"""Consent protocol and input isolation tests. No real dialogs, network, or screen."""
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'agent')]
from rlagent import consent, core, platforms


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class FakeDialog:
    def __init__(self):
        self.status = None

    def poll(self):
        return self.status

    def kill(self):
        self.status = -9

    def wait(self, timeout=None):
        return self.status


class FakeConn:
    def __init__(self):
        self.messages = []
        self.frames = []

    def send_text(self, text):
        self.messages.append(json.loads(text))

    def send(self, frame):
        self.frames.append(frame)


class FakeSource:
    def __init__(self):
        self.dead = False

    def start(self):
        pass

    def events(self):
        while not self.dead:
            yield ('image', b'fake JPEG')
            time.sleep(.005)

    def stop(self):
        self.dead = True


class TestPlatform(platforms.Mock):
    name = 'windows'
    unavailable = False

    def locked(self):
        return self.unavailable


class ConsentTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.dialogs = []
        self.native_consent = consent.Consent
        self.plat = TestPlatform()
        self.agent = core.Agent({}, self.plat, encoders=['mjpeg'], source_factory=lambda *a: FakeSource(), log=lambda _: None)
        self.conn = FakeConn()
        self.agent.conn = self.conn
        self.patcher = patch.object(consent, 'Consent', side_effect=self.make_consent)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.agent._end_session)

    def make_dialog(self, platform, phase, access, ttl):
        dialog = FakeDialog()
        self.dialogs.append((phase, dialog))
        return dialog

    def make_consent(self, platform, options):
        return self.native_consent(platform, options, start_dialog=self.make_dialog, clock=self.clock)

    def open(self, access='view', ttl=120):
        self.agent.handle({'t': 'open', 'sid': 'test', 'codecs': ['jpeg'], 'mcp': {'access': access, 'ttl': ttl}})

    def allow(self):
        self.dialogs[-1][1].status = 0
        self.agent._advance_consent()
        for _ in range(100):
            if any(m['t'] == 'ready' for m in self.conn.messages):
                break
            time.sleep(.005)
        else:
            self.fail('No ready after consent')

    def error(self, code):
        self.assertIsNone(self.agent.session)
        self.assertIsNone(self.agent.pending_consent)
        self.assertEqual(self.conn.messages[-1]['code'], code)
        self.assertTrue(self.conn.messages[-1]['fatal'])

    def try_input(self):
        self.agent.handle({'t': 'key', 'k': 97, 'd': True})
        self.agent.handle({'t': 'ptr', 'x': 20, 'y': 10, 'm': 1})
        self.agent.handle({'t': 'clip', 'text': 'new value'})
        self.agent.handle({'t': 'cliprq'})

    def test_denial_and_view(self):
        self.open()
        self.try_input()
        self.assertEqual(self.plat.log, [])
        self.assertEqual(self.conn.frames, [])
        self.dialogs[-1][1].status = 1
        self.agent._advance_consent()
        self.error('mcp_denied')
        self.open()
        self.allow()
        self.assertEqual(self.conn.messages[-1]['mcp'], {'access': 'view', 'consent': True})
        self.assertEqual(self.dialogs[-1][0], 'stop')
        self.plat.clip_set('private')
        self.try_input()
        self.agent.session.clipboard_tick()
        self.assertEqual(self.plat.log, [])
        self.assertEqual(self.plat.clip, 'private')
        self.assertFalse(any(m['t'] == 'clip' for m in self.conn.messages))

    def test_control_local_stop(self):
        self.open('control')
        self.allow()
        self.try_input()
        self.assertIn(('char', 'a', True), self.plat.log)
        self.assertIn(('button', 'left', True), self.plat.log)
        self.assertEqual(self.plat.clip, '')
        self.dialogs[-1][1].status = 0
        self.agent._advance_consent()
        self.error('mcp_stopped')
        self.assertIn(('button', 'left', False), self.plat.log)
        old = list(self.plat.log)
        self.try_input()
        self.assertEqual(self.plat.log, old)

    def test_expiry(self):
        self.open(ttl=1)
        self.allow()
        self.clock.now += 2
        self.agent._advance_consent()
        self.error('mcp_expired')
        self.open(ttl=120)
        self.clock.now += 61
        self.agent._advance_consent()
        self.error('mcp_denied')

    def test_close_cancels_pending_and_new_request_needs_consent(self):
        self.open()
        pending = self.dialogs[-1][1]
        self.agent.handle({'t': 'close'})
        self.assertEqual(pending.status, -9)
        self.open()
        self.dialogs[-1][1].status = 0
        self.agent.handle({'t': 'close'})
        self.assertEqual(self.conn.frames, [])
        self.assertIsNone(self.agent.session)
        self.open()
        self.allow()
        indicator = self.dialogs[-1][1]
        self.open('control')
        self.assertEqual(indicator.status, -9)
        self.assertIsNone(self.agent.session)
        self.assertEqual(self.dialogs[-1][0], 'ask')

    def test_lock_and_service(self):
        self.open()
        self.allow()
        self.plat.unavailable = True
        self.agent._advance_consent()
        self.error('mcp_stopped')
        self.open()
        self.error('mcp_denied')
        self.plat.unavailable = False
        self.plat.service = True
        self.open()
        self.error('mcp_denied')
        self.assertFalse(core.info_of(self.plat, [], None)['caps']['mcp_consent'])

    def test_malformed_consent_is_denied(self):
        for bad in (None, {}, {'access': 'control', 'ttl': True}, {'access': 'admin', 'ttl': 10}, {'access': 'view', 'ttl': 901}):
            self.agent.handle({'t': 'open', 'sid': 'test', 'mcp': bad})
            self.error('mcp_denied')
        self.assertEqual(self.dialogs, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
