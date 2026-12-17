"""Workflow file contracts, output validation and per-attempt handoff."""
import csv
import hashlib
import io
import json
import re
from pathlib import Path

from .store import save

FORMATS = {"auto": "", "markdown": ".md", "json": ".json", "csv": ".csv", "html": ".html", "multiple": ""}
SOURCES = {"all": "ทุกขั้นก่อนหน้า", "previous": "ขั้นล่าสุด", "selected": "เลือกขั้น", "none": "เฉพาะโจทย์"}
MODES = {"auto": "อัตโนมัติ", "files": "อ่านจากไฟล์", "selected": "เลือกไฟล์", "text": "แนบข้อความ"}
INLINE = 12_000


def contract(task):
    return {"source": "all", "tasks": [], "mode": "auto", "files": [],
            "format": "auto", "names": [], "required": True, **task.get("io", {})}


def names_for(cfg):
    ext = FORMATS[cfg["format"]]
    return cfg["names"] or (["output" + ext] if ext else [])


def valid_name(name):
    return (isinstance(name, str) and re.fullmatch(r"[\wก-๙][\wก-๙ .()-]{0,70}\.(md|csv|json|html)", name)
            and not Path(name).is_reserved() and ".." not in name)


def source_ids(cfg, ids):
    return {"all": ids, "previous": ids[-1:], "selected": cfg["tasks"], "none": []}[cfg["source"]]


def check_io(task, earlier):
    cfg = contract(task)
    if "uploads" in cfg and not isinstance(cfg["uploads"], bool):
        raise ValueError("เลือกการรับเอกสารเป็นเปิดหรือปิด")
    if any(not isinstance(cfg[key], str) or cfg[key] not in options
           for key, options in (("source", SOURCES), ("mode", MODES), ("format", FORMATS))):
        raise ValueError("รูปแบบการรับหรือส่งไฟล์ไม่ถูกต้อง")
    for key in ("files", "tasks", "names"):
        if not isinstance(cfg[key], list) or not all(isinstance(x, str) for x in cfg[key]):
            raise ValueError("รายการไฟล์หรือขั้นตอนไม่ถูกต้อง")
    ids = source_ids(cfg, list(earlier))
    if cfg["source"] == "selected" and (not ids or any(k not in earlier for k in ids)):
        raise ValueError("เลือกขั้นต้นทางที่อยู่ก่อนงานนี้")
    if cfg["mode"] in ("selected", "files") and not ids:
        raise ValueError("ต้องมีขั้นต้นทางเพื่ออ่านไฟล์")
    if cfg["mode"] == "selected":
        if not cfg["files"]:
            raise ValueError("เลือกไฟล์รับเข้าอย่างน้อยหนึ่งไฟล์")
        for key in cfg["files"]:
            origin, _, filename = key.partition("/")
            if origin not in ids or not valid_name(filename) or filename not in possible_names(earlier[origin]):
                raise ValueError("ตรวจรายการไฟล์ต้นทางอีกครั้ง")
    fmt = cfg["format"]
    names = names_for(cfg)
    if not isinstance(cfg["required"], bool) or (fmt == "multiple" and len(names) < 2):
        raise ValueError("ระบุอย่างน้อยสองชื่อสำหรับ Multiple Files")
    if fmt != "multiple" and len(names) > 1:
        raise ValueError("เลือก Multiple Files เพื่อส่งออกหลายไฟล์")
    if len(names) != len({n.casefold() for n in names}) or len(names) > 12:
        raise ValueError("ใช้ชื่อไฟล์ไม่ซ้ำ สูงสุด 12 ไฟล์")
    if any(not valid_name(n) or not n.endswith(FORMATS[fmt]) for n in names):
        raise ValueError("ใช้ชื่อไฟล์พร้อมนามสกุล .md .json .csv หรือ .html ให้ตรงรูปแบบ ห้ามระบุ path")


def possible_names(task):
    return names_for(contract(task)) or ["output" + ext for ext in FORMATS.values() if ext]


def instructions(cfg):
    names = names_for(cfg)
    if cfg["format"] == "multiple" or not cfg["required"]:
        return (
            'Return ONLY a JSON object {"summary":"brief summary","files":{"filename":"full UTF-8 text"}}. '
            "Use escaped strings for file content, even JSON files. "
            + ("Include every file. " if cfg["required"] else "Files may be omitted. Always include a summary. ")
            + "Allowed filenames: " + json.dumps(names or ["output.md"], ensure_ascii=False)
        )
    if names:
        return ("Return ONLY the complete UTF-8 content of " + names[0] +
                ". No code fences or explanation. CSV needs a header and data. HTML needs html and body tags. "
                "The runner writes the response to the file.")
    return "Return the complete deliverable as Markdown, raw JSON, HTML or a fenced csv block."


def strict_json(text):
    def invalid(_):
        raise ValueError("Invalid JSON constant")
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate key")
        return dict(pairs)
    return json.loads(text, parse_constant=invalid, object_pairs_hook=unique)


def verify(name, text):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ValueError(f"{name} ไม่มีข้อมูลที่ใช้ได้")
    ext = Path(name).suffix
    try:
        if ext == ".json":
            if strict_json(text) in (None, {}, [], ""):
                raise ValueError
        if ext == ".csv":
            rows = list(csv.reader(io.StringIO(text), strict=True))
            if (len(rows) < 2 or not rows[0] or not all(x.strip() for x in rows[0])
                    or any(len(row) != len(rows[0]) for row in rows)
                    or not any(cell.strip() for row in rows[1:] for cell in row)):
                raise ValueError
        if ext == ".html" and not re.fullmatch(
                r"\s*(?:<!doctype\s+html>\s*)?<html\b[^>]*>.*?<body\b[^>]*>\s*\S.*?</body>\s*</html>\s*",
                text, re.I | re.S):
            raise ValueError
    except (ValueError, csv.Error):
        raise ValueError(f"ไฟล์ {name} ไม่ผ่านการตรวจรูปแบบหรือไม่มีข้อมูล") from None


def decode(task, answer):
    cfg = contract(task)
    names = names_for(cfg)
    block = re.fullmatch(r"\s*```(\w*)\s*\n(.*?)\n```\s*", answer, re.S)
    text = block[2] if block else answer
    if cfg["format"] == "multiple" or not cfg["required"]:
        try:
            obj = strict_json(text)
            files = obj["files"]
            summary = obj["summary"]
            if not isinstance(files, dict) or not isinstance(summary, str) or not summary.strip():
                raise ValueError
            allowed = set(names or ["output.md"])
            if set(files) - allowed or (cfg["required"] and set(files) != allowed):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise ValueError("ผลลัพธ์ต้องมี summary และไฟล์ตามชื่อที่กำหนด") from None
    else:
        if not names:
            ext = ".md"
            if block and block[1].lower() in ("json", "html", "csv"):
                ext = "." + block[1].lower()
            elif re.match(r"\s*<(?:html\b|!doctype html)", text, re.I):
                ext = ".html"
            elif text.lstrip().startswith(("{", "[")):
                try:
                    strict_json(text)
                    ext = ".json"
                except ValueError:
                    pass
            names = ["output" + ext]
        summary = answer if names[0].endswith(".md") else text
        files = {names[0]: summary}
    for filename, data in files.items():
        verify(filename, data)
    return summary, files


def publish(folder, attempt, task, files):
    entries = []
    for name, text in files.items():
        path = attempt / "output" / name
        save(path, text)
        data = text.encode("utf-8")
        entries.append(dict(id=task["id"] + "/" + name, name=name, task_id=task["id"],
                            path=path.relative_to(folder).as_posix(), bytes=len(data),
                            sha256=hashlib.sha256(data).hexdigest()))
    return entries


def checked(folder, entry):
    path = (folder / entry["path"]).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise ValueError("ไม่พบไฟล์ " + entry["name"])
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError(f"ไฟล์ {entry['name']} ถูกเปลี่ยนหลังจบงาน หยุดเพื่อป้องกันข้อมูลคลาดเคลื่อน")
    return data


def prepare(folder, attempt, task, prior, sources=()):
    cfg = contract(task)
    ids = source_ids(cfg, [item["id"] for item in prior])
    inline, inputs, staged = [], [], []
    remaining = 48_000
    workspace = attempt / "workspace"
    workspace.mkdir(parents=True)
    (workspace / "tmp").mkdir()
    for item in prior:
        if item["id"] not in ids:
            continue
        files = [e for e in item["artifacts"] if not e.get("generated")]
        if not files and cfg["mode"] in ("auto", "text"):
            inline.append({"task": item["task"], "output": item["output"]})
        for entry in files:
            if cfg["mode"] == "selected" and entry["id"] not in cfg["files"]:
                continue
            text = checked(folder, entry).decode("utf-8")
            include = cfg["mode"] == "text" or (
                cfg["mode"] == "auto" and entry["name"].endswith(".md")
                and entry["bytes"] <= min(INLINE, remaining))
            inputs.append(dict(id=entry["id"], sha256=entry["sha256"], route="text" if include else "file"))
            if include:
                inline.append({"task": item["task"], "output": text})
                remaining -= entry["bytes"]
            else:
                save(workspace / "input" / entry["id"], text)
                staged.append({k: entry[k] for k in ("id", "bytes", "sha256")})
    if cfg["mode"] == "selected" and set(cfg["files"]) != {e["id"] for e in staged}:
        raise ValueError("ไม่พบไฟล์ที่เลือกในผลลัพธ์ของงานก่อนหน้า")
    if cfg["mode"] == "files" and not staged:
        raise ValueError("ไม่มีไฟล์รับเข้าจากขั้นที่เลือก")
    for doc in sources:
        if task["id"] not in doc["targets"]:
            continue
        entry = doc["extract"]
        data = checked(folder, entry)
        save(workspace / "input" / entry["id"], data)
        inputs.append(dict(id=entry["id"], name=doc["original"]["name"],
                           sha256=entry["sha256"], route="file"))
        staged.append({k: entry[k] for k in ("id", "bytes", "sha256")})
    if staged:
        save(workspace / "inputs.json", staged)
    return inline, staged, inputs


def audit(attempt, staged):
    path = attempt / "reads.jsonl"
    logs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    for entry in staged:
        end = 0
        for event in sorted(logs, key=lambda e: e["offset"]):
            if event["id"] == entry["id"] and event["sha256"] == entry["sha256"] and event["offset"] <= end:
                end = max(end, event["end"])
        staged_path = {"path": "workspace/input/" + entry["id"], "name": entry["id"], "sha256": entry["sha256"]}
        raw = checked(attempt, staged_path)
        if end != len(raw if entry.get("mime") else raw.decode("utf-8")):
            raise ValueError("อ่านไฟล์ไม่ครบ " + entry["id"] + " ตรวจเครื่องมือ read_artifact หรือเลือกแนบข้อความ")
    return logs


def manifest(folder, flow, state, final=None):
    completed = [
        dict(id=t["id"], name=t["name"], provider=t["provider"], attempt=s["attempts"],
             inputs=s.get("inputs", []), artifacts=s.get("artifacts", []), reads=s.get("reads", []),
             **({"manus": s["manus"]} if "manus" in s else {}))
        for t, s in zip(flow["tasks"], state["steps"]) if s["status"] == "succeeded"
    ]
    save(folder / "manifest.json", dict(version=9,supplements=state.get("supplements",[]), run_id=folder.name, workflow_id=flow["id"],
                                        quality=state.get("quality"),quality_history=state.get("quality_history",[]),
                                        reviews=state.get("reviews", []),
                                        uploads=state.get("uploads", []),
                                        **({"report":flow["report"]} if flow.get("report") else {}),
                                        **({"source_run":state["source_run"]} if state.get("source_run") else {}),
                                        **({"topic_file": state["topic_file"]} if state.get("topic_file") else {}),
                                        demo=state["demo"], tasks=completed, final=final or []))
