"""The fast desktop end to end, without a screen or ffmpeg: a real Rack Live server, a real agent (core.Agent) on a fake platform and a fake video
source, and a viewer speaking the same WebSocket protocol as web/vendor/rlstream/stream.js. Also the security rules:
unbound or switched-off feature, wrong / replayed / brute-forced codes, wrong secret, a server that cannot prove the secret, plain ws://, an untrusted certificate."""
import base64, http.cookiejar, json, os, pathlib, socket, ssl, struct, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

ROOT = str(pathlib.Path(__file__).resolve().parents[1])
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]
from rlagent import core, platforms, proto, wsclient  # noqa: E402

fails = []


def check(name, ok, detail=''):
    print(('  ok   ' if ok else '  FAIL ') + name + (f' — {detail}' if detail and not ok else ''))
    if not ok:
        fails.append(name)


class FakeSource:
    codec = 'h264'

    def __init__(self, fps=120):
        self.dead, self.fps = False, fps

    def start(self):
        pass

    def events(self):
        yield ('config', b'\x01\x64\x00\x28\xff\xe1\x00\x00')
        i = 0
        while not self.dead:
            time.sleep(1 / self.fps)
            yield ('frame', i % 30 == 0, i * 8, struct.pack('>I', i) * 64)
            i += 1

    def stop(self):
        self.dead = True

    def last_error(self):
        return ''


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(data):
    port = free_port()
    env = dict(os.environ, RL_DATA=data, RL_PORT=str(port), PYTHONIOENCODING='utf-8')
    env.pop('RL_DEMO', None)
    out = open(os.environ['RL_TEST_LOG'], 'ab') if os.environ.get('RL_TEST_LOG') else subprocess.DEVNULL
    proc = subprocess.Popen([sys.executable, '-c', 'from rackd.server import main; main()'], cwd=ROOT, env=env, stdout=out, stderr=out)
    return proc, port


class Api:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, path, body=None, anon=False, raw=False):
        headers, data = {}, None
        if body is not None:
            headers['Content-Type'], data = 'application/json', json.dumps(body).encode()
        opener = urllib.request.build_opener() if anon else self.opener
        try:
            with opener.open(urllib.request.Request(self.base + path, data=data, headers=headers), timeout=15) as r:
                return r.status, (r.read() if raw else json.load(r))
        except urllib.error.HTTPError as e:
            try:
                return e.code, (e.read() if raw else json.loads(e.read() or b'{}'))
            except ValueError:
                return e.code, {}

    def cookie(self):
        return '; '.join(f'{c.name}={c.value}' for c in self.jar)


def messages(conn, seconds, until=None):
    """collect (op, data) for a while; stops early when until(msg list) is true"""
    out, end = [], time.time() + seconds
    while time.time() < end:
        got = conn.recv(0.2)
        if got:
            out.append(got)
            if until and until(out):
                break
    return out


def texts(msgs):
    return [json.loads(d) for op, d in msgs if op == 1]


def frames(msgs):
    return [proto.FRAME.unpack(d[:proto.FRAME.size]) + (len(d),) for op, d in msgs if op == 2]


def main():
    with tempfile.TemporaryDirectory() as data:
        proc, port = start_server(data)
        base = f'http://127.0.0.1:{port}'
        api = Api(base)
        agents = []
        try:
            for _ in range(100):
                try:
                    api.call('/api/state')
                    break
                except Exception:
                    time.sleep(.2)
            api.call('/api/setup', {'password': 'test-only-pass'})

            # ── off by default ──
            st, r = api.call('/api/rdagent/status', {})
            check('feature is off by default', st == 200 and r['enabled'] is False and r['agents'] == [])
            check('no code while off', api.call('/api/rdagent/code', {'platform': 'windows'})[0] == 400)
            check('enroll refused while off', api.call('/api/rdagent/enroll', {'code': 'x'}, anon=True)[0] == 403)
            check('agent socket refused while off', api.call('/api/rdagent/ws', anon=True)[0] == 403)
            check('admin endpoints need a login', api.call('/api/rdagent/status', {}, anon=True)[0] == 401
                  and api.call('/api/rdagent/code', {'platform': 'windows'}, anon=True)[0] == 401)

            # ── binding ──
            check('switch on', api.call('/api/rdagent/enable', {'on': True})[1].get('enabled') is True)
            st, dev = api.call('/api/devices', {'driver': 'agentpc', 'name': 'Remote PC', 'platform': 'windows'})
            did = dev['device']['id']
            st, made = api.call('/api/rdagent/code', {'platform': 'windows', 'name': 'Office', 'device': did})
            code = made.get('code')
            check('code created, commands name this server', st == 200 and code and base in made['commands']['windows'] and code in made['commands']['macos'])
            check('code works for the installer download', api.call(f'/api/rdagent/install.ps1?code={code}', anon=True, raw=True)[0] == 200
                  and api.call(f'/api/rdagent/pkg.zip?code={code}', anon=True, raw=True)[0] == 200)
            check('installer refuses a wrong code', api.call('/api/rdagent/install.ps1?code=nope', anon=True, raw=True)[0] == 403)
            ps = api.call(f'/api/rdagent/install.ps1?code={code}', anon=True, raw=True)[1].decode()
            check('installer pins SHA-256 of the runtimes and never disables verification', 'Get-FileHash' in ps and ps.count("'") > 10 and 'SkipCertificateCheck' not in ps
                  and 'ServerCertificateValidationCallback' not in ps)
            st, rec = api.call('/api/rdagent/enroll', {'code': 'wrong', 'info': {}}, anon=True)
            check('wrong code refused', st == 403)
            st, rec = api.call('/api/rdagent/enroll', {'code': code, 'info': {'host': 'OFFICE-PC', 'screens': [{'w': 1920, 'h': 1080, 'x': 0, 'y': 0, 'primary': True}]}}, anon=True)
            check('enroll works once', st == 200 and len(rec.get('secret', '')) == 64 and rec.get('platform') == 'windows')
            check('the code cannot be replayed', api.call('/api/rdagent/enroll', {'code': code}, anon=True)[0] == 403)
            aid, secret = rec['id'], rec['secret']
            check('secret is never listed', 'secret' not in json.dumps(api.call('/api/rdagent/status', {})[1]))
            mode = oct(os.stat(os.path.join(data, 'rdstream', 'agents.json')).st_mode & 0o777)
            check('registry file is private (0600)', mode == '0o600' or os.name == 'nt', mode)

            # ── service mode code and replacement of the old binding of the same computer ──
            st, svc = api.call('/api/rdagent/code', {'platform': 'macos', 'service': True})
            check('service mode is Windows only', st == 400)
            st, svc = api.call('/api/rdagent/code', {'platform': 'windows', 'device': did, 'service': True, 'name': 'Office'})
            sp = api.call(f"/api/rdagent/install.ps1?code={svc['code']}", anon=True, raw=True)[1].decode()
            check('service installer asks for administrator, protects the data folder, pins the runtimes, runs as SYSTEM',
                  'IsInRole' in sp and 'icacls' in sp and 'Get-FileHash' in sp and "-UserId 'SYSTEM'" in sp and 'AtStartup' in sp and 'SkipCertificateCheck' not in sp)
            check('service code gives the service installer (not the per-user one)', 'RackLiveAgentService' in sp and 'LOCALAPPDATA' not in sp.split('Get-ScheduledTask -TaskName RackLiveAgent ')[0])
            st, rec2 = api.call('/api/rdagent/enroll', {'code': svc['code'], 'info': {'host': 'OFFICE-PC'}}, anon=True)
            lst = api.call('/api/rdagent/status', {})[1]['agents']
            check('a new binding of the same computer replaces the old agent', st == 200 and [a['id'] for a in lst] == [rec2['id']] and lst[0]['service'] is True, str(lst))
            aid, secret = rec2['id'], rec2['secret']

            # ── an agent comes online ──
            plat = platforms.Mock(1920, 1080)
            cfg = {'server': base, 'id': aid, 'secret': secret, 'allow_insecure': True}
            logs = []
            agent = core.Agent(cfg, plat, ffmpeg=None, encoders=['libx264'], log=logs.append, source_factory=lambda *a: FakeSource())
            agents.append(agent)
            threading.Thread(target=agent.run_forever, daemon=True).start()
            for _ in range(50):
                if api.call('/api/rdagent/status', {})[1]['agents'][0]['online']:
                    break
                time.sleep(.1)
            lst = api.call('/api/rdagent/status', {})[1]['agents'][0]
            check('agent online with its description', lst['online'] and lst['info'].get('host') and lst['info']['screens'][0]['w'] == 1920, str(lst))
            check('server proof was verified by the agent', any('подключён' in l for l in logs))

            # ── a viewer ──
            def open_viewer(engine='auto'):
                st, t = api.call('/api/desktop/open', {'device': did, 'engine': engine})
                assert st == 200 and t['engine'] == 'stream', (st, t)
                url = f"ws://127.0.0.1:{port}/api/desktop/ws?t={t['ticket']}"
                c = wsclient.Conn(url, allow_insecure=True, headers={'Cookie': api.cookie(), 'Origin': base})
                c.connect()
                return c, t

            st, t = api.call('/api/desktop/open', {'device': did})
            check('open picks the stream engine, no VNC password in the answer', st == 200 and t['engine'] == 'stream' and 'password' not in t and t['agent']['online'])
            v, t = open_viewer()
            try:
                wsclient.Conn(f"ws://127.0.0.1:{port}/api/desktop/ws?t={t['ticket']}", allow_insecure=True, headers={'Cookie': api.cookie(), 'Origin': base}).connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = '401' in str(e)
            check('a ticket is single use', ok)
            v.send_text(json.dumps({'t': 'open', 'codecs': ['h264', 'jpeg'], 'q': 'balanced', 'w': 1170, 'h': 2532, 'dpr': 3}))
            got = messages(v, 4, until=lambda m: len(frames(m)) >= 3)
            ready = next((x for x in texts(got) if x['t'] == 'ready'), None)
            fr = frames(got)
            check('ready describes the stream', bool(ready) and ready['codec'] == 'h264' and ready['w'] == 1920 and ready['avc'] == 'avc1.640028' and ready['avcc'], str(ready))
            check('frames arrive in order with the 10-byte header', len(fr) >= 3 and [f[2] for f in fr[:3]] == [0, 1, 2] and fr[0][1] & 1, str(fr[:3]))
            check('first frame is a key frame, later ones are not', fr and fr[0][1] == 1 and fr[1][1] == 0)

            # flow control: nothing acknowledged → the agent must stop sending
            got = messages(v, 1.2)
            more = len(frames(got))
            check('without acks the agent stops after the window (not hundreds of frames)', more <= core.WINDOW_FRAMES, f'{more} more frames')
            top = max(f[2] for f in fr + frames(got))
            v.send_text(json.dumps({'t': 'ack', 'seq': top, 'g': ready['g']}))
            got = messages(v, 1.5)
            check('an ack lets frames flow again', len(frames(got)) >= 3, str(len(frames(got))))
            top = max([top] + [f[2] for f in frames(got)])
            v.send_text(json.dumps({'t': 'ack', 'seq': top + 1000, 'g': ready['g'] + 99}))
            before = len(frames(messages(v, 0.8)))
            check('an ack of another generation is ignored', before <= core.WINDOW_FRAMES + 1, str(before))

            # input
            def tail(n=0):
                time.sleep(.35)
                return plat.log[n:]

            n0 = len(plat.log)
            v.send_text(json.dumps({'t': 'ptr', 'x': 960, 'y': 540, 'm': 0}))
            v.send_text(json.dumps({'t': 'ptr', 'x': 960, 'y': 540, 'm': 1}))
            v.send_text(json.dumps({'t': 'ptr', 'x': 960, 'y': 540, 'm': 0}))
            log = tail(n0)
            check('pointer is mapped to the desktop and clicks', ('move', 960, 540) in log and ('button', 'left', True) in log and ('button', 'left', False) in log, str(log))
            n0 = len(plat.log)
            v.send_text(json.dumps({'t': 'ptr', 'x': 10, 'y': 10, 'm': 16}))
            v.send_text(json.dumps({'t': 'ptr', 'x': 10, 'y': 10, 'm': 0}))
            v.send_text(json.dumps({'t': 'ptr', 'x': 10, 'y': 10, 'm': 4}))
            v.send_text(json.dumps({'t': 'ptr', 'x': 10, 'y': 10, 'm': 0}))
            log = tail(n0)
            check('wheel and right click', ('wheel', 0, -1) in log and ('button', 'right', True) in log and ('button', 'right', False) in log, str(log))
            n0 = len(plat.log)
            for k, c, d in ((0x61, 'KeyA', 1), (0x61, 'KeyA', 0), (0x01000416, '', 1), (0x01000416, '', 0), (0x1F600 | 0x01000000, '', 1), (0x1F600 | 0x01000000, '', 0)):
                v.send_text(json.dumps({'t': 'key', 'k': k, 'c': c, 'd': d}))
            log = tail(n0)
            check('letters and Unicode (Cyrillic, emoji) are typed as text', ('char', 'a', True) in log and ('char', 'Ж', True) in log and ('char', '😀', True) in log, str(log))
            n0 = len(plat.log)
            for k, c, d in ((0xffe3, 'ControlLeft', 1), (0x76, 'KeyV', 1), (0x76, 'KeyV', 0), (0xffe3, 'ControlLeft', 0), (0xff0d, 'Enter', 1), (0xff0d, 'Enter', 0)):
                v.send_text(json.dumps({'t': 'key', 'k': k, 'c': c, 'd': d}))
            log = tail(n0)
            check('Ctrl+V is a shortcut (key, not text); Enter is a key', ('mod', 0xffe3, True) in log and ('key', 0x76, 'KeyV', True) in log and ('char', 'v', True) not in log
                  and ('key', 0xff0d, 'Enter', True) in log, str(log))
            n0 = len(plat.log)
            for bad in ({'t': 'ptr', 'x': 99999999, 'y': 1, 'm': 0}, {'t': 'ptr', 'x': -5, 'y': 1, 'm': 0}, {'t': 'key', 'k': 'a', 'd': 1}, {'t': 'shell', 'cmd': 'calc'},
                        {'t': 'ptr', 'x': 1.5, 'y': 1, 'm': 0}, {'t': 'ptr', 'x': True, 'y': 1, 'm': 0}):
                v.send_text(json.dumps(bad))
            check('invalid or unknown viewer messages never reach the computer', not tail(n0), str(plat.log[n0:]))

            # clipboard both ways
            v.send_text(json.dumps({'t': 'clip', 'text': 'Привет, мир — 你好 😀'}))
            time.sleep(.4)
            check('clipboard to the computer (Unicode)', plat.clip == 'Привет, мир — 你好 😀', plat.clip)
            plat.clip_set('from the computer')
            got = messages(v, 3, until=lambda m: any(x.get('t') == 'clip' for x in texts(m)))
            check('clipboard from the computer reaches the viewer', any(x.get('t') == 'clip' and x['text'] == 'from the computer' for x in texts(got)), str(texts(got)[:3]))
            v.send_text(json.dumps({'t': 'ping', 'n': 77}))
            got = messages(v, 2, until=lambda m: any(x.get('t') == 'pong' for x in texts(m)))
            check('ping round trip through the relay', any(x.get('t') == 'pong' and x['n'] == 77 for x in texts(got)))

            # quality change restarts the stream with the new profile
            v.send_text(json.dumps({'t': 'q', 'level': 'fast'}))
            got = messages(v, 3, until=lambda m: any(x.get('t') == 'ready' and x['q'] == 'fast' for x in texts(m)))
            r2 = next((x for x in texts(got) if x.get('t') == 'ready'), None)
            check('quality "fast" → 1280 wide stream', bool(r2) and r2['w'] == 1280 and r2['h'] == 720, str(r2))

            # a second viewer takes over; keys held by the first are released
            plat.key(0xffe1, None, True)
            v2, _ = open_viewer()
            v2.send_text(json.dumps({'t': 'open', 'codecs': ['h264', 'jpeg'], 'q': 'auto'}))
            got = messages(v, 3, until=lambda m: any(x.get('t') == 'bye' for x in texts(m)))
            check('the first viewer is told it was taken over', any(x.get('t') == 'bye' and x.get('why') == 'taken' for x in texts(got)), str(texts(got)))
            got = messages(v2, 3, until=lambda m: any(x.get('t') == 'ready' for x in texts(m)))
            check('the new viewer gets a stream', any(x.get('t') == 'ready' for x in texts(got)))
            check('held keys are released when a session ends', ('mod', 0xffe1, False) in plat.log)
            v2.close()
            time.sleep(.5)

            # viewer access control
            st, t = api.call('/api/desktop/open', {'device': did})
            bad = lambda **kw: wsclient.Conn(f"ws://127.0.0.1:{port}/api/desktop/ws?t={kw.get('t', t['ticket'])}", allow_insecure=True, headers=kw.get('h', {}))
            try:
                c = bad(h={'Cookie': api.cookie(), 'Origin': 'http://evil.example'})
                c.connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = '403' in str(e)
            check('a page from another site cannot open the stream (Origin)', ok)
            try:
                bad(t='forged', h={'Cookie': api.cookie(), 'Origin': base}).connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = '401' in str(e)
            check('a forged ticket is refused', ok)
            st, t2 = api.call('/api/desktop/open', {'device': did})
            other = Api(base)
            other.call('/api/login', {'password': 'test-only-pass'})
            try:
                wsclient.Conn(f"ws://127.0.0.1:{port}/api/desktop/ws?t={t2['ticket']}", allow_insecure=True, headers={'Cookie': other.cookie(), 'Origin': base}).connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = '403' in str(e)
            check('a ticket used from another session is refused', ok, other.cookie()[:20])
            check('anonymous cannot ask for a ticket', api.call('/api/desktop/open', {'device': did}, anon=True)[0] == 401)

            # ── the agent's own defences ──
            def run_agent(cfg2, seconds=4):
                a = core.Agent(cfg2, platforms.Mock(), ffmpeg=None, encoders=['libx264'], log=lambda t: None)
                result = []
                th = threading.Thread(target=lambda: result.append(a.run_forever()), daemon=True)
                th.start()
                th.join(seconds)
                a.stop_flag.set()
                return result[0] if result else None

            why = run_agent(dict(cfg, secret='00' * 32))
            check('a wrong secret is refused and the agent stops', bool(why) and 'не принял' in why, str(why))
            check('plain ws:// is forbidden without the explicit flag', run_agent(dict(cfg, allow_insecure=False), 2) is None)
            try:
                wsclient.Conn('ws://8.8.8.8/x', allow_insecure=True).connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = 'домашней' in str(e)
            check('plain ws:// to a public address is forbidden even with the flag', ok)
            try:
                wsclient.Conn('ws://127.0.0.1/x').connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = 'запрещено' in str(e)
            check('plain ws:// without the flag raises before any connection', ok)

            # a fake server that does not know the secret must be rejected before the agent says more
            fake = socket.socket()
            fake.bind(('127.0.0.1', 0))
            fake.listen(1)
            seen = []

            def fake_server():
                from rackd import wsutil
                c, _ = fake.accept()
                head = b''
                while b'\r\n\r\n' not in head:
                    head += c.recv(4096)
                key = [l.split(b': ')[1] for l in head.split(b'\r\n') if l.lower().startswith(b'sec-websocket-key')][0].decode()
                c.sendall(f'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {wsutil.accept_key(key)}\r\n\r\n'.encode())
                c.sendall(wsutil.encode(json.dumps({'t': 'hello', 'proto': 1, 'nonce': 'ab' * 16}).encode(), 1))
                rd = wsutil.Reader(require_mask=True)
                data = rd.feed(c.recv(65536))
                seen.append(data)
                c.sendall(wsutil.encode(json.dumps({'t': 'ok', 'id': aid, 'proof': '00' * 32}).encode(), 1))
                try:
                    c.settimeout(2)
                    seen.append(c.recv(65536))
                except OSError:
                    pass
                c.close()

            threading.Thread(target=fake_server, daemon=True).start()
            why = run_agent({'server': f'http://127.0.0.1:{fake.getsockname()[1]}', 'id': aid, 'secret': secret, 'allow_insecure': True})
            check('a server that cannot prove the secret is refused (possible impersonation)', bool(why) and 'не доказал' in why, str(why))
            check('…and the agent sent nothing after that', len(seen) < 2 or not seen[1], str(seen[1:]))
            first = seen[0][0][1] if seen and seen[0] else b''
            check('the secret itself is never sent', secret.encode() not in first and b'secret' not in first)

            # TLS: an untrusted certificate is refused; the same certificate pinned by the owner is accepted
            certdir = pathlib.Path(data) / 'tls'
            certdir.mkdir()
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(certdir / 'k.pem'), '-out', str(certdir / 'c.pem'), '-days', '2',
                            '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1'], capture_output=True, check=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(certdir / 'c.pem'), str(certdir / 'k.pem'))
            tls = socket.socket()
            tls.bind(('127.0.0.1', 0))
            tls.listen(4)
            tls_port = tls.getsockname()[1]
            reached = []

            def tls_server():
                for _ in range(2):
                    try:
                        c, _ = tls.accept()
                        s = ctx.wrap_socket(c, server_side=True)
                        reached.append(s.recv(1024)[:3])
                        s.close()
                    except (OSError, ssl.SSLError):
                        pass

            threading.Thread(target=tls_server, daemon=True).start()
            try:
                wsclient.Conn(f'wss://localhost:{tls_port}/api/rdagent/ws').connect()
                ok = False
            except wsclient.ConnectError as e:
                ok = 'сертификат' in str(e)
            check('an untrusted TLS certificate is refused (no data sent)', ok and not reached, str(reached))
            try:
                wsclient.Conn(f'wss://localhost:{tls_port}/api/rdagent/ws', ca_file=str(certdir / 'c.pem')).connect()
            except wsclient.ConnectError:
                pass
            check('the same certificate, pinned by the owner, is trusted (handshake reaches the server)', reached == [b'GET'], str(reached))

            # ── «add a remote computer by a link»: several computers, an invitation page, lifetimes, cancel ──
            st, inv = api.call('/api/rdagent/invite', {'name': 'ПК Армена <b>x</b>', 'platform': 'auto', 'hours': 24})
            check('an invitation creates the computer in the list at once (waiting for it)', st == 200 and inv['device']['driver'] == 'agentpc' and inv['device']['location'] == 'remote', str(inv)[:200])
            join = inv['url'].replace(base, '')
            st, page = api.call(join, anon=True, raw=True)
            page = page.decode()
            check('the link opens a page with the command for Windows and macOS', st == 200 and 'install.ps1?code=' in page and 'install.sh?code=' in page and 'Копировать' in page)
            check('the owner\'s name is escaped on that page (no script injection)', '<b>x</b>' not in page and '&lt;b&gt;x&lt;/b&gt;' in page)
            check('the page says plainly what the agent allows', 'видеть экран' in page and 'управлять' in page and 'uninstall' in page)
            check('an invitation lives 24 h (not 15 minutes)', 23.5 * 3600 < inv['until'] - time.time() < 24.5 * 3600, inv['until'] - time.time())
            st, inv1 = api.call('/api/rdagent/invite', {'name': 'one hour', 'hours': 1})
            st, inv7 = api.call('/api/rdagent/invite', {'name': 'too long', 'hours': 9999})
            check('lifetime is clamped between 1 hour and 7 days', 3500 < inv1['until'] - time.time() < 3700 and 6.9 * 86400 < inv7['until'] - time.time() < 7.1 * 86400)
            for x in (inv1, inv7):
                api.call('/api/rdagent/invite/cancel', {'iid': x['iid']})
            check('a wrong or used link shows a plain refusal page', api.call('/api/rdagent/join?code=nope', anon=True, raw=True)[0] == 403)
            code_inv = join.split('code=')[1]
            ps_ = api.call(f'/api/rdagent/install.ps1?code={code_inv}', anon=True, raw=True)
            sh_ = api.call(f'/api/rdagent/install.sh?code={code_inv}', anon=True, raw=True)
            check('an «auto» invitation serves both installers', ps_[0] == 200 and b'LOCALAPPDATA' in ps_[1] and sh_[0] == 200 and b'Application Support' in sh_[1])
            st, rec_m = api.call('/api/rdagent/enroll', {'code': code_inv, 'info': {'host': 'ARMEN-MAC', 'os': 'Darwin 25.6.0'}}, anon=True)
            dev_state = next(x for x in api.call('/api/state')[1]['devices'] if x['id'] == inv['device']['id'])
            check('the computer says what it is: macOS is recorded for the agent and the device', st == 200 and rec_m['platform'] == 'macos' and dev_state.get('platform') == 'macos', (rec_m.get('platform'), dev_state.get('platform')))
            check('the used link no longer works', api.call(join, anon=True, raw=True)[0] == 403)
            st, inv2 = api.call('/api/rdagent/invite', {'name': 'Second friend', 'platform': 'windows'})
            st, rec_w = api.call('/api/rdagent/enroll', {'code': inv2['commands']['windows'].split('code=')[1].split("'")[0], 'info': {'host': 'FRIEND-PC', 'os': 'Windows 10'}}, anon=True)
            lst = api.call('/api/rdagent/status', {})[1]
            check('several computers are bound at once, each to its own device', st == 200 and len([a for a in lst['agents'] if a['id'] in (rec_m['id'], rec_w['id'], aid)]) == 3
                  and len({a['device'] for a in lst['agents']}) == len(lst['agents']), str([(a['name'], a['device']) for a in lst['agents']]))
            st, inv3 = api.call('/api/rdagent/invite', {'name': 'Never used'})
            pend = api.call('/api/rdagent/invites', {})[1]['invites']
            check('pending invitations are listed (names, no codes)', any(i['iid'] == inv3['iid'] and i['name'] == 'Never used' for i in pend) and 'code' not in json.dumps(pend))
            st, _ = api.call('/api/rdagent/invite/cancel', {'iid': inv3['iid']})
            ids = [x['id'] for x in api.call('/api/state')[1]['devices']]
            check('cancelling an unused invitation removes it and its empty device', st == 200 and inv3['device']['id'] not in ids and not any(i['iid'] == inv3['iid'] for i in api.call('/api/rdagent/invites', {})[1]['invites']))
            check('invitations need the feature switched on and a login', api.call('/api/rdagent/invite', {'name': 'x'}, anon=True)[0] == 401)
            api.call('/api/rdagent/revoke', {'id': rec_m['id']})
            api.call('/api/rdagent/revoke', {'id': rec_w['id']})
            from rackd import rdstream as _rs
            h1 = _rs.Hub(os.path.join(data, 'hubtest'))
            c1 = h1.new_code('auto', 'persist', None, ttl=3600)
            h2 = _rs.Hub(os.path.join(data, 'hubtest'))
            check('an invitation survives a restart of Rack Live; only its hash is stored', h2.peek_code(c1['code']) is not None and c1['code'] not in open(os.path.join(data, 'hubtest', 'rdstream', 'codes.json')).read())

            # ── brute force on the binding ──
            replies = [api.call('/api/rdagent/enroll', {'code': 'guess%d' % i}, anon=True) for i in range(12)]
            texts_ = [r[1].get('error', '') for r in replies]
            check('guessing codes is blocked after a few tries', all(r[0] == 403 for r in replies) and 'слишком много' in texts_[-1] and 'слишком много' not in texts_[0], str(texts_[-1]))
            valid = api.call('/api/rdagent/code', {'platform': 'windows'})[1]['code']
            st, rl = api.call('/api/rdagent/enroll', {'code': valid}, anon=True)
            check('…and even a valid code is refused from that address meanwhile', st == 403 and 'слишком много' in rl.get('error', ''), str(rl))

            # ── revoke and switch off ──
            v, _ = open_viewer()
            v.send_text(json.dumps({'t': 'open', 'codecs': ['h264']}))
            messages(v, 1)
            api.call('/api/rdagent/revoke', {'id': aid})
            got = messages(v, 3, until=lambda m: any(x.get('t') == 'bye' for x in texts(m)))
            check('revoking closes the live session and the agent stops for good', any(x.get('t') == 'bye' for x in texts(got)))
            time.sleep(1)
            check('agent list is empty after revoke', api.call('/api/rdagent/status', {})[1]['agents'] == [])
            check('desktop open fails after revoke', api.call('/api/desktop/open', {'device': did})[0] == 400)
        finally:
            for a in agents:
                a.stop_flag.set()
                if a.conn:
                    a.conn.close()
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
    print()
    print('rdstream: ' + ('ВСЁ OK' if not fails else 'ОШИБКИ: ' + ', '.join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
