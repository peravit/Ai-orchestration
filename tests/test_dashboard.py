import unittest

from workflow_runner import dashboard as ui


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.rec = dict(demo=True, created=100, updated=120, status="running",
                        steps=[dict(status="succeeded", started=101, ended=104)])
        self.snap = dict(assembly="sci", tasks=[dict(name="<test>")])

    def test_legacy(self):
        result = ui.overview(self.rec, self.snap)
        self.assertIn("ไม่มีผลตรวจคะแนน", result)
        self.assertNotIn("รอตรวจ", result)
        self.assertIn("&lt;test&gt;", result)
        self.assertIn("3 วิ", result)

    def test_incomplete(self):
        self.rec["quality"] = dict(stages=[
            dict(kind="review", version=0, status="succeeded",
                 review=dict(version=0, total=0, checklist=[])),
            dict(kind="edit", status="running"),
            dict(kind="review", version=1, status="pending"),
            dict(kind="review", version=2, status="pending")])
        result = ui.overview(self.rec, self.snap)
        self.assertIn("เสร็จ 2 จาก 5 ขั้น", result)
        self.assertIn("<b>0</b>", result)
        self.assertEqual(2, result.count("รอตรวจ"))
        self.assertIn("คะแนนจำลอง", result)

    def test_real_decline_and_tie(self):
        self.rec.update(demo=False,quality=dict(stages=[
            dict(kind="review", version=i, status="succeeded",
                 review=dict(version=i, total=score, checklist=[]))
            for i,score in enumerate((88, 88, 72))]))
        result = ui.overview(self.rec, self.snap)
        self.assertIn("คะแนนจาก Claude", result)
        self.assertNotIn("จำลอง", result)
        self.assertIn("เท่าเดิม", result)
        self.assertIn("-16", result)
