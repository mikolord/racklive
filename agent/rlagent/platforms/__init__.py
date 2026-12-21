"""What the agent needs from the operating system: screens, pointer, keyboard, clipboard. Everything above this layer is the same on every platform."""
import sys

from .. import keymap


class Platform:
    name = 'mock'
    ffmpeg_name = 'ffmpeg'

    def __init__(self):
        self.mods = 0
        self.buttons = 0
        self.held = {}            # keysym → what to release

    # ── to override ──
    def screens(self):
        return [{'x': 0, 'y': 0, 'w': 1280, 'h': 720, 'primary': True}]

    def _move(self, x, y):
        pass

    def _button(self, button, down, x, y):
        pass

    def _wheel(self, dx, dy, x, y):
        pass

    def _key_special(self, keysym, down):
        pass

    def _key_sym(self, keysym, code, ch, down):
        pass

    def _type_char(self, ch, down):
        pass

    def clip_get(self):
        return None

    def clip_set(self, text):
        pass

    def clip_seq(self):
        return None               # None: no cheap change counter — the agent polls the text instead

    def permissions(self):
        return {'ok': True}

    service = False                 # True: running as the system service (sign-in screen and UAC prompts are reachable)

    def input_desktop_name(self):
        return None

    def capture_desktop(self):
        return None

    def awake(self, on):
        """keep the computer (and its display) from sleeping while someone is watching"""

    def wake_display(self):
        pass

    def mcp_available(self, access):
        return not self.service and not self.locked()

    def locked(self):
        """the sign-in / lock screen is up: it is a separate secure desktop that a user-level agent can neither capture nor type into"""
        return False

    # ── shared logic ──
    def pointer(self, x, y, mask):
        """x, y: desktop coordinates; mask: RFB buttons (1 left, 2 middle, 4 right) and wheel ticks (8 up, 16 down, 32 left, 64 right)"""
        x, y = int(x), int(y)
        old = self.buttons
        self._move(x, y)
        for bit, name in ((1, 'left'), (2, 'middle'), (4, 'right')):
            if (mask & bit) != (old & bit):
                self._button(name, bool(mask & bit), x, y)
        for bit, dx, dy in ((8, 0, 1), (16, 0, -1), (32, -1, 0), (64, 1, 0)):
            if mask & bit and not old & bit:
                self._wheel(dx, dy, x, y)
        self.buttons = mask & 7 | (mask & 120)

    def key(self, keysym, code, down):
        down = bool(down)
        mod = keymap.MODIFIER_KEYSYMS.get(keysym)
        if mod:
            self.mods = (self.mods | mod) if down else (self.mods & ~mod)
            self._key_special(keysym, down)
            self._track(keysym, down)
            return
        ch = keymap.keysym_char(keysym)
        if ch is not None and not (self.mods & (keymap.CTRL | keymap.ALT | keymap.SUPER)) and ch not in ('\r', '\n', '\t'):
            self._type_char(ch, down)
        else:
            self._key_sym(keysym, code, ch, down)
        self._track(keysym, down)

    def _track(self, keysym, down):
        if down:
            self.held[keysym] = True
        else:
            self.held.pop(keysym, None)

    def release_all(self):
        """a session that ends with a key or button held must not leave it pressed on the computer"""
        for keysym in list(self.held):
            try:
                self.key(keysym, None, False)
            except Exception:
                pass
        if self.buttons & 7:
            try:
                self.pointer(0, 0, 0)
            except Exception:
                pass
        self.held.clear()
        self.mods = 0
        self.buttons = 0


class Mock(Platform):
    """for tests: remembers what it was asked to do"""

    def __init__(self, width=1280, height=720):
        super().__init__()
        self.log = []
        self.w, self.h = width, height
        self.clip = ''
        self.seq = 0

    def screens(self):
        return [{'x': 0, 'y': 0, 'w': self.w, 'h': self.h, 'primary': True}]

    def _move(self, x, y):
        self.log.append(('move', x, y))

    def _button(self, button, down, x, y):
        self.log.append(('button', button, down))

    def _wheel(self, dx, dy, x, y):
        self.log.append(('wheel', dx, dy))

    def _key_special(self, keysym, down):
        self.log.append(('mod', keysym, down))

    def _key_sym(self, keysym, code, ch, down):
        self.log.append(('key', keysym, code, down))

    def _type_char(self, ch, down):
        self.log.append(('char', ch, down))

    def clip_get(self):
        return self.clip

    def clip_set(self, text):
        self.clip = text
        self.seq += 1

    def clip_seq(self):
        return self.seq


def get(service=False):
    if sys.platform == 'win32':
        from .win import Windows
        return Windows(service=service)
    if sys.platform == 'darwin':
        from .mac import MacOS
        return MacOS()
    return Mock()


def winservice_hook():
    from .. import winservice
    return winservice
