from datetime import datetime,timezone
from core.providers.cf_daily_lane import DailyLane
from core.providers.cloudflare_hero import CloudflareHero
from unittest.mock import Mock,patch

def test_missing_context_never_constructs_cloud_transport():
    env={'FOLKLORE_CF_HERO':'1','FOLKLORE_CF_ACCOUNT_ID':'a'*32,'FOLKLORE_CF_CONFIRMED_FREE_ACCOUNT':'a'*32,
         'FOLKLORE_CF_FREE_CHECKED_UTC':datetime.now(timezone.utc).date().isoformat(),'FOLKLORE_CF_TOKEN':'fake'}
    assert CloudflareHero.from_env(env,Mock(),(20,36),Mock()) is None
def test_same_daily_folklore_lane_first_process_only(tmp_path):
    e={'CF_PAIRED_BUDGET_PROTOCOL':'utc-lanes-v1','GITHUB_EVENT_NAME':'schedule','GITHUB_RUN_ATTEMPT':'1','GITHUB_JOB':'generate-and-upload',
       'GITHUB_REPOSITORY':'novorom/slavic-horror-engine','GITHUB_REF':'refs/heads/master',
       'GITHUB_WORKFLOW_REF':'novorom/slavic-horror-engine/.github/workflows/youtube-upload.yml@refs/heads/master','RUNNER_TEMP':str(tmp_path),
       'CF_BUDGET_ANCHOR_UTC':'2026-12-24','FOLKLORE_CF_RUN_ON_ANCHOR':'150','GITHUB_RUN_NUMBER':'151'}
    clock=lambda:datetime(2026,12,25,18,0,tzinfo=timezone.utc)
    assert DailyLane(e,'folklore',clock).claim('opening');assert not DailyLane(e,'folklore',clock).claim('opening')
    assert DailyLane(e,'folklore',clock).claim('ending');assert not DailyLane(e,'folklore',clock).claim('turn')
    assert not DailyLane(e|{'GITHUB_RUN_NUMBER':'152'},'folklore',clock).claim('opening')
