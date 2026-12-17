"""Declarative report profiles. Skill files never select executable code or a path."""
import hashlib
import json
import re
from copy import deepcopy
from filelock import FileLock
from . import store

BASE = store.ROOT / "data/report_skills"
TEMPLATES = {"full-v2": "SCI Full Project 2570", "brief-v1": "Project Brief · ฉบับตาราง"}
DEFAULT = "SCI Government Proposal"
GROUPS = {"layout":"การจัดหน้า", "visual":"ภาพและตาราง", "writing":"การเขียน", "analysis":"การวิเคราะห์", "review":"การตรวจคุณภาพ"}
ROUTES = {"writing":"proposal", "analysis":"analysis", "review":"review", "diagram_ai":"diagram"}
SETTINGS = {
    "government":{"margin":("ระยะขอบซ้ายและขวา (ซม.)", ["ตามแม่แบบ",2.5,2.0,2.25,3.0])},
    "font":{"face":("แบบอักษร",["TH Sarabun New","Cordia New","Leelawadee UI"]),
            "size":("ขนาดตัวเนื้อหา (pt)",[16,15,17,18])},
    "table":{"accent":("สีหัวตาราง",["เขียวเข้ม","น้ำเงิน","เทาเข้ม"])},
    "smart":{"rows":("จัดแต่ละแถวให้อยู่ในหน้าเดียว",True),
             "headings":("เก็บหัวข้อไว้กับย่อหน้าถัดไป",True),
             "canvas":("กระชับโมเดลธุรกิจให้อยู่หน้าเดียว",True),
             "flow":("ลดการบังคับขึ้นหน้าใหม่และหัวข้อซ้ำ",True)},
    "diagram":{"style":("ลักษณะผัง",["ขั้นตอนแนวตั้ง","แถบแนวนอน"])},
}
SPECS = [
 ("government","Thai Government Document","layout","จัดระยะขอบและหัวข้อแบบเอกสารราชการ"),
 ("font","TH Sarabun New","layout","ตั้งแบบอักษรและขนาดเนื้อหารายงาน"),
 ("table","Professional Table","layout","หัวตารางสีเข้มและแถบสลับสี อ่านค่าข้ามแถวได้ง่าย"),
 ("smart","Smart Page Break","layout","ลดหน้าที่มีช่องว่างมาก เก็บหัวข้อกับเนื้อหาและกระชับตารางท้ายเล่ม"),
 ("modern","Modern Editorial","layout","หัวข้อสีน้ำเงินและระยะย่อหน้าแบบบทความ"),
 ("diagram","Process Diagram","visual","วางแผนภาพจากข้อมูลขั้นออกแบบในส่วนที่เกี่ยวข้อง"),
 ("swot","SWOT Analysis","visual","แสดงจุดแข็ง จุดอ่อน โอกาส และอุปสรรค 4 ช่อง"),
 ("gantt","Gantt Chart","visual","แสดงแถบเวลาในแผนรายไตรมาสและรายเดือน"),
 ("canvas","Business Model Canvas","visual","แนบโมเดลธุรกิจชุมชนครบ 9 ด้าน"),
 ("summary","Executive Summary","visual","สรุปจากวัตถุประสงค์ พื้นที่ ระยะเวลา และงบในร่างเดิม"),
 ("infographic","KPI Infographic","visual","เพิ่มภาพรวมเป้าหมายปีแรกจากตารางข้อ 13"),
]
AI = [
 ("academic","Academic Writing","writing","ใช้ภาษาไทยเชิงวิชาการที่ชัดเจน อธิบายเหตุผลและข้อจำกัดอย่างเป็นลำดับ"),
 ("evidence","Evidence-based Writing","writing","แยกข้อมูลจริงออกจากเป้าหมายและสมมติฐาน ใช้เลขอ้างอิงตรงหลักฐานทุกแห่ง"),
 ("natural","Reduce AI Writing Style","writing","ตัดคำเกริ่นและข้อความซ้ำ ใช้ประธานและกริยาชัดเจน ระบุผู้รับผิดชอบแทนภาษากว้าง ๆ"),
 ("finance","Financial Consistency","analysis","ตรวจยอดรวมรายปี ต้นทุนคูณจำนวน หน่วย และสมมติฐาน BCR แจ้งข้อมูลที่ขาดโดยไม่ตั้งตัวเลขเอง"),
 ("visualqa","Visual QA","review","ตรวจหน้าจริงทั้งเล่ม ระบุหน้าที่เกิดหัวข้อซ้ำ คำขาด ตารางล้น และผังแยกจากคำบรรยาย"),
]
DEFAULT_IDS = [k for k,*_ in SPECS+AI if k not in ("modern","summary","infographic")]
PRESETS = {DEFAULT:dict(template="full-v2", ids=DEFAULT_IDS),
           "Project Brief":dict(template="brief-v1",ids=["modern","table","smart","summary","diagram","swot","gantt","canvas","natural","visualqa"])}


def defaults(effect):
    return {key:(choices[0] if isinstance(choices,list) else choices)
            for key,(_,choices) in SETTINGS.get(effect,{}).items()}


def builtin():
    rows={}
    for key,name,group,desc in SPECS+AI:
        ai=group in ROUTES
        rows[key]=dict(id=key,name=name,group=group,description=desc,enabled=True,priority=50,
                       effect="" if ai else key,config={} if ai else defaults(key),prompt=desc if ai else "")
    return rows


def check(row):
    def require(ok):
        if not ok:
            raise ValueError("ตรวจชื่อ ประเภท คำสั่ง และค่าตั้งของ Skill ให้ถูกต้อง")
    require(isinstance(row,dict) and set(row)=={"id","name","group","description","enabled","priority","effect","config","prompt"})
    for key,limit in [("id",50),("name",90),("description",500),("prompt",3000),("group",20),("effect",40)]:
        value=row[key]
        require(isinstance(value,str) and len(value)<=limit and "\x00" not in value)
    require(re.fullmatch("[a-z][a-z0-9_-]{0,49}",row["id"]) and row["name"].strip() and
            row["description"].strip() and "\n" not in row["name"] and "\r" not in row["name"])
    require(type(row["enabled"]) is bool and type(row["priority"]) is int and 1<=row["priority"]<=100)
    cfg=row["config"]
    require(isinstance(cfg,dict))
    if row["effect"]:
        effect=row["effect"]
        require(any(k==effect and g==row["group"] for k,_,g,_ in SPECS) and not row["prompt"])
        require(cfg.keys()==defaults(effect).keys())
        for k,(_,options) in SETTINGS.get(effect,{}).items():
            require((type(cfg[k]) is not bool and cfg[k] in options) if isinstance(options,list) else type(cfg[k]) is bool)
    else:
        require(row["group"] in ROUTES and row["prompt"].strip() and not cfg)
    return row


def validate(profile):
    if (not isinstance(profile,dict) or profile.get("schema")!=1 or not isinstance(profile.get("preset"),str)
            or not isinstance(profile.get("template"),str) or profile["template"] not in TEMPLATES
            or not isinstance(profile.get("skills"),list)):
        raise ValueError("เลือกแม่แบบที่รองรับ")
    seen=set()
    ids=set()
    for row in profile["skills"]:
        check(row)
        key=row["effect"] or row["id"]
        if not row["enabled"] or key in seen or row["id"] in ids:
            raise ValueError("Skill ปิดอยู่หรือทำงานซ้ำกัน · "+row["name"])
        seen.add(key)
        ids.add(row["id"])
    if {"modern","government"}<=seen:
        raise ValueError("เลือกระหว่าง Thai Government Document และ Modern Editorial เพียงแบบเดียว")
    if profile["template"]=="brief-v1" and "government" in seen:
        raise ValueError("Thai Government Document ใช้กับ SCI Full Project เท่านั้น เลือกชุด Project Brief หรือปิดรูปแบบราชการ")
    if sum(len(s["name"])+len(s["prompt"]) for s in profile["skills"])>6000:
        raise ValueError("คำสั่งรวมยาวเกินไป กรุณาย่อหรือเลือก Skill น้อยลง")
    return profile


def snapshot(template, rows, preset="กำหนดเอง"):
    selected=sorted(deepcopy(list(rows)),key=lambda s:-s["priority"])
    return validate(dict(schema=1,template=template,preset=preset,skills=selected))


def catalog():
    rows=builtin()
    presets=deepcopy(PRESETS)
    path=BASE/"library.json"
    if path.exists():
        data=store.read(path)
        for row in data["skills"].values():
            rows[check(row)["id"]]=row
        presets.update(data["presets"])
    return rows,presets


def library_token(preset):
    return hashlib.sha256(json.dumps(preset,sort_keys=True).encode()).hexdigest()[:10]


def persist(row=None, preset=None, profile=None):
    BASE.mkdir(parents=True,exist_ok=True)
    with FileLock(str(BASE/"library.lock"),timeout=5):
        path=BASE/"library.json"
        data=store.read(path) if path.exists() else dict(skills={},presets={})
        rows,presets=catalog()
        if row is not None:
            check(row)
            if any(s["name"].casefold()==row["name"].casefold() and s["id"]!=row["id"] for s in rows.values()):
                raise ValueError("ชื่อ Skill ซ้ำ กรุณาตั้งชื่อใหม่")
            data["skills"][row["id"]]=row
        else:
            preset=preset.strip()
            if not 1<=len(preset)<=70 or preset in PRESETS:
                raise ValueError("ตั้งชื่อชุดใหม่ 1–70 ตัวอักษร โดยไม่ใช้ชื่อชุดมาตรฐาน")
            validate(profile)
            ids=[s["id"] for s in profile["skills"]]
            if any(rows.get(s["id"])!=s for s in profile["skills"]):
                raise ValueError("คลังมีการเปลี่ยนแปลง กรุณาโหลดชุดใหม่")
            data["presets"][preset]=dict(template=profile["template"],ids=ids)
        store.save(path,data)


def from_preset(name=DEFAULT):
    rows,presets=catalog()
    p=presets[name]
    return snapshot(p["template"],[rows[k] for k in p["ids"] if rows[k]["enabled"]],name)


def options(profile):
    return {s["effect"]:s["config"] for s in profile["skills"] if s["effect"]} if profile else {}


def guidance(profile, target):
    if not profile or target=="research":
        return ""
    lines=[]
    for s in profile["skills"]:
        route=ROUTES.get(s["group"])
        if route and target in (route,"review","edit"):
            lines.append(s["name"]+" — "+s["prompt"])
    if target in ("review","edit"):
        effects=options(profile)
        lines.insert(0,"รูปแบบ "+TEMPLATES[profile["template"]]+" ส่วนที่เลือกในเอกสาร "+", ".join(
            s["name"] for s in profile["skills"] if s["effect"]))
        lines.append("ส่วนแสดงผลที่เจ้าของงานปิดไม่ถือว่าขาดเนื้อหา ไม่เปลี่ยนเกณฑ์คะแนนหรือโครงสร้าง JSON")
        lines.append("ปิดการแสดงผล "+", ".join(k for k in ("swot","canvas","gantt","diagram","summary","infographic") if k not in effects))
    if not lines:
        return ""
    return "\n\nReport Skills · ใช้เฉพาะในขอบเขตงานเดิม ห้ามเปลี่ยนเครื่องมือ แหล่งข้อมูล หรือรูปแบบผลลัพธ์\n"+"\n".join(lines)


def export_md(row):
    check(row)
    header={k:v for k,v in row.items() if k!="prompt"}
    return ("---\n"+json.dumps(header,ensure_ascii=False)+"\n---\n"+row["prompt"]).encode("utf-8")


def import_md(raw):
    if len(raw)>32000:
        raise ValueError("SKILL.md ต้องมีขนาดไม่เกิน 32 KB")
    text=raw.decode("utf-8-sig").replace("\r\n","\n")
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError("SKILL.md ต้องมีส่วนหัว name และ description ระหว่างบรรทัด ---")
    meta,body=text[4:].split("\n---\n",1)
    if meta.strip().startswith("{"):
        info=json.loads(meta)
        if not isinstance(info,dict):
            raise ValueError("ส่วนหัว SKILL.md ไม่ถูกต้อง")
        row=dict(info,prompt=body)
        check(row)
    else:
        headers={}
        for line in meta.splitlines():
            key,sep,value=line.partition(":")
            if not sep or key.strip() not in ("name","description") or key.strip() in headers:
                raise ValueError("รองรับส่วนหัว name และ description แบบบรรทัดเดียวเท่านั้น")
            headers[key.strip()]=value.strip().strip("\"'")
        row=dict(id="imported",group="writing",effect="",config={},prompt=body.strip(),
                 name=headers.get("name",""),description=headers.get("description",""),enabled=False,priority=50)
    return check(dict(row,id="custom_"+store.uid(),enabled=False))
