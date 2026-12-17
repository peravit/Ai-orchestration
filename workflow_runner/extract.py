"""Local document text extraction, run in an isolated Python process via stdin."""
import io
import json
import sys
import zipfile
from itertools import zip_longest

MAX_CHARS = 250_000


class InvalidDocument(Exception):
    pass


class Text:
    def __init__(self):
        self.parts = []
        self.size = 0
        self.notes = []
        self.count = 0

    def add(self, label, value):
        value = value.strip().replace("\x00", "")
        if not value:
            return
        line = f"[{label}]\n{value}\n"
        self.size += len(line) + 1
        if self.size > MAX_CHARS:
            raise InvalidDocument("ข้อความเกิน 250,000 ตัวอักษร กรุณาแบ่งเอกสารเป็นไฟล์ย่อย")
        self.parts.append(line)
        self.count += 1


def pdf(data, out):
    from pypdf import PdfReader
    document = PdfReader(io.BytesIO(data))
    if document.is_encrypted:
        raise InvalidDocument("PDF เข้ารหัส กรุณาใช้สำเนาที่ปลดล็อกแล้ว")
    blank = []
    for number, page in enumerate(document.pages, 1):
        value = page.extract_text() or ""
        if not value.strip():
            blank.append(number)
        out.add(f"หน้า {number}", value)
    if not out.parts:
        raise InvalidDocument("ไม่พบข้อความใน PDF หากเป็นไฟล์สแกน ให้ทำ OCR ก่อนอัปโหลด")
    if blank:
        pages = ", ".join(map(str, blank[:20])) + (" …" if len(blank) > 20 else "")
        out.notes.append(f"ไม่พบข้อความ {len(blank)} หน้า อาจเป็นภาพสแกนหรือหน้าว่าง ได้แก่ {pages}")
    return f"{len(document.pages)} หน้า"


def word(data, out):
    from docx import Document
    from docx.text.paragraph import Paragraph
    document = Document(io.BytesIO(data))
    paragraphs = tables = 0
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            paragraphs += 1
            out.add(f"ย่อหน้า {paragraphs}", block.text)
        else:
            tables += 1
            for index, row in enumerate(block.rows, 1):
                values = [cell.text.strip() for cell in row.cells]
                if any(values):
                    out.add(f"ตาราง {tables} แถว {index}", json.dumps(values, ensure_ascii=False))
    if document.inline_shapes:
        out.notes.append("เอกสารมีรูปประกอบ ระบบอ่านเฉพาะข้อความและตาราง")
    return f"{paragraphs} ย่อหน้า · {tables} ตาราง"


def excel(data, out):
    from openpyxl import load_workbook
    formulas = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    cached = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    missing = total = hidden = 0
    try:
        for ws in formulas.worksheets:
            if ws.sheet_state != "visible":
                hidden += 1
                continue
            values = cached[ws.title]
            ws.reset_dimensions()
            values.reset_dimensions()
            for row, saved in zip_longest(ws.iter_rows(), values.iter_rows(), fillvalue=()):
                cells = {}
                for cell, result in zip_longest(row, saved):
                    if cell is None or cell.value is None:
                        continue
                    value = cell.value
                    if cell.data_type == "f":
                        total += 1
                        cached_value = getattr(result, "value", None)
                        missing += int(cached_value is None)
                        value = {"formula": getattr(value, "text", value), "cached": cached_value}
                    cells[cell.coordinate] = value
                if cells:
                    out.add(f"ชีต {ws.title}", json.dumps(cells, ensure_ascii=False, default=str))
        if total:
            out.notes.append(f"พบ {total} สูตร ใช้ค่าที่บันทึกล่าสุด ไม่คำนวณใหม่ มี {missing} สูตรที่ไม่มีค่าบันทึก")
        if hidden:
            out.notes.append(f"ข้ามชีตที่ซ่อนอยู่ {hidden} ชีต")
        return f"{len(formulas.worksheets)-hidden} ชีต · {out.count} แถวข้อมูล"
    finally:
        formulas.close()
        cached.close()


def legacy_excel(data, out):
    import xlrd
    from openpyxl.utils.cell import get_column_letter
    book = xlrd.open_workbook(file_contents=data, on_demand=True)
    hidden = 0
    try:
        for index in range(book.nsheets):
            sheet = book.sheet_by_index(index)
            if sheet.visibility:
                hidden += 1
                continue
            for r in range(sheet.nrows):
                cells = {}
                for c, cell in enumerate(sheet.row(r)):
                    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        continue
                    val = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        val = xlrd.xldate_as_datetime(val, book.datemode).isoformat()
                    elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                        val = bool(val)
                    elif cell.ctype == xlrd.XL_CELL_ERROR:
                        val = xlrd.error_text_from_code.get(val, "#ERROR")
                    cells[f"{get_column_letter(c+1)}{r+1}"] = val
                if cells:
                    out.add(f"ชีต {sheet.name}", json.dumps(cells, ensure_ascii=False))
            book.unload_sheet(index)
        out.notes.append("ไฟล์ .xls แสดงค่าที่บันทึกไว้ ไม่แสดงสูตรหรือคำนวณใหม่")
        if hidden:
            out.notes.append(f"ข้ามชีตที่ซ่อนอยู่ {hidden} ชีต")
        return f"{book.nsheets-hidden} ชีต · {out.count} แถวข้อมูล"
    finally:
        book.release_resources()


def extract(ext, data):
    if ext in ("docx", "xlsx"):
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise InvalidDocument("เปิดไฟล์ไม่ได้ ตรวจชนิดไฟล์และการตั้งรหัสผ่าน")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = archive.infolist()
            if len(files) > 5000 or sum(f.file_size for f in files) > 100 * 1024**2:
                raise InvalidDocument("เอกสารขยายแล้วใหญ่เกินไป กรุณาแบ่งไฟล์")
            required = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
            if required not in archive.namelist() or any(f.flag_bits & 1 for f in files):
                raise InvalidDocument("ชนิดไฟล์ไม่ถูกต้องหรือไฟล์เข้ารหัส")
    out = Text()
    summary = {"pdf": pdf, "docx": word, "xlsx": excel, "xls": legacy_excel}[ext](data, out)
    if not out.parts:
        raise InvalidDocument("ไม่พบข้อความหรือข้อมูลตารางที่อ่านได้")
    return dict(summary=summary, notes=out.notes, text="\n".join(out.parts))


if __name__ == "__main__":
    try:
        result = extract(sys.argv[1], sys.stdin.buffer.read())
    except InvalidDocument as exc:
        result = {"error": str(exc)}
    except ImportError:
        result = {"error": "ติดตั้งไลบรารีอ่านเอกสารจาก requirements.txt ให้ครบ"}
    except Exception:
        result = {"error": "อ่านเอกสารไม่ได้ ตรวจรูปแบบ ความสมบูรณ์ และรหัสผ่านของไฟล์"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
