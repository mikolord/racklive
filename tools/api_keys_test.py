"""API key storage, restart and revocation regression checks."""
import os, tempfile, unittest
from rackd.auth import ApiKeys


class ApiKeysTest(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as path:
            keys = ApiKeys(path)
            token = keys.create('Test agent')
            ident = keys.list()[0]['id']
            with open(os.path.join(path, 'api_keys.json'), encoding='utf-8') as f:
                self.assertNotIn(token, f.read())
            restarted = ApiKeys(path)
            self.assertTrue(restarted.valid(token))
            self.assertFalse(restarted.valid(token + 'x'))
            self.assertTrue(restarted.revoke(ident))
            self.assertFalse(ApiKeys(path).valid(token))

    def test_bad_names(self):
        with tempfile.TemporaryDirectory() as path:
            keys = ApiKeys(path)
            for name in ('', ' ', 'x' * 81):
                with self.assertRaises(ValueError):
                    keys.create(name)
            self.assertEqual(keys.list(), [])


if __name__ == '__main__':
    unittest.main()
