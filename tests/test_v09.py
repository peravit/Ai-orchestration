from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from docx import Document
from workflow_runner import engine, library, quality, report_versions, report_skills, rubric, selection, store
from workflow_runner.thai_wrap import hints


def review(rows,prior=None,edits=None):
    checks={k:dict(status="PASS",evidence="page 1") for k in rows}
    for k,changes in (edits or {}).items():
        checks[k].update(changes)
    return quality.score(dict(checks=checks,summary="test",checklist=[],scores={"fit":999}),rows,prior)


class Criteria(unittest.TestCase):
    def test_weighting(self):
        rows=rubric.default()
        sample=review(rows,edits={"R01":{"status":"FAIL"},"R13":{"status":"PARTIAL"}})
        self.assertEqual((sample["total"],sample["document"]),(93.5,97))
        self.assertEqual(sample["scores"]["budget"],13.5)
        for v in (True,3.5,-1,9):
            invalid=deepcopy(rows)
            invalid["R13"]["ready"]=v
            with self.assertRaises(ValueError):
                rubric.validate(invalid)
        with self.assertRaises(ValueError):
            review(rows,edits={"R12":{"status":"NA"}})
        with self.assertRaises(ValueError):
            review(rows,sample,{"R14":{"status":"FAIL"}})
        with self.assertRaises(ValueError):
            quality.score(dict(summary="test",checklist=[],checks={}),rows)

    def test_regression_and_old_defect(self):
        rows=rubric.default()
        first=review(rows,edits={"R10":{"status":"FAIL"}})
        second=review(rows,first)
        cause=dict(status="PARTIAL",cause="regression",reason="removed section")
        third=review(rows,second,{"R10":cause})
        self.assertEqual(selection.select([first,second,third],rows)["version"],1)
        cause.update(cause="overlooked",reason="already absent")
        third=review(rows,second,{"R22":cause})
        self.assertEqual(selection.select([first,second,third],rows)["version"],2)
        third["rubric_id"]="other"
        with self.assertRaises(ValueError):
            selection.select([first,second,third],rows)

    def test_selected_bytes_follow_earlier_review(self):
        rows=rubric.default()
        first=review(rows,edits={"R13":{"status":"FAIL"}})
        second=review(rows,first)
        third=review(rows,second,{"R13":dict(status="FAIL",cause="regression",reason="budget removed")})
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            qa=quality.start_state()
            for stage in qa["stages"]:
                stage["status"]="succeeded"
                v=stage["version"]
                stage["path"]=f"{v}-{stage['kind']}"
                if stage["kind"]=="edit":
                    stage["actions"]=[]
                elif stage["kind"]=="render":
                    stage["summary"]="ok"
                    stage["artifacts"]=[]
                    for ext in ("docx","pdf"):
                        path=root/stage["path"]/"final"/("Final_Proposal."+ext)
                        entry=quality.proposal.binary(root,path,f"{v}-{ext}".encode(),"assembly")
                        stage["artifacts"].append(entry)
                        [first,second,third][v][ext+"_sha256"]=entry["sha256"]
                else:
                    stage["review"]=dict([first,second,third][v],version=v,pages=1)
            quality.finish(root,qa["stages"],True,rows,qa)
            self.assertEqual(qa["selection"]["version"],1)
            for ext in ("docx","pdf"):
                self.assertEqual((root/"final"/("Final_Proposal."+ext)).read_bytes(),f"1-{ext}".encode())
            qa["stages"][4]["review"]["pdf_sha256"]="changed"
            with self.assertRaises(ValueError):
                quality.finish(root,qa["stages"],True,rows,qa)

    def test_renderer_not_editable(self):
        r=quality.sample("review",0)
        r["checklist"][0]["owner"]="renderer"
        with self.assertRaisesRegex(ValueError,"C01"):
            quality.apply_changes({},r,quality.sample("edit",0,r),{},[])
        phrase="ทดสอบการตัดคำภาษาไทยและข้อมูลที่ต้องคงเดิม"
        self.assertEqual(hints(phrase).replace("\u200b",""),phrase)


class Handoff(unittest.TestCase):
    def test_add_evidence_and_rebuild(self):
        template=next((store.ROOT/"examples/test").glob("Form_full project*SCI*.docx"),None)
        if not template:
            self.skipTest("SCI template unavailable")
        with TemporaryDirectory() as d,patch.object(engine,"RUNS",Path(d)),patch.object(engine,"initialize"), \
                patch.object(engine,"Manus",side_effect=AssertionError("unexpected Manus")), \
                patch.object(rubric,"PATH",Path(d)/"rubric-settings.json"):
            root=Path(d)
            flow=store.read(store.ROOT/"examples/sci-north.json")
            flow["pdf"]=False
            flow["tasks"][0].update(provider="manus",model="standard")
            profile=report_skills.from_preset()
            flow=report_versions.configure(flow,profile)
            uploads=[]
            for slot in flow["slots"]:
                role=slot["key"]
                targets=[t["id"] for t in flow["tasks"] if role in t["roles"]]
                data=template.read_bytes() if role=="proposal_template" else b"sample"
                uploads.append(dict(name=role+"."+slot["ext"],data=data,targets=targets,
                                    role=role,text="example",notes=[],summary="test"))
            m=engine.Manager()
            def run(**kwargs):
                rid=m.start(**kwargs)
                limit=time.monotonic()+90
                while m.active and time.monotonic()<limit:
                    time.sleep(.05)
                self.assertFalse(m.active)
                return root/rid,store.read(root/rid/"state.json")
            folder,pause=run(flow=flow,topic="demo",uploads=uploads)
            self.assertEqual(pause["status"],"review",pause.get("message"))
            self.assertEqual(pause["review_index"],1)
            data=BytesIO()
            doc=Document()
            doc.add_paragraph("sample evidence")
            doc.save(data)
            changed=rubric.default()
            changed["R01"]["a"]="later"
            store.save(rubric.PATH,changed)
            folder,done=run(resume=folder.name,decision="approve",answers="เจ้าของยืนยัน",attachments=[
                dict(name="notes.docx",data=data.getvalue())])
            self.assertEqual(done["status"],"succeeded",done.get("message"))
            self.assertEqual(done["quality"]["rubric_id"],rubric.token(rubric.default()))
            self.assertEqual(done["quality"]["selection"]["version"],2)
            self.assertEqual(len(done["supplements"]),2)
            ids={doc["extract"]["id"] for doc in done["supplements"]}
            for i,step in enumerate(done["steps"]):
                self.assertEqual(ids.intersection({e["id"] for e in step["inputs"]}),ids if i>=2 else set())
            for stage in done["quality"]["stages"]:
                if stage["kind"]!="render":
                    names={e["id"] for e in stage["inputs"]}
                    self.assertTrue(ids<=names)
                    if stage["kind"]=="review" and stage["version"]:
                        self.assertTrue({"previous-content.txt","previous-checks.json"}<=names)
            before=(folder/"state.json").read_bytes()
            second,rebuilt=run(rebuild=folder.name,profile=profile,answers="ตัวเลขเพิ่มเติม")
            self.assertEqual(rebuilt["status"],"succeeded",rebuilt.get("message"))
            self.assertEqual(rebuilt["quality"]["rubric_id"],rubric.token(changed))
            self.assertEqual([s["attempts"] for s in rebuilt["steps"]],[0,0,1,1])
            self.assertEqual(before,(folder/"state.json").read_bytes())
            self.assertEqual(len(rebuilt["supplements"]),3)
            report_versions.read_source(second,profile)
