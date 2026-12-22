"""The agent: keeps one outgoing connection to Rack Live and, while someone watches, streams the screen and applies the input.

Connection rules (see wsclient.py): TLS is always verified; the server must prove it knows the shared secret BEFORE the agent says anything else;
a refused or revoked binding ends the loop instead of retrying forever; nothing falls back to a plain connection.

One viewer at a time. While nobody watches, nothing is captured and nothing is encoded."""
import base64
import hashlib
import hmac
import json
import os
import platform as _platform
import secrets
import socket
import threading
import time

from . import VERSION, consent, proto, source as src
from .wsclient import Conn, ConnectError

WINDOW_FRAMES = 6                # frames the viewer may be behind before the encoder is made to wait
MIN_WINDOW_BYTES = 192 * 1024
CLIP_LIMIT = 262144


class Fatal(Exception):
    """not worth retrying: wrong binding, revoked, incompatible"""


def info_of(platform, encoders, ffmpeg, extra=None):
    host = socket.gethostname()
    try:
        screens = [{'w': s['w'], 'h': s['h'], 'x': s['x'], 'y': s['y'], 'primary': s['primary']} for s in platform.screens()]
    except Exception:
        screens = []
    codecs = (['h264'] if any(e.startswith('h264') or e == 'libx264' for e in encoders) else []) + (['jpeg'] if 'mjpeg' in encoders else [])
    info = {'host': host, 'os': f'{_platform.system()} {_platform.release()}', 'ver': VERSION, 'py': _platform.python_version(),
            'screens': screens, 'codecs': codecs, 'enc': next((e for e in encoders if e != 'mjpeg'), ''), 'ffmpeg': bool(ffmpeg) and 'yes' or 'no',
            'caps': {'clip': True, 'unicode': True, 'cad': False, 'wheel': True, 'login_screen': bool(getattr(platform, 'service', False)), 'mcp_consent': consent.supported(platform)}}
    if getattr(platform, 'service', False):
        info['mode'] = 'service'
    info.update(extra or {})
    return info


class Session:
    """what runs while one viewer is connected"""

    def __init__(self, agent, opts, approval=None):
        self.agent, self.opts = agent, opts
        self.approval = approval
        self.sid = str(opts.get('sid') or '')
        self.stop_event = threading.Event()
        self.cond = threading.Condition()
        self.sent = 0
        self.acked = 0
        self.inflight_bytes = 0
        self.sizes = {}                       # seq → bytes, to account for what an ack frees
        self.source = None
        self.thread = None
        self.level = opts.get('q') if opts.get('q') in src.PROFILES else 'balanced'
        self.mon = int(opts.get('mon') or 0)
        self.screen = None
        self.stream_w = self.stream_h = 0
        self.codec = None
        self.frames = self.bytes_out = 0
        self.t0 = time.monotonic()
        self.last_stat = (time.monotonic(), 0, 0)
        self.generation = 0
        self.clip_seen = None
        self.clip_hash = None
        self.window_bytes = MIN_WINDOW_BYTES
        self.inputs = self.input_errors = 0
        self.input_notice = 0
        self.desktop_name = None
        self.watching = False
        self.lifecycle = threading.RLock()
        self.service_failures = 0
        self.duplication_losses = 0

    def active(self):
        return not self.stop_event.is_set() and (self.approval is None or self.approval.active())

    # ── lifecycle ──
    def start(self):
        with self.lifecycle:
            if self.active():
                self._start()

    def _start(self):
        self.generation += 1
        gen = self.generation
        self._stop_source()
        if self.agent.platform.name == 'macos' and self.approval is None:
            from .maccapture import ensure_display
            ensure_display()
        screens = self.agent.platform.screens()
        self.mon = max(0, min(self.mon, len(screens) - 1))
        self.screen = screens[self.mon]
        codecs = [c for c in self.opts.get('codecs') or [] if c in (self.agent.info.get('codecs') or [])]
        if not codecs:
            raise RuntimeError('нет общего видеокодека: на компьютере не найден ffmpeg или он не умеет кодировать' if not self.agent.info.get('codecs')
                               else 'этот браузер не умеет показывать доступные кодеки')
        self.codec = 'h264' if 'h264' in codecs else 'jpeg'
        max_w, max_fps, mbit = src.PROFILES[self.level]
        if self.codec == 'jpeg':
            max_fps, mbit = min(max_fps, 15), 0
        out_w, out_h = src.target_size(self.screen['w'], self.screen['h'], max_w)
        fps = max_fps
        self.stream_w, self.stream_h = out_w, out_h
        self.window_bytes = max(MIN_WINDOW_BYTES, int(mbit * 1_000_000 / 8 * 0.3))
        self.source = self.agent.make_source(self.codec, self.screen, self.mon, out_w, out_h, fps, mbit)
        self.source.start()
        self.sent = self.acked = self.inflight_bytes = 0
        self.sizes = {}
        self.thread = threading.Thread(target=self._pump, args=(gen, self.source), daemon=True, name='rl-pump')
        self.thread.start()
        if self.agent.platform.service and not self.watching:
            self.watching = True
            self.desktop_name = self.agent.platform.input_desktop_name()
            threading.Thread(target=self._watch_desktop, daemon=True, name='rl-desktop').start()

    def _watch_desktop(self):
        """the lock screen / UAC prompt is another desktop: when the input desktop changes, capture it from there (a new ffmpeg on that desktop) and tell the viewer"""
        while not self.stop_event.is_set():
            time.sleep(0.4)
            try:
                name = self.agent.platform.input_desktop_name()
            except Exception:
                continue
            if name and name != self.desktop_name and not self.stop_event.is_set():
                self.agent.log(f'рабочий стол: {self.desktop_name} → {name}')
                self.desktop_name = name
                self.agent.send({'t': 'desktop', 'name': name, 'sid': self.sid})
                self.agent.capture_fails.pop(self.mon, None)
                self.restart()

    def _stop_source(self):
        s, self.source = self.source, None
        if s:
            s.stop()

    def stop(self):
        self.stop_event.set()
        if self.approval:
            self.approval.close()
        with self.lifecycle:
            self.generation += 1
            self._stop_source()
        with self.cond:
            self.cond.notify_all()
        self.agent.platform.release_all()

    def restart(self, expected_generation=None):
        try:
            with self.lifecycle:
                if not self.active() or (expected_generation is not None and expected_generation != self.generation):
                    return
                self._start()
        except Exception as e:
            self.agent.send({'t': 'err', 'msg': str(e)[:200], 'fatal': True})

    # ── the frame pump ──
    def _window_open(self):
        return (self.sent - self.acked) < WINDOW_FRAMES and self.inflight_bytes < self.window_bytes

    def _pump(self, gen, source):
        seq = 0
        sent_ready = False
        try:
            avcc = None
            for ev in source.events():
                if gen != self.generation or not self.active():
                    return
                kind = ev[0]
                if kind == 'config':
                    avcc = ev[1]
                    self._ready(avcc)
                    sent_ready = True
                    continue
                if kind == 'image' and not sent_ready:
                    self._ready(None)
                    sent_ready = True
                with self.cond:                                    # the viewer is behind: stop reading — the encoder blocks and the capture skips frames
                    while not self._window_open() and not self.stop_event.is_set() and gen == self.generation:
                        self.cond.wait(0.05)
                if gen != self.generation or not self.active():
                    return
                if kind == 'frame':
                    _, key, ms, data = ev
                    frame = proto.pack_frame(proto.KIND_VIDEO, key, seq, ms, data)
                else:
                    ms = int((time.monotonic() - self.t0) * 1000)
                    frame = proto.pack_frame(proto.KIND_IMAGE, True, seq, ms, ev[1])
                conn = self.agent.conn
                if conn is None:
                    return
                conn.send(frame)
                with self.cond:
                    self.sizes[seq] = len(frame)
                    self.inflight_bytes += len(frame)
                    self.sent += 1
                seq += 1
                self.frames += 1
                if seq >= 30:
                    self.service_failures = 0
                    self.duplication_losses = 0
                self.agent.capture_fails.pop(self.mon, None)
                self.bytes_out += len(frame)
                self._stat()
            if gen == self.generation and self.active():
                # Windows can tear down the old capture before the desktop watcher
                # sees Winlogon → Default (or vice versa). Retry even after frames
                # have already flowed, and let either thread win only once.
                if self.agent.platform.service:
                    if self.service_failures < 5:
                        self.service_failures += 1
                        self.agent.log('служебный захват прервался — жду переключение рабочего стола')
                        if not self.stop_event.wait(0.6):
                            self.restart(expected_generation=gen)
                    else:
                        self.agent.send({'t': 'err', 'msg': source.last_error() or 'захват экрана остановился', 'fatal': True})
                    return
                # Desktop Duplication loses its handle when Windows switches desktops.
                # Retain the session and its permissions, but never switch to a secure desktop.
                if self.agent.platform.name == 'windows' and '887a0026' in (source.last_error() or '').lower():
                    self.duplication_losses += 1
                    if self.duplication_losses <= 2:
                        if self.stop_event.wait(0.6) or gen != self.generation or not self.active():
                            return
                        if not self.agent.platform.locked():
                            if self.duplication_losses == 2:
                                self.agent.bad['ddagrab'] = time.time() + 900
                                self.agent.capture.pop(self.mon, None)
                            self.restart(expected_generation=gen)
                            return
                    self.agent.send({'t': 'err', 'msg': 'Windows сменила рабочий стол. Проверьте, что экран разблокирован, и подключитесь снова.', 'fatal': True})
                    return
                if seq == 0 and self.agent.platform.locked():
                    self.agent.send({'t': 'err', 'msg': 'Компьютер заблокирован или показывает экран входа. Разблокируй его на самом ПК: с телефона экран входа и запросы UAC недоступны.', 'fatal': True})
                    return
                if seq == 0 and self.agent.capture_failed(self.mon):
                    self.restart()
                    return
                why = source.last_error() or 'захват экрана остановился'
                self.agent.send({'t': 'err', 'msg': why, 'fatal': True})
        except OSError:
            pass
        except Exception as e:
            if gen == self.generation and self.active():
                self.agent.log('поток кадров остановлен: ' + repr(e))
                self.agent.send({'t': 'err', 'msg': 'сбой потока видео: ' + str(e)[:120], 'fatal': True})

    def _ready(self, avcc):
        if not self.active():
            return
        msg = {'t': 'ready', 'sid': self.sid, 'g': self.generation, 'codec': self.codec, 'w': self.stream_w, 'h': self.stream_h, 'q': self.level, 'mon': self.mon,
               'mons': [{'w': s['w'], 'h': s['h'], 'primary': s['primary']} for s in self.agent.platform.screens()],
               'platform': self.agent.platform.name, 'enc': self.agent.info.get('enc', ''), 'caps': self.agent.info.get('caps')}
        if self.approval:
            msg['mcp'] = {'access': self.approval.access, 'consent': True}
            msg['caps'] = dict(msg['caps'] or {}, clip=False, login_screen=False)
        if avcc is not None:
            msg['avcc'] = base64.b64encode(avcc).decode()
            msg['avc'] = proto.avc_codec_string(avcc)
        self.agent.send(msg)

    def _stat(self):
        now = time.monotonic()
        t, f0, b0 = self.last_stat
        if now - t >= 2:
            self.agent.send({'t': 'stat', 'fps': round((self.frames - f0) / (now - t), 1), 'kbps': int((self.bytes_out - b0) * 8 / 1000 / (now - t)),
                             'in': self.inputs, 'inerr': self.input_errors, 'sid': self.sid})
            self.last_stat = (now, self.frames, self.bytes_out)

    def ack(self, seq):
        with self.cond:
            if seq >= self.acked:
                for s in [k for k in self.sizes if k <= seq]:
                    self.inflight_bytes -= self.sizes.pop(s)
                self.acked = seq + 1
            self.cond.notify_all()

    # ── input ──
    def to_desktop(self, x, y):
        s = self.screen
        if not s or not self.stream_w or not self.stream_h:
            return None
        x = max(0, min(self.stream_w - 1, x))
        y = max(0, min(self.stream_h - 1, y))
        return s['x'] + x * s['w'] / self.stream_w, s['y'] + y * s['h'] / self.stream_h

    def apply(self, what, fn):
        """one input event: a refusal by the system (an elevated window, the lock screen) is counted and reported, it must not end the connection"""
        if not self.active() or (self.approval and self.approval.access != 'control'):
            return
        try:
            fn()
            self.inputs += 1
        except OSError as e:
            self.input_errors += 1
            if self.input_errors <= 3 or self.input_errors % 50 == 0:
                self.agent.log(f'ввод ({what}) не принят: {e} (всего ошибок {self.input_errors})')
            if time.monotonic() - self.input_notice > 10:
                self.input_notice = time.monotonic()
                self.agent.send({'t': 'err', 'msg': 'Windows не принял ввод: ' + str(e)[:120], 'fatal': False})

    def pointer(self, x, y, mask):
        pos = self.to_desktop(x, y)
        if pos:
            self.agent.platform.pointer(pos[0], pos[1], mask)

    def clipboard_tick(self):
        if self.approval:
            return
        p = self.agent.platform
        seq = p.clip_seq()
        if seq is not None and seq == self.clip_seen:
            return
        text = p.clip_get()
        self.clip_seen = seq
        if text is None:
            return
        digest = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()
        if digest != self.clip_hash:
            first = self.clip_hash is None
            self.clip_hash = digest
            if not first and text and len(text) <= CLIP_LIMIT:
                self.agent.send({'t': 'clip', 'text': text})

    def set_clipboard(self, text):
        self.clip_hash = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()
        self.agent.platform.clip_set(text)
        self.clip_seen = self.agent.platform.clip_seq()


class Agent:
    def __init__(self, cfg, platform, ffmpeg=None, encoders=None, log=print, source_factory=None):
        self.cfg, self.platform, self.log = cfg, platform, log
        self.ffmpeg = ffmpeg
        self.encoders = encoders if encoders is not None else (src.available_encoders(ffmpeg) if ffmpeg else [])
        self.encoder = None
        self.capture = {}                 # screen index → (how to grab it, when it was chosen); chosen again after a while
        self.capture_fails = {}           # screen index → starts in a row that gave no picture
        self.bad = {}                     # capture method → time until which it is not tried (Desktop Duplication is refused now and then)
        self.info = info_of(platform, self.encoders, ffmpeg)
        self.conn = None
        self.session = None
        self.pending_consent = None
        self.source_factory = source_factory
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()

    def prepare(self):
        """before the first connection: find the encoder that really starts here (a probe can take seconds — never during a session)"""
        if self.source_factory or not self.ffmpeg:
            return
        self.encoder = src.pick_encoder(self.ffmpeg, self.platform.name, self.encoders, prefer=self.cfg.get('encoder'))
        codecs = (['h264'] if self.encoder else []) + (['jpeg'] if 'mjpeg' in self.encoders else [])
        self.info['codecs'] = codecs
        self.info['enc'] = self.encoder or ''
        self.log(f"ffmpeg: кодер {self.encoder or 'H.264 недоступен'}; режимы: {', '.join(codecs) or 'нет'}")

    # ── sending ──
    def send(self, obj):
        conn = self.conn
        if conn:
            try:
                conn.send_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))
            except OSError:
                pass

    # ── sources ──
    def make_source(self, codec, screen, index, out_w, out_h, fps, mbit):
        if self.source_factory:
            return self.source_factory(codec, screen, index, out_w, out_h, fps, mbit)
        if not self.ffmpeg:
            raise RuntimeError('ffmpeg не найден — установи агента заново')
        if self.platform.name == 'macos':
            from .maccapture import MacCaptureSource
            rate = min(fps, 15)
            cmd = src.build_command(self.ffmpeg, 'linux', codec, self.encoder, index, screen, out_w, out_h, rate, mbit)
            start = cmd.index('-f', cmd.index('-fflags'))
            end = cmd.index('-vf', start)
            cmd[start:end] = ['-f', 'image2pipe', '-vcodec', 'mjpeg', '-framerate', str(rate), '-i', 'pipe:0']
            self.log('захват macOS: Core Graphics')
            return MacCaptureSource(src.FFmpegSource(cmd, codec, self.log, stdin_pipe=True), index, rate, self.log)
        if codec == 'h264' and not self.encoder:
            raise RuntimeError('ни один H.264-кодер не запустился на этом компьютере')
        desktop = None
        if self.platform.service:
            # the system service captures with GDI on the desktop that is shown now (Default / Winlogon); Desktop Duplication cannot see the secure desktop
            entry = ('gdigrab', time.time())
            desktop = self.platform.capture_desktop()
        else:
            entry = self.capture.get(index)
        if not entry or time.time() - entry[1] > 300:
            skip = {m for m, until in self.bad.items() if until > time.time()}
            method = src.pick_capture(self.ffmpeg, self.platform.name, index, screen, skip=skip)
            self.log(f'захват экрана {index}: {method or "стандартный"}')
            if method is None and self.platform.locked():
                raise RuntimeError('Компьютер заблокирован или показывает экран входа. Разблокируй его на самом ПК: с телефона экран входа и запросы UAC недоступны. '
                                   'Чтобы такого не было, на ПК можно отключить блокировку при бездействии (Параметры → Учётные записи → Варианты входа → «Требовать вход» → «Никогда») '
                                   'или поставить служебный режим агента.')
            if method is None and self.platform.name == 'windows':
                raise RuntimeError('Windows не даёт захватить экран: ddagrab и gdigrab отклонены (экран заблокирован или сеанс не интерактивный?)')
            self.capture[index] = entry = (method, time.time())
        cmd = src.build_command(self.ffmpeg, self.platform.name, codec, self.encoder, index, screen, out_w, out_h, fps, mbit, avf_index=self.cfg.get('avf_index'),
                                method=entry[0])
        return src.FFmpegSource(cmd, codec, self.log, desktop=desktop)

    def capture_failed(self, index):
        """the capture produced nothing. The first time: try again in a moment (a capture that was just stopped may still hold the screen). The second
        time on Windows: Desktop Duplication (ddagrab) is refused now and then (another capturing program, a secure desktop) while GDI capture keeps
        working — avoid ddagrab for 15 minutes. False when there is nothing else to try."""
        n = self.capture_fails.get(index, 0) + 1
        self.capture_fails[index] = n
        entry = self.capture.get(index)
        if n == 1:
            self.capture.pop(index, None)
            self.log('захват не запустился — повторяю через секунду')
            time.sleep(1.2)
            return True
        if n == 2 and self.platform.name == 'windows' and entry and entry[0] == 'ddagrab':
            self.bad['ddagrab'] = time.time() + 900
            self.capture.pop(index, None)
            self.log('ddagrab отказал дважды — переключаюсь на gdigrab на 15 минут')
            return True
        return False

    # ── the loop ──
    def run_forever(self):
        delay, failures = 2, 0
        while not self.stop_flag.is_set():
            started = time.monotonic()
            try:
                self.run_once()
                delay, failures = 2, 0
            except Fatal as e:
                self.log('остановлено: ' + str(e))
                return str(e)
            except ConnectError as e:
                failures += 1
                self.log(f'нет подключения: {e}')
            except OSError as e:
                failures += 1
                self.log(f'связь прервалась: {e}')
            if time.monotonic() - started > 60:          # a long good connection resets the back-off
                delay = 2
            self.stop_flag.wait(delay)
            delay = min(delay * 2, 60)

    def run_once(self):
        cfg = self.cfg
        conn = Conn(cfg['server'].rstrip('/').replace('https://', 'wss://', 1).replace('http://', 'ws://', 1) + '/api/rdagent/ws',
                    allow_insecure=bool(cfg.get('allow_insecure')), ca_file=cfg.get('ca_file') or None)
        conn.connect()
        self.conn = conn
        try:
            self._handshake(conn)
            self.log('подключён к Rack Live')
            self._serve(conn)
        finally:
            self.conn = None
            self._end_session()
            conn.close()

    def _handshake(self, conn):
        first = conn.recv(10)
        if not first:
            raise ConnectError('сервер молчит')
        hello = json.loads(first[1])
        if hello.get('t') != 'hello' or int(hello.get('proto') or 0) != proto.PROTO:
            raise Fatal('версия протокола сервера не подходит — обнови агента или Rack Live')
        snonce, cnonce = str(hello.get('nonce') or ''), secrets.token_hex(16)
        if not snonce:
            raise ConnectError('сервер не прислал одноразовое число')
        aid, secret = self.cfg['id'], self.cfg['secret']
        conn.send_text(json.dumps({'t': 'auth', 'id': aid, 'cnonce': cnonce, 'proto': proto.PROTO, 'info': self.info,
                                   'proof': proto.sign(secret, 'agt', aid, snonce, cnonce)}))
        answer = conn.recv(10)
        if not answer:
            raise ConnectError('сервер не ответил на вход')
        msg = json.loads(answer[1])
        if msg.get('t') == 'deny':
            if msg.get('reason') in ('denied',):
                raise Fatal('Rack Live не принял этого агента: привязка удалена или отключена. Привяжи компьютер заново')
            raise Fatal('Rack Live отказал в подключении: ' + str(msg.get('reason')))
        good = proto.sign(secret, 'srv', aid, snonce, cnonce)
        if msg.get('t') != 'ok' or not hmac.compare_digest(good, str(msg.get('proof') or '')):
            raise Fatal('сервер не доказал, что знает общий секрет — подключение прервано (возможна подмена сервера)')

    def _serve(self, conn):
        last_clip = 0
        while not self.stop_flag.is_set():
            got = conn.recv(0.25)
            if not got:
                self._advance_consent()
            now = time.monotonic()
            if self.session and now - last_clip > 0.7:
                last_clip = now
                try:
                    self.session.clipboard_tick()
                except Exception as e:
                    self.log('буфер обмена: ' + str(e))
            if not got:
                continue
            op, data = got
            if op != 1:
                continue
            try:
                msg = json.loads(data)
            except ValueError:
                continue
            self.handle(msg)

    def _end_session(self):
        pending, self.pending_consent = self.pending_consent, None
        if pending:
            pending[1].close()
        s, self.session = self.session, None
        if s:
            s.stop()
            self.platform.awake(False)

    def _consent_error(self, sid, code):
        messages = {
            'mcp_denied': 'Владелец компьютера не подтвердил помощь MCP или сеанс недоступен.',
            'mcp_expired': 'Истёк срок разрешения помощи MCP.',
            'mcp_stopped': 'Помощь MCP прекращена на компьютере.',
        }
        self.log(messages[code])
        self.send({'t': 'err', 'sid': sid, 'code': code, 'msg': messages[code], 'fatal': True})

    def _start_session(self, msg, approval=None):
        self.session = s = Session(self, msg, approval)
        try:
            s.start()
            self.platform.awake(True)
            if not approval:
                self.platform.wake_display()
        except Exception as e:
            self.log('сеанс не начался: ' + str(e))
            self.send({'t': 'err', 'sid': s.sid, 'msg': str(e)[:200], 'fatal': True})
            self._end_session()

    def _advance_consent(self):
        if self.pending_consent:
            msg, approval = self.pending_consent
            state = approval.poll()
            if state == 'pending':
                return
            self.pending_consent = None
            if state == 'approved':
                self._start_session(msg, approval)
            else:
                approval.close()
                self._consent_error(msg.get('sid'), state)
        s = self.session
        if s and s.approval:
            state = s.approval.poll()
            if state != 'approved':
                self._end_session()
                self._consent_error(s.sid, state)

    def handle(self, msg):
        t = msg.get('t')
        # A close or replacement received while the local prompt is pending must
        # cancel it, even if the owner happened to click Yes just before it arrived.
        waiting = self.pending_consent is not None
        if t not in ('open', 'close', 'revoked', 'replaced'):
            self._advance_consent()
            if waiting:
                return  # do not replay input that arrived while asking permission
        s = self.session
        if t == 'open':
            self._end_session()
            if 'mcp' in msg:
                try:
                    approval = consent.Consent(self.platform, msg['mcp'])
                except (OSError, ValueError):
                    self._consent_error(msg.get('sid'), 'mcp_denied')
                    return
                self.pending_consent = (msg, approval)
            else:
                self._start_session(msg)
        elif t == 'close':
            self._end_session()
        elif t in ('revoked',):
            raise Fatal('привязка этого компьютера удалена в Rack Live')
        elif t == 'replaced':
            raise OSError('это же устройство подключилось ещё раз')
        elif s is None:
            return
        elif t == 'ptr':
            s.apply('мышь', lambda: s.pointer(msg['x'], msg['y'], msg['m']))
        elif t == 'key':
            s.apply('клавиша', lambda: self.platform.key(msg['k'], msg.get('c'), msg['d']))
        elif t == 'ack':
            if msg.get('g', s.generation) == s.generation:
                s.ack(msg['seq'])
        elif t == 'clip':
            if s.approval:
                return
            s.apply('буфер', lambda: s.set_clipboard(msg['text']))
        elif t == 'cliprq':
            if s.approval:
                return
            text = self.platform.clip_get()
            if text:
                self.send({'t': 'clip', 'text': text[:CLIP_LIMIT]})
        elif t == 'ping':
            self.send({'t': 'pong', 'n': msg.get('n'), 'sid': s.sid})
        elif t == 'q':
            if msg['level'] != s.level:
                s.level = msg['level'] if msg['level'] in src.PROFILES else 'balanced'
                s.restart()
        elif t == 'mon':
            s.mon = msg['i']
            s.restart()
        elif t == 'kf':
            s.restart()
        elif t == 'cad':
            self.send({'t': 'err', 'msg': 'Ctrl+Alt+Del недоступно в быстром режиме (его нельзя отправить из сеанса пользователя). Используй режим VNC.', 'fatal': False})
