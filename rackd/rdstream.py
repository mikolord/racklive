"""Быстрый рабочий стол («RL-Stream»): the agent on a remote computer dials OUT to Rack Live, the browser connects to the same Rack Live.

    phone / PWA (desktop.html)  ⇄ WSS ⇄  Rack Live (this module: pairs them, copies bytes)  ⇄ WSS ⇄  agent on the computer (Windows / macOS)

No inbound port on the computer, no white address: a computer behind a grey IP works as long as it can open an HTTPS connection to Rack Live.
The relay never decodes the picture — it only passes the agent's frames to the viewer and the viewer's input to the agent, and it understands
only a short list of control messages (everything else is dropped). The existing SSH + VNC desktop (rackd/windesktop.py) is a separate path and stays.

Trust model:
  · the agent is bound once with a one-time code that the administrator creates (15 minutes, single use); the bind returns an agent id and a
    256-bit secret that never travels again;
  · every connection is authenticated in BOTH directions with HMAC-SHA256 over fresh nonces (the agent proves it knows the secret, and so does
    the server — a stranger with a valid certificate for some other site cannot pose as Rack Live);
  · the browser side reuses the one-time ticket of the existing desktop (session of an administrator, same-site WebSocket, ticket valid 30 s);
  · there is exactly one viewer per agent, the relay is not reachable without an authenticated agent AND an authenticated administrator;
  · the whole feature is OFF until the owner switches it on (nothing listens for agents before that).
Wire format: text frames are JSON control messages {"t": …}; binary frames are media: u8 kind, u8 flags, u32 seq, u32 ms, payload (see FRAME)."""
import hashlib
import hmac
import json
import os
import re
import secrets
import select
import socket
import struct
import threading
import time
from pathlib import Path

from . import wsutil

PROTO = 1
FRAME = struct.Struct('>BBII')                     # kind (1 video, 2 image), flags (1 key frame), sequence, milliseconds
CODE_TTL = 15 * 60
MAX_AGENTS = 20
MAX_TEXT = 1 << 20                                  # a control message / clipboard
MAX_MEDIA = 12 << 20
PING_EVERY = 10
DEAD_AFTER = 45
SESSION_MAX = 8 * 3600
HELLO_WAIT = 8
PLATFORMS = ('windows', 'macos', 'linux')
CODECS = ('h264', 'jpeg')

# what the viewer may ask of the agent: type → {field: validator}
_int = lambda lo, hi: (lambda v: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi)
_str = lambda n: (lambda v: isinstance(v, str) and len(v) <= n)
VIEWER_MSG = {
    'ptr': {'x': _int(0, 65535), 'y': _int(0, 65535), 'm': _int(0, 127)},
    'key': {'k': _int(0, 0x1FFFFFF), 'c': _str(24), 'd': _int(0, 1)},
    'clip': {'text': _str(262144)},
    'cliprq': {},
    'ack': {'seq': _int(0, 0xFFFFFFFF), 'g': _int(0, 1 << 30)},
    'kf': {},
    'q': {'level': lambda v: v in ('auto', 'fast', 'balanced', 'sharp')},
    'cad': {},
    'ping': {'n': _int(0, 2 ** 31)},
    'mon': {'i': _int(0, 15)},
}
VIEWER_REQUIRED = {'ptr': ('x', 'y', 'm'), 'key': ('k', 'd'), 'clip': ('text',), 'ack': ('seq',), 'q': ('level',), 'ping': ('n',), 'mon': ('i',)}


class HubError(Exception):
    pass


HUB = None                    # the running Hub (set by the server): drivers/agentpc.py asks it whether an agent is alive


def card_platform(device):
    """Only a supported computer can receive a new invitation. Site nodes use the collector's reported driver."""
    if not device:
        return None
    driver = device.get('driver')
    if driver == 'site_node':
        driver = device.get('origDriver')
    if driver in ('macos', 'windows'):
        return driver
    if driver == 'agentpc':
        platform = device.get('platform')
        return platform if platform in PLATFORMS else 'auto'
    return None


def card_template(platform=None):
    return {'id': 'fastdesktop', 'title': 'Быстрый рабочий стол', 'icon': 'pc', 'kind': 'fastdesktop',
            'description': 'Видеопоток экрана Windows или Mac с телефона. Агент на компьютере сам подключается к Rack Live — серый IP и проброс портов не нужны.',
            'drivers': ['windows', 'macos', 'agentpc', 'site_node'], 'platform': platform if platform in PLATFORMS else None}


def sign(secret_hex, *parts):
    msg = b'rl-stream-v1|' + b'|'.join(p if isinstance(p, bytes) else str(p).encode() for p in parts)
    return hmac.new(bytes.fromhex(secret_hex), msg, hashlib.sha256).hexdigest()


def clean(value, kind, default=None, limit=80):
    if kind == 'str':
        return re.sub(r'[\x00-\x1f\x7f]', '', value)[:limit] if isinstance(value, str) else default
    if kind == 'int':
        return value if isinstance(value, int) and not isinstance(value, bool) and -2 ** 31 < value < 2 ** 31 else default
    return default


def detect_platform(info):
    os_name = str((info or {}).get('os') or '')
    return 'windows' if os_name.startswith('Windows') else 'macos' if os_name.startswith('Darwin') else 'linux' if os_name.startswith('Linux') else 'windows'


def sanitize_info(info):
    """what an agent says about itself ends up in the interface: keep only short plain fields"""
    info = info if isinstance(info, dict) else {}
    out = {k: clean(info.get(k), 'str') for k in ('host', 'os', 'user', 'enc', 'ffmpeg', 'ver', 'py', 'mode') if info.get(k) is not None}
    screens = []
    for s in (info.get('screens') or [])[:8]:
        if isinstance(s, dict) and clean(s.get('w'), 'int') and clean(s.get('h'), 'int'):
            screens.append({'w': s['w'], 'h': s['h'], 'x': clean(s.get('x'), 'int', 0), 'y': clean(s.get('y'), 'int', 0),
                            'primary': bool(s.get('primary'))})
    if screens:
        out['screens'] = screens
    caps = info.get('caps')
    if isinstance(caps, dict):
        out['caps'] = {k: bool(v) for k, v in list(caps.items())[:20] if isinstance(k, str) and re.fullmatch(r'[a-z0-9_]{1,24}', k)}
    codecs = [c for c in (info.get('codecs') or []) if c in CODECS]
    if codecs:
        out['codecs'] = codecs
    return out


class Link:
    """the live connection of one agent"""

    def __init__(self, conn, rec, ip):
        self.conn, self.rec, self.ip = conn, rec, ip
        self.wlock = threading.Lock()
        self.dead = False
        self.viewer = None
        self.since = self.last = time.time()
        self.info = {}
        self.bytes_up = self.frames = 0

    def _send(self, raw):
        with self.wlock:
            if self.dead:
                raise OSError('closed')
            self.conn.sendall(raw)

    def send_json(self, obj):
        self._send(wsutil.encode(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode(), wsutil.OP_TEXT))

    def close(self):
        self.dead = True
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Viewer:
    def __init__(self, conn, ip, ticket_id):
        self.conn, self.ip, self.ticket_id = conn, ip, ticket_id
        self.wlock = threading.Lock()
        self.dead = False
        self.sid = secrets.token_hex(6)
        self.since = time.time()
        self.grant = None
        self.consented = False
        self.opened = False

    def _send(self, raw):
        with self.wlock:
            if self.dead:
                raise OSError('closed')
            self.conn.sendall(raw)

    def send_json(self, obj):
        self._send(wsutil.encode(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode(), wsutil.OP_TEXT))

    def send_bin(self, payload):
        self._send(wsutil.encode(payload, wsutil.OP_BIN))

    def close(self):
        self.dead = True
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Hub:
    def __init__(self, data):
        self.root = Path(data) / 'rdstream'
        self.root.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.lock = threading.RLock()
        self.codes = self._load_codes()  # sha256(one-time code) → what it binds (kept across restarts: an invitation may wait for days; only hashes are stored)
        self.grants = {}
        self.confirmed_macs = {}         # generic SSH cards whose uname -s was Darwin
        self.links = {}                  # agent id → Link
        self.fails = {}                  # ip → [times of wrong codes / wrong proofs]
        self.agents = self._read('agents.json', {})
        self.settings = self._read('settings.json', {})

    @staticmethod
    def _ssh_identity(device):
        return tuple(device.get(k) for k in ('host', 'sshPort', 'username'))

    def remember_mac(self, device):
        if device and device.get('driver') == 'ssh' and not device.get('local'):
            with self.lock:
                self.confirmed_macs[device['id']] = self._ssh_identity(device)

    def platform(self, device):
        result = card_platform(device)
        if result or not device or device.get('driver') != 'ssh' or device.get('local'):
            return result
        with self.lock:
            if self.confirmed_macs.get(device['id']) == self._ssh_identity(device):
                return 'macos'
            rec = self.by_device(device['id'])
            info = (rec.get('info') or {}) if rec else {}
            if rec and rec.get('platform') == 'macos' and str(info.get('os') or '').startswith('Darwin'):
                return 'macos'
        return None

    # ── storage ──
    def _read(self, name, default):
        try:
            return json.loads((self.root / name).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return default

    def _write(self, name, obj):
        path = self.root / name
        tmp = path.with_suffix('.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def _load_codes(self):
        now = time.time()
        data = self._read('codes.json', {})
        return {k: v for k, v in data.items() if isinstance(v, dict) and v.get('until', 0) > now}

    def _save_codes(self):
        self._write('codes.json', self.codes)

    @staticmethod
    def _h(code):
        return hashlib.sha256(str(code or '').encode()).hexdigest()

    def enabled(self):
        return bool(self.settings.get('enabled'))

    def set_enabled(self, on):
        with self.lock:
            self.settings['enabled'] = bool(on)
            self._write('settings.json', self.settings)
            if not on:
                for link in list(self.links.values()):
                    link.close()

    # ── brute-force guard ──
    def blocked(self, ip):
        now = time.time()
        with self.lock:
            hits = [t for t in self.fails.get(ip, []) if now - t < 600]
            self.fails[ip] = hits
            return len(hits) >= 8

    def fail(self, ip):
        with self.lock:
            self.fails.setdefault(ip, []).append(time.time())
            if len(self.fails) > 500:
                self.fails = {k: v for k, v in self.fails.items() if v and time.time() - v[-1] < 600}

    # ── binding ──
    def new_code(self, platform, name='', device=None, insecure=False, service=False, ttl=CODE_TTL, created_device=False):
        """a one-time binding code. platform 'auto': the computer says what it is when it binds (an invitation for somebody else's computer)"""
        if platform not in PLATFORMS + ('auto',):
            raise HubError('нужна платформа: windows или macos')
        with self.lock:
            now = time.time()
            self.codes = {k: v for k, v in self.codes.items() if v['until'] > now}
            pending = [k for k, v in self.codes.items() if device and v.get('device') == device]
            if len(self.codes) - len(pending) >= 30:
                raise HubError('слишком много неиспользованных приглашений — отмени ненужные')
            if len([a for a in self.agents.values() if not a.get('revoked') and (not device or a.get('device') != device)]) >= MAX_AGENTS:
                raise HubError(f'не больше {MAX_AGENTS} компьютеров')
            if service and platform != 'windows':
                raise HubError('служебный режим есть только для Windows')
            ttl = max(300, min(int(ttl or CODE_TTL), 7 * 86400))
            code = secrets.token_urlsafe(18)
            for k in pending:
                self.codes.pop(k)
            self.codes[self._h(code)] = {'platform': None if platform == 'auto' else platform, 'name': clean(name, 'str', '', 60), 'device': device, 'until': now + ttl,
                                         'insecure': bool(insecure), 'service': bool(service), 'iid': secrets.token_hex(4), 'created': now,
                                         'created_device': bool(created_device)}
            self._save_codes()
            return {'code': code, 'until': now + ttl, 'insecure': bool(insecure), 'service': bool(service), 'iid': self.codes[self._h(code)]['iid']}

    def invites(self):
        now = time.time()
        with self.lock:
            return [{'iid': m['iid'], 'name': m['name'], 'platform': m['platform'] or 'auto', 'device': m['device'], 'until': m['until'], 'service': bool(m.get('service')), 'createdDevice': bool(m.get('created_device'))}
                    for m in self.codes.values() if m['until'] > now]

    def cancel_invite(self, iid):
        with self.lock:
            for k, m in list(self.codes.items()):
                if m.get('iid') == iid:
                    self.codes.pop(k)
                    self._save_codes()
                    return m
        raise HubError('приглашение не найдено')

    def peek_code(self, code):
        """the binding behind a live code WITHOUT using it (the installer downloads first, binds after)"""
        with self.lock:
            now = time.time()
            h = self._h(code)
            for known, meta in self.codes.items():
                if meta['until'] > now and hmac.compare_digest(known.encode(), h.encode()):
                    return dict(meta)
        return None

    def enroll(self, code, info, ip, device_valid=None):
        if not self.enabled():
            raise HubError('быстрый рабочий стол выключен в Rack Live')
        if self.blocked(ip):
            raise HubError('слишком много неверных попыток, подожди 10 минут')
        with self.lock:
            now = time.time()
            ok = None
            h = self._h(code)
            for known, meta in list(self.codes.items()):
                if hmac.compare_digest(known.encode(), h.encode()):
                    ok = known
            meta = self.codes.pop(ok, None) if ok else None
            if not meta or meta['until'] < now:
                self.fail(ip)
                raise HubError('код привязки неверный или истёк — создай новый в Rack Live')
            if meta.get('device') and device_valid and not device_valid(meta['device']):
                self._save_codes()
                raise HubError('устройство удалено или отключено')
            # Old installations may have issued several simultaneous codes for a card.
            for k, pending in list(self.codes.items()):
                if meta.get('device') and pending.get('device') == meta['device']:
                    self.codes.pop(k)
            self._save_codes()
            info = sanitize_info(info)
            meta['platform'] = meta['platform'] or detect_platform(info)
            aid = secrets.token_hex(8)
            rec = {'id': aid, 'secret': secrets.token_hex(32), 'platform': meta['platform'], 'device': meta['device'],
                   'name': meta['name'] or info.get('host') or 'Компьютер', 'created': now, 'seen': None, 'info': info, 'insecure': meta['insecure'],
                   'service': bool(meta.get('service'))}
            replaced = [a['id'] for a in self.agents.values() if meta['device'] and a.get('device') == meta['device']]      # one agent per computer: a new binding replaces the old one
            for old in replaced:
                self.agents.pop(old)
            old_links = [self.links[old] for old in replaced if old in self.links]
            self.agents[aid] = rec
            self._write('agents.json', self.agents)
        for link in old_links:
            self._close_revoked(link)
        return dict(rec)

    def public(self, rec):
        link = self.links.get(rec['id'])
        info = dict(link.info if link else rec.get('info') or {})
        return {'id': rec['id'], 'name': rec['name'], 'platform': rec['platform'], 'device': rec.get('device'), 'created': rec['created'],
                'seen': time.time() if link else rec.get('seen'), 'online': bool(link), 'busy': bool(link and link.viewer), 'info': info,
                'ver': info.get('ver'), 'ip': link.ip if link else None, 'insecure': bool(rec.get('insecure')), 'service': bool(rec.get('service'))}

    def list(self):
        with self.lock:
            return [self.public(r) for r in self.agents.values()]

    def card(self, device):
        """state for the plugin card of one device"""
        rec = self.by_device(device['id'])
        return {'enabled': self.enabled(), 'agent': self.public(rec) if rec else None, 'proto': PROTO, 'installed': bool(rec), 'ready': bool(rec and self.online(rec['id']))}

    def get(self, aid):
        return self.agents.get(aid)

    def by_device(self, device_id):
        with self.lock:
            return next((r for r in self.agents.values() if device_id and r.get('device') == device_id), None)

    def online(self, aid):
        link = self.links.get(aid)
        return bool(link and not link.dead)

    def rename(self, aid, name):
        with self.lock:
            rec = self.agents.get(aid)
            if not rec:
                raise HubError('компьютер не найден')
            rec['name'] = clean(name, 'str', rec['name'], 60) or rec['name']
            self._write('agents.json', self.agents)

    def revoke(self, aid):
        with self.lock:
            rec = self.agents.pop(aid, None)
            if not rec:
                raise HubError('компьютер не найден')
            self._cancel_device_codes(rec.get('device'))
            self._write('agents.json', self.agents)
            link = self.links.get(aid)
        if link:
            self._close_revoked(link)

    @staticmethod
    def _close_revoked(link):
        try:
            link.send_json({'t': 'revoked'})
        except OSError:
            pass
        link.close()

    def _cancel_device_codes(self, device):
        if not device:
            return
        keys = [k for k, meta in self.codes.items() if meta.get('device') == device]
        for k in keys:
            self.codes.pop(k)
        if keys:
            self._save_codes()

    def forget_device(self, device):
        """Deleting a card also invalidates old links and invitations, including site nodes that can reappear with the same id."""
        with self.lock:
            self.confirmed_macs.pop(device, None)
            self._cancel_device_codes(device)
            ids = [aid for aid, rec in self.agents.items() if rec.get('device') == device]
            for aid in ids:
                self.revoke(aid)

    # ── agent side ──
    def serve_agent(self, conn, ip, log):
        """Runs in the request thread after the WebSocket upgrade; returns when the agent is gone."""
        link = None
        reader = wsutil.Reader(require_mask=True, limit=MAX_MEDIA)
        try:
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            snonce = secrets.token_hex(16)
            temp = Link(conn, {'id': '?'}, ip)
            temp.send_json({'t': 'hello', 'proto': PROTO, 'nonce': snonce})
            rec, msg = self._first_message(conn, reader, snonce, ip)
            if not rec:
                return
            link = Link(conn, rec, ip)
            link.info = sanitize_info(msg.get('info'))
            with self.lock:
                if self.agents.get(rec['id']) is not rec or not self.enabled():
                    return
                link.send_json({'t': 'ok', 'id': rec['id'], 'name': rec['name'], 'proof': sign(rec['secret'], 'srv', rec['id'], snonce, msg['cnonce'])})
                old = self.links.get(rec['id'])
                self.links[rec['id']] = link
                rec['seen'] = time.time()
                rec['info'] = link.info
                self._write('agents.json', self.agents)
            if old:
                try:
                    old.send_json({'t': 'replaced'})
                except OSError:
                    pass
                old.close()
            log(f"быстрый рабочий стол: компьютер «{rec['name']}» подключился с адреса {ip}")
            self._agent_loop(link, reader)
        except (OSError, ValueError, wsutil.WSError):
            pass
        finally:
            if link:
                with self.lock:
                    if self.links.get(link.rec['id']) is link:
                        self.links.pop(link.rec['id'], None)
                        link.rec['seen'] = time.time()
                        try:
                            self._write('agents.json', self.agents)
                        except OSError:
                            pass
                viewer = link.viewer
                if viewer:
                    try:
                        viewer.send_json({'t': 'bye', 'why': 'agent'})
                    except OSError:
                        pass
                    viewer.close()
                link.close()
                log(f"быстрый рабочий стол: компьютер «{link.rec['name']}» отключился")

    def _first_message(self, conn, reader, snonce, ip):
        until = time.time() + HELLO_WAIT
        conn.settimeout(1)
        while time.time() < until:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                return None, None
            for op, data in reader.feed(chunk):
                if op == wsutil.OP_CLOSE:
                    return None, None
                if op != wsutil.OP_TEXT:
                    continue
                try:
                    msg = json.loads(data)
                except ValueError:
                    return self._deny(conn, ip, 'protocol')
                rec = self.agents.get(str(msg.get('id') or '')) if isinstance(msg, dict) else None
                cnonce = msg.get('cnonce') if isinstance(msg, dict) else None
                if (msg.get('t') != 'auth' or not rec or not isinstance(cnonce, str) or not re.fullmatch(r'[0-9a-f]{16,64}', cnonce)
                        or not self.enabled() or self.blocked(ip)):
                    return self._deny(conn, ip, 'denied')
                good = sign(rec['secret'], 'agt', rec['id'], snonce, cnonce)
                if not hmac.compare_digest(good, str(msg.get('proof') or '')):
                    return self._deny(conn, ip, 'denied')
                if int(msg.get('proto') or 0) != PROTO:
                    return self._deny(conn, ip, 'proto', count=False)
                return rec, msg
        return None, None

    def _deny(self, conn, ip, reason, count=True):
        if count:
            self.fail(ip)
        try:
            conn.sendall(wsutil.encode(json.dumps({'t': 'deny', 'reason': reason}).encode(), wsutil.OP_TEXT))
        except OSError:
            pass
        return None, None

    def _agent_loop(self, link, reader):
        conn = link.conn
        conn.settimeout(1)
        last_ping = time.time()
        while not link.dead and self.enabled():
            now = time.time()
            if now - link.last > DEAD_AFTER:
                return
            if now - last_ping > PING_EVERY:
                link._send(wsutil.encode(b'', wsutil.OP_PING))
                last_ping = now
            try:
                chunk = conn.recv(262144)
            except socket.timeout:
                continue
            if not chunk:
                return
            link.last = time.time()
            for op, data in reader.feed(chunk):
                if op == wsutil.OP_CLOSE:
                    return
                if op == wsutil.OP_PING:
                    link._send(wsutil.encode(data, wsutil.OP_PONG))
                elif op == wsutil.OP_TEXT:
                    if len(data) > MAX_TEXT:
                        raise ValueError('сообщение слишком большое')
                    self._from_agent_text(link, data)
                elif op == wsutil.OP_BIN:
                    viewer = link.viewer
                    link.bytes_up += len(data)
                    link.frames += 1
                    if viewer and viewer.opened and len(data) > FRAME.size and (
                            not viewer.grant or (viewer.consented and viewer.valid() and data[0] == 2)):
                        try:
                            viewer.send_bin(data)
                        except OSError:
                            viewer.close()

    def _from_agent_text(self, link, data):
        try:
            msg = json.loads(data)
        except ValueError:
            return
        t = msg.get('t') if isinstance(msg, dict) else None
        viewer = link.viewer
        if t == 'info':
            link.info = sanitize_info(msg.get('info'))
            link.rec['info'] = link.info
        elif t in ('ready', 'size', 'clip', 'cursor', 'pong', 'err', 'stat', 'mons') and viewer and viewer.opened:
            try:
                if viewer.grant:
                    if t == 'err':
                        viewer.send_json({'t':'err'})
                        viewer.close()
                        return
                    if t != 'ready' or msg.get('sid') != viewer.sid:
                        return
                    if (not viewer.valid() or msg.get('codec') != 'jpeg' or
                            msg.get('mcp') != {'access':viewer.grant['access'],'consent':True}):
                        viewer.close()
                        return
                    viewer.consented = True
                    log = 'Подтверждён доступ MCP'
                    viewer.audit(log)
                    msg = {k:msg.get(k) for k in ('t','g','w','h','codec','mcp')}
                viewer.send_json(msg)
            except OSError:
                viewer.close()

    # ── viewer side ──
    def serve_viewer(self, conn, aid, ip, valid, log, name='', max_seconds=SESSION_MAX, grant=None):
        """Runs in the request thread of the browser's WebSocket (after the ticket / session / origin checks of server.py)."""
        link = self.links.get(aid)
        rec = self.agents.get(aid)
        if not rec or not link or link.dead or not self.enabled():
            raise HubError('компьютер сейчас не в сети: проверь, что он включён и агент запущен')
        viewer = Viewer(conn, ip, None)
        with self.lock:
            if grant:
                if not valid() or (link.viewer and not link.viewer.dead):
                    raise HubError('MCP недоступен')
                viewer.grant = grant
                viewer.valid = valid
                viewer.audit = log
                grant['viewer'] = viewer
            old = link.viewer
            link.viewer = viewer
        if old:
            try:
                old.send_json({'t': 'bye', 'why': 'taken'})
            except OSError:
                pass
            old.close()
        reader = wsutil.Reader(require_mask=True, limit=MAX_TEXT + 4096)
        started = time.time()
        log(f"быстрый рабочий стол: открыт «{rec['name']}» с адреса {ip}")
        try:
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            conn.settimeout(1)
            self._viewer_loop(viewer, link, reader, valid, started, max_seconds)
        except (OSError, ValueError, wsutil.WSError):
            pass
        finally:
            viewer.dead = True
            with self.lock:
                if link.viewer is viewer:
                    link.viewer = None
                    try:
                        link.send_json({'t': 'close'})
                    except OSError:
                        pass
            viewer.close()
            secs = int(time.time() - started)
            log(f"быстрый рабочий стол: «{rec['name']}» закрыт (длился {secs // 60} мин {secs % 60} с)")

    def _viewer_loop(self, viewer, link, reader, valid, started, max_seconds):
        conn = viewer.conn
        checked = last_ping = last_in = time.time()
        while not viewer.dead and not link.dead and link.viewer is viewer:
            now = time.time()
            if viewer.grant and not valid():
                return
            if now - started > max_seconds:
                viewer.send_json({'t': 'bye', 'why': 'limit'})
                return
            if now - checked > 10:
                if not valid():
                    viewer.send_json({'t': 'bye', 'why': 'auth'})
                    return
                checked = now
            if now - last_ping > PING_EVERY:
                viewer._send(wsutil.encode(b'', wsutil.OP_PING))
                last_ping = now
            if now - last_in > DEAD_AFTER:
                return
            if not viewer.opened and now - started > 15:
                return
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                return
            last_in = time.time()
            for op, data in reader.feed(chunk):
                if op == wsutil.OP_CLOSE:
                    return
                if op == wsutil.OP_PING:
                    viewer._send(wsutil.encode(data, wsutil.OP_PONG))
                elif op == wsutil.OP_TEXT:
                    self._from_viewer(viewer, link, data)
                elif op == wsutil.OP_BIN:
                    raise ValueError('зритель не отправляет двоичные данные')

    def _from_viewer(self, viewer, link, data):
        try:
            msg = json.loads(data)
        except ValueError:
            raise ValueError('не JSON')
        if not isinstance(msg, dict):
            raise ValueError('не объект')
        t = msg.get('t')
        if t == 'open':
            if viewer.opened:
                return
            codecs = [c for c in (msg.get('codecs') or []) if c in CODECS]
            if not codecs:
                raise ValueError('нет кодеков')
            out = {'t': 'open', 'sid': viewer.sid, 'codecs': codecs, 'q': msg.get('q') if msg.get('q') in ('auto', 'fast', 'balanced', 'sharp') else 'auto',
                   'w': clean(msg.get('w'), 'int', 0), 'h': clean(msg.get('h'), 'int', 0), 'dpr': msg.get('dpr') if isinstance(msg.get('dpr'), (int, float)) else 1,
                   'mon': clean(msg.get('mon'), 'int', 0)}
            if viewer.grant:
                ttl = int(viewer.grant['deadline'] - time.monotonic())
                if ttl < 1 or not viewer.valid():
                    raise ValueError('MCP истёк')
                out.update(codecs=['jpeg'], q='fast', mon=0, mcp=dict(access=viewer.grant['access'],ttl=ttl))
            viewer.opened = True
            link.send_json(out)
            return
        if viewer.grant:
            if not viewer.consented or not viewer.valid():
                return
            if t != 'ack' and (viewer.grant['access'] != 'control' or t not in ('key','ptr')):
                return
        spec = VIEWER_MSG.get(t)
        if spec is None or not viewer.opened:
            return
        for field in VIEWER_REQUIRED.get(t, ()):
            if field not in msg:
                return
        clean_msg = {'t': t}
        for field, ok in spec.items():
            if field in msg:
                if not ok(msg[field]):
                    return
                clean_msg[field] = msg[field]
        if t == 'ping':                                  # the round trip to the agent is measured by the viewer through it
            clean_msg['sid'] = viewer.sid
        link.send_json(clean_msg)
