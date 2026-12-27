"""Offline contract for the single legacy-source exception. No media, API, GitHub or provider."""
from datetime import date, timedelta
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/youtube-upload.yml"
SPECIAL = "0 18 27 12 *"
EXPECTED_IF = "github.event_name == 'schedule' && github.event.schedule == '0 18 27 12 *'"

def field_match(spec, value):
    for term in spec.split(","):
        if term=="*":
            return True
        parts=term.split("-")
        if int(parts[0])<=value<=int(parts[-1]):
            return True
    return False

class OneScheduledEdition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=WORKFLOW.read_text()
        cls.crons=re.findall(r"^    - cron: '([^']+)'$",cls.source,re.M)
        body=cls.source.split("    steps:\n",1)[1]
        cls.first=body.split("\n      - name: Checkout code",1)[0]
        cls.script=textwrap.dedent(cls.first.split("        run: |\n",1)[1])
    def test_every_valid_date_has_one_18z_source(self):
        self.assertEqual(len(self.crons),3)
        day=date(2025,1,1)
        while day<date(2030,1,1):  # includes a leap year and later Dec 27 editions
            seen=[]
            for expr in self.crons:
                minute,hour,dom,mon,dow=expr.split()
                self.assertEqual((minute,hour,dow),("0","18","*"))
                if field_match(dom,day.day) and field_match(mon,day.month):seen.append(expr)
            self.assertEqual(len(seen),1,day)
            self.assertEqual(seen[0]==SPECIAL,(day.month,day.day)==(12,27),day)
            day+=timedelta(days=1)
    def test_only_scheduled_dec27_runs_can_enter_before_checkout(self):
        self.assertTrue(self.first.startswith("      - name: Hold only the 2026-12-27 legacy edition\n"))
        self.assertIn("        if: "+EXPECTED_IF+"\n",self.first)
        self.assertNotIn("continue-on-error",self.first)
        self.assertNotIn("uses:",self.first)
        self.assertNotIn("secrets.",self.first)
        self.assertNotIn("env:",self.first)
        self.assertIn("  workflow_dispatch:",self.source)
        for event,expr in [("workflow_dispatch",None),("push",None),("schedule","0 18 1-26,28-31 12 *"),("schedule","0 18 * 1-11 *")]:
            self.assertFalse(event=="schedule" and expr==SPECIAL)
    def test_real_guard_shell_with_fixed_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);datebin=d/"date";summary=d/"summary"
            datebin.write_text("#!/bin/sh\n[ \"$1\" = -u ] && [ \"$2\" = +%Y%m%d%H%M ] || exit 77\nprintf '%s\\n' \"$CHECK_UTC\"\n")
            datebin.chmod(0o755)
            for now,code in [("202512271805",0),("202612271759",0),("202612271800",78),
                             ("202612272325",78),("202612280255",78),("202701010900",78),
                             ("202712271800",0),("202712280245",0),("202812271803",0)]:
                summary.write_text("")
                q=subprocess.run(["bash","-eu","-c",self.script],capture_output=True,
                       env={"PATH":str(d)+":"+os.defpath,"CHECK_UTC":now,"GITHUB_STEP_SUMMARY":str(summary)})
                self.assertEqual(q.returncode,code,(now,q.stderr.decode()))
                self.assertEqual("HELD:" in summary.read_text(),code==78)
if __name__=="__main__":
    unittest.main()
