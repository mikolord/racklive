"""python rl_agent.py <command>
    enroll --server https://… --code …   bind this computer to Rack Live (once)
    run                                   keep the connection and stream while someone watches
    install / uninstall                   start at sign-in (Windows: scheduled task, macOS: LaunchAgent)
    status / doctor                       what is configured / what would stop it from working
    permissions                           macOS: ask for the screen-recording permission"""
import argparse
import http.client
import json
import os
import sys
import threading
import time
from urllib.parse import urlsplit

from . import VERSION, config, core, platforms, source as src
from .wsclient import ConnectError, is_private_host, tls_context

LOG_LIMIT = 1_000_000


def make_logger(name='agent.log'):
    path = os.path.join(config.home(), name)
    try:
        if os.path.getsize(path) > LOG_LIMIT:
            os.replace(path, path + '.1')
    except OSError:
        pass

    def log(text):
        line = time.strftime('%Y-%m-%d %H:%M:%S ') + str(text)
        try:
            with open(path, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except OSError:
            pass
        if sys.stdout and sys.stdout.isatty():
            print(line, flush=True)
    return log


def post_json(server, path, body, allow_insecure=False, ca_file=None, timeout=20):
    u = urlsplit(server)
    if u.scheme == 'https':
        conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=tls_context(ca_file))
    elif u.scheme == 'http' and allow_insecure and is_private_host(u.hostname or ''):
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
    else:
        raise ConnectError('нужен адрес https:// (незащищённый http:// разрешён только для домашней сети и только явным ключом --allow-insecure-lan)')
    try:
        raw = json.dumps(body).encode()
        conn.request('POST', path, raw, {'Content-Type': 'application/json', 'Content-Length': str(len(raw)), 'User-Agent': 'RackLiveAgent/' + VERSION})
        res = conn.getresponse()
        data = res.read(1 << 20)
        try:
            payload = json.loads(data)
        except ValueError:
            payload = {}
        if res.status != 200:
            raise ConnectError(payload.get('error') or f'сервер ответил {res.status}')
        return payload
    except OSError as e:
        raise ConnectError('нет связи с сервером: ' + e.__class__.__name__)
    finally:
        conn.close()


def cmd_enroll(args):
    server = args.server.rstrip('/')
    plat = platforms.get()
    ffmpeg = config.find_ffmpeg()
    info = core.info_of(plat, src.available_encoders(ffmpeg) if ffmpeg else [], ffmpeg)
    res = post_json(server, '/api/rdagent/enroll', {'code': args.code, 'info': info}, args.allow_insecure_lan, args.ca)
    config.save({'server': server, 'id': res['id'], 'secret': res['secret'], 'name': res.get('name'), 'allow_insecure': bool(args.allow_insecure_lan),
                 'ca_file': args.ca or '', 'bound': time.time()})
    print(f"Привязано: «{res.get('name')}». Сервер: {server}")
    return 0


def cmd_run(args):
    cfg = config.load()
    if not cfg:
        print('Агент не привязан. Выполни enroll с кодом из Rack Live.', file=sys.stderr)
        return 2
    lock = single_instance()
    if not lock:
        print('Агент уже запущен.', file=sys.stderr)
        return 0
    log = make_logger()
    plat = platforms.get(service=bool(getattr(args, 'service_child', False)))
    ffmpeg = config.find_ffmpeg()
    agent = core.Agent(cfg, plat, ffmpeg=ffmpeg, log=log)
    log(f'агент {VERSION} запущен{" (служебный режим)" if plat.service else ""}, ffmpeg: {ffmpeg or "не найден"}')
    if plat.name == 'macos':
        perm = plat.permissions()
        log(f'разрешения macOS: запись экрана — {"да" if perm.get("screen") else "НЕТ"}, универсальный доступ — {"да" if perm.get("accessibility") else "НЕТ"}')
        threading.Thread(target=mac_status_loop, args=(plat, agent, log), daemon=True).start()
    agent.prepare()
    why = agent.run_forever()
    log('агент остановлен: ' + str(why))
    return 3 if why else 0


def mac_status_loop(platform, agent, log):
    root = config.home()
    status = os.path.join(root, 'setup-status.json')
    request = os.path.join(root, 'setup-request')
    while not agent.stop_flag.is_set():
        try:
            if os.path.isfile(request):
                os.unlink(request)
                platform.request_permissions()
            perm = platform.permissions()
            payload = {'screen': bool(perm.get('screen')), 'accessibility': bool(perm.get('accessibility')),
                       'online': agent.conn is not None, 'updated': time.time()}
            temp = status + '.tmp'
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(payload, f)
            os.replace(temp, status)
        except Exception as e:
            log('проверка разрешений: ' + str(e)[:120])
        agent.stop_flag.wait(2)


def single_instance(name='agent.lock'):
    path = os.path.join(config.home(), name)
    f = open(path, 'a+')
    try:
        if sys.platform == 'win32':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def cmd_service(args):
    """the supervisor of the service mode (a scheduled task as SYSTEM runs it at boot): keeps the agent alive in the console session"""
    if sys.platform != 'win32':
        print('Служебный режим есть только для Windows.', file=sys.stderr)
        return 2
    from . import winservice
    # a SYSTEM task has no profile of its own: the data folder is the one this program was installed into (…\RackLiveAgent\app\rl_agent.py)
    os.environ['RL_AGENT_HOME'] = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0])))
    lock = single_instance('service.lock')
    if not lock:
        return 0
    log = make_logger('service.log')
    script = os.path.abspath(sys.argv[0])
    home = config.home()
    log(f'служба {VERSION} запущена, данные в {home}')
    winservice.run_supervisor([sys.executable, '-I', script, 'run', '--service-child'], {'RL_AGENT_HOME': home, 'PYTHONIOENCODING': 'utf-8'}, log)
    return 0


def cmd_status(args):
    cfg = config.load()
    print('Версия агента:', VERSION)
    print('Привязка:', 'есть, сервер ' + cfg['server'] if cfg else 'нет')
    ff = config.find_ffmpeg()
    print('ffmpeg:', ff or 'не найден')
    if ff:
        print('Кодеры:', ', '.join(src.available_encoders(ff)) or 'нет')
    return 0


def cmd_doctor(args):
    ok = True
    cfg = config.load()
    print('привязка         :', 'ok' if cfg else 'НЕТ — выполни enroll')
    ok &= bool(cfg)
    ff = config.find_ffmpeg()
    print('ffmpeg           :', ff or 'НЕ НАЙДЕН')
    ok &= bool(ff)
    plat = platforms.get()
    if ff:
        enc = src.available_encoders(ff)
        print('кодеры в сборке  :', ', '.join(enc) or 'нет')
        pick = src.pick_encoder(ff, plat.name, enc)
        print('кодер запускается:', pick or 'НИ ОДИН (будет только режим JPEG)')
    print('экраны           :', ', '.join(f"{s['w']}x{s['h']}" + (' (основной)' if s['primary'] else '') for s in plat.screens()))
    if plat.name == 'macos':
        perm = plat.permissions()
        print('запись экрана    :', 'да' if perm.get('screen') else 'НЕТ — Системные настройки → Конфиденциальность → Запись экрана')
        print('универс. доступ  :', 'да' if perm.get('accessibility') else 'НЕТ — Системные настройки → Конфиденциальность → Универсальный доступ')
        ok &= bool(perm.get('ok'))
    if cfg:
        try:
            u = urlsplit(cfg['server'])
            import socket
            socket.create_connection((u.hostname, u.port or (443 if u.scheme == 'https' else 80)), timeout=8).close()
            print('сервер доступен  : ok')
        except OSError as e:
            print('сервер доступен  : НЕТ —', e.__class__.__name__)
            ok = False
    return 0 if ok else 1


def cmd_permissions(args):
    plat = platforms.get()
    if plat.name != 'macos':
        print('Только для macOS.')
        return 0
    plat.request_permissions()
    perm = plat.permissions()
    print('Запись экрана:', 'разрешена' if perm.get('screen') else 'не разрешена (открой Системные настройки → Конфиденциальность → Запись экрана)')
    print('Универсальный доступ:', 'разрешён' if perm.get('accessibility') else 'не разрешён (Конфиденциальность → Универсальный доступ → добавь Python)')
    return 0


def cmd_install(args):
    from . import autostart
    return autostart.install(sys.executable, os.path.abspath(sys.argv[0]))


def cmd_uninstall_service(args):
    from . import autostart
    return autostart.uninstall_service()


def cmd_uninstall(args):
    from . import autostart
    code = autostart.uninstall()
    config.remove()
    print('Агент удалён из автозапуска, привязка стёрта. Компьютер можно удалить и в Rack Live.')
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(prog='rl_agent', description='Агент быстрого рабочего стола Rack Live')
    sub = ap.add_subparsers(dest='cmd', required=True)
    e = sub.add_parser('enroll')
    e.add_argument('--server', required=True)
    e.add_argument('--code', required=True)
    e.add_argument('--allow-insecure-lan', action='store_true', help='разрешить http:// для адреса домашней сети (по умолчанию запрещено)')
    e.add_argument('--ca', default='', help='файл своего корневого сертификата, если сервер использует его')
    r = sub.add_parser('run')
    r.add_argument('--service-child', action='store_true', help='запущен службой в сеансе консоли (экран входа и UAC доступны)')
    for name in ('install', 'uninstall', 'status', 'doctor', 'permissions', 'service', 'uninstall-service'):
        sub.add_parser(name)
    args = ap.parse_args(argv)
    try:
        return {'enroll': cmd_enroll, 'run': cmd_run, 'install': cmd_install, 'uninstall': cmd_uninstall, 'status': cmd_status, 'doctor': cmd_doctor,
                'permissions': cmd_permissions, 'service': cmd_service, 'uninstall-service': cmd_uninstall_service}[args.cmd](args)
    except ConnectError as e:
        print('Ошибка:', e, file=sys.stderr)
        return 1
