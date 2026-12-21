"""One device, one connection, short-lived, in-memory grants. No panel credentials."""
import hashlib
import secrets
import time


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def revoke(hub, did):
    with hub.lock:
        for key, g in list(hub.grants.items()):
            if g['device'] == did or time.monotonic() >= g['deadline']:
                del hub.grants[key]
                if g.get('viewer'):
                    g['viewer'].close()


def issue(hub, device, access):
    if not device or not device.get('enabled', True) or not hub.platform(device) or access not in ('view','control'):
        raise ValueError('Нужны компьютер и право доступа')
    with hub.lock:
        rec = hub.by_device(device['id'])
        link = rec and hub.links.get(rec['id'])
        if not hub.enabled() or not link or link.dead or rec.get('service') or not link.info.get('caps', {}).get('mcp_consent'):
            raise ValueError('Требуется подключённый агент с подтверждением MCP')
        if link.viewer and not link.viewer.dead:
            raise ValueError('Рабочий стол занят')
        revoke(hub, device['id'])
        token = secrets.token_urlsafe(32)
        hub.grants[digest(token)] = dict(device=device['id'], aid=rec['id'], access=access,
                                         deadline=time.monotonic()+600, used=False, link=link)
        return token


def serve(handler, app):
    from .rdstream import HubError
    hub = app.rdstream
    auth = handler.headers.get('Authorization','')
    if (not auth.startswith('Bearer ') or handler.headers.get('Origin') or
            handler.headers.get('Upgrade','').lower() != 'websocket' or not handler.headers.get('Sec-WebSocket-Key')):
        return handler.err('MCP: доступ закрыт',403)
    key = digest(auth[7:])
    with hub.lock:
        g = hub.grants.get(key)
        if not g or g['used'] or g['deadline'] <= time.monotonic():
            return handler.err('MCP: доступ закрыт',403)
        d = app.store.device(g['device'])
        rec = hub.by_device(g['device'])
        if not d or not d.get('enabled',True) or not rec or rec['id'] != g['aid'] or hub.links.get(g['aid']) is not g['link']:
            return handler.err('MCP: привязка изменена',403)
        g['used'] = True
    def valid():
        current = app.store.device(g['device'])
        return (current is not None and hub.grants.get(key) is g and time.monotonic() < g['deadline']
                and hub.links.get(g['aid']) is g['link'] and hub.enabled()
                and current.get('enabled',True))
    def log(text):
        app.store.add_event(d['id'], d.get('name'), 'info', 'MCP '+g['access']+' '+text)
    try:
        handler._upgrade()
        hub.serve_viewer(handler.connection,g['aid'],handler.client_ip(),valid,log,
                         max_seconds=600,grant=g)
    except (HubError,OSError):
        pass
    finally:
        with hub.lock:
            hub.grants.pop(key,None)
