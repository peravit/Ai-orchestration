"""Capture original bytes and immutable text extracts for a workflow run."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from .store import save

EXTENSIONS = ("pdf", "docx", "xlsx", "xls")
MAX_FILES = 10
MAX_MB = 20
TOTAL_MB = 50
MAX_CHARS = 250_000
TOPIC_EXTENSIONS = ("pdf", "docx")
TOPIC_ID = "@topic/project.txt"
MIB = 1024 * 1024


def check_size(sizes):
    if len(sizes) > MAX_FILES or sum(sizes) > TOTAL_MB * MIB:
        raise ValueError(f"แนบได้ไม่เกิน {MAX_FILES} ไฟล์ รวมไม่เกิน {TOTAL_MB} MB")
    if any(not 0 < size <= MAX_MB * MIB for size in sizes):
        raise ValueError(f"แต่ละไฟล์ต้องมีข้อมูลและมีขนาดไม่เกิน {MAX_MB} MB")


def extension(name):
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in EXTENSIONS or any(ord(c) < 32 or c in '/\\:' for c in name):
        raise ValueError("ชื่อไฟล์ไม่ถูกต้อง รองรับ .pdf .docx .xlsx และ .xls")
    return ext


def preview(name, data):
    check_size([len(data)])
    ext = extension(name)
    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("extract.py").resolve()), ext],
            input=data, capture_output=True, timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError("อ่านไฟล์เกิน 45 วินาที ลองแบ่งไฟล์ให้เล็กลง") from None
    except (OSError, ValueError):
        raise ValueError("ตัวอ่านเอกสารทำงานไม่สำเร็จ ลองบันทึกไฟล์ใหม่") from None
    if "error" in result:
        raise ValueError(result["error"])
    return result


def validate_uploads(flow, uploads):
    from .library import verify_roles
    verify_roles(flow, uploads)
    check_size([len(doc["data"]) for doc in uploads])
    ids = {t["id"] for t in flow["tasks"]}
    if flow.get("require_uploads") and not uploads:
        raise ValueError("Workflow นี้ต้องแนบเอกสารอย่างน้อยหนึ่งไฟล์")
    if sum(len(doc["text"]) for doc in uploads) > MAX_CHARS:
        raise ValueError("ข้อความรวมเกิน 250,000 ตัวอักษร กรุณาแบ่งเป็นหลายรอบ")
    for doc in uploads:
        extension(doc["name"])
        if not doc["text"].strip() or not doc["targets"] or not set(doc["targets"]) <= ids:
            raise ValueError("ตรวจข้อความและเลือกขั้นที่อ่านเอกสารอย่างน้อยหนึ่งขั้นต่อไฟล์")


def project_title(name, text):
    # Text PDFs and Word table rows (serialized as JSON) use different separators.
    for line in text.splitlines():
        if line.startswith("["):
            try:
                cells = json.loads(line)
            except ValueError:
                continue
            if not isinstance(cells, list):
                continue
            line = " ".join(map(str, cells))
        match = re.match(r"^\s*(?:[0-9๐-๙]+[.)]?\s*)?(?:ชื่อโครงการ|Project title)\s*[:：]?\s*(.+)$", line, re.I)
        if match:
            title = " ".join(match[1].strip(" .…_:-").split())
            if title and len(title) <= 240:
                return title
    return Path(name).stem


def validate_topic(flow, topic, doc, uploads):
    if flow.get("assembly") != "sci" or extension(doc["name"]) not in TOPIC_EXTENSIONS:
        raise ValueError("หัวข้อโครงการรับเฉพาะไฟล์ PDF หรือ DOCX")
    check_size([len(doc["data"]), *(len(d["data"]) for d in uploads)])
    if not topic.strip() or not doc["text"].strip():
        raise ValueError("ตรวจหัวข้อสำหรับค้นคว้าและเนื้อหาโครงการให้ครบ")
    if len(doc["text"]) > MAX_CHARS:
        raise ValueError("เนื้อหาโครงการเกิน 250,000 ตัวอักษร")


def record(folder, path, name, data):
    save(folder / path, data)
    return {"name": name, "path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def snapshot_topic(folder, doc):
    name = doc["name"]
    original = record(folder, f"input/topic/original.{extension(name)}", name, doc["data"])
    extract = record(folder, "input/topic/project.txt", "project.txt", doc["text"].encode("utf-8"))
    extract["id"] = TOPIC_ID
    return dict(original=original, extract=extract, summary=doc["summary"], notes=doc["notes"],
                targets=["analysis", "proposal", "diagram"])


def snapshot(folder, uploads):
    sources = []
    for i, doc in enumerate(uploads, 1):
        # User-supplied names are metadata only, never filesystem paths.
        name = doc["name"]
        stem = doc.get("role") or f"{i:02}"
        if not stem.isascii() or not stem.replace("_", "").isalnum():
            raise ValueError("รหัสเอกสารไม่ถูกต้อง")
        original = record(folder, f"input/originals/{stem}.{extension(name)}", name, doc["data"])
        header = json.dumps({"source": name, "source_id": stem, "warnings": doc["notes"]}, ensure_ascii=False)
        text = (header + "\n\n" + doc["text"]).encode("utf-8")
        extract = record(folder, f"input/extracted/{stem}.txt", name + ".txt", text)
        extract["id"] = f"@source/{stem}.txt"
        sources.append(dict(role=doc.get("role"), original=original, extract=extract, targets=doc["targets"],
                            summary=doc["summary"], notes=doc["notes"]))
    return sources

def supplement(folder, attachments, answers):
    """Capture evidence once. It must never be staged for research."""
    from .store import uid
    check_size([len(d["data"]) for d in attachments])
    if len(answers)>30000:
        raise ValueError("คำตอบยาวเกิน 30,000 ตัวอักษร")
    targets=["proposal","diagram"]
    batch=uid()[:12]
    docs=[]
    for i,f in enumerate(attachments):
        info=preview(f["name"],f["data"])
        if not info["text"].strip():
            raise ValueError("อ่านหลักฐานไม่ได้ "+f["name"])
        docs.append(dict(info,name=f["name"],data=f["data"],targets=targets,role=f"extra_{batch}_{i}"))
    if sum(len(d["text"]) for d in docs)>MAX_CHARS:
        raise ValueError("หลักฐานเพิ่มเติมยาวเกิน 250,000 ตัวอักษร")
    result=snapshot(folder,docs)
    if answers.strip():
        stem="answers_"+batch
        entry=record(folder,f"input/extracted/{stem}.txt","คำตอบเจ้าของโครงการ.txt",answers.encode())
        result.append(dict(original=entry,extract=dict(entry,id=f"@source/{stem}.txt"),
                           role=stem,targets=targets,summary="คำตอบเจ้าของโครงการ",notes=[]))
    return result
