"""macOS monitoring over SSH using system utilities; no agent on the Mac."""
from . import Driver, FIELD_PASS
from .sshhost import SSHHost
from ..util import DriverError

SCRIPT = r'''set -eu
[ "$(uname -s)" = Darwin ] || { echo NOT_MACOS; exit 0; }
printf 'version='; /usr/bin/sw_vers -productVersion
printf 'model='; /usr/sbin/sysctl -n hw.model
printf 'memory='; /usr/sbin/sysctl -n hw.memsize
printf 'cpus='; /usr/sbin/sysctl -n hw.logicalcpu
printf 'pagesize='; /usr/sbin/sysctl -n hw.pagesize
printf 'availablepages='; /usr/bin/vm_stat | /usr/bin/awk '/Pages free:|Pages inactive:|Pages speculative:/ {gsub(/\./,"",$NF);sum+=$NF} END {print sum}'
printf 'cpu='; /usr/bin/top -l 1 -n 0 | /usr/bin/awk '/CPU usage/ {print $3 + $5; exit}'
printf 'disk='; /bin/df -k / | /usr/bin/awk 'NR==2 {print $2, $3, $4}'
printf 'uptime='; /usr/sbin/sysctl -n kern.boottime
'''

class MacOSHost(Driver):
    id = 'macos'
    title = 'Компьютер macOS (по SSH)'
    kind = 'pc'
    description = 'Mac mini, MacBook, iMac: версия macOS, память и диск; рабочий стол через встроенный общий экран.'
    fields = [{'name': 'host', 'label': 'Адрес (IP или имя)', 'type': 'text', 'required': True},
              {'name': 'sshPort', 'label': 'Порт SSH', 'type': 'text', 'default': '22'},
              {'name': 'username', 'label': 'Пользователь macOS', 'type': 'text', 'required': True},
              dict(FIELD_PASS, hint='Пароль пользователя macOS, если не используется SSH-ключ.'),
              {'name': 'privateKey', 'label': 'Приватный SSH-ключ', 'type': 'textarea', 'secret': True}]
    help = 'На Mac: Системные настройки → Основные → Общий доступ → Удалённый вход. Разреши доступ нужному пользователю и укажи его логин и SSH-ключ.'

    def plugins(self, cfg):
        from ..windesktop import CARD
        from .. import rdstream
        return {'plugins': [dict(CARD, description='Рабочий стол macOS через встроенный общий экран и SSH.', drivers=['macos'], platform='macos'), rdstream.card_template('macos')]}

    def poll(self, cfg):
        import re, time
        text = SSHHost()._run(cfg, SCRIPT, timeout=30)
        if 'NOT_MACOS' in text:
            raise DriverError('По этому адресу отвечает не macOS')
        data = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
        if not data.get('version') or not data.get('model'):
            raise DriverError('macOS не отдала сведения о системе')
        summary = {'model': data['model'].strip(), 'fw': 'macOS ' + data['version'].strip(), 'ip': cfg.get('host', '')}
        m = re.search(r'sec\s*=\s*(\d+)', data.get('uptime', ''))
        if m: summary['uptime'] = max(0, int(time.time()) - int(m.group(1)))
        try:
            total_mem = int(data['memory'])
            avail_mem = int(data['availablepages']) * int(data['pagesize'])
            summary['mem'] = round(max(0, min(100, 100 * (1 - avail_mem / total_mem))), 1)
        except (KeyError, ValueError, ZeroDivisionError): pass
        try: summary['cpu'] = max(0, min(100, float(data['cpu'])))
        except (KeyError, ValueError): pass
        volumes = []
        try:
            total, _, free = map(int, data['disk'].split()[:3])
            used = max(0, total - free)
            if total > 0:
                volumes = [{'name': '/', 'total': total * 1024, 'used': used * 1024, 'status': 'normal' if used / total < .95 else 'почти заполнен'}]
        except (KeyError, ValueError): pass
        return {'status': 'online', 'summary': summary, 'ports': [], 'clients': [], 'children': [],
                'storage': {'volumes': volumes, 'disks': []}, 'services': [], 'sections': [{'title': 'Система', 'rows': [['ОС', 'macOS ' + data['version'].strip()], ['Модель', data['model'].strip()], ['Логических процессоров', data.get('cpus', '—').strip()], ['Подключение', 'SSH, без агента']]}]}
