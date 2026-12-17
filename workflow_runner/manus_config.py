"""Local Manus credential for the SCI Research adapter. No network access."""
import os
from pathlib import Path


def key_path():
    return Path(os.environ["LOCALAPPDATA"]) / "WorkflowRunner" / "manus.env"


def read_key():
    try:
        lines = key_path().read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise ValueError("อ่านไฟล์ manus.env ไม่ได้ โปรดบันทึกเป็น UTF-8") from None
    entries = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    if len(entries) != 1 or not entries[0].startswith("MANUS_API_KEY="):
        raise ValueError("ระบุ MANUS_API_KEY เพียงบรรทัดเดียวใน manus.env")
    value = entries[0].partition("=")[2].strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value or value[0] in ("'", '"'):
        raise ValueError("ใส่คีย์หลัง MANUS_API_KEY= โดยไม่ใส่เครื่องหมายคำพูด")
    return value
