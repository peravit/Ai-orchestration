"""The native clients own credentials. Never load their token stores."""
import json
import os
import shutil
import subprocess as sp
import time
import sys
from tempfile import TemporaryFile
from pathlib import Path
from typing import Protocol

from .store import save, read
from .artifacts import contract, names_for
from .reader import read_chunk


def reader_config(folder):
    base = folder / "workspace"
    if (base / "inputs.json").is_file():
        return {"command": sys.executable,
                "args": ["-I", str(Path(__file__).with_name("reader.py").resolve()), str(base.resolve())]}


class Provider(Protocol):
    def check(self, cwd, stop): ...
    def generate(self, task, prompt, folder, stop) -> str: ...


class Cancelled(Exception):
    pass


class Demo:
    def check(self, cwd, stop):
        pass

    def generate(self, task, prompt, folder, stop):
        if stop.wait(1.5):
            raise Cancelled()
        base = folder / "workspace"
        if reader_config(folder):
            for entry in read(base / "inputs.json"):
                offset = 0
                while offset is not None:
                    offset = read_chunk(base.resolve(), entry, offset)["next_offset"]
        summary = f"[จำลอง · {task['provider']}] {task['name']} รับข้อความ {len(prompt)} ตัวอักษร"
        if "_demo_quality" in task:
            return json.dumps(task["_demo_quality"],ensure_ascii=False)
        if task.get("_sci"):
            from .proposal import example
            return json.dumps(example(task["id"]), ensure_ascii=False)
        cfg = contract(task)
        sample = {".json": '{"demo":true}', ".csv": "item,value\ndemo,1",
                  ".md": summary, ".html": "<html><body>Demo</body></html>"}
        files = {n: sample[Path(n).suffix] for n in names_for(cfg) or ["output.md"]}
        if cfg["format"] == "multiple" or not cfg["required"]:
            return json.dumps(dict(files=files, summary=summary), ensure_ascii=False)
        return next(iter(files.values()))


def executable(name):
    path = shutil.which(name + ".exe" if os.name == "nt" else name)
    if path:
        return path
    if os.name == "nt":
        candidates = [Path.home() / ".local/bin" / (name + ".exe")]
        if name == "codex":
            base = Path.home() / "AppData/Local/OpenAI/Codex/bin"
            candidates.extend(sorted(base.glob("*/codex.exe"), key=lambda p: -p.stat().st_mtime))
        for p in candidates:
            if p.is_file():
                return str(p)
    raise ValueError(f"ไม่พบ {name} CLI ติดตั้งตัว native แล้วเปิดแอปอีกครั้ง")


def clean_env():
    keep = set("PATH PATHEXT HOME USERPROFILE HOMEDRIVE HOMEPATH LOCALAPPDATA APPDATA "
               "TEMP TMP SYSTEMROOT WINDIR COMSPEC PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) "
               "USERNAME COMPUTERNAME LANG LC_ALL TERM".split())
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def reason(message):
    for terms, hint in [
        (("invalid model", "model_not_found", "unsupported model", "model is not available"),
         "โมเดลไม่พร้อมใช้ ตรวจสอบสิทธิ์และโมเดลที่เลือก"),
        (("quota exceeded", "usage limit reached", "usage limit exceeded", "hit your limit",
          "hit your usage limit", "insufficient_quota"), "โควตาหมด รอรอบใหม่ก่อนทำต่อ"),
        (("rate_limit", "rate limit"), "ถึงขีดจำกัดการเรียกใช้งาน รอก่อนทำต่อ"),
        (("not logged in", "unauthorized", "authentication failed", "please log in"),
         "ตรวจสอบการลงชื่อเข้าใช้ใน CLI"),
        (("permission denied", "permission required", "requires approval"),
         "งานต้องการสิทธิ์เพิ่มเติม ลองปรับคำสั่งงาน"),
    ]:
        if any(term in message.lower() for term in terms):
            return hint
    return "CLI ทำงานไม่สำเร็จโดยไม่ทราบสาเหตุ ตรวจเวอร์ชันและสถานะ CLI"


def invoke(args, cwd, stop, prompt="", log=None, timeout=25):
    if stop.is_set():
        raise Cancelled()
    # File-backed stdin avoids blocking a Windows writer on large prompts.
    env = clean_env()
    temp = cwd / "tmp" if log and (cwd / "tmp").is_dir() else None
    if temp:
        env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    with TemporaryFile(dir=temp) as source:
        source.write(prompt.encode("utf-8"))
        source.seek(0)
        proc = sp.Popen(args, cwd=cwd, env=env, shell=False,
                        stdin=source, stdout=sp.PIPE, stderr=sp.PIPE,
                        creationflags=getattr(sp, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + timeout
    try:
        while True:
            if stop.is_set():
                raise Cancelled()
            if time.monotonic() >= deadline:
                raise ValueError(f"หมดเวลา {timeout} วินาที")
            try:
                out, err = proc.communicate(timeout=.35)
                break
            except sp.TimeoutExpired:
                continue
    finally:
        if proc.poll() is None:
            if os.name == "nt":
                try:
                    sp.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                            "/PID", str(proc.pid), "/T", "/F"], timeout=5,
                           capture_output=True, creationflags=sp.CREATE_NO_WINDOW)
                except (OSError, sp.TimeoutExpired):
                    pass
            proc.kill()
            proc.wait(timeout=5)
    if log:
        save(log / "stdout.log", f"exit={proc.returncode} bytes={len(out)}")
        save(log / "stderr.log", f"bytes={len(err)}")
    if proc.returncode:
        raise ValueError(f"exit {proc.returncode} · " + reason((err + out).decode("utf-8", "replace")))
    return out.decode("utf-8"), err.decode("utf-8", "replace")


class Codex:
    def check(self, cwd, stop):
        self.bin = executable("codex")
        try:
            out, err = invoke([self.bin, "login", "status"], cwd, stop)
        except ValueError as exc:
            raise ValueError(f"ตรวจ codex login status ไม่สำเร็จ · {exc}") from None
        if (out + err).strip() != "Logged in using ChatGPT":
            raise ValueError("ต้องใช้ codex login ผ่าน ChatGPT")
        help_text, _ = invoke([self.bin, "exec", "--help"], cwd, stop)
        if "--ignore-user-config" not in help_text:
            raise ValueError("อัปเดต Codex CLI ให้รองรับ --ignore-user-config")

    def generate(self, task, prompt, folder, stop):
        result = folder / "answer.tmp"
        args = [self.bin, "--no-daemon", "-a", "never", "exec", "--ignore-user-config",
                "--ignore-rules", "--ephemeral", "--sandbox", "read-only", "--skip-git-repo-check",
                "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
                "-o", str(result)]
        mcp = reader_config(folder)
        if mcp:
            for key, value in dict(mcp, required=True, default_tools_approval_mode="writes").items():
                args += ["-c", "mcp_servers.workflow." + key + "=" + json.dumps(value, ensure_ascii=False)]
        for feature in ("hooks", "plugins", "shell_tool", "unified_exec"):
            args += ["--disable", feature]
        args += ["-c", 'web_search="disabled"']
        if task.get("system"):
            args += ["-c", "developer_instructions=" + json.dumps(task["system"], ensure_ascii=False)]
        if task["model"]:
            args += ["--model", task["model"]]
        invoke(args + ["-"], folder / "workspace", stop, prompt, folder, 900)
        if not result.is_file():
            raise ValueError("Codex ไม่ส่งคำตอบสุดท้าย")
        answer = result.read_text(encoding="utf-8")
        result.unlink()
        return answer


class Claude:
    def check(self, cwd, stop):
        self.bin = executable("claude")
        if os.name == "nt":
            managed = Path(os.environ["PROGRAMFILES"]) / "ClaudeCode"
            if (managed / "managed-settings.json").exists() or (managed / "managed-settings.d").exists():
                raise ValueError("พบ managed settings ของ Claude ตรวจเส้นทางเรียกเก็บเงินไม่ได้")
        help_text, _ = invoke([self.bin, "--help"], cwd, stop)
        if "--restricted" not in help_text:
            raise ValueError("ต้องใช้ Claude Code ที่รองรับ --restricted")
        try:
            raw, _ = invoke([self.bin, "auth", "status"], cwd, stop)
        except ValueError as exc:
            raise ValueError(f"ตรวจ claude auth status ไม่สำเร็จ · {exc}") from None
        info = json.loads(raw)
        if not (info.get("loggedIn") is True and info.get("authMethod") == "claude.ai"
                and info.get("apiProvider") == "firstParty"
                and info.get("subscriptionType") in ("pro", "max", "ultra", "team", "enterprise")
                and not info.get("apiKeySource")):
            raise ValueError("ยืนยัน Claude subscription ไม่ได้ ตรวจ claude auth status และลงชื่อเข้าใช้ผ่าน Claude")

    def generate(self, task, prompt, folder, stop):
        web = task.get("web", False)
        allowed = ["WebSearch", "WebFetch"] if web else []
        args = [self.bin, "-p", "--restricted", "--output-format", "stream-json" if web else "json",
                "--permission-mode", "dontAsk", "--tools", ",".join(allowed), "--strict-mcp-config",
                "--no-session-persistence", "--disable-slash-commands"]
        if web:
            args.append("--verbose")
        if task.get("system"):
            args += ["--append-system-prompt", task["system"]]
        mcp = reader_config(folder)
        if mcp:
            args += ["--mcp-config", json.dumps({"mcpServers": {"workflow": mcp}})]
            allowed.append("mcp__workflow__read_artifact")
        else:
            args += ["--disallowedTools", "mcp__*"]
        if allowed:
            args += ["--allowedTools", *allowed]
        if task["model"]:
            args += ["--model", task["model"]]
        raw, _ = invoke(args, folder / "workspace", stop, prompt, folder, 900)
        if web:
            events = [json.loads(line) for line in raw.splitlines() if line.strip()]
            obj = next((e for e in reversed(events) if e.get("type") == "result"), {})
            calls, success = {}, set()
            for event in events:
                message = event.get("message")
                if not isinstance(message,dict):
                    continue
                for block in message.get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use" and block.get("name") in ("WebSearch", "WebFetch"):
                        calls[block["id"]] = block["name"]
                    elif block.get("type") == "tool_result" and not block.get("is_error"):
                        success.add(block["tool_use_id"])
            used = [v for k,v in calls.items() if k in success]
            save(folder / "web.json", {"successful_tools": used})
            if "WebSearch" not in used or "WebFetch" not in used:
                raise ValueError("ยืนยันการค้นและเปิดหน้าแหล่งข้อมูลไม่ได้ ตรวจ WebSearch / WebFetch ใน Claude Code")
        else:
            obj = json.loads(raw)
        if obj.get("permission_denials"):
            raise ValueError("Claude ต้องการสิทธิ์เพิ่มเติม โปรดปรับคำสั่งงาน")
        if obj.get("subtype") != "success" or obj.get("is_error") is not False:
            raise ValueError(reason(str(obj.get("result"))))
        return obj.get("result")


NATIVE = {"codex": Codex, "claude": Claude}
