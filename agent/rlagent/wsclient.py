"""A small WebSocket client over TLS that never goes down quietly.

· wss:// is verified against the system certificate store (or against a CA file the owner pinned at binding time) and against the host name;
· there is no «verify=False» and no automatic fallback from wss:// to ws://; plain ws:// is accepted ONLY when the binding was explicitly made
  with --allow-insecure-lan AND the host is a loopback or private-network address."""
import base64
import ipaddress
import os
import select
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

try:
    from . import wsutil
except ImportError:                       # running from the source tree
    from rackd import wsutil


class ConnectError(Exception):
    pass


def is_private_host(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:
            ip = ipaddress.ip_address(socket.gethostbyname(host))
        except OSError:
            return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def tls_context(ca_file=None):
    ctx = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()
    if not ca_file and not ssl.get_default_verify_paths().cafile and os.path.exists('/etc/ssl/cert.pem'):
        ctx.load_verify_locations('/etc/ssl/cert.pem')                    # a bundled Python on macOS has no store of its own
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


class Conn:
    def __init__(self, url, allow_insecure=False, ca_file=None, connect_timeout=15, limit=16 << 20, headers=None):
        self.url = urlsplit(url)
        if self.url.scheme not in ('wss', 'ws'):
            raise ConnectError('адрес должен начинаться с wss://')
        if self.url.scheme == 'ws':
            if not allow_insecure:
                raise ConnectError('незащищённое соединение запрещено: нужен адрес https:// (wss://)')
            if not is_private_host(self.url.hostname or ''):
                raise ConnectError('незащищённое соединение допустимо только для адресов домашней сети')
        self.ca_file, self.timeout = ca_file, connect_timeout
        self.headers = dict(headers or {})
        self.sock = None
        self.reader = wsutil.Reader(forbid_mask=True, limit=limit)
        self.wlock = threading.Lock()
        self.pending = []
        self.closed = False
        self.sent = self.received = 0

    def connect(self):
        host, port = self.url.hostname, self.url.port or (443 if self.url.scheme == 'wss' else 80)
        try:
            raw = socket.create_connection((host, port), timeout=self.timeout)
        except OSError as e:
            raise ConnectError(f'нет связи с сервером ({e.__class__.__name__})')
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        try:
            if self.url.scheme == 'wss':
                try:
                    self.sock = tls_context(self.ca_file).wrap_socket(raw, server_hostname=host)
                except ssl.SSLCertVerificationError as e:
                    raw.close()
                    raise ConnectError('сертификат сервера не прошёл проверку: ' + str(e.verify_message or e))
                except ssl.SSLError as e:
                    raw.close()
                    raise ConnectError('ошибка TLS: ' + str(e))
            else:
                self.sock = raw
            key = base64.b64encode(os.urandom(16)).decode()
            path = (self.url.path or '/') + ('?' + self.url.query if self.url.query else '')
            req = (f'GET {path} HTTP/1.1\r\nHost: {self.url.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                   f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: RackLiveAgent\r\n'
                   + ''.join(f'{k}: {v}\r\n' for k, v in self.headers.items()) + '\r\n')
            self.sock.sendall(req.encode())
            head = b''
            self.sock.settimeout(self.timeout)
            while b'\r\n\r\n' not in head:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise ConnectError('сервер закрыл соединение')
                head += chunk
                if len(head) > 16384:
                    raise ConnectError('слишком длинный ответ сервера')
            head, _, rest = head.partition(b'\r\n\r\n')
            lines = head.decode('latin-1').split('\r\n')
            if ' 101 ' not in lines[0] + ' ':
                raise ConnectError('сервер не принял соединение: ' + lines[0][:80])
            headers = {l.split(':', 1)[0].strip().lower(): l.split(':', 1)[1].strip() for l in lines[1:] if ':' in l}
            if headers.get('sec-websocket-accept') != wsutil.accept_key(key):
                raise ConnectError('сервер не подтвердил WebSocket — это не Rack Live')
            if rest:
                self.pending = self.reader.feed(rest)
            self.sock.settimeout(30)              # a write that makes no progress for 30 s is a dead link; reads are guarded by select()
        except Exception:
            self.close()
            raise

    def send(self, payload, op=wsutil.OP_BIN):
        data = wsutil.encode(payload, op, mask=True)
        with self.wlock:
            if self.closed:
                raise OSError('closed')
            self.sock.sendall(data)
            self.sent += len(data)

    def send_text(self, text):
        self.send(text.encode('utf-8') if isinstance(text, str) else text, wsutil.OP_TEXT)

    def recv(self, timeout=1.0):
        """one message (op, data), or None on timeout; ping/pong are answered here; raises OSError when the peer is gone"""
        while True:
            if self.pending:
                op, data = self.pending.pop(0)
            else:
                ready = (hasattr(self.sock, 'pending') and self.sock.pending() > 0) or select.select([self.sock], [], [], timeout)[0]
                if not ready:
                    return None
                chunk = self.sock.recv(262144)
                if not chunk:
                    raise OSError('соединение закрыто')
                self.received += len(chunk)
                self.pending = self.reader.feed(chunk)
                if not self.pending:
                    continue
                op, data = self.pending.pop(0)
            if op == wsutil.OP_PING:
                self.send(data, wsutil.OP_PONG)
                continue
            if op == wsutil.OP_PONG:
                continue
            if op == wsutil.OP_CLOSE:
                raise OSError('сервер закрыл соединение')
            return op, data

    def close(self):
        self.closed = True
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
