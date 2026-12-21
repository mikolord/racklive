"""A computer that cannot be reached from outside (grey IP, another network): there is no SSH to it and no address to poll.
Its agent (rackd/rdstream.py, agent/) dials out to Rack Live; this driver only reports whether that connection is alive."""
import time

from . import Driver
from .. import rdstream
from ..util import DriverError


class AgentPC(Driver):
    id = 'agentpc'
    title = 'Удалённый компьютер (агент, серый IP)'
    kind = 'pc'
    description = ('Компьютер или Mac в другой сети или за серым IP: на нём работает маленький агент, который сам подключается к Rack Live. '
                   'Без проброса портов и VPN. Экран — быстрый видеопоток, управление с телефона.')
    fields = [{'name': 'platform', 'label': 'Система компьютера', 'type': 'select', 'default': 'windows',
               'options': [{'value': 'windows', 'label': 'Windows'}, {'value': 'macos', 'label': 'macOS'}]}]
    help = 'После добавления открой «Плагины» → «Удалённый рабочий стол» и открой страницу установки по одноразовой ссылке.'

    def plugins(self, cfg):
        return {'plugins': [rdstream.card_template(cfg.get('platform'))]}

    def poll(self, cfg):
        hub = rdstream.HUB
        rec = hub.by_device(cfg.get('id')) if hub else None
        if not rec:
            raise DriverError('агент ещё не привязан: «Плагины» → «Быстрый рабочий стол»')
        pub = hub.public(rec)
        info = pub.get('info') or {}
        if not pub['online']:
            seen = pub.get('seen')
            raise DriverError('агент не в сети' + (f" (последний раз {time.strftime('%d.%m %H:%M', time.localtime(seen))})" if seen else ''))
        screens = info.get('screens') or []
        return {'status': 'online',
                'summary': {'model': info.get('host') or rec['name'], 'fw': info.get('os') or rec['platform'], 'ip': pub.get('ip') or ''},
                'metrics': [{'label': 'Агент', 'value': 'v' + str(info.get('ver') or '?')}, {'label': 'Кодер', 'value': info.get('enc') or 'JPEG'},
                            {'label': 'Экраны', 'value': ', '.join(f"{s['w']}×{s['h']}" for s in screens) or '—'}],
                'sections': [{'title': 'Быстрый рабочий стол', 'rows': [['Подключение', 'исходящее, агент → Rack Live'], ['Система', info.get('os') or '—'],
                                                                    ['Сейчас смотрят', 'да' if pub.get('busy') else 'нет']]}]}
