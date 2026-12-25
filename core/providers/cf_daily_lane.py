"""Offline UTC quota partition for TWO pinned GitHub scheduled workflows. No API/token/state service."""
from datetime import date, datetime, timezone
from pathlib import Path
import os

class DailyLane:
    JOBS = {
        "classic": ("novorom/classic","main","daily-classic.yml",("opening","turn")),
        "folklore": ("novorom/slavic-horror-engine","master","youtube-upload.yml",("opening","ending")),
    }

    def __init__(self,env,project,clock=None):
        self.env=dict(env);self.project=project
        self.clock=clock or (lambda:datetime.now(timezone.utc))

    def eligible(self):
        e=self.env;now=self.clock();day=now.date()
        if now.tzinfo is None or now.utcoffset()!=timezone.utc.utcoffset(now):return False
        # Avoid ambiguous provider-day assignment across midnight, including a 65s request timeout.
        if (now.hour==23 and now.minute>=57) or (now.hour==0 and now.minute<3):return False
        repo,branch,workflow,_=self.JOBS[self.project]
        if (e.get("CF_PAIRED_BUDGET_PROTOCOL")!="utc-lanes-v1" or e.get("GITHUB_EVENT_NAME")!="schedule"
                or e.get("GITHUB_RUN_ATTEMPT")!="1" or e.get("GITHUB_JOB")!="generate-and-upload"
                or e.get("GITHUB_REPOSITORY")!=repo or e.get("GITHUB_REF")!="refs/heads/"+branch
                or e.get("GITHUB_WORKFLOW_REF")!=f"{repo}/.github/workflows/{workflow}@refs/heads/{branch}"):
            return False
        try:
            age=(day-date.fromisoformat(e["CF_BUDGET_ANCHOR_UTC"])).days
            anchor=int(e[self.project.upper()+"_CF_RUN_ON_ANCHOR"])
            n=int(e["GITHUB_RUN_NUMBER"])
            return 0<=age<7 and anchor>0 and n==anchor+age and Path(e["RUNNER_TEMP"]).is_absolute()
        except (KeyError,ValueError,TypeError):return False

    def claim(self,slot):
        if slot not in self.JOBS[self.project][3] or not self.eligible():return False
        now=self.clock()
        try:
            marker=Path(self.env["RUNNER_TEMP"])/f"cf-hero-{self.project}-{now.date().isoformat()}-{slot}.used"
            # Shared by all processes of this job. Never delete or refund an attempted slot.
            fd=os.open(str(marker),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd);return True
        except (OSError,ValueError):return False
