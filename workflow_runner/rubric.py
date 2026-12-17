"""Fixed SCI checks. The reviewer supplies evidence, never weights or totals."""
from hashlib import sha256
import json

from . import store

# Each check has two observable tests. A single pass is worth half the weight.
GROUPS = {
    "fit": ("ความสอดคล้องกับโจทย์และเกณฑ์ SCI", 20),
    "evidence": ("หลักฐาน ข้อมูลพื้นที่ และการอ้างอิง", 20),
    "plan": ("เป้าหมาย วิธีดำเนินงาน และตัวชี้วัด", 20),
    "budget": ("งบประมาณและการวัดความคุ้มค่า", 15),
    "feasibility": ("ความเป็นไปได้ ความเสี่ยง และการถ่ายทอด", 15),
    "presentation": ("ความครบถ้วน ภาษา ตาราง และภาพ", 10),
}
ROWS = [
    ("fit",5,0,"ระบุสถานะโครงการชัดเจน","มีหลักฐานยืนยันสิทธิ์และผลเดิมตามสถานะ"),
    ("fit",5,0,"พื้นที่ตรงตามแผนภาค","มีหลักฐานยืนยันห่วงโซ่คุณค่าปีที่ขอ"),
    ("fit",5,0,"กำหนดขอบเขตกลุ่มเป้าหมายได้แน่ชัด","ยืนยันจำนวนผู้เข้าเกณฑ์ได้"),
    ("fit",5,0,"หน่วยงานมีสิทธิตามรายชื่อ","ยืนยันสังกัดทีมรายบุคคลได้"),
    ("evidence",5,0,"มีผลสำรวจพื้นที่ลงนาม","มีทะเบียนผู้เข้าร่วมที่ตรวจสอบได้"),
    ("evidence",5,0,"มีบัญชีฐานรายได้และต้นทุนจริงครบปี","มีข้อมูลปริมาณผลิตและขายจริงครบปี"),
    ("evidence",5,8,"ตัวเลขสำคัญอ้างกลับถึงเอกสารและตำแหน่งได้","แยกข้อมูลโครงการจากตัวอย่างภายนอก"),
    ("evidence",5,8,"แยกผลจริงออกจากเป้าหมายและสมมติฐาน","ระบุข้อมูลที่ยังต้องยืนยันโดยไม่แต่งหลักฐาน"),
    ("plan",5,7,"ปัญหาเชื่อมวัตถุประสงค์","วัตถุประสงค์เชื่อมกิจกรรมทุกข้อ"),
    ("plan",5,7,"กิจกรรมมีผู้รับผิดชอบครบ","แผนรายเดือนตรงกับรายไตรมาส"),
    ("plan",5,7,"KPI มีหน่วยและเป้ารายปีครบ","KPI ระบุวิธีวัดและหลักฐาน"),
    ("plan",5,7,"ผลผลิตสอดคล้องกันทุกปีทุกตาราง","แผนติดตามระบุผู้รายงานและความถี่"),
    ("budget",3,6,"ผลคูณต่อรายการถูกต้อง","ยอดรวมรายปีและรวมโครงการถูกต้อง"),
    ("budget",2,6,"งบตรงกิจกรรม","งบตรงช่วงเวลาและทุกตาราง"),
    ("budget",2,0,"มีหลักฐานอัตราเบิก","มีใบเสนอราคาหรือหลักฐานราคาครบทุกรายการที่ต้องใช้"),
    ("budget",3,0,"กิจกรรมจำเป็นมีแหล่งเงินรองรับครบ","งบไม่เกินเพดาน"),
    ("budget",3,0,"มีข้อมูลฐานจริงสำหรับ BCR","มีหลักฐานรองรับสัดส่วนผลและอัตราคิดลด"),
    ("budget",2,6,"อธิบายวิธีคำนวณ BCR ถูกต้อง","แสดงที่มาและข้อจำกัดของตัวเลขจำลอง"),
    ("feasibility",5,0,"มีหลักฐานกำลังผลิตรองรับเป้า","มีหลักฐานตลาดรองรับเป้า"),
    ("feasibility",5,0,"มีหลักฐานมาตรฐานและความปลอดภัยตามที่จำเป็น","มีหนังสือตอบรับภาคีที่ต้องใช้"),
    ("feasibility",5,8,"ความเสี่ยงมีมาตรการและเกณฑ์ตัดสิน","ระบุแผนถ่ายทอดและการใช้งานต่อ"),
    ("presentation",3,8,"มีหัวข้อครบตามแม่แบบที่ใช้","ฟอร์มและเชิงอรรถที่บังคับครบ"),
    ("presentation",3,8,"ไม่มีคำไทยตัดผิดหรือข้อความหลุดกรอบ","ย่อหน้าและช่องลงนามไม่ขาดช่วงผิดธรรมชาติ"),
    ("presentation",2,7,"ตารางอ่านง่ายและหัวตารางครบเมื่อข้ามหน้า","ภาพและคำอธิบายสีอยู่ด้วยกันและเข้าใจได้"),
    ("presentation",2,7,"ภาษาและหน่วยสม่ำเสมอ","เนื้อหาในภาพและข้อความไม่ขัดกัน"),
]
VALUES = {"PASS":2,"PARTIAL":1,"FAIL":0}
CAUSES = ("regression","overlooked","reassessment")
PATH = store.ROOT / "data/report-skills/rubric.json"


def default():
    return {f"R{i:02}":dict(group=g,ready=r,document=d,a=a,b=b)
            for i,(g,r,d,a,b) in enumerate(ROWS,1)}


def validate(rows):
    expected=default()
    if not isinstance(rows,dict) or rows.keys()!=expected.keys():
        raise ValueError("ต้องมีเกณฑ์ครบ 25 ข้อ")
    for key,row in rows.items():
        orig=expected[key]
        if (not isinstance(row,dict) or row.keys()!=orig.keys() or row["group"]!=orig["group"]
                or any(type(row[k])!=int or not 0<=row[k]<=100 for k in ("ready","document"))
                or row["ready"]<1 or (not orig["document"] and row["document"])
                or any(not isinstance(row[k],str) or not 1<=len(row[k].strip())<=160 or
                       any(ord(c)<32 for c in row[k]) for k in ("a","b"))):
            raise ValueError("ตรวจเงื่อนไขและน้ำหนัก "+key+" ข้อที่ต้องใช้หลักฐานจริงไม่มีคะแนนเอกสาร")
    for g,(label,m) in GROUPS.items():
        if sum(r["ready"] for r in rows.values() if r["group"]==g)!=m:
            raise ValueError(f"{label} ต้องรวม {m} คะแนน")
    if sum(r["document"] for r in rows.values())!=100:
        raise ValueError("คุณภาพเอกสารต้องรวม 100 คะแนน")
    return rows


def current():
    return validate(store.read(PATH) if PATH.exists() else default())


def token(rows):
    return sha256(json.dumps(validate(rows),sort_keys=True).encode()).hexdigest()


INSTRUCTIONS = """
ตรวจตามเกณฑ์คงที่ด้านล่างทีละข้อ R01 ถึง R25 แต่ละข้อมี 2 เงื่อนไข a และ b
PASS เมื่อผ่านทั้งคู่ PARTIAL ผ่านข้อเดียว FAIL ไม่ผ่านทั้งคู่ ให้ยึดหลักฐานจริง ไม่ทราบถือว่ายังไม่ผ่าน
ตอบ JSON เท่านั้น ตามสัญญานี้ ไม่ให้คะแนนตัวเลข ระบบคำนวณเอง
{"summary":"สรุปความพร้อมและข้อจำกัด","checks":{"R01":{"status":"PARTIAL","evidence":"a ผ่านเพราะ... b ไม่ผ่านเพราะ... ระบุหน้าและจุดอ้างอิง"}},"checklist":[{"id":"C01","severity":"critical","owner":"human","location":"หน้าและหัวข้อ","issue":"ปัญหาพร้อมหลักฐาน","action":"สิ่งที่ให้แก้หรือคำถามเจ้าของงาน","verify":"เงื่อนไขตรวจรับ"}]}
checks เป็น object ต้องมีครบทุก R แต่ละข้อระบุ evidence สั้นกระชับเจาะจงทั้งสองเงื่อนไข
หากมี previous-checks.json ให้เทียบกับ previous-content และการแก้จริง ทุกรายการที่สถานะลดลงต้องเพิ่ม cause และ reason ในข้อนั้น
cause เลือก regression เมื่อการแก้ทำให้แย่ลงจริง overlooked เมื่อมีอยู่ก่อนแต่เพิ่งพบ reassessment เมื่อประเมินต่างหรือหลักฐานไม่พอตัดสิน
reason อ้างหลักฐานก่อนและหลัง ห้ามตีความปัญหาที่พบใหม่ว่าเกิดจากการแก้โดยไม่มีหลักฐาน
คงรหัส C เดิมสำหรับประเด็นค้าง ห้ามใช้รหัสเดิมแทนปัญหาใหม่ ตรวจหาข้อมูลที่สูญหายด้วย
severity เลือก critical/major/minor ใช้รหัส C ตามด้วยเลขไม่ซ้ำ ใช้ [] เมื่อไม่มีข้อบกพร่อง
owner เลือก human เมื่อขาดหลักฐานหรือการตัดสินใจ gpt เมื่อแก้เนื้อหาจากหลักฐานได้ renderer เมื่อเป็นปัญหาจัดหน้า ฟอนต์ ตัดคำ ตำแหน่งภาพ เชิงอรรถแม่แบบ หรือตารางข้ามหน้า แยกประเด็นคนละ owner ออกจากกัน
อย่าหักคุณภาพการเขียนเพียงเพราะเจ้าของงานยังไม่ให้หลักฐาน เมื่อกล่าวถึงช่องว่างนั้นอย่างถูกต้อง
"""


def prompt(rows):
    return INSTRUCTIONS+json.dumps({k:[r["a"],r["b"]] for k,r in validate(rows).items()},ensure_ascii=False)


def calculate(obj,rows,previous=None):
    rows=validate(rows)
    checks=obj.get("checks")
    if not isinstance(checks,dict) or checks.keys()!=rows.keys():
        raise ValueError("ผลตรวจต้องมี R01–R25 ครบทุกข้อ")
    totals={k:0 for k in GROUPS}
    reasons={k:[] for k in GROUPS}
    document=0
    changes=[]
    for key,row in rows.items():
        item=checks[key]
        if (not isinstance(item,dict) or not isinstance(item.get("status"),str) or item["status"] not in VALUES
                or not isinstance(item.get("evidence"),str) or not item["evidence"].strip()):
            raise ValueError("ขาดสถานะหรือหลักฐาน "+key)
        value=VALUES[item["status"]]
        group=row["group"]
        totals[group]+=row["ready"]*value/2
        document+=row["document"]*value/2
        reasons[group].append(key+" "+item["status"]+" "+item["evidence"])
        if previous:
            prior=previous["checks"][key]
            was=VALUES[prior["status"]]
            if value==was:
                continue
            if value<was and (item.get("cause") not in CAUSES or not isinstance(item.get("reason"),str)
                              or not item["reason"].strip()):
                raise ValueError("คะแนนลดโดยไม่มีสาเหตุหรือหลักฐานก่อนและหลัง "+key)
            changes.append(dict(id=key,before=prior["status"],after=item["status"],
                                cause=item["cause"] if value<was else "improved",
                                reason=item["reason"] if value<was else item["evidence"]))
    return dict(scores=totals,reasons={k:" · ".join(v) for k,v in reasons.items()},
                checks=checks,document=document,changes=changes,rubric_id=token(rows))
