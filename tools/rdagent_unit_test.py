"""Agent logic without a network or a screen: a capture that dies at start (Desktop Duplication refused) must fall back to the other method, once, and the
session must still produce frames; a capture that keeps failing must end with an error, not a loop."""
import os, pathlib, sys, threading, time
ROOT = str(pathlib.Path(__file__).resolve().parents[1])
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]
from rlagent import core, platforms, source  # noqa: E402

fails = []


def check(name, ok, detail=''):
    print(('  ok   ' if ok else '  FAIL ') + name + (f' — {detail}' if detail and not ok else ''))
    if not ok:
        fails.append(name)


class Conn:
    def __init__(self):
        self.text, self.bin = [], []

    def send(self, data, op=2):
        self.bin.append(data)

    def send_text(self, t):
        self.text.append(t)


class WinMock(platforms.Mock):
    name = 'windows'


class Dies:
    codec = 'h264'
    def start(self): pass
    def events(self):
        return iter(())
    def stop(self): pass
    def last_error(self): return 'Desktop duplication access denied'


class Works:
    codec = 'h264'
    def __init__(self): self.dead = False
    def start(self): pass
    def events(self):
        yield ('config', b'\x01\x64\x00\x28\xff\xe1\x00\x00')
        i = 0
        while not self.dead and i < 50:
            time.sleep(.01); yield ('frame', i == 0, i, b'x' * 100); i += 1
    def stop(self): self.dead = True
    def last_error(self): return ''


def run(factory, wait=1.5):
    calls = []

    def make(*a):
        calls.append(1)
        agent.capture.setdefault(0, ('ddagrab', time.time()))      # what Agent.make_source does between attempts
        return factory(len(calls))

    agent = core.Agent({}, WinMock(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=make)
    agent.conn = Conn()
    agent.capture[0] = ('ddagrab', time.time())
    s = core.Session(agent, {'sid': 's1', 'codecs': ['h264'], 'q': 'balanced'})
    agent.session = s
    s.start()
    time.sleep(wait)
    s.stop()
    return agent, calls


agent, calls = run(lambda n: Dies() if n == 1 else Works(), wait=3)
check('a capture that dies at start is retried once with the same method', len(calls) == 2 and 'ddagrab' not in agent.bad, (calls, agent.bad))
check('…and frames flow afterwards', len(agent.conn.bin) > 5, len(agent.conn.bin))
check('…without a fatal error for the viewer', not any('"fatal":true' in t for t in agent.conn.text), agent.conn.text[-2:])
agent, calls = run(lambda n: Dies() if n <= 2 else Works(), wait=5)
check('refused twice → the other capture method, ddagrab avoided for a while', len(calls) == 3 and agent.bad.get('ddagrab', 0) > time.time() + 800, (calls, agent.bad))
check('…and frames flow', len(agent.conn.bin) > 5)
agent, calls = run(lambda n: Dies(), wait=6)
check('a capture that keeps failing ends with one error, not a loop', len(calls) == 3 and sum('"fatal":true' in t for t in agent.conn.text) == 1, (len(calls), agent.conn.text[-3:]))

class Locked(WinMock):
    def locked(self): return True
agent2 = core.Agent({}, Locked(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=lambda *a: Dies())
agent2.conn = Conn(); s2 = core.Session(agent2, {'sid': 's', 'codecs': ['h264']}); agent2.session = s2; s2.start(); time.sleep(.6); s2.stop()
check('a locked PC gets an explanation, not a retry loop', any('заблокирован' in t for t in agent2.conn.text) and len(agent2.conn.text) <= 3, agent2.conn.text)

class Refusing(platforms.Mock):
    def _move(self, x, y): raise OSError('SendInput отклонён')
agent3 = core.Agent({}, Refusing(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=lambda *a: Works())
agent3.conn = Conn(); s3 = core.Session(agent3, {'sid': 's', 'codecs': ['h264']}); agent3.session = s3; s3.start()
try:
    for _ in range(5): agent3.handle({'t': 'ptr', 'x': 1, 'y': 1, 'm': 0})
    survived = True
except OSError:
    survived = False
s3.stop()
check('a refused input event does not end the connection and is counted', survived and s3.input_errors == 5, (survived, s3.input_errors))
allp = lambda ff, enc: True
check('x264 is the first encoder on Windows and macOS', source.pick_encoder('f', 'windows', ['h264_amf', 'libx264', 'h264_nvenc'], probe=allp) == 'libx264'
      and source.pick_encoder('f', 'macos', ['h264_videotoolbox', 'libx264'], probe=allp) == 'libx264')
check('hardware encoder is used when x264 is missing, and when the owner prefers it',
      source.pick_encoder('f', 'windows', ['h264_amf'], probe=allp) == 'h264_amf' and source.pick_encoder('f', 'windows', ['h264_amf', 'libx264'], probe=allp, prefer='h264_amf') == 'h264_amf')
check('an encoder that does not start is skipped', source.pick_encoder('f', 'windows', ['libx264', 'h264_amf'], probe=lambda ff, e: e == 'h264_amf') == 'h264_amf')

class DeskMock(platforms.Mock):
    name = 'windows'
    service = True
    cur = 'Default'
    def input_desktop_name(self): return self.cur
    def capture_desktop(self): return 'winsta0\\' + self.cur
agent4 = core.Agent({}, DeskMock(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=lambda *a: Works())
agent4.conn = Conn(); s4 = core.Session(agent4, {'sid': 's', 'codecs': ['h264']}); agent4.session = s4; s4.start()
time.sleep(.8); agent4.platform.cur = 'Winlogon'; time.sleep(1.5)
check('the lock screen (another desktop) restarts the capture and tells the viewer', any('"t":"desktop"' in t and 'Winlogon' in t for t in agent4.conn.text) and s4.generation >= 2, agent4.conn.text[-3:])
agent4.platform.cur = 'Default'; time.sleep(1.2); s4.stop()
check('…and back to the user desktop after unlock', sum('"t":"desktop"' in t for t in agent4.conn.text) == 2, [t for t in agent4.conn.text if 'desktop' in t])

class DropsAfterFrames(Dies):
    def events(self):
        yield ('config', b'\x01\x64\x00\x28\xff\xe1\x00\x00')
        yield ('frame', True, 0, b'x' * 100)
    def last_error(self): return 'gdigrab failed to capture image (error 5)'

class LostDuplication(DropsAfterFrames):
    def last_error(self): return 'AcquireNextFrame failed: 887a0026'

resumed, tries = run(lambda n: LostDuplication() if n == 1 else Works(), wait=1.6)
check('Windows unlock resumes video in the same session', len(tries) == 2 and len(resumed.conn.bin) > 1 and not any('"fatal":true' in t for t in resumed.conn.text))
bounded, tries = run(lambda n: LostDuplication(), wait=2)
check('repeated DXGI losses avoid ddagrab and stop after two retries', len(tries) == 3 and 'ddagrab' in bounded.bad and sum('"fatal":true' in t for t in bounded.conn.text)==1)

attempts = []
def during_switch(*args):
    attempts.append(1)
    return DropsAfterFrames() if len(attempts) == 1 else Works()
agent5 = core.Agent({}, DeskMock(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=during_switch)
agent5.conn = Conn(); s5 = core.Session(agent5, {'sid': 's', 'codecs': ['h264']}); agent5.session = s5; s5.start()
time.sleep(1.5); s5.stop()
check('service capture recovers when access is lost after the first frame', len(attempts) == 2 and len(agent5.conn.bin) > 1 and not any('"fatal":true' in t for t in agent5.conn.text), (len(attempts), agent5.conn.text[-3:]))

attempts6 = []
def always_fails(*args):
    attempts6.append(1)
    return Dies()
agent6 = core.Agent({}, DeskMock(), ffmpeg=None, encoders=['libx264'], log=lambda t: None, source_factory=always_fails)
agent6.conn = Conn(); s6 = core.Session(agent6, {'sid': 's', 'codecs': ['h264']}); agent6.session = s6; s6.start()
time.sleep(4.5); s6.stop()
check('service capture stops retrying after repeated failures', len(attempts6) == 6 and sum('"fatal":true' in t for t in agent6.conn.text) == 1, (len(attempts6), agent6.conn.text[-3:]))
print('rdagent unit: ' + ('ВСЁ OK' if not fails else 'ОШИБКИ: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
