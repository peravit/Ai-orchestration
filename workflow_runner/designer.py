"""Streamlit controls for named source files, tool permissions and review."""
import json
import streamlit as st
from . import library
from .uploads import EXTENSIONS, validate_uploads
from .store import uid, read


def slots_config(flow, rev):
    slots=flow.get("slots",[])
    with st.expander("เอกสารประจำ Workflow และคลังไฟล์",expanded=bool(slots)):
        st.caption("เลือกไฟล์จากคลัง หรือเพิ่มต้นฉบับใหม่แล้วกดบันทึก Workflow เพื่อเปลี่ยนค่าเริ่มต้น")
        require=st.checkbox("ต้องกรอกหัวข้อ",flow.get("require_topic",False),key=rev+"topic",disabled=bool(flow.get("assembly")))
        if require or "require_topic" in flow:
            flow["require_topic"]=require
        catalog=library.options()
        for i,slot in enumerate(slots):
            prefix=rev+slot["key"]+str(i)
            st.text(slot["key"]+" · "+slot["ext"].upper())
            slot["label"]=st.text_input("ชื่อช่อง",slot["label"],key=prefix+"label")
            slot["required"]=st.checkbox("จำเป็น",slot.get("required",True),key=prefix+"req",disabled=bool(flow.get("assembly")))
            new=st.file_uploader("เพิ่มไฟล์เข้าคลัง",type=[slot["ext"]],key=prefix+"new",max_upload_size=20)
            if new and st.button("เก็บไฟล์นี้เป็นค่าเริ่มต้น",key=prefix+"store"):
                try:
                    slot["default"]=library.register(new.name,new.getvalue())
                    st.session_state.rev=uid()
                    st.rerun()
                except (OSError,ValueError) as e:
                    st.error(str(e))
            keys=[""]+[k for k,v in catalog.items() if v.lower().endswith("."+slot["ext"])]
            current=slot.get("default","")
            if current and current not in keys:
                st.warning("ไม่พบไฟล์เดิมในคลัง")
            slot["default"]=st.selectbox("ไฟล์เริ่มต้น",keys,index=keys.index(current) if current in keys else 0,
                format_func=lambda k: catalog[k]+" · "+k[:6] if k else "ให้เลือกตอน Run",key=prefix+"file")
            if not flow.get("assembly") and st.button("ลบช่องนี้",key=prefix+"delete"):
                slots.pop(i)
                for task in flow["tasks"]:
                    task["roles"]=[k for k in task.get("roles",[]) if k!=slot["key"]]
                st.session_state.rev=uid()
                st.rerun()
        if not flow.get("assembly"):
            ext=st.selectbox("ชนิดช่องใหม่",EXTENSIONS,key=rev+"ext")
            if st.button("＋ เพิ่มช่องเอกสาร"):
                flow.setdefault("slots",[]).append(dict(key="doc_"+uid()[:8],label="เอกสารใหม่",
                                                        ext=ext,required=True,default=""))
                st.rerun()
        else:
            flow["pdf"]=st.checkbox("ส่งออก PDF ด้วย Microsoft Word",flow.get("pdf",True),key=rev+"pdf")
            if flow.get("layout")=="brief-v1":
                st.info("Final ใช้ตารางแบบ Project Brief และเนื้อหา Full Project 18 ข้อ โปรดคง swot, sti และ canvas ในคำสั่ง GPT")
            st.caption("แม่แบบ SCI ผูกกับผล JSON ของทั้ง 4 ขั้น ต้องคงลำดับและชื่อไฟล์เดิม")


def task_config(flow,t,key):
    slots={s["key"]:s["label"] for s in flow.get("slots",[])}
    if slots:
        t["roles"]=st.multiselect("อ่านเอกสารต้นฉบับ",list(slots),default=t.get("roles",[]),
                                  format_func=slots.get,key=key+"roles")
    system=st.text_area("System prompt · บทบาทและเกณฑ์งาน",t.get("system",""),height=190,key=key+"system")
    if system or "system" in t:
        t["system"]=system
    a,b=st.columns(2)
    pause=a.checkbox("พักให้ตรวจหลังจบขั้น",t.get("review",False),key=key+"review")
    web=b.checkbox("ค้นและเปิดเว็บด้วย Claude",t.get("web",False) and t["provider"]=="claude",
                   disabled=t["provider"]!="claude",key=key+"web"+t["provider"])
    if pause or "review" in t:
        t["review"]=pause
    if web or "web" in t:
        t["web"]=web


def named_files(flow,active):
    docs=[]
    ready=True
    for i,slot in enumerate(flow["slots"],1):
        role=slot["key"]
        receivers=[t for t in flow["tasks"] if role in t.get("roles",[])]
        with st.container(border=True):
            st.text(f"{i}. {slot['label']} · {slot['ext'].upper()}" + (" *" if slot.get("required",True) else ""))
            st.caption("ส่งให้ " + " / ".join(t["name"] for t in receivers))
            key=flow["id"]+"_"+role+"_"+str(st.session_state.get("upload_epoch",0))
            if not slot.get("required",True) and not st.checkbox("ใช้เอกสารนี้",True,key=key+"use"):
                continue
            use=slot.get("default","")
            replace=not use or st.checkbox("เปลี่ยนไฟล์เฉพาะรอบนี้",key=key+"replace")
            try:
                if replace:
                    f=st.file_uploader("เลือก "+slot["label"],type=[slot["ext"]],disabled=active,
                                       key=key+"upload",max_upload_size=20)
                    if f is None:
                        ready=False
                        continue
                    data=f.getvalue()
                    cache=st.session_state.setdefault("slot_cache",{})
                    if cache.get(role,{}).get("file_id")!=f.file_id:
                        cache[role]=dict(file_id=f.file_id,**library.analyze(f.name,data))
                    doc=dict(cache[role],name=f.name,data=data)
                else:
                    doc=library.fetch(use)
                st.text(doc["name"])
                with st.expander("ดูข้อมูล · "+doc["summary"]):
                    for note in doc["notes"]:
                        st.info(note)
                    st.text(doc["text"])
                    st.download_button("เปิดสำเนาต้นฉบับ",doc["data"],doc["name"],key=key+"download")
                docs.append(dict(doc,role=role,targets=[t["id"] for t in receivers]))
            except (OSError,ValueError) as e:
                ready=False
                st.error(str(e)+" · ลองเลือกไฟล์อื่น")
    if ready:
        try:
            validate_uploads(flow, docs)
        except (ValueError,OSError) as e:
            st.error(str(e))
            ready=False
    return docs,ready


def review_controls(folder,rec,disabled,launch,confirmed):
    if rec["status"]=="running" or (rec.get("source_run") and not rec.get("supplemented")):
        return
    steps=rec["steps"]
    flow=read(folder/"workflow.json")
    rid=folder.name
    pause=rec["status"]=="review"
    if pause:
        i=rec["review_index"]
        st.subheader("ตรวจงานก่อนดำเนินการต่อ")
        st.text(flow["tasks"][i]["name"])
        content=(folder/steps[i]["output"]).read_text(encoding="utf-8")
        answers=""
        attachments=[]
        try:
            obj=json.loads(content)
            if isinstance(obj,dict) and flow.get("assembly")=="sci" and i==1:
                st.text(obj["assessment"])
                st.dataframe(obj["matrix"],hide_index=True)
                st.subheader("ข้อมูลที่ยังขาด",anchor=False)
                st.caption("ตอบเฉพาะข้อที่ทราบ หรือเว้นว่างแล้วกดอนุมัติเพื่อข้าม ระบบจะเก็บข้อมูลส่งให้ GPT และ Claude ตั้งแต่ขั้นเขียนร่าง")
                lines=[]
                for pos,q in enumerate(obj["questions"]):
                    st.text(f"{pos+1}. {q}")
                    reply=st.text_input("คำตอบข้อ "+str(pos+1),key=f"answer_{rid}_{steps[i]['attempts']}_{pos}",
                                        label_visibility="collapsed",placeholder="พิมพ์คำตอบหรือเว้นไว้")
                    if reply.strip():
                        lines.append(f"{q}\n{reply.strip()}")
                answers="\n\n".join(lines)
                attachments=extra_files("evidence_"+rid+str(steps[i]["attempts"]))
                with st.expander("ผลวิเคราะห์ทั้งหมด"):
                    st.json(obj)
            else:
                st.json(obj)
        except ValueError:
            st.text(content)
        note=st.text_area("คำแนะนำสำหรับขั้นถัดไป หรือแก้ไขแล้วทำขั้นนี้ใหม่",key=f"notes_{rid}_{i}_{steps[i]['attempts']}")
        a,b=st.columns(2)
        if a.button("อนุมัติและทำต่อ",disabled=disabled,type="primary"):
            launch(resume=rid,confirmed=confirmed,decision="approve",feedback=note,attachments=attachments,answers=answers)
        if b.button("ทำขั้นนี้ใหม่",disabled=disabled):
            launch(resume=rid,confirmed=confirmed,decision="retry",retry_index=i,feedback=note)
    choices=[i for i,t in enumerate(steps) if t["status"]!="pending" and not t.get("reused")]
    if choices:
        with st.expander("ทำใหม่จากขั้นที่เลือก"):
            idx=st.selectbox("เริ่มใหม่จาก",choices,index=len(choices)-1,
                             format_func=lambda n:flow["tasks"][n]["name"],key=rid+"redo")
            st.caption("เก็บไฟล์เดิมไว้ ทำขั้นนี้และขั้นถัดไปใหม่ โหมดจริงจะใช้โควตา")
            if idx == 0 and not rec["demo"] and flow["tasks"][0]["provider"] == "manus":
                st.warning("การเริ่ม Research ใหม่จะสร้างงาน Manus ใหม่และอาจใช้เครดิตเพิ่ม")
            feedback=st.text_area("คำแนะนำเพิ่มเติม",key=rid+"correction"+str(idx))
            if st.button("เริ่มทำใหม่",disabled=disabled):
                launch(resume=rid,confirmed=confirmed,decision="retry",retry_index=idx,feedback=feedback)


def extra_files(key):
    files=st.file_uploader("หลักฐานเพิ่มเติม · PDF, Word หรือ Excel",type=EXTENSIONS,
                           accept_multiple_files=True,key=key,max_upload_size=20,
                           help="สูงสุด 10 ไฟล์ รวม 50 MB ระบบจะแยกข้อความจากไฟล์ที่แนบ")
    return [dict(name=f.name,data=f.getvalue()) for f in files]
