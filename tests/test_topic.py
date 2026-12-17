import tempfile
import unittest
from pathlib import Path

from workflow_runner import artifacts, quality, store, uploads


class ProjectInputTests(unittest.TestCase):
    def setUp(self):
        self.flow = store.read(store.ROOT/"examples/sci-north.json")
        self.doc = dict(name="โจทย์.PDF", data=b"original", text="edited project",
                        summary="1 หน้า", notes=[])

    def test_title(self):
        self.assertEqual(uploads.project_title("brief.pdf", "[หน้า 1]\n3. ชื่อโครงการ โครงการตัวอย่าง  "), "โครงการตัวอย่าง")
        self.assertEqual(uploads.project_title("abc.docx", '[ตาราง 1 แถว 1]\n["ชื่อโครงการ", "Test"]'), "Test")
        self.assertEqual(uploads.project_title("ทดลอง.docx", "ข้อมูลอื่น"), "ทดลอง")

    def test_validation(self):
        uploads.validate_topic(self.flow, "test", self.doc, [])
        uploads.validate_topic(self.flow, "test", dict(self.doc, name="test.docx"), [])
        for change in [dict(name="bad.xlsx"), dict(name="../bad.pdf"), dict(data=b""), dict(text="  ")]:
            with self.assertRaises(ValueError):
                uploads.validate_topic(self.flow, "test", dict(self.doc, **change), [])
        with self.assertRaises(ValueError):
            uploads.validate_topic(self.flow, "", self.doc, [])

    def test_research_isolation_and_approved_content(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            doc = uploads.snapshot_topic(folder, self.doc)
            self.assertEqual(artifacts.checked(folder, doc["original"]), b"original")
            for task in self.flow["tasks"]:
                attempt = folder / task["id"]
                # Isolate topic routing from the normal prior-result dependencies.
                task = dict(task, io=dict(task["io"], mode="auto", source="none"))
                _, staged, _ = artifacts.prepare(folder, attempt, task, [], [doc])
                prompt = store.prompt_for(self.flow, task, "public title", [], staged)
                self.assertIn("public title", prompt)
                self.assertNotIn("edited project", prompt)
                if task["id"] == "research":
                    self.assertFalse(staged)
                    self.assertNotIn(uploads.TOPIC_ID, prompt)
                else:
                    self.assertIn(uploads.TOPIC_ID, prompt)
                    path = attempt / "workspace/input" / uploads.TOPIC_ID
                    self.assertEqual(path.read_bytes(), b"edited project")
            prior = [dict(output="{}")] * 2
            evidence = quality.evidence(folder, dict(topic_file=doc), prior, {})
            self.assertEqual(evidence[uploads.TOPIC_ID], b"edited project")
            store.save(folder/doc["extract"]["path"], "modified")
            with self.assertRaises(ValueError):
                quality.evidence(folder, dict(topic_file=doc), prior, {})
