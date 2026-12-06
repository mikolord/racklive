"""Owner-installed local plugin. Admin control stays behind Rack Live authentication.
Agents receive only their own explicitly queued commands through pinned TLS.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PORT = 9997
ROOT = os.path.dirname(__file__)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Hub:
    def __init__(self, directory, enabled=lambda: True, event=lambda *a: None):
        self.directory, self.enabled, self.event = directory, enabled, event
        os.makedirs(directory, mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.path = os.path.join(directory, 'agents.json')
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except FileNotFoundError:
            self.data = {'agents': {}, 'invites': {}}

    def save(self):
        p = self.path + '.tmp'
        fd = os.open(p, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(self.data, f)
        os.replace(p, self.path)

    def invite(self, name):
        name = str(name).strip()[:60]
        if not name:
            raise ValueError('Укажи название компьютера')
        with self.lock:
            self.data['invites'] = {k:v for k,v in self.data['invites'].items() if v['until'] > time.time()}
            if len(self.data['invites']) >= 20:
                raise ValueError('Слишком много приглашений')
            code = secrets.token_urlsafe(32)
            self.data['invites'][digest(code)] = {'name': name, 'until': time.time()+1200}
            self.save()
            return code

    def peek(self, code):
        v = self.data['invites'].get(digest(code))
        if not v or v['until'] < time.time():
            raise ValueError('Ссылка истекла или уже использована')
        return v

    def enroll(self, code, host):
        with self.lock:
            v = self.peek(code)
            ident, token = secrets.token_hex(8), secrets.token_urlsafe(40)
            self.data['agents'][ident] = {'id': ident, 'name': v['name'], 'host': str(host)[:80],
                'tokenHash': digest(token), 'seen': 0, 'jobs': []}
            del self.data['invites'][digest(code)]
            self.save()
            self.event('info', 'Подключён Windows Agent: '+v['name'])
            return {'id': ident, 'token': token}

    def poll(self, ident, token, result=None):
        with self.lock:
            a = self.data['agents'].get(str(ident))
            if not a or not hmac.compare_digest(a['tokenHash'], digest(token)):
                raise PermissionError('Доступ отозван')
            a['seen'] = time.time()
            if isinstance(result, dict):
                job = next((j for j in a['jobs'] if j['id'] == result.get('id') and j['state']=='running'), None)
                if job:
                    job.update(state='done', output=str(result.get('output',''))[:65536],
                               exitCode=result.get('exitCode'), finished=time.time())
            job = next((j for j in a['jobs'] if j['state']=='queued'), None)
            if job:
                job['state']='running'
            self.save()
            return {'job': {k:job[k] for k in ('id','script')} if job else None}

    def submit(self, ident, script):
        if not isinstance(script, str) or not script.strip() or len(script)>16000:
            raise ValueError('Команда пустая или слишком длинная')
        with self.lock:
            a = self.data['agents'].get(str(ident))
            if not a or time.time()-a['seen']>30:
                raise ValueError('Компьютер не в сети')
            if any(j['state'] in ('queued','running') for j in a['jobs']):
                raise ValueError('Предыдущая команда ещё не завершена')
            a['jobs'] = a['jobs'][-19:]
            job = {'id':secrets.token_hex(8), 'script':script, 'state':'queued', 'created':time.time()}
            a['jobs'].append(job)
            self.save()
            self.event('warning', 'Команда Windows Agent: '+a['name']+' / '+job['id'])
            return {'ok':True, 'id':job['id']}

    def public(self):
        with self.lock:
            return {'agents':[{k:v for k,v in a.items() if k!='tokenHash'} for a in self.data['agents'].values()]}

    def revoke(self, ident):
        with self.lock:
            self.data['agents'].pop(str(ident),None)
            self.save()
            self.event('warning', 'Отозван доступ Windows Agent '+str(ident))
        return {'ok':True}


PIN_CS = r'''Add-Type -TypeDefinition 'using System; using System.Net; using System.Security.Cryptography; public static class RackLiveTls { public static void Set(string pin) { ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12; ServicePointManager.ServerCertificateValidationCallback = (s,c,ch,e) => c != null && BitConverter.ToString(SHA256.Create().ComputeHash(c.GetRawCertData())).Replace("-", "").Equals(pin, StringComparison.OrdinalIgnoreCase); } }'
[RackLiveTls]::Set('__PIN__')
'''


def pinned(pin):
    lines = PIN_CS.replace('__PIN__', pin).splitlines()
    return "if (-not ('RackLiveTls' -as [type])) { " + lines[0] + " }\n" + '\n'.join(lines[1:]) + '\n'


def installer(base, code, pin):
    with open(os.path.join(ROOT,'agent.txt'),encoding='utf-8') as f:
        agent = f.read()
    return "$ErrorActionPreference='Stop'\n" + pinned(pin) + '''
$admin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (!$admin) { throw 'Run PowerShell as Administrator and retry.' }
$dir=Join-Path $env:ProgramData 'RackLiveWindowsAgent'
New-Item -ItemType Directory -Force $dir | Out-Null
& icacls.exe $dir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cannot protect agent folder' }
Stop-ScheduledTask -TaskName 'RackLive Windows Agent' -ErrorAction SilentlyContinue
$enroll=Invoke-RestMethod -Uri '__BASE__/enroll' -Method Post -ContentType 'application/json' -Body (@{code='__CODE__';host=$env:COMPUTERNAME}|ConvertTo-Json)
$cfg=@{base='__BASE__';id=$enroll.id;token=$enroll.token;pin='__PIN__'}
$cfg | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $dir 'config.json')
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__AGENT__')) | Set-Content -Encoding UTF8 (Join-Path $dir 'agent.ps1')
$action=New-ScheduledTaskAction -Execute "$env:SystemRoot\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "'+(Join-Path $dir 'agent.ps1')+'"')
$trigger=New-ScheduledTaskTrigger -AtStartup
$settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'RackLive Windows Agent' -Action $action -Trigger $trigger -Settings $settings -User SYSTEM -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName 'RackLive Windows Agent'
Write-Host 'RackLive Windows Agent installed. Return to the controller.' -ForegroundColor Green
'''.replace('__BASE__',base).replace('__CODE__',code).replace('__PIN__',pin).replace('__AGENT__',base64.b64encode(agent.encode()).decode())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log enrollment codes or agent credentials.

    def reply(self, code, data, text=False):
        b = data.encode() if text else json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type','text/plain; charset=utf-8' if text else 'application/json')
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(b)

    def handle_one_request(self):
        self.connection.settimeout(15)
        super().handle_one_request()

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        hub = self.server.hub
        if not hub.enabled():
            return self.reply(403, {'error':'Plugin disabled'})
        try:
            # This endpoint is deliberately for LAN/VPN, not an Internet listener.
            if not ipaddress.ip_address(self.client_address[0]).is_private:
                raise PermissionError('LAN/VPN only')
            path = urlsplit(self.path)
            n = int(self.headers.get('Content-Length','0'))
            if n<0 or n>100000:
                return self.reply(413, {'error':'Too large'})
            b = json.loads(self.rfile.read(n)) if post else {}
            if path.path=='/install' and not post:
                code=parse_qs(path.query).get('code',[''])[0]
                with hub.lock:
                    hub.peek(code)
                return self.reply(200,installer(self.server.base,code,self.server.pin),True)
            if path.path=='/enroll' and post:
                return self.reply(200,hub.enroll(str(b.get('code','')),b.get('host','')))
            if path.path=='/poll' and post:
                token=self.headers.get('Authorization','').removeprefix('Bearer ')
                return self.reply(200,hub.poll(b.get('id'),token,b.get('result')))
            return self.reply(404,{'error':'Not found'})
        except PermissionError as e:
            self.reply(403,{'error':str(e)})
        except (ValueError,TypeError,KeyError):
            self.reply(400,{'error':'Invalid request or expired code'})
        except Exception:
            self.reply(500,{'error':'Agent request failed'})


def register(api):
    hub=Hub(api.data_dir,lambda: api._h.is_on(api.id),api.event)
    cert,key=[os.path.join(api.data_dir,n) for n in ('tls.crt','tls.key')]
    if not os.path.exists(cert):
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','3650',
            '-keyout',key,'-out',cert,'-subj','/CN=RackLive Windows Agent'],check=True,capture_output=True)
        os.chmod(key,0o600)
    raw=ssl.PEM_cert_to_DER_cert(open(cert).read())
    pin=hashlib.sha256(raw).hexdigest().upper()
    # Bind once; private peers only. No router port forwarding is required.
    server=ThreadingHTTPServer(('0.0.0.0',PORT),Handler)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert,key)
    server.socket=context.wrap_socket(server.socket,server_side=True,do_handshake_on_connect=False)
    server.hub,server.pin=hub,pin
    # Controller's LAN IP, determined by the actual outbound interface.
    import socket
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1',9));host=s.getsockname()[0]
    finally:
        s.close()
    server.base='https://'+host+':'+str(PORT)
    threading.Thread(target=server.serve_forever,daemon=True,name='windows-agent').start()
    def make(req):
        code=hub.invite(req.json().get('name','Windows PC'))
        bootstrap=pinned(pin)+"\nInvoke-Expression (Invoke-WebRequest -UseBasicParsing -Uri '"+server.base+'/install?code='+code+"').Content"
        command='powershell.exe -NoProfile -ExecutionPolicy Bypass -EncodedCommand '+base64.b64encode(bootstrap.encode('utf-16le')).decode()
        return {'ok':True,'command':command,'minutes':20}
    api.route('GET','status',lambda req:hub.public())
    api.route('POST','invite',make)
    api.route('POST','run',lambda req:hub.submit(req.json().get('id'),req.json().get('script')))
    api.route('POST','revoke',lambda req:hub.revoke(req.json().get('id')))
    def stop_disabled():
        # Local plugin API stops scheduled callbacks on disable; independent watcher
        # must close the socket too, otherwise a disabled plugin would retain it.
        time.sleep(2)
        while hub.enabled():
            time.sleep(2)
        server.shutdown()
        server.server_close()
    threading.Thread(target=stop_disabled,daemon=True,name='windows-agent-stop').start()
