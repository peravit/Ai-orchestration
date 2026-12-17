import os
from copy import deepcopy
from html import escape
from pathlib import Path
from time import time

import streamlit as st

from workflow_runner.engine import Manager, RETRY
from workflow_runner.uploads import EXTENSIONS, MAX_MB, check_size, preview, validate_uploads
from workflow_runner.uploads import TOPIC_EXTENSIONS, project_title, validate_topic
from workflow_runner.artifacts import (FORMATS, SOURCES, MODES, checked, contract, names_for,
                                       possible_names, source_ids)
from workflow_runner.providers import executable
from workflow_runner.store import FLOWS, MODELS, RUNS, read, save_workflow, uid, validate
from workflow_runner import designer, quality, dashboard as ui, manus
from workflow_runner import report_ui, report_versions, rubric

st.set_page_config(page_title="Workflow Runner v0.9", page_icon=":material/bolt:", layout="wide")
st.html(Path(ui.__file__).with_suffix(".css"))
s = st.session_state
names = {"codex": "GPT", "claude": "Claude", "manus": "Manus"}


@st.cache_resource
def runner():
    return Manager()


manager = runner()
flows = {}
for path in sorted(FLOWS.glob("*.json")):
    try:
        flow = validate(read(path))
        if flow["id"] != path.stem:
            raise ValueError("ID ต้องตรงกับชื่อไฟล์")
        flows[flow["id"]] = flow
    except (OSError, ValueError) as err:
        st.error(f"{path.name} · {err}")


def task():
    return dict(id=uid(), name="", prompt="", provider="codex", model=None)


def load(key):
    s.draft = deepcopy(flows[key]) if key else dict(
        schema_version=1, id=uid(), name="", overall_instruction="", tasks=[task()])
    s.rev = uid()


def io_config(t, earlier, key, named=False):
    original = contract(t)
    cfg = deepcopy(original)
    by_id = {item["id"]: item for item in earlier}
    labels = {k: f"{i+1}. {v['name']}" for i, (k, v) in enumerate(by_id.items())}
    with st.expander("ไฟล์รับเข้าและผลลัพธ์", expanded=bool(t.get("io"))):
        if not named:
            receive = st.checkbox("อ่านเอกสารที่อัปโหลดเมื่อเริ่มรอบ", cfg.get("uploads", not earlier),
                                  key=key+"uploads", help="ตั้งค่าเริ่มต้น เปลี่ยนผู้รับแยกตามไฟล์ได้ตอน Run")
            if receive != original.get("uploads", not earlier):
                cfg["uploads"] = receive
        def choose(col, field, title, options):
            cfg[field] = col.selectbox(title, list(options), index=list(options).index(cfg[field]),
                                       key=key+field, format_func=options.get)

        left, right = st.columns(2)
        choose(left, "source", "รับผลงานจากขั้นก่อนหน้า", SOURCES)
        if cfg["source"] == "selected":
            cfg["tasks"] = st.multiselect("ขั้นต้นทาง", list(by_id),
                default=[k for k in cfg["tasks"] if k in by_id], format_func=labels.get, key=key+"sources")
        ids = source_ids(cfg, list(by_id))
        if ids:
            choose(right, "mode", "วิธีส่งต่อ", MODES)
            if cfg["mode"] == "selected":
                options = {k+"/"+n: labels[k]+" · "+n for k in ids if k in by_id
                           for n in possible_names(by_id[k])}
                cfg["files"] = st.multiselect("ไฟล์ที่ต้องอ่าน", list(options),
                    default=[k for k in cfg["files"] if k in options], format_func=options.get, key=key+"inputs")
            elif cfg["mode"] == "auto":
                st.caption("แนบ Markdown ขนาดเล็กในข้อความ ส่วนไฟล์อื่นให้โมเดลอ่านจากไฟล์")
        elif cfg["mode"] in ("selected", "files"):
            st.warning("เลือกขั้นต้นทางก่อนใช้ไฟล์ หรือเปลี่ยนเป็นโหมดอัตโนมัติ")
            choose(right, "mode", "วิธีส่งต่อ", MODES)
        else:
            right.caption("ไม่มีผลงานจากขั้นก่อนหน้า")
        formats = dict(auto="Auto", markdown="Markdown", json="JSON", csv="CSV",
                       html="HTML", multiple="Multiple Files")
        choose(st, "format", "รูปแบบผลลัพธ์", formats)
        fmt = cfg["format"]
        if fmt != original["format"]:
            cfg["names"] = []
        hint = "sales.csv, notes.md" if fmt == "multiple" else (
            "เว้นว่างเพื่อเลือกอัตโนมัติ" if fmt == "auto" else "output"+FORMATS[fmt])
        value = st.text_input("ชื่อไฟล์คั่นด้วยจุลภาค" if fmt == "multiple" else "ชื่อไฟล์",
                              ", ".join(cfg["names"]), key=key+"filename"+fmt, placeholder=hint)
        cfg["names"] = [part.strip() for part in value.split(",") if part.strip()]
        cfg["required"] = st.checkbox("ต้องได้ไฟล์ครบก่อนทำขั้นต่อไป", cfg["required"], key=key+"required")
        if not cfg["required"]:
            st.caption("หากไม่มีไฟล์ ระบบจะเก็บข้อความสรุป ขั้นที่ต้องอ่านไฟล์ที่ขาดจะหยุด")
        if cfg != original:
            t["io"] = cfg


def config():
    if "draft" not in s:
        load("sci-north" if "sci-north" in flows else next(iter(flows), None))
    d = s.draft
    dirty = d != flows.get(d["id"])
    left, mid, right = st.columns([3, 1, 1])
    target = left.selectbox("เปิด Workflow", list(flows), format_func=lambda k: flows[k]["name"],
                            index=list(flows).index(d["id"]) if d["id"] in flows else 0,
                            placeholder="ยังไม่มี Workflow", disabled=dirty)
    mid.button("เปิด", on_click=load, args=(target,), disabled=dirty or not target)
    right.button("สร้างใหม่", on_click=load, args=(None,), disabled=dirty)
    rev = s.rev
    d["name"] = st.text_input("ชื่อ Workflow", d["name"], key=rev + "name")
    d["overall_instruction"] = st.text_area("คำสั่งรวม", d["overall_instruction"], key=rev + "overall")
    required = st.checkbox("ต้องแนบเอกสารอย่างน้อยหนึ่งไฟล์", d.get("require_uploads", False),
                           key=rev + "require_uploads")
    if required != d.get("require_uploads", False):
        d["require_uploads"] = required
    designer.slots_config(d,rev)
    fixed = bool(d.get("assembly"))
    tasks = d["tasks"]
    for i, t in enumerate(tasks):
        key = rev + t["id"]
        with st.container(border=True):
            a, b, c, e = st.columns([5, 1, 1, 1])
            a.markdown(f"**ขั้นที่ {i+1:02}**")
            up = b.button("↑", key=key+"up", disabled=fixed or i == 0)
            down = c.button("↓", key=key+"down", disabled=fixed or i == len(tasks)-1)
            remove = e.button("ลบ", key=key+"del", disabled=fixed)
            left, mid, right = st.columns([2, 1, 1.4])
            t["name"] = left.text_input("ชื่องาน", t["name"], key=key+"title")
            providers = ["codex", "claude"] if t["provider"] != "manus" else ["manus"]
            p = mid.selectbox("ผู้ให้บริการ", providers, index=providers.index(t["provider"]),
                              key=key+"provider", format_func=names.get)
            if p != t["provider"]:
                t.update(provider=p, model=None)
            choices = MODELS[p]
            t["model"] = right.selectbox("โมเดล", choices, index=choices.index(t["model"]),
                                         format_func=lambda m: m or "CLI default", key=key+p)
            t["prompt"] = st.text_area("Prompt", t["prompt"], key=key+"prompt")
            designer.task_config(d,t,key)
            if fixed:
                st.caption("รับจาก " + (", ".join(source_ids(contract(t), [x["id"] for x in tasks[:i]])) or "โจทย์") +
                           " → " + ", ".join(names_for(contract(t))))
            else:
                io_config(t, tasks[:i], key, bool(d.get("slots")))
            if up or down or remove:
                item = tasks.pop(i)
                if not remove:
                    tasks.insert(i-1 if up else i+1, item)
                st.rerun()
    if fixed:
        st.subheader("ขั้นบังคับหลังประกอบเอกสาร")
        st.caption("Claude ตรวจ 3 ฉบับ · GPT แก้ 2 รอบ · เลือกฉบับส่งมอบจากผลตรวจ")
        with st.expander("เกณฑ์และ System prompt ประจำขั้นตรวจ"):
            st.json(quality.RUBRIC)
            for check in (True,False):
                st.text(quality.system_prompt(dict(d,rubric=rubric.current()),check))
    if st.button("＋ เพิ่มขั้นตอน", disabled=fixed):
        tasks.append(task())
        st.rerun()
    st.caption("รายการโมเดลอ้างอิงเอกสาร CLI สิทธิ์จริงขึ้นกับบัญชีตอนรัน")
    if d != flows.get(d["id"]):
        st.warning("ยังไม่ได้บันทึก · บันทึกหรือทิ้งการแก้ไขก่อนเปิด Workflow อื่น")
    a, b = st.columns(2)
    if a.button("บันทึก Workflow", type="primary"):
        try:
            d["schema_version"] = 2
            save_workflow(d)
            s.saved = True
            st.rerun()
        except (ValueError, OSError) as err:
            st.error(str(err))
    b.button("ทิ้งการแก้ไข", on_click=load, args=(d["id"] if d["id"] in flows else next(iter(flows), None),))
    if s.pop("saved", False):
        st.success("บันทึกแล้ว")


def status_text(t):
    files = ", ".join(names_for(contract(t))) or "Auto"
    return f"{t['name']}  ·  {names[t['provider']]} / {t['model'] or 'default'}  →  {files}"


def launch(**kwargs):
    try:
        s.pending_history = manager.start(**kwargs)
        if kwargs.get("uploads") or kwargs.get("topic_file"):
            s.upload_epoch = s.get("upload_epoch", 0) + 1
            s.pop("topic_cache", None)
            s.pop("parsed_files", None)
            s.pop("slot_cache", None)
        st.rerun()
    except (ValueError, OSError) as err:
        st.error(str(err))


def attachments(flow, active):
    required = flow.get("require_uploads", False)
    label = "เอกสารต้นทาง" + (" · จำเป็น" if required else " · ไม่บังคับ")
    files = st.file_uploader(label, type=list(EXTENSIONS), accept_multiple_files=True,
                             max_upload_size=MAX_MB, disabled=bool(active),
                             key=f"uploads_{flow['id']}_{s.get('upload_epoch', 0)}")
    st.caption("PDF ที่มีข้อความ · Excel (.xlsx, .xls) · Word (.docx) · ไม่เกิน 10 ไฟล์ รวม 50 MB")
    previous = s.get("parsed_files", {})
    cache = s.parsed_files = {}
    try:
        check_size([f.size for f in files])
    except ValueError as exc:
        st.error(str(exc))
        return [], False
    if not files:
        return [], not required
    tasks = flow["tasks"]
    labels = {t["id"]: f"{i+1}. {t['name']} · {names[t['provider']]}" for i,t in enumerate(tasks)}
    defaults = [t["id"] for i,t in enumerate(tasks) if contract(t).get("uploads", i == 0)]
    docs = []
    for i, f in enumerate(files, 1):
        data = f.getvalue()
        try:
            if f.file_id not in previous:
                with st.spinner(f"กำลังอ่านข้อความไฟล์ที่ {i} ในเครื่อง…"):
                    result = preview(f.name, data)
            else:
                result = previous[f.file_id]
            cache[f.file_id] = result
        except ValueError as exc:
            st.error(f"ไฟล์ที่ {i} · {exc} กรุณานำไฟล์นี้ออกหรือเลือกไฟล์ใหม่")
            continue
        with st.container(border=True):
            st.text(f"{i:02} · {f.name}")
            st.caption(f"{result['summary']} · {len(result['text']):,} ตัวอักษร")
            for note in result["notes"]:
                st.warning(note)
            targets = st.multiselect("ส่งข้อความจากไฟล์นี้ให้", list(labels), default=defaults,
                                     format_func=labels.get, key=f"targets_{flow['id']}_{f.file_id}")
            with st.expander("ดูข้อความที่ดึงได้"):
                st.text(result["text"])
            docs.append(dict(result, data=data, name=f.name, targets=targets))
    if len(docs) != len(files):
        return [], False
    try:
        validate_uploads(flow, docs)
    except ValueError as exc:
        st.warning(str(exc))
        return [], False
    st.caption("เมื่อกด Run ระบบเก็บต้นฉบับในเครื่อง โหมด Subscription ส่งข้อความให้ขั้นที่เลือก และผลสรุปอาจส่งต่อไปขั้นถัดไป")
    return docs, True


def project_input(flow, active):
    key = "topic_" + flow["id"]
    prefix = f"{key}_{s.get('upload_epoch', 0)}"
    mode = st.radio("หัวข้อโครงการ *", ["พิมพ์ข้อความ", "อัปโหลด PDF หรือ DOCX"],
                    key=prefix+"_mode", horizontal=True, disabled=active)
    if mode == "พิมพ์ข้อความ":
        s.pop("topic_cache", None)
        topic = st.text_area("หัวข้อโครงการ", value=s.get(prefix+"_draft", ""), key=key, label_visibility="collapsed",
                             placeholder="ระบุหัวข้อ พื้นที่ กลุ่มเป้าหมาย ปีที่ขอ และผลปีก่อนถ้ามี")
        s[prefix+"_draft"] = topic
        return topic, None
    file = st.file_uploader("ไฟล์หัวข้อโครงการ", type=list(TOPIC_EXTENSIONS), disabled=active,
                            max_upload_size=MAX_MB, key=prefix+"_file", label_visibility="collapsed")
    if file is None:
        s.pop("topic_cache", None)
        st.caption(f"เลือก Project Brief หนึ่งไฟล์ ขนาดไม่เกิน {MAX_MB} MB ระบบจะอ่านและให้แก้ข้อความก่อนเริ่มงาน")
        return "", None
    data = file.getvalue()
    try:
        if s.get("topic_cache", {}).get("id") != file.file_id:
            with st.spinner("กำลังอ่านหัวข้อโครงการในเครื่อง…"):
                result = preview(file.name, data)
                s.topic_cache = dict(id=file.file_id, result=result, title=project_title(file.name, result["text"]))
        cache = s.topic_cache
    except ValueError as exc:
        st.error(str(exc))
        return "", None
    doc = cache["result"]
    prefix += "_" + file.file_id
    topic = st.text_input("หัวข้อสำหรับค้นคว้า", value=cache["title"], key=prefix+"_title")
    st.caption("ขั้น Research ใช้เฉพาะหัวข้อด้านบน แก้ไขหรือเพิ่มพื้นที่และปีที่ต้องการค้นได้")
    for note in doc["notes"]:
        st.warning(note)
    text = st.text_area("เนื้อหาโครงการ · " + doc["summary"], value=doc["text"],
                        height=220, key=prefix+"_body")
    st.caption(f"{len(text):,} ตัวอักษร · โหมดจริงส่งข้อความนี้ให้ Claude และ GPT ตั้งแต่ขั้นวิเคราะห์ถึงตรวจคะแนน "
               "โปรดลบข้อมูลส่วนตัวที่ไม่จำเป็นก่อนเริ่มงาน ต้นฉบับจะเก็บในเครื่อง")
    return topic, dict(doc, name=file.name, data=data, text=text)


def run_page():
    st.title("เริ่มงานใหม่")
    flow = None
    if flows:
        default = "sci-north" if "sci-north" in flows else next(iter(flows))
        key = st.selectbox("Workflow", list(flows), index=list(flows).index(default),
                           format_func=lambda k: flows[k]["name"])
        flow = flows[key]
    demo = st.radio("โหมด", [True, False], horizontal=True,
                    format_func=lambda d: "จำลองในเครื่อง" if d else "ใช้ Subscription")
    use_manus = False
    if flow and flow.get("assembly") == "sci":
        research = flow["tasks"][0]
        default_provider = research["provider"]
        options = list(dict.fromkeys([default_provider, "claude", "manus"]))
        selection = st.radio("ผู้วิจัย · Research ขั้นที่ 1", options, horizontal=True,
                             format_func=lambda p: "Manus API" if p=="manus" else names[p],
                             key="research_provider_"+key)
        use_manus = selection == "manus"
        if use_manus:
            flow = deepcopy(flow)
            manus.select_research(flow)
            if research.get("roles") or research.get("io",{}).get("uploads"):
                st.warning("ขั้น Research นี้ตั้งให้รับเอกสาร กรุณาใช้ Claude หรือยกเลิกการส่งเอกสารให้ขั้นแรกในหน้าตั้งค่า")
                return
            if not demo:
                st.caption("Manus ใช้เครดิต API สำหรับ Research เท่านั้น ส่งหัวข้อและคำสั่งวิจัยโดยไม่แนบไฟล์ "
                           "ขั้นถัดไปยังใช้ Claude และ GPT ผ่าน Subscription")
        elif selection != default_provider:
            flow = deepcopy(flow)
            flow["tasks"][0].update(provider="claude", model=None, web=True)
    confirmed = False
    if demo:
        st.html('<div class="wr notice">โหมดจำลองใช้ข้อมูลตัวอย่างเพื่อสาธิตการส่งต่อไฟล์และข้อความ โดยไม่เรียก AI</div>')
    else:
        required = dict.fromkeys(t["provider"] for t in flow["tasks"]) if flow else {}
        if flow and flow.get("assembly")=="sci":
            required.update(claude=None,codex=None)
        for p in required:
            if p == "manus":
                continue
            try:
                executable(p)
                st.caption(f"พบ {p} CLI · ตรวจการลงชื่อเข้าใช้เมื่อเริ่มงาน")
            except ValueError as err:
                st.warning(str(err))
        confirm_text = "ตรวจบัญชีที่ใช้แล้วว่าปิดการคิดเงินส่วนเกินและการเติมเครดิตอัตโนมัติ"
        if use_manus:
            confirm_text += " และยืนยันใช้เครดิต Manus สำหรับ Research"
        confirmed = st.checkbox(confirm_text, key="confirm_" + (flow["id"] if flow else "history")
                                + ("_manus" if use_manus else ""))
    active = manager.active
    if flow:
        with st.expander("ขั้นตอนและการส่งต่อไฟล์", icon=":material/account_tree:"):
            for i, t in enumerate(flow["tasks"], 1):
                st.text(f"{i:02}    {status_text(t)}")
                if t.get("review"):
                    st.caption("หยุดให้ตรวจและเพิ่มคำแนะนำหลังขั้นนี้")
            if flow.get("assembly") == "sci":
                st.text("05    ประกอบไฟล์ในเครื่อง  →  Word พร้อมภาพและเอกสารอ้างอิง" +
                        (" · PDF ผ่าน Microsoft Word" if flow.get("pdf") else ""))
                st.caption("เลือกแม่แบบและส่วนประกอบของ Final ที่ Report Skills ด้านล่าง")
                st.text("06    Claude ตรวจและให้คะแนน → GPT แก้ตามรายการ  ×  2 รอบ")
                st.text("07    Claude ตรวจ V2 → เทียบทั้งสามฉบับและเลือก Final")
        if flow.get("assembly") == "sci" and not demo:
            st.caption("ทุกรอบ SCI ใช้ Claude ตรวจ 3 ครั้ง และ GPT แก้ 2 ครั้ง หากโครงสร้างคำตอบผิด ระบบจะขอให้ GPT แก้รูปแบบเพิ่มได้อีก 1 ครั้งต่อรอบแก้ ทั้งสองรายได้รับเนื้อหาและหลักฐานประกอบ Claude ได้ภาพหน้าจาก PDF เมื่อส่งออกได้")
        if not demo and any(t.get("web") for t in flow["tasks"]):
            st.caption("ขั้นค้นเว็บใช้ข้อมูลจากโจทย์ โปรดใส่เฉพาะข้อมูลที่เปิดเผยได้")
        if key in ("gpt-only", "gpt-files") and not s.get("topic"):
            if st.button("ใส่โจทย์ตัวอย่าง"):
                s.topic = ("ร้านกาแฟริมคลอง สรุปยอดขายจำลอง 3 วัน หน่วยบาท" if key == "gpt-files"
                           else "ร้านกาแฟเล็ก ๆ อยากเพิ่มลูกค้าช่วงบ่ายใน 7 วัน งบไม่เกิน 1,000 บาท")
        sci = flow.get("assembly") == "sci"
        topic_file = None
        if sci:
            topic, topic_file = project_input(flow, bool(active))
        else:
            topic = st.text_area("หัวข้อหรือโจทย์" + (" *" if flow.get("require_topic") else ""),
                                 key="topic", placeholder="กรอกหัวข้อหรือโจทย์")
        docs, ready = designer.named_files(flow,bool(active)) if flow.get("slots") else attachments(flow,active)
        if topic_file is not None:
            try:
                validate_topic(flow, topic, topic_file, docs)
            except ValueError as exc:
                st.warning(str(exc))
                ready = False
        if sci:
            flow=deepcopy(flow)
            flow["tasks"][1]["review"]=st.checkbox("พักหลังวิเคราะห์เพื่อให้ตอบคำถามหรือแนบหลักฐาน",value=True,key="ask_"+key)
            flow["skip_questions"]=not flow["tasks"][1]["review"]
            st.caption("ตรวจด้วยเกณฑ์ SCI 25 ข้อ · ความพร้อมยื่นและคุณภาพเอกสารเต็มด้านละ 100 · แก้เกณฑ์ได้ใน Report Skills")
            with st.expander("Report Skills · รูปแบบ Final",icon=":material/auto_stories:",expanded=True):
                profile=report_ui.choose("newreport_"+key,new=True)
            if profile:
                flow=report_versions.configure(flow,profile)
            else:
                ready=False
        disabled = bool(active) or not (demo or confirmed) or not ready or not (topic.strip() or (docs and not sci and not flow.get("require_topic")))
        if st.button("เริ่มทำงาน", icon=":material/play_arrow:", type="primary", disabled=disabled):
            launch(flow=deepcopy(flow), topic=topic, demo=demo, confirmed=confirmed, uploads=docs, topic_file=topic_file)
    else:
        st.info("สร้าง Workflow ในหน้าตั้งค่าก่อนเริ่มงาน")


def downloads(folder, entries):
    for entry in entries:
        try:
            data = checked(folder, entry)
            st.download_button("ดาวน์โหลด " + entry["name"], data, entry["name"],
                               "application/octet-stream", key=str(folder / entry["path"]), on_click="ignore")
        except (ValueError, OSError) as error:
            st.error(str(error))


def explore(folder, target, label, key):
    if st.button(label, icon=":material/folder_open:", key=f"explore_{folder.name}_{key}",
                 disabled=not target.is_dir(), help=str(target)):
        try:
            root = folder.resolve(strict=True)
            dest = target.resolve(strict=True)
            if root.parent != RUNS.resolve() or not dest.is_relative_to(root) or not dest.is_dir():
                raise ValueError("ปลายทางต้องอยู่ในโฟลเดอร์รอบนี้")
            os.startfile(str(dest), "explore")
        except (OSError, ValueError, AttributeError) as exc:
            st.error(f"เปิด File Explorer ไม่ได้ · {exc}")
            st.code(str(target), language=None)


def step_panel(folder, index, item, label):
    status = item["status"]
    symbol, color = {"succeeded":("check_circle","green"), "running":("pending","orange"),
                     "pending":("radio_button_unchecked","gray"),
                     "cancelled":("cancel","gray")}.get(status, ("error","red"))
    detail = ui.STATUS[status]
    if item.get("reused"):
        detail += " · ใช้ผลเดิม"
    if "started" in item and ("ended" in item or status=="running"):
        detail += " · " + ui.duration(item.get("ended",time()) - item["started"])
    if item.get("review") and status=="succeeded":
        r=item["review"]
        detail += (f" · ยื่น {r['total']:g} · เอกสาร {r['document']:g}" if "document" in r else f" · {r['total']}/100")
    return st.expander(f":{color}[:material/{symbol}:]   **{index:02}  {label}**   :{color}[{detail}]",
                       key=f"step_{folder.name}_{index}", on_change="rerun")


def score_summary(rec,snap):
    reviews = ui.reviews(rec)
    if not reviews:
        return
    chosen=rec["quality"].get("selection")
    if chosen:
        st.caption(chosen["reason"].split("พิจารณา")[0])
    with st.expander("เปรียบเทียบคะแนนรายเกณฑ์และข้อเสนอแนะ", icon=":material/analytics:"):
        latest=reviews[chosen["version"]] if chosen else reviews[-1]
        if chosen:
            st.text(chosen["reason"])
            st.dataframe([{"ฉบับ":f"V{c['version']}","วิกฤต":c["critical"],
                           "ถดถอย":", ".join(c["regressions"]) or "–",
                           "พร้อมยื่นที่ใช้เทียบ":c["compare_ready"],"เอกสารที่ใช้เทียบ":c["compare_doc"]}
                          for c in chosen["candidates"]],hide_index=True)
        if "document" in latest:
            report_ui.comparison(snap["rubric"],reviews)
            labels={"overlooked":"เพิ่งพบปัญหาเดิม","regression":"ถดถอย","reassessment":"ประเมินต่าง","improved":"ดีขึ้น"}
            for r in reviews[1:]:
                for d in r["changes"]:
                    st.text(f"V{r['version']} · {d['id']} · {labels[d['cause']]} · {d['reason']}")
        st.text(latest["summary"])
        if not latest["pages"]:
            st.warning("ตรวจข้อความจาก Word และภาพประกอบแล้ว ไม่มีภาพหน้าจาก PDF เพื่อประเมินการจัดหน้า")
        if not chosen and latest["total"]<max(r["total"] for r in reviews):
            st.warning("คะแนนล่าสุดลดลงจากฉบับก่อน ดูไฟล์แต่ละฉบับเพื่อเปรียบเทียบก่อนใช้")
        issues=latest["checklist"]
        critical=sum(i["severity"]=="critical" for i in issues)
        human=sum(i["owner"]=="human" for i in issues)
        (st.warning if critical else st.caption)(f"V{latest['version']} · ยังมี {len(issues)} ประเด็น · สำคัญมาก {critical} · รอเจ้าของงาน {human}")
        st.dataframe([{"เกณฑ์":label,"เต็ม":maximum,**{f"V{r['version']}":r["scores"][k] for r in reviews}}
                      for k,(label,maximum) in quality.RUBRIC.items()],hide_index=True)
        for c in issues:
            st.text(f"{c['id']} · {c['severity']} · {c['owner']} · {c['location']}\n{c['issue']}\nแก้ไข  {c['action']}\nตรวจรับ  {c['verify']}")


def quality_steps(folder,rec,busy):
    for i,s in enumerate(ui.stages(rec)):
        with step_panel(folder,len(rec["steps"])+i+1,s,s["name"]) as panel:
            if not panel.open:
                continue
            if s["status"]=="pending":
                st.caption("รอขั้นก่อนหน้าเสร็จ")
            if "path" in s:
                base=folder/s["path"]
                explore(folder,base/"final" if s["kind"]=="render" else base,"Open Folder",f"qa_{i}")
            if s.get("reused_from"):
                st.caption("ใช้คำตอบ GPT ที่บันทึกไว้จากครั้งก่อน หลังตรวจไฟล์รับเข้าและคำสั่งแล้ว")
            if s.get("repair"):
                st.text("ขอให้ GPT แก้รูปแบบอีกครั้ง · "+s["repair"]["reason"])
            if s["status"]!="succeeded":
                continue
            if s.get("layout_checks"):
                st.caption("จัดหน้าใหม่และรอตรวจรับประเด็น "+", ".join(s["layout_checks"]))
            if s["kind"]=="review":
                r=s["review"]
                st.text(r["summary"])
                if "document" in r:
                    st.text(f"พร้อมยื่น {r['total']:g} · คุณภาพเอกสาร {r['document']:g} · ตรวจ PDF {r['pages']} หน้า")
                else:
                    st.text(f"{r['total']}/100 · ตรวจภาพจาก PDF {r['pages']} หน้า")
                for k,(name,maximum) in quality.RUBRIC.items():
                    st.text(f"{name} {r['scores'][k]}/{maximum}   {r['reasons'][k]}")
                for c in r["checklist"]:
                    st.text(f"{c['id']}  {c['severity']}  {c['owner']}  {c['location']}\n{c['issue']}\nแก้ไข  {c['action']}\nตรวจรับ  {c['verify']}")
                if not r["checklist"]:
                    st.caption("ผู้ตรวจไม่มีรายการเพิ่มเติม")
            if s["kind"]=="edit":
                for a in s["actions"]:
                    st.text(f"{a['id']}  {a['status']}  {a['note']}")
                if not s["actions"]:
                    st.caption("GPT ตรวจแล้ว ไม่มีรายการที่ต้องแก้")
            if not busy:
                downloads(folder,s.get("artifacts",[]))


def task_steps(folder,rec,snap):
    for i,(t,item) in enumerate(zip(snap["tasks"],rec["steps"]),1):
        with step_panel(folder,i,item,t["name"]+" · "+names[t["provider"]]) as panel:
            if not panel.open:
                continue
            st.caption("ใช้ผลจากรอบต้นทาง" if item.get("reused") else f"ครั้งที่ {item['attempts']}" if item.get("attempts") else "รอเริ่มงาน")
            st.caption(status_text(t))
            if "path" in item:
                base = folder / item["path"]
                a,b,c = st.columns(3)
                with a:
                    explore(folder,base,"Open Folder · Task",t["id"]+"_task")
                with b:
                    explore(folder,base/"workspace"/"input","เปิดไฟล์รับเข้า",t["id"]+"_input")
                with c:
                    explore(folder,base/"output","เปิด Output",t["id"]+"_output")
                for filename in ("stdout.log", "stderr.log"):
                    if (base / filename).exists():
                        st.text(filename + " · " + (base / filename).read_text(encoding="utf-8"))
                for name in ("system_prompt.md","prompt.md","web.json","manus.json"):
                    if (base / name).is_file():
                        st.download_button(name, (base / name).read_bytes(), name, key=str(base/name))
            for entry in item.get("inputs", []):
                route = "อ่านจากไฟล์" if entry["route"] == "file" else "แนบข้อความ"
                st.text(f"{route} · {entry.get('name', entry['id'])}")
            if "output" in item:
                st.text((folder / item["output"]).read_text(encoding="utf-8"))
                downloads(folder, item.get("artifacts", []))


def files(folder, rec, snap, busy):
    with st.container(key="sources",gap="small"):
        st.subheader("ข้อมูลรอบงาน",anchor=False)
        with st.expander("ตำแหน่งไฟล์และฉบับจัดหน้าใหม่",icon=":material/folder_open:"):
            st.code(str(folder), language=None)
            for revision in sorted((folder/"revisions").glob("*/final")):
                explore(folder,revision,"เปิดฉบับจัดหน้าใหม่ · "+revision.parent.name,"revision_"+revision.parent.name)
        if rec.get("topic_file"):
            doc = rec["topic_file"]
            with st.expander("ไฟล์หัวข้อโครงการ · " + doc["summary"]):
                st.text(doc["original"]["name"])
                st.caption("ต้นฉบับและข้อความที่ใช้ตั้งแต่ขั้นวิเคราะห์ถึงตรวจคะแนน")
                for note in doc["notes"]:
                    st.warning(note)
                if not busy:
                    downloads(folder, [doc["original"], doc["extract"]])
        if rec.get("supplements"):
            with st.expander("คำตอบและหลักฐานเพิ่มเติม"):
                for doc in rec["supplements"]:
                    st.text(doc["original"]["name"])
                    if not busy:
                        downloads(folder,[doc["extract"]] if doc["extract"]["path"]==doc["original"]["path"] else [doc["original"],doc["extract"]])
        if rec.get("uploads"):
            with st.expander(f"เอกสารต้นทาง · {len(rec['uploads'])} ไฟล์"):
                for doc in rec["uploads"]:
                    st.text(doc["original"]["name"])
                    recipients = [t["name"] for t in snap["tasks"] if t["id"] in doc["targets"]]
                    st.caption(doc["summary"] + " · ส่งให้ " + ", ".join(recipients))
                    for note in doc["notes"]:
                        st.warning(note)
                    if not busy:
                        downloads(folder, [doc["original"], doc["extract"]])
                if busy:
                    st.caption("ดาวน์โหลดต้นฉบับและข้อความได้เมื่อจบรอบ")
        with st.expander("โจทย์และการตั้งค่าเมื่อเริ่มรอบ"):
            st.text((folder / "input.md").read_text(encoding="utf-8"))
            st.json(snap)
        if rec.get("reviews"):
            with st.expander("ประวัติการตรวจและคำแนะนำ"):
                for review in rec["reviews"]:
                    st.text(f"ขั้น {review['index']+1} · ครั้งที่ {review['attempt']} · {review['decision']}")
                    st.text(review["feedback"] or "ไม่มีคำแนะนำเพิ่มเติม")
        if (folder / "manifest.json").is_file():
            st.download_button("สารบัญไฟล์ · manifest.json", (folder / "manifest.json").read_bytes(),
                               "manifest.json", "application/json")


def results(folder,rec):
    if rec["status"]!="succeeded":
        return
    with st.expander("ผลลัพธ์และไฟล์ดาวน์โหลด", icon=":material/download:", on_change="rerun",
                     key="result_"+folder.name) as panel:
        if not panel.open:
            return
        final = (folder/"final.md").read_text(encoding="utf-8")
        if rec.get("final"):
            with st.container(horizontal=True):
                downloads(folder,rec["final"])
        else:
            st.download_button("ดาวน์โหลด Markdown",final.encode("utf-8"),"final.md","text/markdown")
        st.text(final)


def controls(folder, rec):
    rid = folder.name
    if rec["status"] == "running":
        if manager.active == rid:
            if st.button("ยกเลิกงาน",icon=":material/stop_circle:",disabled=manager.stop.is_set()):
                manager.cancel(rid)
        return
    confirmed = False
    if not rec["demo"]:
        st.caption("การทำงานต่อหรือทำใหม่จะใช้ผู้ให้บริการที่เลือกไว้ในรอบนี้")
        if rec.get("quality"):
            st.caption("หากผลแก้ไขมีโครงสร้างผิด ระบบจะขอให้ GPT แก้รูปแบบเพิ่มได้อีก 1 ครั้งต่อรอบแก้")
        confirmed = st.checkbox("ตรวจบัญชีที่ใช้แล้วว่าปิดการคิดเงินส่วนเกินและการเติมเครดิตอัตโนมัติ",
                                key="resume_confirm_"+rid)
    disabled = bool(manager.active) or not (rec["demo"] or confirmed)
    meta = rec["steps"][0].get("manus", {})
    unresolved = meta and not meta.get("task_id")
    if unresolved:
        st.warning("ยังไม่มีรหัสงาน Manus ตรวจรายการงานในบัญชีก่อนเลือกทำใหม่จากขั้นแรก เพื่อป้องกันการใช้เครดิตซ้ำ")
    if rec["status"] in RETRY and not unresolved and st.button("ทำต่อจากจุดที่หยุด",type="primary",disabled=disabled):
        launch(resume=rid,confirmed=confirmed)
    designer.review_controls(folder,rec,disabled,launch,confirmed)


def details(folder,busy):
    snap = read(folder/"workflow.json")

    @st.fragment(run_every=1 if busy else None)
    def render():
        rec = read(folder/"state.json")
        if busy and rec["status"]!="running" and not manager.active:
            st.rerun()
        st.html(ui.heading(folder,rec))
        st.html(ui.overview(rec,snap))
        remote = rec["steps"][0].get("manus", {})
        if remote.get("stop_unconfirmed"):
            st.warning("Manus ยังไม่ยืนยันการยกเลิก งานอาจใช้เครดิตต่อ โปรดตรวจใน Manus")
        if remote.get("task_id") and rec["steps"][0]["status"] in RETRY:
            st.caption("ทำต่อจะดึงงาน Manus เดิม หากต้องการวิจัยใหม่ให้เลือกทำใหม่จากขั้นแรก ซึ่งอาจใช้เครดิตเพิ่ม")
        if rec["status"]=="running":
            current = rec["message"] or "กำลังเตรียมงาน"
            for index,item in enumerate(rec["steps"]+ui.stages(rec),1):
                if item["status"]=="running":
                    if index<=len(rec["steps"]):
                        t = snap["tasks"][index-1]
                        current = t["name"] + " · " + names[t["provider"]]
                    else:
                        current = item["name"]
                        if item.get("repair"):
                            current += " · กำลังแก้รูปแบบ"
                    current = f"ขั้นที่ {index} · {current}"
                    break
            if manager.active==folder.name and manager.stop.is_set():
                current = "กำลังยกเลิกงาน"
            st.html(f'<div class="wr notice" role="status">{escape(current)}</div>')
        elif rec["message"] and rec["status"]!="review":
            (st.error if rec["status"]=="failed" else st.warning)(rec["message"])
        if rec["status"]!="succeeded":
            controls(folder,rec)
        with st.container(horizontal=True,key="actions",vertical_alignment="center",gap="small"):
            if manus.TASK_ID.fullmatch(remote.get("task_id", "")):
                st.link_button("เปิดงาน Manus", "https://manus.im/app/"+remote["task_id"],
                               icon=":material/open_in_new:")
            explore(folder,folder,"โฟลเดอร์งาน","run")
            explore(folder,folder/"input","Input","input")
            explore(folder,folder/"final","Final","final")
        with st.container(key="resources",gap="small"):
            report_ui.stability(folder,rec)
            score_summary(rec,snap)
            results(folder,rec)
            if snap.get("assembly")=="sci":
                report_ui.versions_panel(folder,rec,snap,launch,explore,busy or bool(manager.active))
        with st.container(key="timeline",gap="xxsmall"):
            st.subheader("สถานะแต่ละขั้น",anchor=False)
            task_steps(folder,rec,snap)
            quality_steps(folder,rec,busy)
        files(folder,rec,snap,busy)
        if rec["status"]=="succeeded" and not rec.get("source_run"):
            with st.expander("ทำงานนี้อีกครั้ง",icon=":material/replay:"):
                controls(folder,rec)
    render()


def visit(page,rid=None):
    s.view = page
    s.scroll_home = True
    if rid:
        s.selected_run = rid


def records():
    rows = {}
    for path in RUNS.glob("*/state.json"):
        try:
            rows[path.parent.name] = read(path)
        except (OSError,ValueError):
            st.warning(f"อ่านประวัติ {path.parent.name} ไม่ได้")
    return dict(sorted(rows.items(), key=lambda pair:-pair[1]["created"]))


@st.fragment(run_every=2 if manager.active else None)
def history():
    runs = records()
    if active and not manager.active and (active not in runs or runs[active]["status"]!="running"):
        st.rerun()
    st.title("ประวัติงาน")
    left,right = st.columns([2,1])
    query = left.text_input("ค้นหางาน",placeholder="ชื่อ Workflow หัวข้อ หรือรหัสงาน",icon=":material/search:")
    status = right.selectbox("สถานะ",["ทั้งหมด",*dict.fromkeys(ui.STATUS[r["status"]] for r in runs.values())])
    matched = []
    for rid,rec in runs.items():
        if status!="ทั้งหมด" and ui.STATUS[rec["status"]]!=status:
            continue
        topic = (RUNS/rid/"input.md").read_text(encoding="utf8")
        if query.strip().casefold() in (rid+" "+rec["name"]+" "+topic+" "+rec.get("report_preset","")).casefold():
            matched.append(rid)
    if not matched:
        st.info("ไม่พบงาน ลองเปลี่ยนคำค้นหาหรือสถานะ")
    for rid in matched:
        rec = runs[rid]
        done,total = ui.progress(rec)
        values = {r["version"]:str(r["total"]) for r in ui.reviews(rec)}
        mode = ui.run_mode(rec)
        if rec.get("report_preset"):
            mode+=" · "+escape(rec["report_preset"])
        scores = " · คะแนน " + " → ".join(values.get(i,"–") for i in range(3)) if ui.stages(rec) else ""
        choice=rec.get("quality",{}).get("selection")
        if choice:
            v=choice["version"]
            report=ui.reviews(rec)[v]
            scores=f" · ส่งมอบ V{v} · พร้อมยื่น {report['total']:g} · เอกสาร {report['document']:g}"
        with st.container(key="record_"+rid,horizontal=True,vertical_alignment="center"):
            st.html(f"""<div class="wr record">{ui.badge(rec["status"])}<b>{escape(ui.title(RUNS/rid,rec))}</b>
                    <div>{ui.stamp(rec)} · {mode} · {escape(rec["name"])} · {done}/{total} ขั้น{scores} · {rid[-8:]}</div></div>""")
            if st.button("ดูงาน",key="select_"+rid,icon=":material/arrow_forward:",icon_position="right"):
                visit("track",rid)
                st.rerun()


runs = records()
pending = s.pop("pending_history",None)
active = manager.active or next((k for k,r in runs.items() if r["status"]=="running"),None)
waiting = [k for k,r in runs.items() if r["status"]=="review"]
if pending:
    visit("track",pending)
if s.get("selected_run") not in runs:
    s.selected_run = active or next(iter(waiting), next(iter(runs),None))
page = s.setdefault("view","track" if runs else "new")
if s.pop("scroll_home",False):
    # Only run this static snippet when changing views, never during live updates.
    st.html("""<script>requestAnimationFrame(() => {
      document.querySelector('[data-testid="stMain"]')?.scrollTo(0,0)
    })</script>""",unsafe_allow_javascript=True)
with st.container(horizontal=True,vertical_alignment="center",gap="small",key="nav"):
    st.html(f'<div class="wr brand"><span>{ui.icon("bolt")}</span>Workflow Runner</div>',width="content")
    for key,label,symbol in [("track","ติดตามงาน","space_dashboard"),("history","ประวัติ","history"),
                             ("config","ตั้งค่า","tune"),("skills","Report Skills","auto_stories"),("new","งานใหม่","add")]:
        st.button(label,key="nav_"+key,type="primary" if key==page else "secondary",
                  on_click=visit,args=(key,),icon=f":material/{symbol}:")
if manager.error:
    st.error(manager.error)
focus = active or next(iter(waiting),None)
if focus and (page!="track" or focus!=s.selected_run):
    st.button("กลับไปที่งานที่กำลังทำ" if active else f"เปิดงานรออนุมัติ · {len(waiting)} งาน",
              on_click=visit,args=("track",focus),icon=":material/notifications:")
if page=="skills":
    report_ui.library_page()
elif page=="config":
    st.title("ตั้งค่า Workflow")
    config()
elif page=="new":
    run_page()
    if active:
        @st.fragment(run_every=2)
        def watch_new():
            if not manager.active and read(RUNS/active/"state.json")["status"]!="running":
                st.rerun()
        watch_new()
elif page=="history":
    history()
elif s.selected_run:
    details(RUNS/s.selected_run,runs[s.selected_run]["status"]=="running" or active==s.selected_run)
else:
    st.info("เริ่มงานใหม่เพื่อดูสถานะและคะแนนของแต่ละรอบ")
