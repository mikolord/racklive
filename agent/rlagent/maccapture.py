"""macOS capture using Core Graphics; JPEG frames feed the existing encoder."""
import ctypes
import os
import threading
import subprocess
import time

cg = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
cf = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
io = ctypes.CDLL('/System/Library/Frameworks/ImageIO.framework/ImageIO')
P = ctypes.c_void_p
cg.CGGetActiveDisplayList.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
class Point(ctypes.Structure): _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]
class Size(ctypes.Structure): _fields_ = [('w', ctypes.c_double), ('h', ctypes.c_double)]
class Rect(ctypes.Structure): _fields_ = [('origin', Point), ('size', Size)]
cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]; cg.CGDisplayBounds.restype = Rect
cg.CGMainDisplayID.restype = ctypes.c_uint32
cg.CGDisplayCreateImage.argtypes = [ctypes.c_uint32]; cg.CGDisplayCreateImage.restype = P
cf.CFRelease.argtypes = [P]
cf.CFDataCreateMutable.argtypes = [P, ctypes.c_long]; cf.CFDataCreateMutable.restype = P
cf.CFDataGetLength.argtypes = [P]; cf.CFDataGetLength.restype = ctypes.c_long
cf.CFDataGetBytePtr.argtypes = [P]; cf.CFDataGetBytePtr.restype = P
cf.CFStringCreateWithCString.argtypes = [P, ctypes.c_char_p, ctypes.c_uint32]; cf.CFStringCreateWithCString.restype = P
io.CGImageDestinationCreateWithData.argtypes = [P, P, ctypes.c_size_t, P]; io.CGImageDestinationCreateWithData.restype = P
io.CGImageDestinationAddImage.argtypes = [P, P, P]
io.CGImageDestinationFinalize.argtypes = [P]; io.CGImageDestinationFinalize.restype = ctypes.c_bool

def ensure_display():
    """Wake a sleeping display only on an explicit desktop request, before sizing the stream."""
    def available():
        count = ctypes.c_uint32()
        ids = (ctypes.c_uint32 * 16)()
        return cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count)) == 0 and count.value > 0
    if available():
        return
    try:
        # Temporary user activity assertion. No changes to power or lock preferences.
        subprocess.run(['/usr/bin/caffeinate', '-u', '-t', '1'], timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass
    for _ in range(25):
        if available():
            return
        time.sleep(.2)
    raise RuntimeError('На Mac нет активного дисплея. Проверьте подключение и питание монитора.')


def display_id(index):
    ids = (ctypes.c_uint32 * 16)(); count = ctypes.c_uint32()
    if cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count)) != 0 or not count.value:
        raise RuntimeError('Экран не найден')
    main = cg.CGMainDisplayID()
    displays = list(ids[:count.value]); displays.sort(key=lambda i: (i != main, cg.CGDisplayBounds(i).origin.x, cg.CGDisplayBounds(i).origin.y))
    if index >= len(displays): raise RuntimeError('Экран больше не подключён')
    return displays[index]

def capture_jpeg(display):
    image = cg.CGDisplayCreateImage(display)
    if not image: raise RuntimeError('macOS не разрешила запись экрана')
    data = kind = dest = None
    try:
        data = cf.CFDataCreateMutable(None, 0)
        kind = cf.CFStringCreateWithCString(None, b'public.jpeg', 0x08000100)
        if not data or not kind: raise RuntimeError('Не удалось подготовить кадр')
        dest = io.CGImageDestinationCreateWithData(data, kind, 1, None)
        if not dest: raise RuntimeError('Не удалось создать JPEG')
        io.CGImageDestinationAddImage(dest, image, None)
        if not io.CGImageDestinationFinalize(dest): raise RuntimeError('Не удалось кодировать кадр')
        return ctypes.string_at(cf.CFDataGetBytePtr(data), cf.CFDataGetLength(data))
    finally:
        for item in (dest, kind, data, image):
            if item: cf.CFRelease(item)

class MacCaptureSource:
    def __init__(self, encoder, index, fps, log):
        self.encoder, self.index, self.fps, self.log = encoder, index, min(fps, 15), log
        self.dead = threading.Event(); self.error = ''
    def start(self):
        self.display = display_id(self.index)
        self.encoder.start()
        self.assertion = None
        try:
            self.assertion = subprocess.Popen(['/usr/bin/caffeinate', '-d', '-w', str(os.getpid())])
        except OSError:
            self.log('Не удалось удержать дисплей включённым')
        self.thread = threading.Thread(target=self._feed, daemon=True)
        self.thread.start()
    def _feed(self):
        try:
            while not self.dead.is_set():
                started = time.monotonic()
                frame = capture_jpeg(self.display)
                data = memoryview(frame)
                while data and not self.dead.is_set():
                    written = os.write(self.encoder.proc.stdin.fileno(), data)
                    if written <= 0: raise BrokenPipeError()
                    data = data[written:]
                self.dead.wait(max(0, 1 / self.fps - (time.monotonic() - started)))
        except (BrokenPipeError, OSError):
            pass
        except Exception as e:
            self.error = str(e); self.log('захват macOS: ' + self.error)
        finally:
            try: self.encoder.proc.stdin.close()
            except OSError: pass
    def events(self): return self.encoder.events()
    def stop(self):
        self.dead.set()
        assertion = getattr(self, 'assertion', None)
        if assertion and assertion.poll() is None:
            assertion.terminate()
            try:
                assertion.wait(timeout=2)
            except subprocess.TimeoutExpired:
                assertion.kill()
                assertion.wait()
        self.encoder.stop()
        if hasattr(self, 'thread'): self.thread.join(timeout=3)
    def last_error(self): return self.error or self.encoder.last_error()
