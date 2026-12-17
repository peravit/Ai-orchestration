"""Report skill editor, run checklist, and version controls."""
from copy import deepcopy
from html import escape
import json
from filelock import Timeout
import streamlit as st
from . import rubric, designer, report_skills as rs, report_versions as versions, store, artifacts

LABELS={**rs.GROUPS,"diagram_ai":"คำสั่งออกแบบภาพ"}
STAGE={"writing":"GPT · เขียนร่าง","analysis":"Claude · วิเคราะห์","review":"Claude · ตรวจคะแนน",
       "diagram_ai":"Claude · ออกแบบภาพ"}
ERRORS=(ValueError,OSError,KeyError,TypeError,StopIteration,Timeout)


def engine(row):
    return STAGE.get(row["group"],"Python · จัดหน้า")


def settings(effect,config,key):
    out={}
    for param,(label,choices) in rs.SETTINGS.get(effect,{}).items():
        if isinstance(choices,list):
            out[param]=st.selectbox(label,choices,index=choices.index(config[param]),key=key+param)
        else:
            out[param]=st.checkbox(label,value=config[param],key=key+param)
    return out


def editor(row):
    token=st.session_state.setdefault("skill_token",store.uid())
    key="edit_"+token
    a,b=st.columns([3,1],vertical_alignment="center")
    name=a.text_input("ชื่อ Skill",row["name"],max_chars=90,key=key+"name")
    enabled=b.toggle("เปิดใช้งาน",row["enabled"],key=key+"enabled")
    desc=st.text_input("คำอธิบาย",row["description"],max_chars=500,key=key+"desc")
    types=["AI","Python"]
    a,b,c=st.columns([1,2,1])
    local=a.selectbox("ทำงานด้วย",types,index=int(bool(row["effect"])),key=key+"type")=="Python"
    priority=c.number_input("ลำดับความสำคัญ",1,100,int(row["priority"]),key=key+"priority",
                            help="เรียงคำสั่งจากค่าสูงไปต่ำ")
    if local:
        choices={k:(title,g,desc) for k,title,g,desc in rs.SPECS}
        keys=list(choices)
        effect=b.selectbox("ฟังก์ชันจัดหน้า",keys,index=keys.index(row["effect"]) if row["effect"] else 0,
                           format_func=lambda k:choices[k][0],key=key+"fx")
        group=choices[effect][1]
        config=settings(effect,row["config"] if effect==row["effect"] else rs.defaults(effect),key+effect)
        prompt=""
        st.caption(choices[effect][2]+" · ใช้เฉพาะฟังก์ชันที่ติดตั้งในแอป")
    else:
        keys=list(STAGE)
        group=b.selectbox("ใช้ครั้งแรกที่ขั้น",keys,index=keys.index(row["group"]) if row["group"] in keys else 0,
                          format_func=STAGE.get,key=key+"target")
        effect,config="",{}
        prompt=st.text_area("คำสั่งสำหรับ AI",row["prompt"],height=140,key=key+"prompt",max_chars=3000)
        st.caption("ส่งกติกานี้ให้ผู้ตรวจและผู้แก้ไขด้วย ห้ามใส่รหัสลับหรือข้อมูลส่วนบุคคล")
    draft=dict(row,name=name.strip(),description=desc.strip(),enabled=enabled,priority=priority,
               group=group,effect=effect,config=config,prompt=prompt.strip())
    with st.container(horizontal=True):
        if st.button("บันทึก Skill",key=key+"save",icon=":material/check:",type="primary"):
            try:
                rs.persist(row=draft)
                st.session_state.pop("editing_skill",None)
                st.session_state["skill_saved"]=draft["name"]
                st.rerun()
            except ERRORS as exc:
                st.error(str(exc))
        if st.button("กลับคลัง",key=key+"cancel"):
            st.session_state.pop("editing_skill",None)
            st.rerun()
        try:
            payload=rs.export_md(draft)
        except ValueError:
            payload=None
        if payload:
            st.download_button("ส่งออก SKILL.md",payload,"SKILL.md","text/markdown",key=key+"export",on_click="ignore")
    if payload and local:
        st.divider()
        rows=rs.builtin()
        others=[rows[k] for k in rs.DEFAULT_IDS if k not in (effect,"government" if effect=="modern" else "modern")]
        sample_preview(rs.snapshot("full-v2",others+[dict(draft,enabled=True)]),key)
    elif payload:
        st.subheader("ตัวอย่างคำสั่งที่ส่ง")
        st.text(rs.guidance(rs.snapshot("full-v2",[dict(draft,enabled=True)]),rs.ROUTES[group]))


def edit(row):
    st.session_state.editing_skill=deepcopy(row)
    st.session_state.skill_token=store.uid()
    st.rerun()


def library_page():
    st.title("Report Skills")
    if "editing_skill" in st.session_state:
        st.caption("การเปลี่ยนแปลงใช้กับงานใหม่ งานเดิมจะใช้การตั้งค่าเมื่อเริ่มรอบ")
        editor(st.session_state.editing_skill)
        return
    rubric_editor()
    rows,presets=rs.catalog()
    if "skill_saved" in st.session_state:
        st.success("บันทึกแล้ว · "+st.session_state.pop("skill_saved"))
    with st.container(horizontal=True,vertical_alignment="center"):
        st.caption(f"เปิดใช้ {sum(r['enabled'] for r in rows.values())} จาก {len(rows)} รายการ · {len(presets)} ชุด")
        if st.button("สร้าง Skill",icon=":material/add:",type="primary"):
            edit(dict(rs.builtin()["academic"],id="custom_"+store.uid(),name="",description="",prompt=""))
        if st.button("นำเข้า SKILL.md",icon=":material/upload:"):
            st.session_state.show_import=not st.session_state.get("show_import",False)
    if st.session_state.get("show_import"):
        with st.container(border=True):
            st.caption("ตรวจคำสั่งก่อนบันทึก รายการนำเข้าเริ่มต้นเป็นปิดใช้งาน ระบบไม่รันสคริปต์ในไฟล์")
            file=st.file_uploader("เลือกไฟล์ Markdown",type=["md"],max_upload_size=1,key="skill_upload")
            if file:
                try:
                    draft=rs.import_md(file.getvalue())
                    if st.button("ตรวจและแก้ไขก่อนบันทึก"):
                        st.session_state.show_import=False
                        edit(draft)
                except ERRORS as exc:
                    st.error(str(exc))
    a,b=st.columns([3,2],vertical_alignment="bottom")
    query=a.text_input("ค้นหาในคลัง",placeholder="พิมพ์ชื่อหรือคำอธิบาย").casefold().strip()
    kind=b.selectbox("ประเภท",["all",*LABELS],format_func=lambda k:LABELS.get(k,"ทั้งหมด"))
    visible=[r for r in rows.values() if (kind=="all" or r["group"]==kind)
             and query in (r["name"]+" "+r["description"]).casefold()]
    if not visible:
        st.info("ไม่พบ Skill ที่ตรงกัน ลองเปลี่ยนคำค้นหรือเลือกประเภททั้งหมด")
    with st.container(key="skill_list",gap="small"):
        for r in visible:
            key=r["id"]
            with st.container(key="skillrow_"+key,gap="small"):
                a,b=st.columns([3.6,1.4],vertical_alignment="center")
                status="เปิดใช้" if r["enabled"] else "ปิดอยู่"
                a.html(f'<div class="wr skrow"><strong>{escape(r["name"])}</strong> <span class="skon{int(r["enabled"])}">{status}</span>'
                       f'<p>{escape(r["description"])}</p><small>{LABELS[r["group"]]} · {engine(r)}</small></div>')
                with b.container(horizontal=True,vertical_alignment="center",gap="small"):
                    if st.button("ตั้งค่า",key="edit_skill_"+key,icon=":material/tune:"):
                        edit(r)
                    if st.button("ทำสำเนา",key="copy_skill_"+key,icon=":material/content_copy:"):
                        edit(dict(r,id="custom_"+store.uid(),name=r["name"]+" สำเนา",enabled=False))


def display_preview(files,key):
    pdf=files.get("Final_Proposal.pdf")
    if pdf:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(pdf) as doc:
            n=st.number_input("หน้าเอกสาร",1,len(doc),1,key=key+"_page")
            page=doc[n-1]
            bitmap=page.render(scale=1200/max(page.get_size()))
            st.image(bitmap.to_pil().copy(),width="stretch")
            bitmap.close()
            page.close()
            st.caption(f"หน้า {n} จาก {len(doc)} · ตัวอย่างจัดหน้าในเครื่อง ยังไม่มีคะแนน")
    else:
        st.warning("Word ส่งออก PDF ไม่สำเร็จ เปิดดูจากไฟล์ DOCX ได้")
    with st.container(horizontal=True):
        for name,data in files.items():
            st.download_button("ดาวน์โหลด "+name.split(".")[-1].upper(),data,"Preview_"+name,
                               key=key+"file"+name,on_click="ignore")


def sample_preview(profile,key):
    if st.button("ดูตัวอย่างจากข้อมูลจำลอง",key=key+"_sample",icon=":material/preview:"):
        try:
            with st.spinner("กำลังจัดหน้าตัวอย่างในเครื่อง…"):
                from filelock import FileLock
                with FileLock(str(store.RUNS/".worker.lock"),timeout=0):
                    st.session_state.layout_sample=(profile,versions.sample(profile))
        except Timeout:
            st.warning("กำลังทำงานอยู่ ลองดูตัวอย่างอีกครั้งเมื่อจบรอบ")
        except ERRORS as exc:
            st.error(str(exc))
    sample=st.session_state.get("layout_sample")
    if sample and sample[0]==profile:
        display_preview(sample[1],key+"_example")


def picker(key,*,new=False):
    rows,presets=rs.catalog()
    a,b=st.columns(2)
    selected=a.selectbox("ชุด Report Skills",list(presets),key=key+"_preset")
    p=presets[selected]
    token=key+"_"+str(list(presets).index(selected))+"_"+rs.library_token(p)
    choices=list(rs.TEMPLATES)
    template=b.selectbox("แม่แบบเอกสาร",choices,index=choices.index(p["template"]),
                          format_func=rs.TEMPLATES.get,key=token+"_layout")
    st.caption("Full Project มีแบบแนบและช่องลงนาม · Project Brief ใช้ตารางสรุปสำหรับอ่านทบทวน")
    checked=[]
    with st.container(key="checklist_"+key):
        left,right=st.columns(2)
        for col,label,groups in [(left,"การจัดหน้า",["layout"]),(right,"ภาพและตาราง",["visual"]),
                                 (left,"การเขียนและวิเคราะห์",["writing","analysis"]),(right,"ภาพจาก AI และการตรวจ",["diagram_ai","review"])]:
            group=[r for r in rows.values() if r["group"] in groups and r["enabled"]]
            if group:
                col.markdown("**"+label+"**")
            for row in group:
                if col.checkbox(row["name"],row["id"] in p["ids"],key=token+row["id"],
                                help=engine(row)+" · "+row["description"]):
                    checked.append(row)
    if any(k not in rows or not rows[k]["enabled"] for k in p["ids"]):
        st.caption("บาง Skill ในชุดนี้ถูกปิดใช้ในคลัง จึงเว้นไว้สำหรับรอบนี้")
    changed=template!=p["template"] or {s["id"] for s in checked}!=set(p["ids"])
    try:
        profile=rs.snapshot(template,checked,selected+(" (ปรับเอง)" if changed else ""))
    except ValueError as exc:
        st.error(str(exc))
        return None
    local=sum(bool(s["effect"]) for s in checked)
    st.caption(f"เลือก {len(checked)} รายการ · จัดหน้าในเครื่อง {local} · คำสั่ง AI {len(checked)-local} · ตรวจและแก้ 2 รอบเสมอเมื่อออก Final")
    if st.toggle("บันทึกชุดนี้",key=token+"save_options"):
        name=st.text_input("ชื่อชุด",key=token+"saveas",max_chars=70)
        replace=name.strip() in presets
        allow=not replace or st.checkbox("แทนที่ชุดที่เคยบันทึก",key=token+"replace")
        if st.button("บันทึก Preset",key=token+"save",disabled=not allow):
            try:
                rs.persist(preset=name,profile=profile)
                st.session_state[key+"_next"]=name.strip()
                st.rerun()
            except ERRORS as exc:
                st.error(str(exc))
    if new:
        sample_preview(profile,token)
    return profile


def choose(key,new=False):
    if key+"_next" in st.session_state:
        st.session_state[key+"_preset"]=st.session_state.pop(key+"_next")
    try:
        return picker(key,new=new)
    except ERRORS as exc:
        st.error("ตรวจการตั้งค่า Report Skills · "+str(exc))
        return None


def versions_panel(folder,rec,snap,launch,explore,busy):
    if rec.get("source_run"):
        source=rec["source_run"]
        previous=folder.parent/source/"state.json"
        st.caption("งานต้นทาง "+source+(" · ใช้ผลเดิมของขั้น 01–02" if rec.get("supplemented") else " · ใช้ผลเดิมของขั้น 01–04"))
        if previous.is_file() and previous.parent.parent.resolve()==folder.parent.resolve():
            parent=store.read(previous)
            reviews=[s["review"] for s in parent.get("quality",{}).get("stages",[]) if "review" in s]
            if reviews and parent.get("status")=="succeeded" and not busy:
                st.caption("คะแนนต้นทางก่อนจัดหน้า "+str(reviews[parent["quality"].get("selection",{}).get("version",-1)]["total"])+"/100 · คะแนนบนแผงด้านบนเป็นของรอบใหม่")
                if st.button("ดูงานต้นทาง",key="parent_"+folder.name,icon=":material/arrow_back:"):
                    st.session_state.selected_run=source
                    st.rerun()
    if snap.get("report"):
        saved=snap["report"]
        with st.expander("ชุดที่ใช้ · "+saved["preset"],icon=":material/fact_check:"):
            st.text(rs.TEMPLATES[saved["template"]])
            for r in saved["skills"]:
                st.text(r["name"]+" · "+engine(r))
            st.download_button("ดาวน์โหลดการตั้งค่า",json.dumps(saved,ensure_ascii=False,indent=2),
                               "report-skills.json","application/json",key="snap_"+folder.name,on_click="ignore")
    if rec["status"]!="succeeded" or not rec.get("quality"):
        return
    key="rr_"+folder.name
    with st.expander("Re-render · จัดหน้าใหม่",icon=":material/auto_stories:",key=key,on_change="rerun") as panel:
        if not panel.open:
            return
        st.caption("ใช้ฉบับส่งมอบและผลวิจัยเดิม เก็บงานใหม่แยกจากต้นฉบับ ไม่เรียก Research ซ้ำ")
        profile=choose(key+"_options")
        st.caption("ตัวอย่างใช้เฉพาะการจัดหน้าในเครื่อง คำสั่ง AI จะมีผลตอนตรวจและแก้ Final ใหม่")
        if st.button("จัดหน้า Word และ PDF ในเครื่อง",icon=":material/preview:",key=key+"preview",
                     disabled=busy or not profile):
            try:
                with st.spinner("กำลังจัดหน้าฉบับใหม่…"):
                    versions.rerender(folder,profile)
                st.success("บันทึกฉบับจัดหน้าใหม่แล้ว")
            except Timeout:
                st.error("รอให้รอบปัจจุบันเสร็จก่อน")
            except ERRORS as exc:
                st.error(str(exc))
        history=sorted((folder/"revisions").glob("preview-*/preview.json"),reverse=True)
        if history:
            path=st.selectbox("ตัวอย่างที่บันทึกไว้",history,format_func=lambda p:p.parent.name,key=key+"hist")
            try:
                record=store.read(path)
                st.text(record["profile"]["preset"]+" · "+rs.TEMPLATES[record["profile"]["template"]])
                explore(folder,path.parent/"files","เปิดโฟลเดอร์ตัวอย่าง","rr"+path.parent.name)
                display_preview({e["name"]:artifacts.checked(folder,e) for e in record["files"]},key+path.parent.name)
            except ERRORS as exc:
                st.error(str(exc))
        st.divider()
        st.subheader("ออก Final ใหม่",anchor=False)
        answers=""
        docs=[]
        adding=st.checkbox("เพิ่มข้อมูลแล้วเขียนร่างและภาพใหม่จากผลวิเคราะห์เดิม",key=key+"add")
        if adding:
            st.caption("ใช้ GPT เขียนข้อเสนอและ Claude สร้างภาพใหม่ก่อนตรวจ 2 รอบ ไม่ส่งหลักฐานให้ Manus")
            index=rec["quality"].get("selection",{}).get("version",2)
            for item in rec["quality"]["stages"][3*index+1]["review"]["checklist"]:
                if item["owner"]=="human":
                    st.text(item["id"]+" · "+item["action"])
            answers=st.text_area("ข้อมูลที่ยืนยันแล้ว",max_chars=30000,key=key+"answers")
            docs=designer.extra_files(key+"more")
        confirmed=False
        if not rec["demo"]:
            st.caption("สร้างรอบงานแยก Claude ตรวจ 3 ครั้ง GPT แก้ 2 รอบ และอาจแก้รูปแบบเพิ่ม 1 ครั้งต่อรอบ")
            confirmed=st.checkbox("ตรวจบัญชีและปิดการคิดเงินส่วนเกินกับเติมเครดิตอัตโนมัติแล้ว ยืนยันใช้ Claude และ GPT",key=key+"confirm")
        if st.button("สร้างรอบตรวจและออก Final",type="primary",key=key+"start",
                     disabled=busy or not profile or (adding and not (answers.strip() or docs)) or not (confirmed or rec["demo"])):
            launch(rebuild=folder.name,profile=profile,confirmed=confirmed,answers=answers,attachments=docs)


def rubric_editor():
    with st.expander("เกณฑ์ตรวจ SCI · 25 ข้อ",icon=":material/rule:",key="weights",on_change="rerun") as panel:
        if not panel.open:
            return
        st.caption("กำหนดเงื่อนไขและน้ำหนักสำหรับงาน SCI ที่เริ่มใหม่ทุกชุด งานเดิมใช้เกณฑ์ที่บันทึกไว้ตอนเริ่ม")
        st.text("ผ่านทั้งสองเงื่อนไขได้เต็ม ผ่านข้อเดียวได้ครึ่งหนึ่ง ไม่ผ่านทั้งคู่ได้ศูนย์")
        rows=rubric.current()
        st.caption("พร้อมยื่น 100 คะแนน · ความสอดคล้อง 20 · หลักฐาน 20 · แผน 20 · งบ 15 · ความเป็นไปได้ 15 · การนำเสนอ 10")
        st.caption("คุณภาพเอกสาร 100 คะแนน ข้อที่ต้องใช้หลักฐานจากเจ้าของงานมีน้ำหนักเอกสารเป็นศูนย์")
        labels={"ready":"พร้อมยื่น","document":"เอกสาร","a":"เงื่อนไข ก","b":"เงื่อนไข ข"}
        with st.form("rubric_form"):
            edited=st.data_editor([dict(id=k,**r) for k,r in rows.items()],hide_index=True,
                    disabled=["id","group"],key="criteria_"+rubric.token(rows)[:12],
                    column_config={"id":st.column_config.TextColumn("ข้อ",width="small"),
                        "group":"หมวด",**{k:st.column_config.NumberColumn(labels[k],min_value=0,max_value=100,step=1,required=True) for k in ("ready","document")},
                        **{k:st.column_config.TextColumn(labels[k],width="large",required=True,max_chars=160) for k in ("a","b")}})
            with st.container(horizontal=True):
                save=st.form_submit_button("บันทึกเกณฑ์",type="primary")
                reset=st.form_submit_button("คืนค่าเกณฑ์มาตรฐาน")
        if save or reset:
            try:
                new=rubric.default() if reset else {r["id"]:{k:r[k] for k in ("group",*labels)} for r in edited}
                store.save(rubric.PATH,rubric.validate(new))
                st.session_state.skill_saved="เกณฑ์ตรวจ SCI"
                st.rerun()
            except ERRORS as exc:
                st.error(str(exc))


def comparison(rows,reviews,*,repeat=False):
    labels={"PASS":"ผ่าน","PARTIAL":"บางส่วน","FAIL":"ไม่ผ่าน"}
    columns=[f"ครั้ง {i+1}" if repeat else f"V{r['version']}" for i,r in enumerate(reviews)]
    st.dataframe([{"ข้อ":k,**{col:labels[r["checks"][k]["status"]] for col,r in zip(columns,reviews)},
                   "พร้อมยื่น":row["ready"],"เอกสาร":row["document"],"เงื่อนไข ก":row["a"],"เงื่อนไข ข":row["b"]}
                  for k,row in rows.items()],hide_index=True)
    key=st.selectbox("ดูเหตุผลรายข้อ",list(rows),format_func=lambda k:k+" · "+rows[k]["a"],key="evidence_detail_"+str(repeat))
    st.text("ก. "+rows[key]["a"]+"\nข. "+rows[key]["b"])
    for col,r in zip(columns,reviews):
        st.text(col+" · "+r["checks"][key]["evidence"])


def stability(folder,rec):
    tests=sorted((folder/"revisions").glob("fixed-*/results.json"),reverse=True)
    if not tests:
        return
    path=tests[0]
    try:
        record=store.read(path)
        reviews=record["reviews"]
        if record["source_run"]!=folder.name or any(r["rubric_id"]!=rubric.token(record["rubric"]) for r in reviews):
            raise ValueError("ชุดเกณฑ์ไม่ตรงกับผลทดสอบ")
    except ERRORS:
        st.warning("อ่านผลทดสอบเกณฑ์แยกไม่ได้ ยังเปิดผลตรวจเดิมได้")
        return
    if len(reviews) not in (2,3) or not all(any(e["name"]=="Final_Proposal.pdf" and e["sha256"]==r["pdf_sha256"]
                                    for e in rec.get("final",[])) for r in reviews):
        return
    with st.expander(f"ผลทดสอบเกณฑ์ v0.9 · ตรวจไฟล์เดียวกัน {len(reviews)} ครั้ง",icon=":material/analytics:",expanded=True):
        st.caption("ทดสอบแยกจากคะแนนเดิม ใช้ PDF และหลักฐานชุดเดิมทุกครั้ง ไม่มีการแก้เนื้อหาระหว่างตรวจ")
        st.dataframe([{"ครั้ง":i+1,"พร้อมยื่น":r["total"],"คุณภาพเอกสาร":r["document"],
                       "เนื้อหา":sum(x["owner"]=="gpt" for x in r["checklist"]),
                       "ต้องขอข้อมูล":sum(x["owner"]=="human" for x in r["checklist"]),
                       "จัดหน้า":sum(x["owner"]=="renderer" for x in r["checklist"])} for i,r in enumerate(reviews)],hide_index=True)
        st.text(record["summary"])
        if st.toggle("เปรียบเทียบทั้ง 25 ข้อ",key="compare_repeat"):
            comparison(record["rubric"],reviews,repeat=True)
        with st.container(horizontal=True):
            notes=path.with_name("Comparison.md")
            if notes.is_file():
                st.download_button("รายงานเปรียบเทียบ",notes.read_bytes(),notes.name,on_click="ignore")
            st.download_button("ผลตรวจ JSON",path.read_bytes(),"results.json",on_click="ignore")
