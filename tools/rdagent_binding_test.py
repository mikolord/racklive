"""Invitation lifecycle on an isolated local server, including collector-backed cards."""
import json
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from rdstream_test import Api, FakeSource, start_server
from rlagent import core, platforms
from rackd.rdstream import Hub, HubError


def code(inv):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(inv['url']).query)['code'][0]


def run_binding_tests(data):
    proc, port = start_server(data)
    base = f'http://127.0.0.1:{port}'
    api = Api(base)
    agents = []

    def req(path, body=None, status=200, anon=False):
        actual, result = api.call(path, body, anon=anon)
        assert actual == status, (path, actual, status)
        return result

    def invite(did, **extra):
        return req('/api/rdagent/invite', dict(deviceId=did, **extra))

    def enroll(inv, status=200):
        return req('/api/rdagent/enroll', {'code': code(inv), 'info': {'os': 'Darwin 25.0'}},
                   status=status, anon=True)

    def push_site(token, devices, path='/api/site', expected=200):
        request = urllib.request.Request(base + path, data=json.dumps(
            {'devices': devices}).encode(), headers={
            'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                actual = response.status
        except urllib.error.HTTPError as error:
            actual = error.code
        assert actual == expected, (path, actual, expected)

    try:
        for _ in range(100):
            try:
                api.call('/api/state')
                break
            except OSError:
                time.sleep(.2)
        req('/api/setup', {'password': 'test-only-pass'})
        req('/api/rdagent/enable', {'on': True})
        dev = req('/api/devices', {'driver': 'macos', 'name': 'My Mac', 'host': '127.0.0.1',
                                   'username': 'owner', 'password': 'test-ssh-only'})['device']
        did = dev['id']

        req('/api/rdagent/invite', {'deviceId': did}, 401, anon=True)
        req('/api/rdagent/invite', {'deviceId': 'missing'}, 404)
        req('/api/rdagent/invite', {'deviceId': did, 'platform': 'windows'}, 400)
        inv = invite(did)
        assert inv['device']['id'] == did and not inv['createdDevice']
        assert inv['device'].get('passwordSet') and 'password' not in inv['device']
        req('/api/rdagent/invite/cancel', {'iid': inv['iid']})
        again = invite(did)
        assert again['device']['id'] == did
        old = enroll(again)
        enroll(again, 403)

        first = invite(did)
        second = invite(did)
        enroll(first, 403)
        assert req('/api/rdagent/status', {})['agents'][0]['id'] == old['id']
        replacement = enroll(second)
        assert replacement['id'] != old['id']
        status = req('/api/rdagent/status', {})
        assert [x['id'] for x in status['agents']] == [replacement['id']]
        cards = req('/api/devices/' + did + '/plugins', {'op': 'status'})['plugins']
        legacy = next(c for c in cards if c['id'] == 'desktop')
        fast = next(c for c in cards if c['id'] == 'fastdesktop')
        assert not legacy.get('ready') and fast['agent']['id'] == replacement['id']
        pending = invite(did)
        req('/api/rdagent/revoke', {'id': replacement['id']})
        enroll(pending, 403)
        assert req('/api/rdagent/status', {})['agents'] == []
        print('Existing macOS card, secrets, cancellation, rebind, revoke and replay OK')

        placeholder = req('/api/devices', {'driver': 'agentpc', 'name': 'Existing card',
                                           'platform': 'macos'})['device']
        inv = invite(placeholder['id'])
        req('/api/rdagent/invite/cancel', {'iid': inv['iid']})
        assert invite(placeholder['id'])['device']['id'] == placeholder['id']
        fresh = req('/api/rdagent/invite', {'name': 'New remote', 'platform': 'macos'})
        assert fresh['createdDevice']
        req('/api/rdagent/invite/cancel', {'iid': fresh['iid']})
        req('/api/rdagent/invite', {'deviceId': fresh['device']['id']}, 404)
        print('Existing agent card survives cancellation; new empty invitation card is removed')

        site = req('/api/sites', {'name': 'Collector test'})
        site_devices = [{'key': 'mac', 'driver': 'macos', 'kind': 'pc',
                         'name': 'Collector Mac', 'state': {'status': 'online'}}]
        site_did = f"s{site['id']}-mac"
        push_site(site['token'], site_devices)
        push_site(site['token'], site_devices, '/api/rdagent/invite', 401)
        push_site(site['token'], site_devices, '/api/desktop/open', 401)
        inv = invite(site_did)
        rec = enroll(inv)
        cards = req('/api/devices/' + site_did + '/plugins', {'op': 'status'})
        assert cards['plugins'][0]['agent']['id'] == rec['id']
        agent = core.Agent({'server': base, 'id': rec['id'], 'secret': rec['secret'],
                            'allow_insecure': True}, platforms.Mock(), ffmpeg=None,
                           encoders=['libx264'], log=lambda _: None, source_factory=lambda *a: FakeSource())
        agents.append(agent)
        threading.Thread(target=agent.run_forever, daemon=True).start()
        for _ in range(50):
            if req('/api/rdagent/status', {})['agents'][0]['online']:
                break
            time.sleep(.1)
        opened = req('/api/desktop/open', {'device': site_did})
        assert opened['engine'] == 'stream'
        pending = invite(site_did)
        push_site(site['token'], [])
        push_site(site['token'], site_devices)
        assert req('/api/rdagent/status', {})['agents'] == []
        enroll(pending, 403)
        req('/api/desktop/open', {'device': site_did}, 400)
        print('Collector binding is admin-only and uses stream; removal expires old access')
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def expiry_test(data):
    hub = Hub(data)
    hub.set_enabled(True)
    invitation = hub.new_code('macos', device='test-card')
    hub.codes[hub._h(invitation['code'])]['until'] = time.time() - 1
    assert hub.peek_code(invitation['code']) is None
    try:
        hub.enroll(invitation['code'], {}, 'test')
    except HubError:
        pass
    else:
        raise AssertionError('expired invitation accepted')
    print('Invitation expiry OK')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as data:
        run_binding_tests(data)
    with tempfile.TemporaryDirectory() as data:
        expiry_test(data)
