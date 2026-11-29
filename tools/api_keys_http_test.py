import os, sys, subprocess, tempfile, time, urllib.request, urllib.error, json, http.cookiejar, pathlib, socket
root=str(pathlib.Path(__file__).resolve().parents[1])
tmp=tempfile.TemporaryDirectory(); sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
env=dict(os.environ,RL_DATA=tmp.name,RL_PORT=str(port),PYTHONIOENCODING='utf-8');env.pop('RL_DEMO',None)
p=subprocess.Popen([sys.executable,'-c',"from rackd import windesktop; windesktop.Desktops.state=lambda self,did:{'ready':True,'password':'fixture'}; from rackd.server import main; main()"],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
base=f'http://127.0.0.1:{port}';op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def req(path, body=None, key=None, cookie=True, method=None, origin=False):
 h={};data=None
 if origin:h['Origin']=base
 if body is not None: data=json.dumps(body).encode();h['Content-Type']='application/json'
 if key is not None:h['Authorization']='Bearer '+key
 try:
  r=(op.open if cookie else urllib.request.urlopen)(urllib.request.Request(base+path,data=data,headers=h,method=method),timeout=10);return r.status,json.loads(r.read())
 except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
try:
 for i in range(80):
  try:req('/api/state');break
  except Exception:time.sleep(.2)
 assert req('/api/setup',{'password':'test-only-pass'})[0]==200
 status,r=req('/api/keys/create',{'name':'Test agent'});assert status==200;key=r['key']
 status,r=req('/api/state',key=key,cookie=False);assert status==200 and r['authed']
 status,r=req('/api/settings',{'title':'API test'},key=key,cookie=False,method='PUT');assert status==200
 status,r=req('/api/keys/list',{},key=key,cookie=False);assert status==200 and len(r['keys'])==1;ident=r['keys'][0]['id']
 assert key not in pathlib.Path(tmp.name,'api_keys.json').read_text(encoding='utf-8')
 device=req('/api/devices',{'driver':'windows','name':'Test Windows','host':'127.0.0.1','username':'tester'})[1]['device']['id']
 desk=req('/api/desktop/open',{'device':device},key=key,cookie=False)[1]['ticket']
 assert req('/api/desktop/ws?t='+desk,cookie=False,origin=True)[0]==400
 desk_revoked=req('/api/desktop/open',{'device':device},key=key,cookie=False)[1]['ticket']
 ticket=req('/api/term/ticket',{},key=key,cookie=False)[1]['t']
 assert req('/api/term/ws?t='+ticket,cookie=False)[0]==400
 revoked_ticket=req('/api/term/ticket',{},key=key,cookie=False)[1]['t']
 assert req('/api/keys/list',{},key='rlk_invalid',cookie=False)[0]==401
 assert req('/api/keys/revoke',{'id':ident})[1]['ok']
 assert req('/api/keys/list',{},key=key,cookie=False)[0]==401
 assert req('/api/term/ws?t='+revoked_ticket,cookie=False)[0]==401
 assert req('/api/desktop/ws?t='+desk_revoked,cookie=False,origin=True)[0]==401
 print('API key lifecycle: OK')
finally:
 p.terminate();p.wait(timeout=10);tmp.cleanup()
