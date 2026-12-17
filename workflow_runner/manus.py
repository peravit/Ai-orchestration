"""Manus v2 adapter for the topic-only SCI research step."""
import http.client
import json
import math
import re
from time import monotonic
from urllib.parse import urlencode

from .manus_config import read_key
from .providers import Cancelled
from .store import save


def _object(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


_TEXT = {"type": "string"}
_LIST = {"type": "array", "items": _TEXT}
_REFERENCE = _object(id=_TEXT, title=_TEXT, publisher=_TEXT, year=_TEXT, url=_TEXT, evidence=_TEXT)
_SCHEMA = _object(question=_TEXT, findings=_LIST, alternatives=_LIST, gaps=_LIST,
                  references={"type": "array", "items": _REFERENCE})
TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def select_research(flow):
    """Apply to a per-run copy only. Never alter saved workflow defaults."""
    task = flow["tasks"][0]
    task.update(provider="manus", model="standard", web=True)
    task["system"] = (task.get("system", "").replace("WebSearch", "เครื่องมือค้นเว็บของ Manus")
                      .replace("WebFetch", "หน้าเว็บต้นทางด้วย Manus"))
    task["system"] += (
        "\nใช้เว็บสาธารณะเท่านั้น ห้ามเข้าถึงบัญชี ไฟล์ส่วนตัว หรือติดต่อบุคคลอื่น "
        "ไม่สร้างงานต่อเนื่อง ไม่รอถามผู้ใช้ ให้ใส่สิ่งที่ยังไม่ทราบใน gaps "
        "เปิดอ่านแหล่งต้นฉบับก่อนอ้างอิง ส่งเนื้อหา JSON ในคำตอบโดยตรง"
    )


class Manus:
    def check(self, cwd, stop):
        self._key = read_key()

    def _request(self, endpoint, *, query=None, payload=None):
        # A single fixed HTTPS origin, with no automatic redirects or POST retries.
        conn = http.client.HTTPSConnection("api.manus.ai", timeout=30)
        path = "/v2/" + endpoint
        if query:
            path += "?" + urlencode(query)
        headers = {"x-manus-api-key": self._key, "Content-Type": "application/json"}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        try:
            conn.request("POST" if body else "GET", path, body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            raw = response.read(8_000_001)
        except (OSError, http.client.HTTPException, ValueError):
            raise ValueError("ติดต่อ Manus ไม่สำเร็จ ตรวจเครือข่ายและสถานะงานใน Manus") from None
        finally:
            conn.close()
        if status in (401, 403):
            raise ValueError("Manus ปฏิเสธการเข้าถึง ตรวจคีย์ใน manus.env และสิทธิ์บัญชี")
        if status == 429:
            raise ValueError("Manus จำกัดคำขอชั่วคราว ตรวจโควตาและรอสักครู่ก่อนทำต่อ")
        if not 200 <= status < 300:
            raise ValueError(f"Manus API · {endpoint} · HTTP {status} ตรวจสถานะงานและเครดิตใน Manus")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("อ่านผลตอบกลับจาก Manus ไม่ได้") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError(f"Manus ไม่ยืนยันผลของ {endpoint} โปรดตรวจงานใน Manus")
        return data

    def _result(self, task_id):
        query = dict(task_id=task_id, order="desc", limit=50)
        for _ in range(10):
            page = self._request("task.listMessages", query=query)
            for message in page.get("messages", []):
                result = message.get("structured_output_result")
                if not result:
                    continue
                value = result.get("value")
                if result.get("success") is not True or not isinstance(value, dict):
                    raise ValueError("Manus สร้าง research.json ไม่สำเร็จ ตรวจผลใน Manus ก่อนทำวิจัยใหม่")
                if not isinstance(value.get("references"), list) or not value["references"]:
                    raise ValueError("Manus ไม่ส่งแหล่งอ้างอิง ตรวจผลใน Manus ก่อนทำวิจัยใหม่")
                return value
            if not page.get("has_more") or not page.get("next_cursor"):
                break
            query["cursor"] = page["next_cursor"]
        return None

    def generate(self, task, prompt, folder, stop, *, previous, record):
        if task["id"] != "research" or not task.get("_sci") or (folder/"workspace/inputs.json").exists():
            raise ValueError("Manus ใช้เฉพาะขั้น Research ของ SCI ที่รับหัวข้อโดยไม่มีไฟล์แนบ")
        meta = dict(previous)
        task_id = meta.get("task_id")

        def update(**changes):
            meta.update(changes)
            record(dict(meta))
            save(folder/"manus.json", meta)

        if stop.is_set():
            raise Cancelled()
        if not task_id:
            if meta:
                raise ValueError("ยังยืนยันรหัสงานเดิมไม่ได้ ตรวจใน Manus ก่อนเลือกทำใหม่จากขั้น Research เพื่อป้องกันการใช้เครดิตซ้ำ")
            # Mark submission before sending. A lost response must not generate a second paid task.
            update(status="submitting")
            payload = dict(message={"content": task["system"] + "\n\n" + prompt},
                           structured_output_schema=_SCHEMA, agent_profile="standard",
                           share_visibility="private", clear_connectors=True, locale="th",
                           async_title=True)
            try:
                created = self._request("task.create", payload=payload)
            except ValueError as exc:
                raise ValueError(f"{exc} · ตรวจใน Manus ก่อนกดทำใหม่จากขั้น Research") from None
            task_id = created.get("task_id")
            if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
                raise ValueError("ไม่ได้รับรหัสงานที่ใช้ได้ ตรวจใน Manus ก่อนทำใหม่")
            update(task_id=task_id, status="running")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
            raise ValueError("รหัสงาน Manus ไม่ถูกต้อง")

        deadline = monotonic() + 1800
        stopped_at = None
        while True:
            if stop.is_set():
                try:
                    self._request("task.stop", payload={"task_id": task_id})
                except ValueError:
                    update(stop_unconfirmed=True)
                else:
                    update(status="cancel_requested")
                raise Cancelled()
            if monotonic() >= deadline:
                raise ValueError("รอ Manus ครบ 30 นาที งานอาจยังใช้เครดิตอยู่ ตรวจใน Manus แล้วกดทำต่อเพื่อดึงงานเดิม")
            info = self._request("task.detail", query={"task_id": task_id}).get("task")
            if not isinstance(info, dict) or info.get("id") != task_id:
                raise ValueError("ตรวจสอบรหัสงาน Manus ไม่ได้")
            status = info.get("status")
            if status not in ("running", "waiting", "stopped", "error", "deleted"):
                raise ValueError("ไม่รู้จักสถานะงาน Manus โปรดตรวจงานใน Manus")
            usage = info.get("credit_usage")
            changes = {"status": status}
            if type(usage) in (int, float) and math.isfinite(usage) and usage >= 0:
                changes["credit_usage"] = usage
            if any(meta.get(k) != v for k,v in changes.items()) or not (folder/"manus.json").exists():
                update(**changes)
            if status == "waiting":
                raise ValueError("Manus รอคำตอบหรือการยืนยัน เปิดงานใน Manus แล้วกลับมากดทำต่อจากจุดที่หยุด")
            if status in ("error", "deleted"):
                raise ValueError("งาน Manus ผิดพลาดหรือถูกลบ ตรวจใน Manus ก่อนสั่งทำใหม่จากขั้น Research")
            if status == "stopped" and not info.get("has_running_background_jobs"):
                stopped_at = stopped_at or monotonic()
                result = self._result(task_id)
                if result is not None:
                    save(folder/"web.json", dict(provider="manus", task_id=task_id,
                         reported_sources=[r.get("url") for r in result["references"] if isinstance(r, dict)]))
                    return json.dumps(result, ensure_ascii=False, allow_nan=False)
                if monotonic() - stopped_at > 45:
                    raise ValueError("Manus หยุดแล้วแต่ยังไม่มีผล JSON ให้ตรวจงานใน Manus แล้วดึงผลเดิมด้วยปุ่มทำต่อ")
            else:
                stopped_at = None
            stop.wait(5)
