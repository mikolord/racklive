"""macOS Screen Sharing over the existing SSH desktop transport."""
import os, re, time
from .drivers.sshhost import SSHHost
from .util import DriverError
from .windesktop import CARD

PROBE = r'''[ "$(uname -s)" = Darwin ] || { echo NOT_MACOS; exit 0; }
if /usr/bin/nc -z -w 2 127.0.0.1 5900 >/dev/null 2>&1; then echo SCREEN_OPEN; else echo SCREEN_CLOSED; fi
if [ -r /etc/ssh/ssh_host_ed25519_key.pub ]; then printf 'HOSTKEY '; /bin/cat /etc/ssh/ssh_host_ed25519_key.pub; fi
'''


def probe(device):
    out = SSHHost()._run(device, PROBE, timeout=30)
    if 'NOT_MACOS' in out:
        raise DriverError('По этому адресу отвечает не macOS')
    if 'SCREEN_OPEN' not in out and 'SCREEN_CLOSED' not in out:
        raise DriverError('Не удалось проверить общий экран macOS по SSH')
    key = next((line[8:].strip().split() for line in out.splitlines() if line.startswith('HOSTKEY ')), [])
    if len(key) < 2 or key[0] != 'ssh-ed25519' or not re.fullmatch(r'[A-Za-z0-9+/=]+', key[1]):
        raise DriverError('Не удалось проверить открытый ключ SSH-сервера Mac')
    return 'SCREEN_OPEN' in out, ' '.join(key[:2])


def card(manager, device, demo=False):
    base = dict(CARD, platform='macos', drivers=['macos'], description='Общий экран macOS через SSH.', installed=False,
                running=False, managed=False, ready=False, demo=demo)
    if demo:
        return base
    running, _ = probe(device)
    saved = manager.state(device['id'])
    configured = bool(saved.get('ready') and saved.get('platform') == 'macos' and saved.get('password')
                      and manager._key(device['id']).is_file() and manager._known(device['id']).is_file())
    base.update(installed=configured, managed=configured, running=running, ready=bool(running and configured))
    if not running:
        base['warning'] = 'На Mac выключен общий экран или он пока не отвечает. Включи его в системных настройках.'
    return base


def configure(manager, device, op, password=''):
    did = device['id']
    if op == 'remove':
        manager.close_device(did)
        state = manager.state(did)
        if state.get('platform') != 'macos':
            raise DriverError('Настройка этого рабочего стола не найдена')
        manager._path(did).unlink(missing_ok=True)
        manager._key(did).unlink(missing_ok=True)
        manager._known(did).unlink(missing_ok=True)
        return {'ok': True, 'message': 'Подключение удалено из Rack Live. Общий экран на Mac не менялся.'}
    if op != 'setup':
        raise DriverError('Неизвестная операция')
    password = str(password or '')
    if not re.fullmatch(r'[\x20-\x7e]{1,8}', password):
        raise DriverError('Для VNC нужен пароль из 1–8 латинских символов, цифр или знаков ASCII')
    private = str(device.get('privateKey') or '').strip()
    if not private:
        raise DriverError('Для рабочего стола Mac укажи приватный SSH-ключ в настройках устройства')
    running, host_key = probe(device)
    if not running:
        raise DriverError('Включи на Mac общий экран и доступ VNC с паролем')
    with manager.lock:
        if did in manager.busy:
            raise DriverError('Операция с этим Mac уже выполняется')
        manager.busy.add(did)
    try:
        manager.close_device(did)
        for path, data in ((manager._key(did), private + '\n'), (manager._known(did), '* ' + host_key + '\n')):
            temp = path.with_suffix(path.suffix + '.tmp')
            fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(data)
            os.chmod(temp, 0o600)
            os.replace(temp, path)
        manager._save(did, {'platform': 'macos', 'password': password, 'ready': True, 'installed': time.time()})
        return {'ok': True, 'message': 'Подключение к Mac сохранено. Открой рабочий стол для проверки пароля.'}
    finally:
        with manager.lock:
            manager.busy.discard(did)
