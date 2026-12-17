import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from workflow_runner import artifacts as art, engine, store
from workflow_runner.reader import read_chunk


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        runs = self.folder / "runs"
        for module, name, value in [(engine, "RUNS", runs), (store, "RUNS", runs),
                                    (store, "FLOWS", self.folder / "workflows")]:
            p = patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.flow = store.read(store.ROOT / "examples/gpt-files.json")
        self.first, self.second = self.flow["tasks"]

    def test_names(self):
        for name in ("../out.csv", "data.csv:foo", "nul.csv", "C:/tmp.csv", "x.json", "x.exe"):
            self.first["io"]["names"] = [name]
            with self.assertRaises(ValueError):
                store.validate(self.flow)

    def test_invalid(self):
        for name, data in [("a.csv", "a,b\n1"), ("a.md", " "), ("a.html", "<p>"),
                           ("a.json", "NaN"), ("a.json", '{"a":2,"a":3}')]:
            with self.assertRaises(ValueError):
                art.verify(name, data)

    def test_multiple(self):
        self.first["io"].update(format="multiple", names=["one.md", "two.html"])
        store.validate(self.flow)
        files = {"one.md": "สวัสดี", "two.html": "<html><body>ok</body></html>"}
        def answer(payload):
            return art.decode(self.first, json.dumps(dict(summary="sum", files=payload)))
        self.assertEqual(answer(files)[1], files)
        with self.assertRaises(ValueError):
            answer({"one.md": "ok"})
        self.first["io"]["required"] = False
        self.assertEqual(answer({})[1], {})
        with self.assertRaises(ValueError):
            answer({"evil.md": "x"})

    def test_selection_and_hash(self):
        files = {"one.md": "ความลับ", "two.md": "ก"*7000}
        self.first["io"].update(format="multiple", names=list(files))
        self.second["io"].update(mode="selected", files=["sales/two.md"])
        store.validate(self.flow)
        entries = art.publish(self.folder, self.folder/"s1", self.first, files)
        target = self.folder / "s2"
        inline, staged, _ = art.prepare(self.folder, target, self.second, [
            dict(task="first", id="sales", output="no", artifacts=entries)])
        self.assertFalse(inline)
        self.assertEqual([e["id"] for e in staged], ["sales/two.md"])
        base = target / "workspace"
        self.assertFalse((base / "input/sales/one.md").exists())
        offset = read_chunk(base, staged[0])["next_offset"]
        with self.assertRaises(ValueError):
            art.audit(target, staged)
        read_chunk(base, staged[0], offset)
        self.assertEqual(len(art.audit(target, staged)), 2)
        path = self.folder / entries[0]["path"]
        store.save(path, "changed")
        with self.assertRaises(ValueError):
            art.checked(self.folder, entries[0])
        path.unlink()
        with self.assertRaises(ValueError):
            art.checked(self.folder, entries[0])

    def test_failure_resume(self):
        m = engine.Manager()
        def wait():
            deadline = time.monotonic()+5
            while m.active and time.monotonic()<deadline:
                time.sleep(.02)
            self.assertFalse(m.active)
            return store.read(folder/"state.json")
        calls = []
        def fake(self, task, prompt, folder, stop):
            calls.append(task["id"])
            if task["id"]=="sales":
                return "id,amount\nB94,235"
            assert "B94" not in prompt
            workspace = folder / "workspace"
            data = read_chunk(workspace, store.read(workspace/"inputs.json")[0])
            assert "B94" in data["content"]
            return "broken" if len(calls)==2 else '{"total":235}'
        with patch.object(engine.Demo, "generate", fake):
            rid = m.start(self.flow, "ตัวอย่าง")
            folder = engine.RUNS / rid
            self.assertEqual(wait()["status"], "failed")
            self.assertEqual(len(store.read(folder/"manifest.json")["tasks"]), 1)
            m.start(resume=rid)
            self.assertEqual(wait()["status"], "succeeded")
            self.assertEqual(calls, ["sales", "summary", "summary"])
            self.assertEqual(store.read(folder/"final/summary.json"), {"total":235})

    def test_v1_and_hybrid(self):
        old = store.validate(store.read(store.ROOT/"examples/gpt-only.json"))
        files = {"a.md":"short", "b.md":"b"*12001, "c.csv":"x,y\n1,2"}
        entries = art.publish(self.folder, self.folder/"a", old["tasks"][0], files)
        inline, staged, _ = art.prepare(self.folder, self.folder/"b", old["tasks"][1],
            [dict(task="first", id="ideas", artifacts=entries)])
        self.assertEqual(inline[0]["output"], "short")
        self.assertEqual(len(staged), 2)
