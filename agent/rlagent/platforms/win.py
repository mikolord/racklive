"""Windows: SendInput (mouse, keyboard, Unicode text), the clipboard, monitors. ctypes only.

The agent must run in the signed-in user's session (a scheduled task «at log on»): a service in session 0 sees no desktop. The sign-in screen and
UAC prompts live on a separate secure desktop that user-level input cannot reach — the same limit every non-service remote tool has."""
import ctypes
import threading
import time
from ctypes import wintypes

from . import Platform
from .. import keymap

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
ULONG_PTR = ctypes.c_size_t

MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x1, 0x2, 0x4, 0x8, 0x10
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL, MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x20, 0x40, 0x800, 0x1000, 0x4000, 0x8000
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x4, 0x8
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x2


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                ('dwExtraInfo', ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [('uMsg', wintypes.DWORD), ('wParamL', wintypes.WORD), ('wParamH', wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT), ('hi', HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ('u',)
    _fields_ = [('type', wintypes.DWORD), ('u', _U)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = (wintypes.HANDLE,)
user32.GetUserObjectInformationW.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
user32.GetUserObjectInformationW.restype = wintypes.BOOL
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.GetClipboardData.restype = wintypes.HANDLE
user32.GetClipboardData.argtypes = (wintypes.UINT,)
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE
kernel32.GlobalAlloc.restype = wintypes.HANDLE
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = (wintypes.HANDLE,)
kernel32.GlobalUnlock.argtypes = (wintypes.HANDLE,)
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalSize.argtypes = (wintypes.HANDLE,)


def dpi_aware():
    for fn in (lambda: user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)),
               lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
               lambda: user32.SetProcessDPIAware()):
        try:
            if fn():
                return True
        except (OSError, AttributeError):
            continue
    return False


class Windows(Platform):
    name = 'windows'

    def __init__(self, service=False):
        super().__init__()
        dpi_aware()
        self.service = service
        self._local = threading.local()
        self._awake_stop = None

    # ── desktops (service mode) ──
    def _desktop(self):
        """as the service, input and the clipboard must be sent from a thread that sits on the desktop that receives input (Default, or Winlogon for the lock screen)"""
        if not self.service:
            return
        now = time.monotonic()
        if now - getattr(self._local, 'at', 0) < 0.05:
            return
        self._local.at = now
        from . import winservice_hook
        winservice_hook().attach_to_input_desktop()

    def input_desktop_name(self):
        if not self.service:
            return None
        from . import winservice_hook
        return winservice_hook().input_desktop_name()

    def capture_desktop(self):
        name = self.input_desktop_name()
        return ('winsta0\\' + name) if name else None

    def awake(self, on):
        if on and self._awake_stop is None:
            stop = self._awake_stop = threading.Event()

            def run():
                kernel32.SetThreadExecutionState(0x80000000 | 0x1 | 0x2)           # ES_CONTINUOUS | SYSTEM_REQUIRED | DISPLAY_REQUIRED
                stop.wait()
                kernel32.SetThreadExecutionState(0x80000000)

            threading.Thread(target=run, daemon=True, name='rl-awake').start()
        elif not on and self._awake_stop is not None:
            self._awake_stop.set()
            self._awake_stop = None

    def wake_display(self):
        try:
            self._send(self._mouse(MOUSEEVENTF_MOVE, 0, 1, 0))
            self._send(self._mouse(MOUSEEVENTF_MOVE, 0, -1, 0))
        except OSError:
            pass

    def mcp_available(self, access):
        # Never use an elevated or service agent for MCP assistance.
        if self.service or ctypes.windll.shell32.IsUserAnAdmin():
            return False
        desktop = user32.OpenInputDesktop(0, False, 0x101)  # read objects + switch desktop
        if not desktop:
            return False
        try:
            name = ctypes.create_unicode_buffer(256)
            count = wintypes.DWORD()
            ok = user32.GetUserObjectInformationW(desktop, 2, name, ctypes.sizeof(name), ctypes.byref(count))  # UOI_NAME
            return bool(ok and name.value.lower() == 'default')
        finally:
            user32.CloseDesktop(desktop)

    def locked(self):
        if self.service:
            return False
        h = user32.OpenInputDesktop(0, False, 0x100)           # DESKTOP_SWITCHDESKTOP: refused while the lock screen or a UAC prompt owns the input desktop
        if not h:
            return True
        user32.CloseDesktop(h)
        return False

    # ── monitors ──
    def screens(self):
        out = []
        Monitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]

        def cb(handle, hdc, rect, data):
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                r = info.rcMonitor
                out.append({'x': r.left, 'y': r.top, 'w': r.right - r.left, 'h': r.bottom - r.top, 'primary': bool(info.dwFlags & 1)})
            return True

        user32.EnumDisplayMonitors(None, None, Monitor(cb), 0)
        out.sort(key=lambda s: (not s['primary'], s['x'], s['y']))          # the primary monitor is output 0 for the capture
        return out or [{'x': 0, 'y': 0, 'w': user32.GetSystemMetrics(0), 'h': user32.GetSystemMetrics(1), 'primary': True}]

    def _virtual(self):
        return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77), max(1, user32.GetSystemMetrics(78)), max(1, user32.GetSystemMetrics(79)))

    def _send(self, *inputs):
        self._desktop()
        arr = (INPUT * len(inputs))(*inputs)
        sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise OSError('SendInput отклонён (экран заблокирован или запрос UAC?)')

    def _mouse(self, flags, data=0, dx=0, dy=0):
        i = INPUT(type=0)
        i.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        return i

    # ── pointer ──
    def _move(self, x, y):
        vx, vy, vw, vh = self._virtual()
        nx = int((x - vx) * 65535 / max(1, vw - 1))
        ny = int((y - vy) * 65535 / max(1, vh - 1))
        self._send(self._mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, max(0, min(65535, nx)), max(0, min(65535, ny))))

    def _button(self, button, down, x, y):
        flag = {('left', True): MOUSEEVENTF_LEFTDOWN, ('left', False): MOUSEEVENTF_LEFTUP, ('right', True): MOUSEEVENTF_RIGHTDOWN,
                ('right', False): MOUSEEVENTF_RIGHTUP, ('middle', True): MOUSEEVENTF_MIDDLEDOWN, ('middle', False): MOUSEEVENTF_MIDDLEUP}[(button, bool(down))]
        self._send(self._mouse(flag))

    def _wheel(self, dx, dy, x, y):
        if dy:
            self._send(self._mouse(MOUSEEVENTF_WHEEL, 120 * dy))
        if dx:
            self._send(self._mouse(MOUSEEVENTF_HWHEEL, 120 * dx))

    # ── keyboard ──
    def _key_input(self, vk, down, scan=None, extra=0, unicode_unit=None):
        i = INPUT(type=1)
        flags = 0 if down else KEYEVENTF_KEYUP
        if unicode_unit is not None:
            i.ki = KEYBDINPUT(0, unicode_unit, flags | KEYEVENTF_UNICODE, 0, 0)
            return i
        if vk in keymap.WIN_EXTENDED:
            flags |= KEYEVENTF_EXTENDEDKEY
        scan = user32.MapVirtualKeyW(vk, 0) if scan is None else scan
        i.ki = KEYBDINPUT(vk, scan, flags | extra, 0, 0)
        return i

    def _vk(self, keysym, code, ch):
        vk = keymap.WIN_SPECIAL.get(keysym)
        if vk is None and code:
            vk = keymap.WIN_CODE.get(code)
        if vk is None and ch:
            c = keymap.ascii_code(ch)
            vk = keymap.WIN_CODE.get(c) if c else None
            if vk is None:
                r = user32.VkKeyScanW(ord(ch))
                vk = r & 0xFF if r != -1 else None
        return vk

    def _key_special(self, keysym, down):
        vk = keymap.WIN_SPECIAL.get(keysym)
        if vk:
            self._send(self._key_input(vk, down))

    def _key_sym(self, keysym, code, ch, down):
        vk = self._vk(keysym, code, ch)
        if vk is None:
            if ch:
                self._type_char(ch, down)
            return
        self._send(self._key_input(vk, down))

    def _type_char(self, ch, down):
        units = ch.encode('utf-16-le')
        inputs = [self._key_input(0, down, unicode_unit=int.from_bytes(units[i:i + 2], 'little')) for i in range(0, len(units), 2)]
        self._send(*inputs)

    # ── clipboard ──
    def _open_clipboard(self):
        for _ in range(10):
            if user32.OpenClipboard(None):
                return True
            time.sleep(0.02)
        return False

    def clip_seq(self):
        return user32.GetClipboardSequenceNumber()

    def clip_get(self):
        self._desktop()
        if not self._open_clipboard():
            return None
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ''
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return None
            try:
                size = kernel32.GlobalSize(handle)
                return ctypes.wstring_at(ptr, size // 2).split('\x00', 1)[0]
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def clip_set(self, text):
        self._desktop()
        data = text.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le') + b'\x00\x00'
        if not self._open_clipboard():
            raise OSError('буфер обмена занят другой программой')
        try:
            user32.EmptyClipboard()
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            ptr = kernel32.GlobalLock(handle)
            ctypes.memmove(ptr, data, len(data))
            kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise OSError('не удалось записать буфер обмена')
        finally:
            user32.CloseClipboard()
