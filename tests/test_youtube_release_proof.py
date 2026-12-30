import json, sys, unittest
from unittest.mock import patch
from importlib import import_module
m = import_module('scripts.youtube_release_proof')
V = "wwOfIArZe4g"
LINE = f"generate-and-upload\tUpload to YouTube\t2026-12-17T21:52:59.1853456Z Video uploaded: https://www.youtube.com/watch?v={V}\n"
CHAN = 'https://www.youtube.com/@CuentosTerrorEslavo'
J = dict(id=79, run_id=12, name='generate-and-upload', status='completed', conclusion='success', steps=[dict(name='Upload to YouTube', status='completed', conclusion='success')])
O = dict(type='video', provider_name='YouTube', author_url=CHAN, title='Episode')
class GuardTest(unittest.TestCase):
 def test_full_path(self):
  with patch.object(m,'_gh',side_effect=[json.dumps({'jobs':[J]}),LINE]), patch.object(m,'_oembed',return_value=O) as share:
   self.assertEqual(m.verify_publication('owner/repo',12,CHAN,'mock'),V)
   share.assert_called_once_with('https://www.youtube.com/watch?v='+V)
 def test_malformed_or_ambiguous_evidence(self):
  for log in (LINE+LINE, LINE.replace('Upload to YouTube','Generate video'),LINE.replace('www.youtube.com','another.invalid'), LINE.replace(V,V+'a')):
   if log == LINE+'fake': continue
   with self.subTest(log=log), self.assertRaises(m.PublicationUnconfirmed): m.read_video_id(log)
 def test_missing_skipped_failed_or_wrong_job(self):
  for jobs in ([],[J,J],[{**J,'run_id':13}],[{**J,'conclusion':'failure'}],[{**J,'steps':[{**J['steps'][0],'conclusion':'skipped'}]}]):
   with self.subTest(jobs=jobs), self.assertRaises(m.PublicationUnconfirmed): m.select_upload_job({'jobs':jobs},12)
 def test_wrong_channel_or_unavailable_metadata(self):
  for payload in ({},{**O,'author_url':'https://www.youtube.com/@other'},{**O,'title':''}):
   with self.subTest(payload=payload), self.assertRaises(m.PublicationUnconfirmed): m.validate_oembed(payload,CHAN)
if __name__ == '__main__':
 unittest.main(verbosity=2)
