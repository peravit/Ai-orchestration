import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from workflow_runner import quality as q, proposal, store, artifacts


class QualityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.flow=store.read(store.ROOT/"examples/sci-north.json")
        self.flow["pdf"]=False
        self.prior=[dict(output=q.dumps(proposal.example(t["id"]))) for t in self.flow["tasks"]]
        self.current=dict(proposal=proposal.example("proposal"),**proposal.example("diagram"))

    def test_score_and_edit_validation(self):
        review=q.sample("review",0)
        review["total"]=100
        self.assertEqual(q.score(review)["total"],70)
        for invalid in (21,True,"20",-1,18.5):
            bad=deepcopy(review)
            bad["scores"]["fit"]=invalid
            with self.assertRaises(ValueError):
                q.score(bad)
        edit=q.sample("edit",0,review)
        for bad in (dict(actions=[]),dict(actions=edit["actions"]*2)):
            with self.assertRaises(ValueError):
                q.apply_changes(self.current,review,bad,self.flow,[])
        for path in ("../outside","/proposal/unknown","/proposal/sections/19","/diagrams/-1/label"):
            bad=deepcopy(edit)
            bad["actions"][0]["changes"][0]["path"]=path
            with self.assertRaises(ValueError):
                q.apply_changes(self.current,review,bad,self.flow,[])
        review["checklist"][0]["owner"]="human"
        with self.assertRaises(ValueError):
            q.apply_changes(self.current,review,edit,self.flow,[])
        action=edit["actions"][0]
        action.update(status="needs_input",changes=[])
        new,notes=q.apply_changes(self.current,review,edit,self.flow,[])
        self.assertEqual(self.current,new)
        self.assertEqual(notes[0]["status"],"needs_input")

    def test_kpi_contract(self):
        table=self.current["proposal"]["tables"]["kpi"]
        proposal.validate_result("proposal",self.current["proposal"],False)
        review=q.sample("review",0)
        edit=q.sample("edit",0,review)
        change=edit["actions"][0]["changes"][0]
        change["path"]="/proposal/tables/kpi"
        for rows in (table[:-1],table+[[1,2,3]]*2,table+[[1,2]],table+[[{},2,3]]):
            change["value"]=rows
            with self.assertRaisesRegex(ValueError,"kpi"):
                q.apply_changes(self.current,review,edit,self.flow,[])
        change["value"]=table+[["ฐานเรียนรู้ 1 แห่ง",2,3]]
        revised,_=q.apply_changes(self.current,review,edit,self.flow,[])
        self.assertEqual(len(revised["proposal"]["tables"]["kpi"]),7)
        change["value"]=table
        with self.assertRaisesRegex(ValueError,"ห้ามลบ"):
            q.apply_changes(revised,review,edit,self.flow,[])

    def edit_run(self,answers):
        from workflow_runner.reader import read_chunk
        review=q.sample("review",0)
        stage=q.start_state()["stages"][2]
        state={"demo":True,"uploads":[]}
        def generate(task,prompt,path,stop):
            workspace=path/"workspace"
            for entry in store.read(workspace/"inputs.json"):
                offset=0
                while offset is not None:
                    offset=read_chunk(workspace,entry,offset)["next_offset"]
            response=next(answers)
            if isinstance(response,Exception):
                raise response
            return response
        def run(n,topic="test"):
            stage["attempts"]=n
            with patch.object(q.Demo,"generate",side_effect=generate):
                return q.revise(self.root,stage,[dict(review=review)],self.root/str(n),
                                self.flow,state,topic,self.prior,self.current,Event())
        return run,stage

    def test_resume_edit_checks_content_and_reuses(self):
        answer=q.dumps(q.sample("edit",0,q.sample("review",0)))
        run,stage=self.edit_run(iter([answer,answer]))
        first=run(1)
        # Fail any unexpected extra request by exhausting the response iterator.
        self.assertEqual(first,run(2))
        self.assertEqual(stage["reused_from"],"1")
        self.assertEqual(store.read(self.root/"2/reuse.json")["sha256"],q.digest(answer.encode()))
        self.assertEqual(first,run(3,"new topic"))
        self.assertNotIn("reused_from",stage)
        store.save(self.root/"3/response.txt",answer+" ")
        with self.assertRaisesRegex(ValueError,"ถูกเปลี่ยน"):
            run(4,"new topic")

    def test_schema_repair_is_bounded(self):
        edit=q.sample("edit",0,q.sample("review",0))
        invalid=deepcopy(edit)
        invalid["actions"][0]["changes"]=[dict(path="/proposal/tables/kpi",value=[[1,2,3]]*8)]
        bad=q.dumps(invalid)
        run,stage=self.edit_run(iter([bad,q.dumps(edit),"invalid json",bad,ValueError("offline")]))
        revised=run(1)
        self.assertNotEqual(self.current,revised)
        self.assertIn("kpi",stage["repair"]["reason"])
        self.assertEqual((self.root/"1/repair/workspace/input/invalid-edit.txt").read_text(encoding="utf8"),bad)
        with self.assertRaisesRegex(q.InvalidEdit,"kpi"):
            run(2,"next")
        self.assertFalse((self.root/"2/repair/repair").exists())
        with self.assertRaisesRegex(ValueError,"offline"):
            run(3,"third")
        self.assertFalse((self.root/"3/repair").exists())

    def test_swot_repair_includes_shape_and_row(self):
        review=q.sample("review",1)
        edit=q.sample("edit",1,review)
        edit["actions"][0]["changes"]=[dict(path="/proposal/swot/3",value=["หนึ่ง","สอง","สาม"])]
        with self.assertRaisesRegex(ValueError,"swot แถวที่ 4 ต้องมีข้อความ 2 ช่อง ได้ 3 ช่อง"):
            q.apply_changes(self.current,review,edit,self.flow,[])
        self.assertIn("หมวดละ 2 ข้อความ",q.system_prompt(self.flow,False))

    def test_reader_image(self):
        base=self.root/"workspace"
        raw=proposal.draw(self.current["diagrams"][0],True)[1]
        entry=dict(id="page.png",sha256=hashlib.sha256(raw).hexdigest(),mime="image/png")
        store.save(base/"inputs.json",[entry])
        store.save(base/"input/page.png",raw)
        req=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name="read_artifact",arguments=dict(id="page.png")))
        result=subprocess.run([sys.executable,"-I",str(store.ROOT/"workflow_runner/reader.py"),str(base)],
                              input=json.dumps(req).encode()+b"\n",capture_output=True,check=True,timeout=10)
        block=json.loads(result.stdout)["result"]["content"][0]
        self.assertEqual(block["type"],"image")
        self.assertEqual(base64.b64decode(block["data"]),raw)
        self.assertEqual(artifacts.audit(self.root,[entry])[0]["end"],len(raw))

    def test_mandatory_rounds_and_resume(self):
        # Historical brief-v1 snapshots did not need a Word template to render.
        self.flow["layout"]="brief-v1"
        state=dict(demo=True,uploads=[],steps=[])
        calls=[]
        def fake(folder,attempt,stage,flow,state,topic,files,stop,review):
            calls.append((stage["kind"],stage["version"]))
            if len(calls)==4:
                raise ValueError("interrupted")
            if stage["kind"]=="review":
                self.assertIn("Final_Proposal.docx.txt",files)
                sample=q.sample("review",stage["version"])
                if not stage["version"]:
                    sample["checklist"]=[]
                    sample["scores"]={k:v[1] for k,v in q.RUBRIC.items()}
                return sample
            return q.sample("edit",stage["version"],review)
        def run():
            return q.run(self.root,state,self.flow,"ทดสอบ",self.prior,Event(),lambda *args: None)
        with patch.object(q,"call",side_effect=fake):
            with self.assertRaisesRegex(ValueError,"interrupted"):
                run()
            self.assertFalse((self.root/"final").exists())
            self.assertEqual(state["quality"]["stages"][1]["review"]["total"],100)
            result,_=run()
        self.assertEqual(calls,[("review",0),("edit",0),("review",1),("edit",1),("edit",1),("review",2)])
        report=store.read(self.root/"final/Review.json")
        self.assertEqual((len(report["reviews"]),len(report["edits"])),(3,2))
        final=next(e for e in result if e["name"]=="Final_Proposal.docx")
        self.assertEqual(report["reviews"][-1]["docx_sha256"],final["sha256"])
        self.assertTrue(all(t["status"]=="succeeded" for t in state["quality"]["stages"]))
        stage=state["quality"]["stages"][0]
        store.save(self.root/stage["artifacts"][0]["path"],b"changed")
        with self.assertRaises(ValueError):
            run()

    def test_full_project_rounds(self):
        from docx import Document
        from io import BytesIO
        template=next((store.ROOT/"examples/test").glob("Form_full project*SCI*.docx"),None)
        if not template:
            self.skipTest("The user-supplied SCI template is not installed")
        self.assertEqual(self.flow["layout"],"full-v2")
        self.current["proposal"]["tables"]["kpi"].append(["ฐานเรียนรู้ 1 แห่ง","ต้นแบบ 2 รายการ","ถ่ายทอด 3 ครั้ง"])
        self.prior[2]["output"]=q.dumps(self.current["proposal"])
        data=template.read_bytes()
        entry=proposal.binary(self.root,self.root/"input"/template.name,data,"source")
        extract=proposal.binary(self.root,self.root/"input/template.txt",b"Template text","source")
        state=dict(demo=True,uploads=[dict(role="proposal_template",original=entry,extract=extract)],steps=[])
        result,_=q.run(self.root,state,self.flow,"ตรวจแบบเต็ม",self.prior,Event(),lambda *args: None)
        report=store.read(self.root/"final/Review.json")
        doc_entry=next(e for e in result if e["name"]=="Final_Proposal.docx")
        self.assertEqual(report["reviews"][-1]["docx_sha256"],doc_entry["sha256"])
        for stage in state["quality"]["stages"][::3]:
            self.assertEqual(stage["kind"],"render")
            doc=Document(BytesIO(q.read_output(self.root,stage,"Final_Proposal.docx")))
            paragraphs=[p.text for p in doc.paragraphs]
            for n in range(1,19):
                self.assertTrue(any(p.startswith(f"{n}. ") for p in paragraphs))
            self.assertIn("แบบสำรวจข้อมูลความต้องการของชุมชน/หมู่บ้าน",paragraphs)
            self.assertIn("แบบฟอร์มการนำผลงานวิจัยและพัฒนาไปใช้ประโยชน์",paragraphs)
            self.assertTrue(any(len(t.rows)>=51 for t in doc.tables))
            table=next(t for t in doc.tables if t.cell(0,0).text=="ผลผลิตและผลลัพธ์")
            self.assertEqual(len(table.rows),8)
            self.assertIn("นำไปใช้ในชุมชน",table.cell(2,0).text)
            self.assertIn("อื่น ๆ",table.cell(7,0).text)
            self.assertEqual(table.cell(7,3).text,"ถ่ายทอด 3 ครั้ง")
            self.assertEqual(len(doc.sections),2)
            self.assertIn("Community Business Model Canvas",doc._element.xml)
