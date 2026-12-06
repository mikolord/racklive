import importlib.util
import pathlib
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('winagent',pathlib.Path(__file__).with_name('main.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.h=m.Hub(self.tmp.name)

    def test_single_use_and_no_plaintext_token(self):
        code=self.h.invite('PC');a=self.h.enroll(code,'HOST')
        with self.assertRaises(ValueError):self.h.enroll(code,'OTHER')
        self.assertNotIn(a['token'],pathlib.Path(self.h.path).read_text())
        self.assertNotIn('tokenHash',self.h.public()['agents'][0])

    def test_wrong_token_and_revocation(self):
        a=self.h.enroll(self.h.invite('PC'),'HOST')
        with self.assertRaises(PermissionError):self.h.poll(a['id'],'wrong')
        self.h.revoke(a['id'])
        with self.assertRaises(PermissionError):self.h.poll(a['id'],a['token'])

    def test_delivery_is_not_replayed_and_results_are_scoped(self):
        a=self.h.enroll(self.h.invite('A'),'A');b=self.h.enroll(self.h.invite('B'),'B')
        self.h.poll(a['id'],a['token']);j=self.h.submit(a['id'],'whoami')
        self.assertIsNone(self.h.poll(b['id'],b['token'])['job'])
        self.assertEqual(self.h.poll(a['id'],a['token'])['job']['id'],j['id'])
        self.assertIsNone(self.h.poll(a['id'],a['token'])['job'])
        self.h.poll(b['id'],b['token'],{'id':j['id'],'output':'forged'})
        self.assertEqual(self.h.public()['agents'][0]['jobs'][0]['state'],'running')
        self.h.poll(a['id'],a['token'],{'id':j['id'],'output':'x'*70000,'exitCode':0})
        job=self.h.public()['agents'][0]['jobs'][0]
        self.assertEqual(job['state'],'done');self.assertEqual(len(job['output']),65536)

    def test_offline_and_parallel_jobs_refused(self):
        a=self.h.enroll(self.h.invite('A'),'A')
        with self.assertRaises(ValueError):self.h.submit(a['id'],'whoami')
        self.h.poll(a['id'],a['token']);self.h.submit(a['id'],'whoami')
        with self.assertRaises(ValueError):self.h.submit(a['id'],'whoami')

    def test_expired_invite(self):
        code=self.h.invite('A');self.h.data['invites'][m.digest(code)]['until']=0
        with self.assertRaises(ValueError):self.h.enroll(code,'A')

    def test_installer_pinning_and_admin_task(self):
        s=m.installer('https://192.168.1.69:9997','TESTCODE','A'*64)
        self.assertIn('A'*64,s);self.assertNotIn('__BASE__',s)
        self.assertIn('-User SYSTEM -RunLevel Highest',s)
        self.assertIn('icacls.exe',s)
        self.assertIn("if (-not ('RackLiveTls' -as [type]))", s)


if __name__=='__main__':unittest.main()
