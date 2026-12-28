import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from turnlab.__main__ import make_report
from turnlab.capacity import budget
from turnlab.common import read
from turnlab.report import render
from turnlab.sim import spans_from_agent


class PipelineTest(unittest.TestCase):
    def test_resume_and_replay_use_only_valid_rows(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"r.json"
            rows=[dict(policy=k,ok=ok,tool_span_ms=x) for k,ok,x in [
                ('serial',True,101),('parallel',True,51),('serial',False,666)]]
            p.write_text(json.dumps({'runs':rows}),encoding='utf-8')
            self.assertEqual(spans_from_agent(p,'serial'),[101])
            self.assertEqual(spans_from_agent(p,'parallel'),[51])

    def test_minimal_local_suite_and_no_overwrite(self):
        with TemporaryDirectory() as d:
            report=make_report(d,count=5,seeds=2,repeat=1,lite=True,no_http=True)
            self.assertEqual(read(Path(d)/'results.json'),report)
            self.assertTrue(all(r["status"]=="inconclusive" for r in read(Path(d)/"fault.json")["runs"]))
            page=(Path(d)/"report.html").read_text(encoding="utf-8")
            self.assertNotIn("@@data@@",page)
            self.assertIsNone(report["bench"])
            with self.assertRaises(ValueError):
                make_report(d,lite=True)

    def test_report_script_escapes_text(self):
        payload="</script><p>untrusted</p>"
        self.assertNotIn(payload,render(dict(value=payload)))

    def test_budget(self):
        self.assertEqual(budget()["per_request_gib"],1)
        self.assertEqual(budget(context=17)["slots"],32)
        self.assertEqual([budget(card=x)["max_full_requests"] for x in [12,24,48]],[0,6,30])
        with self.assertRaises(ValueError):
            budget(page=0)

if __name__=='__main__':
    unittest.main()
