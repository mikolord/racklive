"""Screen capture + encoding. The engine is ffmpeg (hardware encoders when the machine has them, libx264 otherwise); this module only builds its
command line, supervises the process and turns its pipe into whole frames. Nothing here talks to the network."""
import os
import queue
import re
import subprocess
import sys
import threading
import time

from . import demux

PROFILES = {            # name → (max width, max fps, Mbit/s)
    'fast': (1280, 30, 2.5),
    'balanced': (1920, 60, 8.0),
    'sharp': (2560, 45, 16.0),
}
ENCODER_ORDER = {          # libx264 first: its stream carries the reorder information (num_reorder_frames=0) that browsers' decoders need to show every frame
    'windows': ['libx264', 'h264_nvenc', 'h264_qsv', 'h264_amf'],      # AMF's stream has none: Chromium held back all but a few frames (measured, 13 of 180)
    'macos': ['libx264', 'h264_videotoolbox'],
    'linux': ['libx264'],
}
NO_WINDOW = 0x08000000 if sys.platform == 'win32' else 0


def even(n):
    return max(2, int(n) // 2 * 2)


def target_size(src_w, src_h, max_w):
    """the picture sent: not larger than the profile allows, never enlarged, even sides (H.264)"""
    w = min(src_w, max_w)
    h = src_h * w / src_w
    return even(w), even(h)


def encoder_args(enc, mbit, fps):
    bps = int(mbit * 1_000_000)
    gop = max(15, int(fps * 2))
    base = ['-b:v', str(bps), '-maxrate', str(bps), '-bufsize', str(max(bps // max(fps, 1) * 2, 100_000)), '-g', str(gop), '-bf', '0']
    if enc == 'h264_nvenc':
        return ['-c:v', enc, '-preset', 'p1', '-tune', 'ull', '-rc', 'cbr', '-zerolatency', '1', '-profile:v', 'main'] + base
    if enc == 'h264_amf':
        return ['-c:v', enc, '-usage', 'ultralowlatency', '-quality', 'speed', '-rc', 'cbr', '-profile:v', 'main'] + base
    if enc == 'h264_qsv':
        return ['-c:v', enc, '-preset', 'veryfast', '-look_ahead', '0', '-profile:v', 'main'] + base
    if enc == 'h264_videotoolbox':
        return ['-c:v', enc, '-realtime', '1', '-prio_speed', '1', '-allow_sw', '0', '-profile:v', 'main'] + base
    if enc == 'libx264':
        return ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'main', '-pix_fmt', 'yuv420p'] + base
    raise ValueError('неизвестный кодер ' + enc)


def capture_args(platform, screen_index, screen, fps, avf_index=None, method=None):
    """(input arguments, filter chain that leaves a system-memory picture)"""
    if platform == 'windows':
        if method == 'gdigrab':      # slower (a CPU copy, ~20-25 fps at 1080p measured) but works where Desktop Duplication is refused
            return (['-f', 'gdigrab', '-framerate', str(fps), '-draw_mouse', '1', '-offset_x', str(screen['x']), '-offset_y', str(screen['y']),
                     '-video_size', f"{screen['w']}x{screen['h']}", '-i', 'desktop'], [])
        return (['-f', 'lavfi', '-i', f'ddagrab=output_idx={screen_index}:framerate={fps}:draw_mouse=1'], ['hwdownload', 'format=bgra'])
    if platform == 'macos':
        return (['-f', 'avfoundation', '-capture_cursor', '1', '-framerate', str(fps), '-pixel_format', 'nv12', '-i', f'{avf_index if avf_index is not None else screen_index}:none'], [])
    if platform == 'linux':
        return (['-f', 'x11grab', '-framerate', str(fps), '-video_size', f"{screen['w']}x{screen['h']}", '-draw_mouse', '1', '-i',
                 os.environ.get('DISPLAY', ':0') + f"+{screen['x']},{screen['y']}"], [])
    raise ValueError('платформа не поддерживается')


def build_command(ffmpeg, platform, codec, encoder, screen_index, screen, out_w, out_h, fps, mbit, avf_index=None, method=None):
    cap, flt = capture_args(platform, screen_index, screen, fps, avf_index, method)
    flt = list(flt)
    flt.append(f'scale={out_w}:{out_h}:flags=fast_bilinear')
    flt.append('format=yuv420p' if codec == 'jpeg' else 'format=nv12' if encoder != 'libx264' else 'format=yuv420p')
    if codec == 'jpeg':
        enc = ['-c:v', 'mjpeg', '-q:v', '6', '-pix_fmt', 'yuvj420p', '-f', 'mjpeg']
        flt[-1] = 'format=yuvj420p'
    else:
        enc = encoder_args(encoder, mbit, fps) + ['-f', 'flv', '-flvflags', 'no_duration_filesize']
    return ([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-fflags', 'nobuffer'] + cap + ['-vf', ','.join(flt), '-an', '-fps_mode', 'cfr']
            + enc + ['-flush_packets', '1', 'pipe:1'])


def available_encoders(ffmpeg, timeout=15):
    try:
        out = subprocess.run([ffmpeg, '-hide_banner', '-encoders'], capture_output=True, timeout=timeout, creationflags=NO_WINDOW).stdout.decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError):
        return []
    return [e for e in ('h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox', 'libx264', 'mjpeg') if re.search(r'\b' + e + r'\b', out)]


def probe_encoder(ffmpeg, enc, timeout=10):
    """does this encoder really start on this machine (a listed GPU encoder often fails without the right hardware or driver)?"""
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30', '-frames:v', '12',
           '-vf', 'format=nv12' if enc != 'libx264' else 'format=yuv420p'] + encoder_args(enc, 4, 30) + ['-f', 'null', '-']
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def probe_capture(ffmpeg, platform, screen_index, screen, method, timeout=12):
    """does this way of grabbing the screen work for the signed-in user right now? (Desktop Duplication is refused in some sessions)"""
    cap, flt = capture_args(platform, screen_index, screen, 10, None, method)
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin'] + cap + (['-vf', ','.join(flt)] if flt else []) + ['-frames:v', '3', '-f', 'null', '-']
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def pick_capture(ffmpeg, platform, screen_index, screen, probe=probe_capture, skip=()):
    for method in (['ddagrab', 'gdigrab'] if platform == 'windows' else [None]):
        if method in skip:
            continue
        if probe(ffmpeg, platform, screen_index, screen, method):
            return method
    return None


def pick_encoder(ffmpeg, platform, listed=None, probe=probe_encoder, prefer=None):
    listed = listed if listed is not None else available_encoders(ffmpeg)
    order = ENCODER_ORDER.get(platform, ['libx264'])
    if prefer in order:                                  # the owner's choice in agent.json ("encoder": "h264_amf")
        order = [prefer] + [e for e in order if e != prefer]
    for enc in order:
        if enc in listed and probe(ffmpeg, enc):
            return enc
    return None


class FFmpegSource:
    """one capture+encode process; iterating yields ('config', avcC) / ('frame', is_key, ms, data) / ('image', jpeg bytes)"""

    def __init__(self, cmd, codec, log=lambda t: None, desktop=None, stdin_pipe=False):
        self.stdin_pipe = stdin_pipe
        self.cmd, self.codec, self.log, self.desktop = cmd, codec, log, desktop
        self.proc = None
        self.dead = False
        self.errors = []

    def start(self):
        if self.desktop:                       # service mode: ffmpeg must run ON the desktop that is shown (Default, or Winlogon for the lock screen)
            from . import winservice
            self.proc = winservice.start_on_desktop(self.cmd, self.desktop)
        else:
            self.proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE if self.stdin_pipe else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, creationflags=NO_WINDOW)
        threading.Thread(target=self._drain_err, daemon=True).start()

    def _drain_err(self):
        for line in iter(self.proc.stderr.readline, b''):
            text = line.decode('utf-8', 'replace').strip()
            if text:
                self.errors.append(text)
                del self.errors[:-20]

    def events(self):
        parser = demux.FlvDemux() if self.codec == 'h264' else demux.JpegSplit()
        while not self.dead:
            data = os.read(self.proc.stdout.fileno(), 1 << 20)
            if not data:
                return
            if self.codec == 'h264':
                yield from parser.feed(data)
            else:
                for jpeg in parser.feed(data):
                    yield ('image', jpeg)

    def stop(self):
        self.dead = True
        p = self.proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(3)
        for s in (getattr(p, 'stdout', None), getattr(p, 'stderr', None)):
            try:
                s and s.close()
            except OSError:
                pass

    def last_error(self):
        return ' · '.join(self.errors[-3:])[:300]


class ReplaySource:
    """for tests: replays frames recorded in a file (see tools/rdstream_record.mjs), paced like a live capture.
    File: repeated records [kind u8 (0 config, 1 key, 2 delta)] [ms u32] [length u32] [data]."""

    def __init__(self, path, fps=30, loop=True):
        import struct
        self.records = []
        raw = open(path, 'rb').read()
        i = 0
        while i + 9 <= len(raw):
            kind, ms, n = struct.unpack('>BII', raw[i:i + 9])
            self.records.append((kind, ms, raw[i + 9:i + 9 + n]))
            i += 9 + n
        self.fps, self.loop, self.dead = fps, loop, False
        self.codec = 'h264'

    def start(self):
        pass

    def events(self):
        config = next(r for r in self.records if r[0] == 0)
        yield ('config', config[2])
        frames = [r for r in self.records if r[0] != 0]
        t0 = time.monotonic()
        n = 0
        while not self.dead:
            for kind, ms, data in frames:
                if self.dead:
                    return
                due = t0 + n / self.fps
                n += 1
                wait = due - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                yield ('frame', kind == 1, int((time.monotonic() - t0) * 1000), data)
            if not self.loop:
                return

    def stop(self):
        self.dead = True

    def last_error(self):
        return ''
