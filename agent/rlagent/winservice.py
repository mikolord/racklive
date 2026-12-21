"""Windows «service mode»: seeing and driving the sign-in / lock screen and UAC prompts.

Those screens live on a separate secure desktop (winsta0\\Winlogon) that a normal user program can neither capture nor type into. A program running as SYSTEM inside
the console session can — it only has to (1) be started in that session, (2) look at which desktop currently receives input, (3) capture and inject on THAT desktop.

    supervisor (SYSTEM, started at boot by a scheduled task, session 0)  →  child agent (SYSTEM token, console session)  →  ffmpeg on the active desktop

Nothing here is used unless the owner installs the service mode (install.ps1 with a service code, as administrator). ctypes only; Windows only."""
import ctypes
import msvcrt
import os
import subprocess
import threading
import time
from ctypes import wintypes

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
adv = ctypes.WinDLL('advapi32', use_last_error=True)
u32 = ctypes.WinDLL('user32', use_last_error=True)

NO_SESSION = 0xFFFFFFFF
CREATE_NO_WINDOW, CREATE_UNICODE_ENVIRONMENT = 0x08000000, 0x00000400
STARTF_USESTDHANDLES = 0x100
STILL_ACTIVE = 259
TOKEN_ALL_ACCESS, MAXIMUM_ALLOWED = 0xF01FF, 0x02000000
TOKEN_SESSION_ID, TOKEN_PRIMARY, SECURITY_IMPERSONATION = 12, 1, 2
HANDLE_FLAG_INHERIT = 1
UOI_NAME = 2
DESKTOP_READOBJECTS, GENERIC_ALL = 0x0001, 0x10000000


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('lpReserved', wintypes.LPWSTR), ('lpDesktop', wintypes.LPWSTR), ('lpTitle', wintypes.LPWSTR),
                ('dwX', wintypes.DWORD), ('dwY', wintypes.DWORD), ('dwXSize', wintypes.DWORD), ('dwYSize', wintypes.DWORD),
                ('dwXCountChars', wintypes.DWORD), ('dwYCountChars', wintypes.DWORD), ('dwFillAttribute', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                ('wShowWindow', wintypes.WORD), ('cbReserved2', wintypes.WORD), ('lpReserved2', ctypes.c_void_p),
                ('hStdInput', wintypes.HANDLE), ('hStdOutput', wintypes.HANDLE), ('hStdError', wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [('hProcess', wintypes.HANDLE), ('hThread', wintypes.HANDLE), ('dwProcessId', wintypes.DWORD), ('dwThreadId', wintypes.DWORD)]


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [('nLength', wintypes.DWORD), ('lpSecurityDescriptor', ctypes.c_void_p), ('bInheritHandle', wintypes.BOOL)]


k32.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD
k32.GetCurrentProcess.restype = wintypes.HANDLE
k32.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(SECURITY_ATTRIBUTES), wintypes.DWORD]
k32.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                               ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
adv.DuplicateTokenEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wintypes.HANDLE)]
adv.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
adv.CreateProcessAsUserW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
u32.OpenInputDesktop.restype = wintypes.HANDLE
u32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
u32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
u32.CloseDesktop.argtypes = [wintypes.HANDLE]
u32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]


def console_session():
    sid = k32.WTSGetActiveConsoleSessionId()
    return None if sid == NO_SESSION else sid


def env_block(extra=None):
    env = dict(os.environ)
    env.update(extra or {})
    text = ''.join(f'{k}={v}\x00' for k, v in env.items()) + '\x00'
    return ctypes.create_unicode_buffer(text, len(text))


class WinProc:
    """the few parts of subprocess.Popen the capture code uses, for a process created with an explicit desktop"""

    def __init__(self, process, pid, stdout=None, stderr=None):
        self._h, self.pid, self.stdout, self.stderr, self.returncode = process, pid, stdout, stderr, None

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        code = wintypes.DWORD()
        if k32.GetExitCodeProcess(self._h, ctypes.byref(code)) and code.value != STILL_ACTIVE:
            self.returncode = code.value
        return self.returncode

    def terminate(self):
        if self.poll() is None:
            k32.TerminateProcess(self._h, 1)

    kill = terminate

    def wait(self, timeout=None):
        k32.WaitForSingleObject(self._h, 0xFFFFFFFF if timeout is None else int(timeout * 1000))
        if self.poll() is None:
            raise subprocess.TimeoutExpired('process', timeout)
        return self.returncode

    def close(self):
        if self._h:
            k32.CloseHandle(self._h)
            self._h = None


def _pipe():
    r, w = wintypes.HANDLE(), wintypes.HANDLE()
    sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
    if not k32.CreatePipe(ctypes.byref(r), ctypes.byref(w), ctypes.byref(sa), 0):
        raise OSError('CreatePipe: ' + str(ctypes.get_last_error()))
    k32.SetHandleInformation(r, HANDLE_FLAG_INHERIT, 0)                 # the parent's read end is not inherited by the child
    return r, w


def _nul():
    sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
    return k32.CreateFileW('NUL', 0xC0000000, 3, ctypes.byref(sa), 3, 0, None)


def start_on_desktop(argv, desktop, env=None, cwd=None):
    """a process in THIS session (and with this token) on the given desktop, e.g. 'winsta0\\\\Winlogon'; stdout / stderr come back as pipes"""
    out_r, out_w = _pipe()
    err_r, err_w = _pipe()
    nul = _nul()
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    si.lpDesktop = desktop
    si.dwFlags = STARTF_USESTDHANDLES
    si.hStdInput, si.hStdOutput, si.hStdError = nul, out_w, err_w
    pi = PROCESS_INFORMATION()
    cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
    ok = k32.CreateProcessW(None, cmd, None, None, True, CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT, env_block(env) if env is not None else None, cwd, ctypes.byref(si),
                            ctypes.byref(pi))
    err = ctypes.get_last_error()
    for h in (out_w, err_w, nul):
        k32.CloseHandle(h)
    if not ok:
        k32.CloseHandle(out_r)
        k32.CloseHandle(err_r)
        raise OSError(f'CreateProcess (рабочий стол {desktop}): ошибка {err}')
    k32.CloseHandle(pi.hThread)
    stdout = os.fdopen(msvcrt.open_osfhandle(out_r.value, os.O_RDONLY), 'rb', buffering=0)
    stderr = os.fdopen(msvcrt.open_osfhandle(err_r.value, os.O_RDONLY), 'rb', buffering=0)
    return WinProc(pi.hProcess, pi.dwProcessId, stdout, stderr)


def start_in_session(argv, session_id, desktop='winsta0\\default', env=None, cwd=None):
    """the supervisor's way to put the agent into the console session: this (SYSTEM) token, duplicated and re-targeted to that session"""
    tok, dup = wintypes.HANDLE(), wintypes.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), TOKEN_ALL_ACCESS, ctypes.byref(tok)):
        raise OSError('OpenProcessToken: ' + str(ctypes.get_last_error()))
    try:
        if not adv.DuplicateTokenEx(tok, MAXIMUM_ALLOWED, None, SECURITY_IMPERSONATION, TOKEN_PRIMARY, ctypes.byref(dup)):
            raise OSError('DuplicateTokenEx: ' + str(ctypes.get_last_error()))
        sid = wintypes.DWORD(session_id)
        if not adv.SetTokenInformation(dup, TOKEN_SESSION_ID, ctypes.byref(sid), ctypes.sizeof(sid)):
            raise OSError('SetTokenInformation(сеанс): нужны права SYSTEM, ошибка ' + str(ctypes.get_last_error()))
        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = desktop
        pi = PROCESS_INFORMATION()
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        if not adv.CreateProcessAsUserW(dup, None, cmd, None, None, False, CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT, env_block(env), cwd, ctypes.byref(si), ctypes.byref(pi)):
            raise OSError('CreateProcessAsUser: ' + str(ctypes.get_last_error()))
        k32.CloseHandle(pi.hThread)
        return WinProc(pi.hProcess, pi.dwProcessId)
    finally:
        k32.CloseHandle(tok)
        if dup:
            k32.CloseHandle(dup)


# ───────── which desktop receives input right now ─────────
def input_desktop_name():
    """'Default' (the user's desktop), 'Winlogon' (sign-in / lock screen, UAC prompts), 'Screen-saver' … or None when it cannot be opened"""
    h = u32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(256)
        need = wintypes.DWORD()
        if u32.GetUserObjectInformationW(h, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(need)):
            return buf.value
        return None
    finally:
        u32.CloseDesktop(h)


_threads = threading.local()


def attach_to_input_desktop():
    """make the CALLING thread belong to the desktop that receives input, so SendInput and the clipboard act there; returns its name"""
    h = u32.OpenInputDesktop(0, False, GENERIC_ALL)
    if not h:
        return None
    if not u32.SetThreadDesktop(h):
        u32.CloseDesktop(h)
        return None
    old = getattr(_threads, 'handle', None)
    _threads.handle = h
    if old:
        u32.CloseDesktop(old)
    return input_desktop_name()


# ───────── the supervisor ─────────
def run_supervisor(argv_child, env, log, stop=None, poll=2.0):
    """Keeps one agent alive in the console session: starts it when a session exists, restarts it when it dies or the console moves to another session (sign-in,
    sign-out, fast user switching). An agent that stops for good (binding removed: exit code 3) is not restarted for 10 minutes."""
    stop = stop or threading.Event()
    child, child_sid, hold_until = None, None, 0
    while not stop.is_set():
        sid = console_session()
        if child is not None and child.poll() is not None:
            log(f'агент завершился с кодом {child.returncode}')
            if child.returncode == 3:
                hold_until = time.time() + 600
            child.close()
            child = None
        if child is not None and sid != child_sid:
            log(f'консоль перешла в сеанс {sid}: перезапускаю агента')
            child.terminate()
            child.close()
            child = None
        if child is None and sid is not None and time.time() >= hold_until:
            try:
                child = start_in_session(argv_child, sid, env=env)
                child_sid = sid
                log(f'агент запущен в сеансе {sid} (pid {child.pid})')
            except OSError as e:
                log('не удалось запустить агента: ' + str(e))
        stop.wait(poll)
    if child is not None:
        child.terminate()
