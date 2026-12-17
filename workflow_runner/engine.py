"""Single worker per data directory. The UI only reads atomic checkpoints."""
from threading import Event, Lock, Thread
from datetime import datetime
import json
from time import time

from filelock import FileLock, Timeout

from .providers import Cancelled, Demo, NATIVE
from .manus import Manus
from .artifacts import audit, checked, decode, manifest, prepare, publish
from .store import RUNS, initialize, prompt_for, read, save, uid, validate
from .uploads import snapshot, snapshot_topic, validate_topic, validate_uploads
from . import report_skills, rubric

RETRY = ("interrupted", "failed", "cancelled")


def checkpoint(folder, state, status, message=""):
    state.update(status=status, updated=time(), message=message)
    save(folder / "state.json", state)


def interrupt_stale():
    for path in RUNS.glob("*/state.json"):
        state = read(path)
        if state["status"] == "running":
            for item in state["steps"]+state.get("quality",{}).get("stages",[]):
                if item["status"] == "running":
                    item.update(status="interrupted", ended=state["updated"])
            checkpoint(path.parent, state, "interrupted", "แอปปิดระหว่างทำงาน กด Resume เพื่อทำต่อ")


class Manager:
    def __init__(self):
        initialize()
        self.guard = Lock()
        self.active = None
        self.error = ""
        self.stop = Event()
        self.lock = FileLock(str(RUNS / ".worker.lock"), thread_local=False, timeout=0)
        try:
            with self.lock:
                interrupt_stale()
        except Timeout:
            pass

    def cancel(self, run_id):
        with self.guard:
            if self.active == run_id:
                self.stop.set()

    def start(self, flow=None, topic="", demo=True, resume=None, confirmed=False, uploads=(),
              decision=None, feedback="", retry_index=None, topic_file=None, rebuild=None, profile=None,
              attachments=(), answers=""):
        with self.guard:
            if self.active:
                raise ValueError("มีงานกำลังทำอยู่")
            try:
                self.lock.acquire()
            except Timeout:
                raise ValueError("มีหน้าต่างอื่นกำลังทำงาน") from None
            try:
                interrupt_stale()
                self.error = ""
                extra=bool(attachments or answers.strip())
                if extra and not ((rebuild and not resume) or (resume and decision=="approve")):
                    raise ValueError("เพิ่มข้อมูลตอนตรวจผลวิเคราะห์หรือสร้างฉบับใหม่")
                if rebuild:
                    from .report_versions import seed_run
                    parent=(RUNS/rebuild).resolve()
                    if parent.parent!=RUNS.resolve() or resume:
                        raise ValueError("เลือกงานต้นทางสำหรับ Re-render")
                    if not read(parent/"state.json")["demo"] and not confirmed:
                        raise ValueError("ยืนยันการใช้ Claude และ GPT ก่อนตรวจฉบับใหม่")
                    folder=RUNS/(datetime.now().strftime("%Y%m%d-%H%M%S-")+uid()[:10])
                    flow,state,topic=seed_run(parent,folder,profile)
                    if extra:
                        state["supplemented"]=True
                        state["name"]=flow["name"]+" · เพิ่มหลักฐาน"
                        for idx in (2,3):
                            state["steps"][idx]=dict(status="pending",attempts=0)
                    state["created"]=time()
                    demo=state["demo"]
                elif resume:
                    folder = RUNS / resume
                    state = read(folder / "state.json")
                    if state.get("source_run") and decision and not (state.get("supplemented") and (
                            decision=="approve" and state.get("review_index",-1)>=2 or
                            decision=="retry" and retry_index in (2,3))):
                        raise ValueError("รอบจัดหน้าใช้ผลเดิมเท่านั้น กรุณาเลือก Re-render")
                    if decision not in (None,"approve","retry") or (decision=="approve" and state["status"]!="review"):
                        raise ValueError("รอบนี้ไม่ได้รออนุมัติ")
                    if state["status"] == "review" and decision not in ("approve","retry"):
                        raise ValueError("เลือกอนุมัติหรือทำขั้นนี้ใหม่")
                    if state["status"] not in (*RETRY, "review", "succeeded"):
                        raise ValueError("รอบนี้ทำต่อไม่ได้")
                    if state["status"] == "succeeded" and decision != "retry":
                        raise ValueError("รอบนี้เสร็จแล้ว")
                    flow = validate(read(folder / "workflow.json"))
                    topic = (folder / "input.md").read_bytes().decode("utf-8")
                    demo = state["demo"]
                else:
                    validate(flow)
                    validate_uploads(flow, uploads)
                    if topic_file is not None:
                        validate_topic(flow, topic, topic_file, uploads)
                    if flow.get("require_topic") and not topic.strip():
                        raise ValueError("กรอกหัวข้อโครงการ")
                    if not topic.strip():
                        if not uploads:
                            raise ValueError("กรอกหัวข้องานหรือแนบเอกสาร")
                        topic = "ทำตามคำสั่งของ Workflow โดยใช้เอกสารที่แนบและผลจากขั้นก่อนหน้าตามที่กำหนด"
                    folder = RUNS / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uid()[:10])
                    state = dict(created=time(), demo=demo, name=flow["name"],
                                 steps=[dict(status="pending", attempts=0) for _ in flow["tasks"]])
                    if flow.get("assembly") == "sci":
                        state["research_provider"] = flow["tasks"][0]["provider"]
                if not demo and not confirmed:
                    raise ValueError("ตรวจการเรียกเก็บเงินส่วนเกินก่อนใช้บัญชีจริง")
                if extra:
                    if flow.get("assembly")!="sci" or (resume and state["review_index"]!=1):
                        raise ValueError("เพิ่มข้อมูลได้เมื่อทบทวนผลวิเคราะห์ SCI")
                    from .uploads import supplement
                    state.setdefault("supplements",[]).extend(supplement(folder,attachments,answers))
                if resume and decision:
                    idx = retry_index if decision == "retry" else state["review_index"]
                    if not isinstance(idx,int) or not 0 <= idx < len(state["steps"]):
                        raise ValueError("เลือกขั้นที่ต้องการ")
                    if state["steps"][idx]["status"] == "pending":
                        raise ValueError("ขั้นนี้ยังไม่เริ่ม")
                    if decision=="retry":
                        for previous in state.get("reviews",[]):
                            if previous["index"]>=idx:
                                previous["superseded"]=True
                    state.setdefault("reviews",[]).append(dict(index=idx,decision=decision,
                        feedback=feedback.strip(),at=time(),attempt=state["steps"][idx]["attempts"]))
                    if decision=="retry":
                        if (folder/"final").exists():
                            (folder/"final").rename(folder/("final-before-"+uid()[:10]))
                        if (folder/"final.md").exists():
                            (folder/"final.md").rename(folder/("summary-before-"+uid()[:10]+".md"))
                        state.pop("final",None)
                        if "quality" in state:
                            state.setdefault("quality_history",[]).append(state.pop("quality"))
                        for item in state["steps"][idx:]:
                            count=item.get("attempts",0)
                            item.clear()
                            item.update(status="pending",attempts=count)
                    state.pop("review_index",None)
                if not resume:
                    if flow.get("assembly")=="sci":
                        flow=dict(flow,rubric=rubric.current())
                        save(folder/"rubric.json",flow["rubric"])
                    save(folder / "workflow.json", flow)
                    if flow.get("report"):
                        save(folder/"report-skills.json",flow["report"])
                        state["report_preset"]=flow["report"]["preset"]
                    for n,t in enumerate(flow["tasks"],1):
                        save(folder / "prompts" / f"{n:02}-{t['id']}.md",t.get("system","")+"\n\n"+t["prompt"]+report_skills.guidance(flow.get("report"),t["id"]))
                    save(folder / "input.md", topic)
                    save(folder / "input/user-request.md", topic)
                    if not rebuild:
                        state["uploads"] = snapshot(folder, uploads)
                    if topic_file is not None:
                        state["topic_file"] = snapshot_topic(folder, topic_file)
                if flow.get("assembly")=="sci":
                    from .quality import system_prompt,start_state
                    if "quality" not in state:
                        state["quality"]=start_state()
                        if flow.get("rubric"):
                            state["quality"]["rubric_id"]=rubric.token(flow["rubric"])
                        save(folder/"prompts/06-review.md",system_prompt(flow,True))
                        save(folder/"prompts/07-edit.md",system_prompt(flow,False))
                manifest(folder, flow, state)
                self.stop = Event()
                self.active = folder.name
                checkpoint(folder, state, "running", "ตรวจความพร้อม")
                Thread(target=self._work, args=(folder, state, flow, topic), daemon=True).start()
                return folder.name
            except BaseException:
                self.active = None
                self.lock.release()
                raise

    def _work(self, folder, state, flow, topic):
        current = None
        label = ""
        try:
            sources = list(state.get("uploads", []))
            sources.extend(state.get("supplements",[]))
            if state.get("topic_file"):
                sources.append(state["topic_file"])
            for source in sources:
                label = "ตรวจเอกสารต้นทาง"
                checked(folder, source["original"])
                checked(folder, source["extract"])
            providers = {}
            tasks = list(zip(flow["tasks"], state["steps"], strict=True))
            if state.get("source_run") and any(step["status"]!="succeeded" for _,step in tasks[:2 if state.get("supplemented") else 4]):
                raise ValueError("ข้อมูลสำหรับจัดหน้าไม่ครบ ระบบหยุดโดยไม่รันขั้นต้นทาง")
            for task, step in tasks:
                name = task["provider"]
                if step["status"] != "succeeded" and name not in providers:
                    label = "Preflight · " + name
                    factory = Manus if name == "manus" else NATIVE[name]
                    provider = Demo() if state["demo"] else factory()
                    provider.check(folder, self.stop)
                    providers[name] = provider

            prior = []
            sci = flow.get("assembly")=="sci"
            for i, (task, step) in enumerate(tasks, 1):
                if step["status"] == "succeeded":
                    answer = (folder / step["output"]).read_bytes().decode("utf-8")
                    if step.get("reused") and answer.encode("utf8")!=checked(folder,step["artifacts"][0]):
                        raise ValueError("ข้อมูลจากรอบเดิมเปลี่ยนไป")
                    for entry in step.get("artifacts", []):
                        checked(folder, entry)
                    if not answer.strip():
                        raise ValueError("ผลที่บันทึกไว้ไม่สมบูรณ์")
                else:
                    if self.stop.is_set():
                        raise Cancelled()
                    current = step
                    label = task["name"]
                    count = step["attempts"] + 1
                    remote = step.get("manus")
                    step.clear()
                    if remote:
                        step["manus"] = remote
                    step.update(status="running", started=time(), attempts=count)
                    attempt = folder / "tasks" / f"{i:02}-{task['id']}" / str(step["attempts"])
                    step["path"] = str(attempt.relative_to(folder))
                    checkpoint(folder, state, "running", label)
                    inline, staged, inputs = prepare(folder, attempt, task, prior, sources)
                    step["inputs"] = inputs
                    checkpoint(folder, state, "running", label)
                    task = dict(task, _sci=sci, _brief=flow.get("layout")=="brief-v1",
                                _full=flow.get("layout")=="full-v2")
                    task["prompt"]+=report_skills.guidance(flow.get("report"),task["id"])
                    if sci and i==2 and flow.get("rubric"):
                        task["prompt"]+="\nใน questions ระบุคำถามสั้นเฉพาะข้อมูลตัดสินใจที่ขาด พร้อมหลักฐานที่ต้องการ ข้อสำคัญที่สุดก่อน"
                    if sci and i>=3 and state.get("supplements"):
                        task["prompt"]+="\nอ่าน @source/answers_ และ @source/extra_ เป็นหลักฐานเพิ่มเติมจากเจ้าของโครงการ พิจารณาตามลำดับที่ได้รับ แจ้งเมื่อขัดแย้ง ห้ามสรุปว่าคำตอบแทนเอกสารลงนามได้"
                    comments = [f"ขั้น {r['index']+1} · {r['feedback']}" for r in state.get("reviews",[])
                                if r["feedback"] and not r.get("superseded") and r["index"] < i]
                    if comments:
                        task["prompt"] += "\nความเห็นเจ้าของงานตามลำดับเวลา ใช้ข้อแก้ไขล่าสุดเมื่อขัดกัน\n"+"\n".join(comments)
                    prompt = prompt_for(flow, task, topic, inline, staged)
                    save(attempt / "system_prompt.md", task.get("system",""))
                    save(attempt / "prompt.md", prompt)
                    provider = providers[task["provider"]]
                    if i > 1:
                        provider.check(attempt / "workspace", self.stop)
                    if task["provider"] == "manus" and not state["demo"]:
                        def record_manus(meta):
                            step["manus"] = meta
                            checkpoint(folder, state, "running", label)

                        answer = provider.generate(task, prompt, attempt, self.stop,
                                                   previous=remote or {}, record=record_manus)
                    else:
                        answer = provider.generate(task, prompt, attempt, self.stop)
                    if self.stop.is_set():
                        raise Cancelled()
                    if not isinstance(answer, str) or not answer.strip():
                        raise ValueError("ไม่ได้รับข้อความตอบกลับที่ใช้ได้")
                    save(attempt / "response.txt", answer)
                    step["reads"] = audit(attempt, staged)
                    answer, files = decode(task, answer)
                    extras = []
                    if sci:
                        from .proposal import generated
                        extras = generated(folder,attempt,state,task,files,prior)
                    step["artifacts"] = publish(folder, attempt, task, files) + extras
                    output = attempt / "output.md"
                    save(output, answer)
                    step.update(status="succeeded", ended=time(), output=str(output.relative_to(folder)))
                    if task.get("review") or (sci and i==2 and flow.get("rubric") and not flow.get("skip_questions")):
                        state["review_index"] = i-1
                        checkpoint(folder,state,"review","รอตรวจงาน · "+label)
                        current = None
                        manifest(folder,flow,state)
                        return
                    checkpoint(folder, state, "running")
                    current = None
                    manifest(folder, flow, state)
                prior.append({"task": task["name"], "id": task["id"], "output": answer,
                              "artifacts": step.get("artifacts", [])})
            if self.stop.is_set():
                raise Cancelled()
            if sci:
                from . import quality
                label = "ตรวจคุณภาพ Final"
                checkpoint(folder,state,"running",label)
                final,summary = quality.run(folder,state,flow,topic,prior,self.stop,checkpoint)
                if self.stop.is_set():
                    raise Cancelled()
                save(folder/"final.md",summary)
                state["final"]=final
                manifest(folder,flow,state,final)
                checkpoint(folder,state,"succeeded")
                return
            final = []
            for entry in prior[-1]["artifacts"]:
                path = "final/" + entry["name"]
                save(folder / path, checked(folder, entry).decode("utf-8"))
                final.append(dict(entry, path=path))
            save(folder / "final.md", prior[-1]["output"])
            if not final:
                save(folder / "final/output.md", prior[-1]["output"])
            state["final"] = final
            manifest(folder, flow, state, final)
            checkpoint(folder, state, "succeeded")
        except Exception as exc:
            status = "cancelled" if isinstance(exc, Cancelled) else "failed"
            if current is not None and current["status"] == "running":
                current.update(status=status, ended=time())
            message = str(exc) if type(exc) is ValueError else type(exc).__name__
            if isinstance(exc,json.JSONDecodeError):
                message = "ข้อมูล JSON ไม่ครบหรือรูปแบบผิด ตรวจ response.txt แล้วลองขั้นนี้ใหม่"
            if status == "cancelled":
                message = "ยกเลิกแล้ว"
            try:
                checkpoint(folder, state, status, f"{label} · {message}")
                if state.get("quality"):
                    manifest(folder,flow,state)
            except OSError:
                self.error = "บันทึกสถานะไม่ได้ ตรวจพื้นที่ดิสก์และสิทธิ์เขียน แล้วเปิดแอปใหม่"
        finally:
            with self.guard:
                self.active = None
                self.lock.release()
