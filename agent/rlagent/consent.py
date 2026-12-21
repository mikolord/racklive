"""Local, per-session consent for the graphical assistance protocol.

The agent owns the deadline and asks the signed-in user before the first frame.
A separate local dialog stays available to terminate the approved session.
There is no IPC command from the MCP client to approve its own request.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time

MAX_TTL = 900
ASK_TIMEOUT = 60


def supported(platform):
    return platform.name in ('windows', 'macos') and not platform.service


def eligible(platform, access):
    try:
        return supported(platform) and platform.mcp_available(access)
    except Exception:
        return False


def validate(options):
    if not isinstance(options, dict) or options.get('access') not in ('view', 'control'):
        raise ValueError('Некорректный режим помощи MCP')
    ttl = options.get('ttl')
    if type(ttl) is not int or not 1 <= ttl <= MAX_TTL:
        raise ValueError('Некорректный срок помощи MCP')
    return options['access'], ttl


def dialog(platform, phase, access, ttl):
    """Only fixed local text is passed to the OS dialog, never text from the server."""
    if platform.name == 'macos':
        mode = 'просматривать экран и управлять мышью и клавиатурой' if access == 'control' else 'просматривать экран'
        if phase == 'ask':
            script = (f'set r to display dialog "Оператор Rack Live (MCP) запрашивает разрешение {mode}. '
                      f'Срок доступа — не более {ttl} секунд." with title "Rack Live · помощь" '
                      f'buttons {{"Отказать", "Разрешить"}} default button "Отказать" giving up after {min(ttl, ASK_TIMEOUT)}\n'
                      'if gave up of r or button returned of r is not "Разрешить" then error number -128')
        else:
            script = (f'display dialog "Активна помощь Rack Live (MCP). Оператор может {mode}. '
                      'Нажмите кнопку, чтобы немедленно завершить сеанс." with title "Rack Live · помощь" '
                      f'buttons {{"Прекратить помощь"}} default button 1 giving up after {ttl}')
        args = ['/usr/bin/osascript', '-e', script]
    else:
        # Use the agent's own Python runtime and native Windows MessageBox.
        args = [sys.executable, '-I', os.path.abspath(__file__), phase, access, str(ttl)]
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Consent:
    def __init__(self, platform, options, start_dialog=dialog, clock=time.monotonic):
        self.access, self.ttl = validate(options)
        self.platform, self.clock = platform, clock
        now = clock()
        self.deadline = now + self.ttl
        self.ask_deadline = min(self.deadline, now + ASK_TIMEOUT)
        self.start_dialog = start_dialog
        self.lock = threading.RLock()
        self.approved = False
        self.process = None
        if not eligible(platform, self.access):
            raise ValueError('Для помощи MCP нужен разблокированный пользовательский сеанс и необходимые разрешения')
        self.process = self.start_dialog(platform, 'ask', self.access, self.ttl)

    def poll(self):
        with self.lock:
            return self._poll()

    def _poll(self):
        if self.process is None:
            return 'mcp_stopped'
        if self.clock() >= self.deadline:
            return 'mcp_expired'
        if not eligible(self.platform, self.access):
            return 'mcp_stopped' if self.approved else 'mcp_denied'
        status = self.process.poll()
        if self.approved:
            return 'approved' if status is None else 'mcp_stopped'
        if self.clock() >= self.ask_deadline:
            return 'mcp_denied'
        if status is None:
            return 'pending'
        if status != 0:
            return 'mcp_denied'
        try:
            self.process = self.start_dialog(self.platform, 'stop', self.access, self.ttl)
        except OSError:
            return 'mcp_denied'
        self.approved = True
        return 'approved' if self.process.poll() is None else 'mcp_stopped'

    def active(self):
        with self.lock:
            return self.approved and self._poll() == 'approved'

    def close(self):
        with self.lock:
            process, self.process = self.process, None
        if process and process.poll() is None:
            try:
                process.kill()
                process.wait(timeout=2)
            except (OSError, subprocess.SubprocessError):
                pass


def windows_dialog(phase, access, ttl):
    mode = 'просматривать экран и управлять мышью и клавиатурой' if access == 'control' else 'просматривать экран'
    user32 = ctypes.windll.user32
    user32.MessageBoxW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint)
    user32.MessageBoxW.restype = ctypes.c_int
    flags = 0x40000 | 0x10000 | 0x30  # topmost, foreground, warning icon
    if phase == 'ask':
        text = f'Оператор Rack Live (MCP) запрашивает разрешение {mode}.\nСрок доступа — не более {ttl} секунд.\n\nРазрешить?'
        # Yes/No, default No. The parent enforces the deadline and terminates the child.
        result = user32.MessageBoxW(None, text, 'Rack Live · помощь', flags | 0x4 | 0x100)
        return 0 if result == 6 else 1
    text = f'Активна помощь Rack Live (MCP). Оператор может {mode}.\nНажмите OK, чтобы немедленно завершить сеанс.'
    user32.MessageBoxW(None, text, 'Rack Live · завершить помощь', flags)
    return 0


if __name__ == '__main__':
    # This subprocess has no network access code or shell commands.
    if sys.platform != 'win32' or len(sys.argv) != 4:
        sys.exit(1)
    phase, access, ttl = sys.argv[1:]
    if phase not in ('ask', 'stop') or access not in ('view', 'control') or not ttl.isdigit():
        sys.exit(1)
    sys.exit(windows_dialog(phase, access, int(ttl)))
