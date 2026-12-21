"""macOS: Quartz Event Services through ctypes (pointer, keyboard, Unicode text), pasteboard through pbcopy/pbpaste.

macOS asks the owner for two permissions, and only the owner can grant them (System Settings → Privacy & Security):
  · Screen & System Audio Recording — for the program that runs the capture (ffmpeg and the agent that starts it),
  · Accessibility — for the agent, to post mouse and keyboard events.
permissions() reports both so the desktop screen can say exactly what is missing instead of showing a black picture."""
import ctypes
import ctypes.util
import os
import subprocess

from . import Platform
from .. import keymap

kCGHIDEventTap = 0
EV = {'move': 5, 'left': (1, 2, 6, 0), 'right': (3, 4, 7, 1), 'middle': (25, 26, 27, 2)}
FLAG = {keymap.SHIFT: 0x20000, keymap.CTRL: 0x40000, keymap.ALT: 0x80000, keymap.SUPER: 0x100000}


class CGPoint(ctypes.Structure):
    _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double), ('w', ctypes.c_double), ('h', ctypes.c_double)]


def _load():
    app = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices')
    cf = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    app.CGEventCreateMouseEvent.restype = ctypes.c_void_p
    app.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, CGPoint, ctypes.c_uint32]
    app.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
    app.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
    app.CGEventCreateScrollWheelEvent2.restype = ctypes.c_void_p
    app.CGEventCreateScrollWheelEvent2.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32]
    app.CGEventKeyboardSetUnicodeString.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_uint16)]
    app.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    app.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
    app.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    app.CGGetActiveDisplayList.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
    app.CGDisplayBounds.restype = CGRect
    app.CGDisplayBounds.argtypes = [ctypes.c_uint32]
    app.CGMainDisplayID.restype = ctypes.c_uint32
    app.AXIsProcessTrusted.restype = ctypes.c_bool
    app.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
    app.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    return app, cf


class MacOS(Platform):
    name = 'macos'

    def __init__(self):
        super().__init__()
        self.cg, self.cf = _load()
        self.down_button = None

    def screens(self):
        n = ctypes.c_uint32(0)
        ids = (ctypes.c_uint32 * 16)()
        self.cg.CGGetActiveDisplayList(16, ids, ctypes.byref(n))
        main = self.cg.CGMainDisplayID()
        out = []
        for i in range(n.value):
            r = self.cg.CGDisplayBounds(ids[i])
            out.append({'x': int(r.x), 'y': int(r.y), 'w': int(r.w), 'h': int(r.h), 'primary': ids[i] == main})
        out.sort(key=lambda s: (not s['primary'], s['x'], s['y']))
        return out or [{'x': 0, 'y': 0, 'w': 1440, 'h': 900, 'primary': True}]

    def permissions(self):
        screen = bool(self.cg.CGPreflightScreenCaptureAccess())
        ax = bool(self.cg.AXIsProcessTrusted())
        return {'ok': screen and ax, 'screen': screen, 'accessibility': ax}

    def mcp_available(self, access):
        if os.geteuid() == 0:
            return False
        # CGSessionCopyCurrentDictionary describes the current graphical login.
        # Require an on-console login and fail closed if the dictionary is unavailable.
        self.cg.CGSessionCopyCurrentDictionary.restype = ctypes.c_void_p
        self.cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        self.cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        self.cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.cf.CFDictionaryGetValue.restype = ctypes.c_void_p
        self.cf.CFEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.cf.CFEqual.restype = ctypes.c_bool
        session = self.cg.CGSessionCopyCurrentDictionary()
        if not session:
            return False
        try:
            def flag(name):
                key = self.cf.CFStringCreateWithCString(None, name, 0x08000100)
                if not key:
                    return None
                try:
                    value = self.cf.CFDictionaryGetValue(session, key)
                    return None if not value else bool(self.cf.CFEqual(value, ctypes.c_void_p.in_dll(self.cf, 'kCFBooleanTrue')))
                finally:
                    self.cf.CFRelease(key)
            if flag(b'kCGSSessionOnConsoleKey') is not True or flag(b'kCGSessionLoginDoneKey') is not True or flag(b'CGSSessionScreenIsLocked') is True:
                return False
            permission = self.permissions()
            return permission['screen'] and (access == 'view' or permission['accessibility'])
        finally:
            self.cf.CFRelease(session)

    def request_permissions(self):
        """shows the system prompts (macOS lets the owner approve them once; nothing is granted by this call itself)"""
        self.cg.CGRequestScreenCaptureAccess()
        self.cf.CFDictionaryCreateMutable.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
        self.cf.CFDictionaryCreateMutable.restype = ctypes.c_void_p
        self.cf.CFDictionarySetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        self.cg.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
        d = self.cf.CFDictionaryCreateMutable(None, 0, None, None)
        if d:
            try:
                self.cf.CFDictionarySetValue(d, ctypes.c_void_p.in_dll(self.cg, 'kAXTrustedCheckOptionPrompt'), ctypes.c_void_p.in_dll(self.cf, 'kCFBooleanTrue'))
                self.cg.AXIsProcessTrustedWithOptions(d)
            finally:
                self.cf.CFRelease(d)

    def _post(self, event):
        if not event:
            raise OSError('macOS не создала событие ввода')
        try:
            self.cg.CGEventPost(kCGHIDEventTap, event)
        finally:
            self.cf.CFRelease(event)

    def _flags(self):
        f = 0
        for bit, value in FLAG.items():
            if self.mods & bit:
                f |= value
        return f

    def _move(self, x, y):
        kind = EV['move']
        button = 0
        if self.down_button:
            kind, button = EV[self.down_button][2], EV[self.down_button][3]
        self._post(self.cg.CGEventCreateMouseEvent(None, kind, CGPoint(x, y), button))

    def _button(self, button, down, x, y):
        t = EV[button]
        self._post(self.cg.CGEventCreateMouseEvent(None, t[0] if down else t[1], CGPoint(x, y), t[3]))
        self.down_button = button if down else None

    def _wheel(self, dx, dy, x, y):
        self._post(self.cg.CGEventCreateScrollWheelEvent2(None, 1, 2, int(dy) * 3, int(dx) * -3, 0))     # kCGScrollEventUnitLine

    def _key(self, keycode, down, unicode_text=None):
        ev = self.cg.CGEventCreateKeyboardEvent(None, keycode, bool(down))
        if ev and unicode_text:
            units = unicode_text.encode('utf-16-le')
            arr = (ctypes.c_uint16 * (len(units) // 2)).from_buffer_copy(units)
            self.cg.CGEventKeyboardSetUnicodeString(ev, len(arr), arr)
        if ev:
            self.cg.CGEventSetFlags(ev, self._flags())
        self._post(ev)

    def _key_special(self, keysym, down):
        code = keymap.MAC_SPECIAL.get(keysym)
        if code is not None:
            self._key(code, down)

    def _key_sym(self, keysym, code, ch, down):
        kc = keymap.MAC_SPECIAL.get(keysym)
        if kc is None and code:
            kc = keymap.MAC_CODE.get(code)
        if kc is None and ch:
            c = keymap.ascii_code(ch)
            kc = keymap.MAC_CODE.get(c) if c else None
        if kc is None:
            if ch:
                self._type_char(ch, down)
            return
        self._key(kc, down)

    def _type_char(self, ch, down):
        self._key(0, down, unicode_text=ch)

    def clip_get(self):
        try:
            return subprocess.run(['/usr/bin/pbpaste'], capture_output=True, timeout=3, env={'LANG': 'en_US.UTF-8'}).stdout.decode('utf-8', 'replace')
        except (OSError, subprocess.SubprocessError):
            return None

    def clip_set(self, text):
        subprocess.run(['/usr/bin/pbcopy'], input=text.encode('utf-8'), timeout=3, env={'LANG': 'en_US.UTF-8'}, check=True)
