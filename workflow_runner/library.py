"""Content-addressed, local originals. Workflow settings store only role and digest."""
import hashlib
import re

from .store import ROOT, read, save
from .uploads import preview, extension, check_size

BASE = ROOT / "data/library"
NOTES = ROOT / "examples/notes"


def local_defaults():
    """Only use local page notes when the exact source file matches."""
    path = NOTES / "defaults.json"
    if not path.is_file():
        return {}
    values = read(path)
    return {role: key for role, key in values.items()
            if role in ("regional_plan", "proposal_guide", "proposal_template")
            and isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def analyze(name, data):
    key = digest(data)
    check_size([len(data)])
    local = local_defaults()
    if key == local.get("proposal_guide") and (NOTES/"guide.md").is_file():
        return dict(text=(NOTES/"guide.md").read_text(encoding="utf-8"),
                    notes=["คู่มือเป็นภาพ ใช้บันทึกสรุปรายหน้า 1–19 ตรวจอัตราเบิกจ่ายกับต้นฉบับก่อนยื่น"],
                    summary="19 หน้า · บันทึกจากภาพ")
    out = preview(name, data)
    if key == local.get("regional_plan") and (NOTES/"north.md").is_file():
        out["text"] += "\n\n" + (NOTES/"north.md").read_text(encoding="utf-8")
        out["notes"] = ["หน้า 10–13 ใช้บันทึกจากภาพประกอบ ตรวจความต่างของกราฟหน้า 10 และ 13"]
    return out


def register(name, data):
    result = analyze(name, data)
    key = digest(data)
    save(BASE/key/"original", data)
    save(BASE/key/"metadata.json", dict(name=name, **result))
    return key


def fetch(key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("รหัสเอกสารไม่ถูกต้อง")
    data = (BASE/key/"original").read_bytes()
    if digest(data) != key:
        raise ValueError("ต้นฉบับในคลังเปลี่ยนไป กรุณาเลือกใหม่")
    meta = read(BASE/key/"metadata.json")
    return dict(meta, data=data)


def options():
    return {p.parent.name: read(p)["name"] for p in BASE.glob("*/metadata.json")
            if re.fullmatch("[0-9a-f]{64}", p.parent.name)}


def seed():
    defaults = local_defaults()
    missing = {key for key in defaults.values()
               if not all((BASE/key/n).is_file() for n in ("metadata.json","original"))}
    if missing:
        for path in (ROOT/"examples/test").glob("*"):
            if path.is_file() and path.suffix.lower() in (".pdf", ".docx"):
                data = path.read_bytes()
                key = digest(data)
                if key in missing:
                    register(path.name, data)
                    missing.remove(key)
    return {role:key for role,key in defaults.items() if key not in missing}


def validate_roles(flow):
    roles = {}
    if not isinstance(flow.get("slots",[]),list):
        raise ValueError("รายการช่องเอกสารไม่ถูกต้อง")
    for item in flow.get("slots", []):
        if not isinstance(item,dict) or not all(isinstance(item.get(k),str) for k in ("key","label","ext")):
            raise ValueError("ระบุรหัส ชื่อ และประเภทเอกสารให้ครบ")
        if not isinstance(item.get("required",True),bool) or not isinstance(item.get("default",""),str):
            raise ValueError("ตรวจค่าเริ่มต้นของช่องเอกสาร")
        k = item["key"]
        if not re.fullmatch("[a-z][a-z0-9_]{0,39}", k) or k in roles or not item["label"].strip():
            raise ValueError("ระบุชื่อและรหัสเอกสารไม่ซ้ำ ใช้อักษรอังกฤษเล็ก เลข หรือ _")
        if item["ext"] not in ("docx","pdf","xlsx","xls"):
            raise ValueError("ชนิดเอกสารไม่ถูกต้อง")
        roles[k] = item["ext"]
    used = set()
    for t in flow["tasks"]:
        if not isinstance(t.get("roles",[]),list) or not all(isinstance(k,str) for k in t.get("roles",[])):
            raise ValueError("รายการเอกสารของงานไม่ถูกต้อง")
        used.update(t.get("roles", []))
        if t["provider"] == "manus":
            io = t.get("io", {})
            if (flow.get("assembly") != "sci" or t["id"] != "research" or
                    not t.get("web") or t.get("roles") or io.get("uploads") or io.get("source") != "none"):
                raise ValueError("Manus ใช้ได้เฉพาะ Research ของ SCI ที่ค้นเว็บจากหัวข้อโดยไม่รับเอกสาร")
        elif t.get("web") and t["provider"] != "claude":
            raise ValueError("เปิดการค้นเว็บได้ในขั้น Claude หรือ Manus Research เท่านั้น")
        if not isinstance(t.get("system",""),str) or len(t.get("system","")) > 10000:
            raise ValueError("System prompt ต้องเป็นข้อความไม่เกิน 10,000 ตัวอักษร")
    if used != set(roles):
        raise ValueError("เลือกผู้รับให้ครบทุกเอกสารและเอารหัสเอกสารที่เลิกใช้แล้วออก")
    if flow.get("assembly") == "sci":
        if (roles.get("proposal_template") != "docx" or
            any(not slot.get("required",True) for slot in flow["slots"]) or
            [t["id"] for t in flow["tasks"]] != ["research","analysis","proposal","diagram"]):
            raise ValueError("โหมดประกอบ SCI ต้องใช้แม่แบบ proposal_template และลำดับงานเดิม 4 ขั้น")
        for t, name in zip(flow["tasks"], ["research.json","analysis.json","proposal.json","diagrams.json"]):
            if t.get("io",{}).get("names") != [name] or t["io"].get("format") != "json" or not t["io"].get("required"):
                raise ValueError("โหมด SCI ต้องใช้ไฟล์ JSON ตามชื่อเดิม " + name)


def verify_roles(flow, uploads):
    index = {doc.get("role"):doc for doc in uploads if doc.get("role")}
    for slot in flow.get("slots", []):
        role = slot["key"]
        doc = index.get(role)
        if not doc:
            if slot.get("required",True):
                raise ValueError("ต้องแนบ " + slot["label"])
            continue
        expected = [t["id"] for t in flow["tasks"] if role in t.get("roles", [])]
        if extension(doc["name"]) != slot["ext"] or expected != doc["targets"]:
            raise ValueError("ตรวจประเภทและผู้รับ " + slot["label"])
        if role == "proposal_template" and flow.get("assembly") == "sci":
            from .proposal import template
            template(doc["data"])
