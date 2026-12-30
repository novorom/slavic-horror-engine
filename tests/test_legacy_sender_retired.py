"""The old public senders must have no route to media, credentials or a provider."""
from pathlib import Path
import os,re,subprocess,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
FILES=['youtube-upload.yml', 'buffer-tiktok.yml', 'instagram-folklore-reel.yml']
class PublicOriginFence(unittest.TestCase):
    def test_all_legacy_entrypoints_are_single_permissionless_holds(self):
        for name in FILES:
            text=(ROOT/'.github/workflows'/name).read_text()
            header,block=text.split('\njobs:\n',1)
            self.assertIn('workflow_dispatch:',header)
            self.assertIn('permissions: {}',header)
            if name==FILES[0]:
                self.assertIn("cron: '0 18 * * *'",header)
            else:self.assertIn('workflow_run:',header)
            self.assertEqual(re.findall(r'^  ([\w-]+):$',block,re.M),['held'])
            self.assertNotIn('uses:',block);self.assertNotIn('secrets.',text)
            self.assertNotIn('checkout',block.lower());self.assertNotIn('artifact',block.lower())
            self.assertEqual(block.count('run: |'),1)
            shell=block.split('run: |\n')[-1]
            self.assertEqual(set(line.strip() for line in shell.splitlines() if line.strip()),
                {'printf "%s\\n" "HELD/AWAIT_PRIVATE_DECISION" | tee -a "$GITHUB_STEP_SUMMARY"','exit 78'})
            with tempfile.NamedTemporaryFile() as sm:
                run=subprocess.run(['bash','-eu','-c',shell],env={'GITHUB_STEP_SUMMARY':sm.name},capture_output=True)
                self.assertEqual(run.returncode,78);self.assertIn(b'HELD/AWAIT_PRIVATE_DECISION',run.stdout)
if __name__=='__main__':unittest.main()
