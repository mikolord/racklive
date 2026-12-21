"""Where the agent keeps its binding (server address, agent id, secret) — a private file of the signed-in user, never printed."""
import json
import os
import shutil
import sys


def home():
    if os.environ.get('RL_AGENT_HOME'):
        path = os.environ['RL_AGENT_HOME']
    elif sys.platform == 'win32':
        path = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'RackLiveAgent')
    elif sys.platform == 'darwin':
        path = os.path.expanduser('~/Library/Application Support/RackLiveAgent')
    else:
        path = os.path.expanduser('~/.config/racklive-agent')
    os.makedirs(path, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def path():
    return os.path.join(home(), 'agent.json')


def load():
    try:
        with open(path(), encoding='utf-8') as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    return cfg if isinstance(cfg, dict) and cfg.get('server') and cfg.get('id') and cfg.get('secret') else None


def save(cfg):
    target = path()
    tmp = target + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, target)


def remove():
    try:
        os.remove(path())
    except OSError:
        pass


def find_ffmpeg():
    exe = 'ffmpeg.exe' if sys.platform == 'win32' else 'ffmpeg'
    candidates = [os.environ.get('RL_FFMPEG'), os.path.join(home(), exe)]
    if sys.platform == 'darwin':
        candidates += ['/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg']
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return shutil.which('ffmpeg')
