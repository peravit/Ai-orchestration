"""Use a completed SCI run as input. Local previews never dispatch to a provider."""
from copy import deepcopy
from datetime import datetime
from threading import Event
from tempfile import TemporaryDirectory
from pathlib import Path
from filelock import FileLock

from . import artifacts, library, proposal, quality, report_skills, store


def configure(flow,profile):
    flow=deepcopy(flow)
    flow.update(layout=profile["template"],report=deepcopy(profile))
    return store.validate(flow)


def read_source(folder,profile):
    state=store.read(folder/"state.json")
    flow=configure(store.read(folder/"workflow.json"),profile)
    qa=state.get("quality",{}).get("stages",[])
    expected=quality.start_state()["stages"]
    if state["status"]!="succeeded" or [(s.get("kind"),s.get("version")) for s in qa]!=[
            (s["kind"],s["version"]) for s in expected] or len(state["steps"])!=4 or any(
            s["status"]!="succeeded" for s in qa+state["steps"]):
        raise ValueError("เลือกงาน SCI ที่ตรวจครบ 2 รอบและมีข้อมูลฉบับแก้ล่าสุด")
    doc=next((e for e in state["final"] if e["name"]=="Final_Proposal.docx"),None)
    if not doc or not any(e["name"]=="revised.json" for e in qa[-3].get("artifacts",[])):
        raise ValueError("ไม่มีไฟล์ Word หรือข้อมูล V2 สำหรับจัดหน้า")
    index=state["quality"].get("selection",{}).get("version",2)
    if index not in (0,1,2) or library.digest(artifacts.checked(folder,doc))!=qa[index*3+1]["review"]["docx_sha256"]:
        raise ValueError("ต้นฉบับที่เลือกไม่ตรงกับฉบับตรวจคะแนน")
    if index:
        seed=quality.read_output(folder,qa[index*3-1],"revised.json")
        current=artifacts.strict_json(seed)
    else:
        draft=artifacts.strict_json(quality.read_output(folder,state["steps"][2],"proposal.json"))
        pics=artifacts.strict_json(quality.read_output(folder,state["steps"][3],"diagrams.json"))
        current=dict(proposal=draft,diagrams=pics["diagrams"])
        seed=quality.dumps(current).encode()
    if "selection" in state["quality"]:
        original=next(x for x in qa[index*3+1]["inputs"] if x["id"]=="current.json")
        if library.digest(quality.dumps(current).encode())!=original["sha256"]:
            raise ValueError("ข้อมูลฉบับส่งมอบไม่ตรงกับที่ตรวจ")
    proposal.validate_result("proposal",current["proposal"],state["demo"])
    proposal.validate_result("diagram",current,state["demo"])
    prior=[]
    for step,name in zip(state["steps"],("research.json","analysis.json")):
        entry=next((e for e in step["artifacts"] if e["name"]==name),None)
        if not entry:
            raise ValueError("ไม่พบผลต้นทาง "+name)
        prior.append(dict(output=artifacts.checked(folder,entry).decode("utf8")))
    return flow,state,current,prior,library.digest(seed)


def seed_run(parent,folder,profile):
    flow,base,current,prior,source_hash=read_source(parent,profile)
    state=dict(name=flow["name"]+" · Re-render",demo=base["demo"],uploads=base["uploads"],
               source_run=parent.name,source_sha256=source_hash,steps=[],reviews=base.get("reviews",[]))
    state["supplements"]=base.get("supplements",[])
    docs=list(state["uploads"])+state["supplements"]
    if base.get("topic_file"):
        state["topic_file"]=base["topic_file"]
        docs.append(state["topic_file"])
    for doc in docs:
        for entry in (doc["original"],doc["extract"]):
            data=artifacts.checked(parent,entry)
            dest=(folder/entry["path"]).resolve()
            if not dest.is_relative_to((folder/"input").resolve()):
                raise ValueError("เส้นทางเอกสารต้นทางไม่ตรงกับโฟลเดอร์ Input")
            store.save(dest,data)
    prior.extend([dict(output=quality.dumps(current["proposal"])),
                  dict(output=quality.dumps(dict(diagrams=current["diagrams"])))])
    for i,(task,item) in enumerate(zip(flow["tasks"],prior,strict=True),1):
        path=f"tasks/{i:02}-{task['id']}/source"
        name=task["io"]["names"][0]
        text=item["output"]
        entries=artifacts.publish(folder,folder/path,task,{name:text})
        store.save(folder/path/"output.md",text)
        state["steps"].append(dict(status="succeeded",attempts=0,path=path,output=path+"/output.md",
                                   reused=True,artifacts=entries))
    return flow,state,(parent/"input.md").read_text(encoding="utf-8")


def render_preview(root,profile,source=None):
    """Generate the same Word/PDF pair as assembly, with no score or final status."""
    if source:
        flow,state,current,prior,sha=read_source(source,profile)
    else:
        flow=configure(store.read(store.ROOT/"examples/sci-north.json"),profile)
        saved=store.FLOWS/"sci-north.json"
        slots=store.read(saved)["slots"] if saved.exists() else []
        key=next((s.get("default") for s in slots if s["key"]=="proposal_template"),None)
        if not key:
            raise ValueError("ตั้งค่าไฟล์แม่แบบ Word ของ SCI ภาคเหนือและบันทึก Workflow ก่อนดูตัวอย่าง")
        template=library.fetch(key)
        entry=proposal.binary(root,root/"form.docx",template["data"],"source")
        entry["name"]=template["name"]
        state=dict(demo=True,uploads=[dict(role="proposal_template",original=entry)])
        current=dict(proposal=proposal.example("proposal"),**proposal.example("diagram"))
        current["proposal"]["sections"].update({"2":"ตัวอย่างการพัฒนางานหัตถกรรมชุมชน","6":"ตัวอย่างสำหรับตรวจรูปแบบเอกสารและระยะย่อหน้า"})
        prior=[dict(output='{"references":[]}'),dict(output="{}")]
        sha=None
    flow["pdf"]=True
    stage={}
    quality.render(source or root,root,stage,current,state,prior,flow,Event(),preview_only=True)
    record=dict(type="preview",profile=profile,source_run=source.name if source else None,
                source_sha256=sha,created=datetime.now().isoformat(timespec="seconds"),
                files=[e for e in stage["artifacts"] if e["name"].startswith("Final_Proposal.")])
    store.save(root/"preview.json",record)
    return record


def rerender(folder,profile):
    # Serialize Word exports with live runs. Store previews apart from reviewed finals.
    with FileLock(str(folder.parent/".worker.lock"),timeout=0):
        root=folder/"revisions"/("preview-"+datetime.now().strftime("%Y%m%d-%H%M%S-")+store.uid()[:6])
        root.mkdir(parents=True,exist_ok=False)
        record=render_preview(root,profile,folder)
        return root,record


def sample(profile):
    with TemporaryDirectory() as tmp:
        path=Path(tmp).resolve()
        rec=render_preview(path,profile)
        return {e["name"]:artifacts.checked(path,e) for e in rec["files"]}
