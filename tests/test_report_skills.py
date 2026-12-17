from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from threading import Event
import time
import unittest

from docx import Document

from workflow_runner import report_skills as rs, report_versions as rv
from workflow_runner import artifacts, engine, proposal, quality, store, library


class ReportTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.runs=self.root/"runs"
        self.runs.mkdir()
        for module,name,value in [(rs,"BASE",self.root/"library"),(engine,"RUNS",self.runs),(store,"RUNS",self.runs)]:
            p=patch.object(module,name,value)
            p.start()
            self.addCleanup(p.stop)
        self.flow=store.read(store.ROOT/"examples/sci-north.json")
        self.flow["pdf"]=False
        self.profile=rs.from_preset()
        self.obj=proposal.example("proposal")

    def test_catalog_snapshots(self):
        self.assertEqual(13,len(self.profile["skills"]))
        rows,_=rs.catalog()
        row=rows["academic"]
        row["prompt"]="กำหนดคำใหม่"
        row["priority"]=90
        rs.persist(row=row)
        self.assertNotIn(row["prompt"],rs.guidance(self.profile,"proposal"))
        saved=rs.from_preset()
        self.assertIn(row["prompt"],rs.guidance(saved,"proposal"))
        self.assertNotIn(row["prompt"],rs.guidance(saved,"analysis"))
        self.assertIn(row["prompt"],rs.guidance(saved,"review"))
        self.assertIn(row["prompt"],rs.guidance(saved,"edit"))
        self.assertEqual(rs.guidance(saved,"research"),"")
        rs.persist(preset="ทดสอบ",profile=rs.snapshot("brief-v1",[row]))
        self.assertEqual(rs.from_preset("ทดสอบ")["template"],"brief-v1")
        rs.persist(row=dict(row,enabled=False))
        self.assertEqual([],rs.from_preset("ทดสอบ")["skills"])
        self.assertIn(row["prompt"],rs.guidance(saved,"proposal"))

    def test_import_never_enables_code(self):
        rows,_=rs.catalog()
        for r in rows.values():
            clone=rs.import_md(rs.export_md(r))
            self.assertFalse(clone["enabled"])
            self.assertNotEqual(r["id"],clone["id"])
            self.assertEqual(r["config"],clone["config"])
            self.assertEqual(r["prompt"],clone["prompt"])
        classic=rs.import_md(b"---\nname: Style\ndescription: Test\n---\nKeep the style")
        self.assertFalse(classic["enabled"])
        self.assertEqual(classic["group"],"writing")
        for invalid in [b"---\nname: unsafe\nrun: a.exe\n---\nX",b"bad",b"x"*33000]:
            with self.assertRaises(ValueError):
                rs.import_md(invalid)
        for change in [dict(effect="../module"),dict(config={"action":"run"}),dict(priority=False)]:
            with self.assertRaises(ValueError):
                rs.check(dict(rows["smart"],**change))

    def test_conflict_and_disabled(self):
        rows,_=rs.catalog()
        for second in [rows["modern"],dict(rows["government"],id="copy"),dict(rows["swot"],enabled=False)]:
            with self.assertRaises(ValueError):
                rs.snapshot("full-v2",[rows["government"],second])
        with self.assertRaises(ValueError):
            rs.snapshot("bad",[])
        with self.assertRaises(ValueError):
            rs.snapshot("brief-v1",[rows["government"]])
        self.assertNotIn("report",self.flow)
        copy=rv.configure(self.flow,self.profile)
        self.assertNotIn("report",self.flow)
        self.assertIn("Financial Consistency",quality.system_prompt(copy,True))
        self.assertIn("Financial Consistency",quality.system_prompt(copy,False))

    def test_layout(self):
        from workflow_runner import full_project,brief
        template=next((store.ROOT/"examples/test").glob("Form_full project*SCI*.docx"),None)
        if not template:
            self.skipTest("template not installed")
        self.obj["sections"]["15"]="15.1 เศรษฐกิจ รายได้\n15.2 สังคม งานชุมชน\n15.3 สิ่งแวดล้อม ของเสีย"
        result=full_project.compose(template.read_bytes(),self.obj,[],[],[],profile=self.profile)
        doc=Document(BytesIO(result))
        p=[p.text for p in doc.paragraphs]
        for i in range(1,4):
            self.assertEqual(sum(s.startswith(f"15.{i}") for s in p),1)
        self.assertIn("งานชุมชน",p)
        self.assertIn("Community Business Model Canvas",doc._element.xml)
        rows,_=rs.catalog()
        profile=rs.snapshot("brief-v1",[rows[k] for k in ("summary","infographic","modern")])
        built=Document(BytesIO(brief.compose(self.obj,[],[],[],True,profile)))
        xml=built._element.xml
        self.assertIn("เป้าหมายปีแรก",xml)
        self.assertIn("สรุปโครงการ",xml)
        self.assertNotIn("Community Business Model Canvas",xml)
        self.assertNotIn("ปัจจัยภายในและภายนอกที่มีผลต่อโครงการ",xml)
        self.assertNotIn("แถบสีแสดงช่วงดำเนินงาน",xml)

    def seed(self):
        parent=self.runs/"original"
        f=self.flow
        f["layout"]="brief-v1"
        f["tasks"][0].update(provider="manus",model="standard")
        store.save(parent/"workflow.json",f)
        store.save(parent/"input.md","Project")
        steps=[]
        for task in f["tasks"]:
            key=task["id"]
            val=quality.dumps(proposal.example(key))
            steps.append(dict(status="succeeded",artifacts=artifacts.publish(parent,parent/key,task,{task["io"]["names"][0]:val})))
        self.obj["sections"]["2"]="Latest approved project"
        current=dict(proposal=self.obj,**proposal.example("diagram"))
        revised=proposal.binary(parent,parent/"edit/revised.json",quality.dumps(current).encode(),"edit")
        word=proposal.binary(parent,parent/"final/Final_Proposal.docx",b"source","assembly")
        stages=quality.start_state()["stages"]
        for stage in stages:stage["status"]="succeeded"
        stages[-3]["artifacts"]=[revised]
        stages[-1]["review"]=dict(docx_sha256=word["sha256"])
        state=dict(status="succeeded",quality={"stages":stages},demo=True,uploads=[],steps=steps,final=[word])
        store.save(parent/"state.json",state)
        return parent

    def test_local_preview_reuses_latest_not_initial_draft(self):
        parent=self.seed()
        profile=rs.snapshot("brief-v1",[])
        with patch.object(proposal.subprocess,"run",side_effect=OSError),patch.object(quality,"call",side_effect=AssertionError):
            base,preview=rv.rerender(parent,profile)
        self.assertEqual(preview["type"],"preview")
        self.assertNotIn("score",preview)
        self.assertEqual((parent/"final/Final_Proposal.docx").read_bytes(),b"source")
        data=artifacts.checked(parent,preview["files"][0])
        doc=Document(BytesIO(data))
        self.assertIn("Latest approved project",doc._element.xml)
        self.assertFalse((base/"images").exists())
        store.save(parent/"edit/revised.json","tampered")
        with self.assertRaises(ValueError):
            rv.read_source(parent,profile)

    def test_scored_copy_no_research(self):
        parent=self.seed()
        orig=(parent/"state.json").read_bytes()
        profile=rs.from_preset("Project Brief")
        with patch.object(engine,"initialize"),patch.object(engine,"Manus",side_effect=AssertionError),patch.object(
              engine.Demo,"generate",autospec=True) as generate:
            from workflow_runner.reader import read_chunk
            def fake(client,task,prompt,folder,stop):
                self.assertIn("_demo_quality",task)
                base=folder/"workspace"
                for entry in store.read(base/"inputs.json"):
                    offset=0
                    while offset is not None:
                        offset=read_chunk(base,entry,offset)["next_offset"]
                return quality.dumps(task["_demo_quality"])
            generate.side_effect=fake
            m=engine.Manager()
            rid=m.start(rebuild=parent.name,profile=profile)
            limit=time.monotonic()+60
            while m.active and time.monotonic()<limit:
                time.sleep(.1)
            state=store.read(self.runs/rid/"state.json")
            self.assertEqual(state["status"],"succeeded",state.get("message"))
            self.assertTrue(all(s["reused"] and not s["attempts"] for s in state["steps"]))
            self.assertEqual(generate.call_count,5)
            self.assertEqual(state["source_run"],parent.name)
            self.assertEqual((parent/"state.json").read_bytes(),orig)
            self.assertEqual(store.read(self.runs/rid/"report-skills.json"),profile)
            self.assertEqual(len(store.read(self.runs/rid/"final/Review.json")["reviews"]),3)
            with self.assertRaises(ValueError):
                m.start(resume=rid,decision="retry",retry_index=0)
