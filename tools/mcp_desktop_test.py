"""Loopback only: real relay, synthetic JPEG, fake consent UI, no desktop."""
import tempfile,time,threading,io,json,base64,subprocess,sys
from pathlib import Path
from PIL import Image
from rdstream_test import Api,start_server,FakeSource
from rlagent import core,platforms,wsclient
import racklive_mcp as m
from unittest.mock import patch

class Frames(FakeSource):
    codec='jpeg'
    def events(self):
        buf=io.BytesIO()
        Image.new('RGB',(320,240)).save(buf,'JPEG')
        while not self.dead:
            time.sleep(.04)
            yield ('image',buf.getvalue())

class Approval:
    status='approved'
    def __init__(self,platform,opts): self.access=opts['access']
    def active(self): return self.status=='approved'
    def poll(self): return self.status
    def close(self): pass

def wait(fn):
    for _ in range(100):
        if fn():return
        time.sleep(.05)
    raise AssertionError('timeout')

def run(data):
    proc,port=start_server(data)
    base='http://127.0.0.1:'+str(port)
    api=Api(base)

    agent=None
    try:
        for i in range(100):
            try: api.call('/api/state'); break
            except OSError:time.sleep(.1)
        assert api.call('/api/setup',{'password':'test-only-pass'})[0]==200
        api.call('/api/rdagent/enable',{'on':True})
        inv=api.call('/api/rdagent/invite',{'name':'TEST','platform':'macos'})[1]
        did=inv['device']['id']
        rec=api.call('/api/rdagent/enroll',{'code':inv['url'].split('code=')[1],'info':{'os':'Darwin'}},anon=True)[1]
        plat=platforms.Mock(320,240)
        agent=core.Agent({'server':base,'id':rec['id'],'secret':rec['secret'],'allow_insecure':True},plat,
                         encoders=['mjpeg'],source_factory=lambda *a:Frames(),log=lambda x:None)
        agent.info['caps']['mcp_consent']=True
        threading.Thread(target=agent.run_forever,daemon=True).start()
        wait(lambda:api.call('/api/rdagent/status',{})[1]['agents'][0]['online'])
        m.grantfile=Path(data)/'grant.json'
        api.opener.addheaders=[('X-Forwarded-Proto','https')]
        def issue(access):
            status,g=api.call('/api/rdagent/grant',{'deviceId':did,'access':access})
            assert status==200,status
            m.grantfile.write_text(json.dumps(g))
        def rpc(name,**args):
            return m.rpc({'method':'tools/call','params':{'name':name,'arguments':args}})
        original=wsclient.Conn
        def loop(url,**kw):
            assert url=='wss://127.0.0.1:'+str(port)+'/api/desktop/mcp'
            return original(url.replace('wss:','ws:'),allow_insecure=True,**kw)
        with patch.object(m.wsclient,'Conn',loop),patch.object(core.consent,'Consent',Approval):
            issue('view')
            assert rpc('open',computer='other').get('isError')
            assert not rpc('open',computer='TEST').get('isError')
            pic=rpc('screenshot')['content'][0]
            assert pic['type']=='image' and Image.open(io.BytesIO(base64.b64decode(pic['data']))).size==(320,240)
            assert rpc('mouse',x=1,y=1,mask=1).get('isError')
            m.session.send(t='ptr',x=12,y=21,m=1)
            time.sleep(.2)
            assert not any(e[0]=='button' for e in plat.log)
            rpc('close')
            assert rpc('open',computer='TEST').get('isError')
            print('view, image, target, replay OK')
            time.sleep(.3)
            issue('control')
            assert not rpc('open',computer='TEST').get('isError')
            for mask in [1,0]: assert not rpc('mouse',x=10,y=15,mask=mask).get('isError')
            for down in [True,False]: assert not rpc('key',keysym=97,code='KeyA',down=down).get('isError')
            wait(lambda:('button','left',True) in plat.log and ('char','a',True) in plat.log)
            api.call('/api/rdagent/ungrant',{'deviceId':did})
            wait(lambda:m.session.closed)
            assert rpc('screenshot').get('isError')
            time.sleep(.3)
            issue('control')
            Approval.status='mcp_denied'
            assert rpc('open',computer='TEST').get('isError')
            print('control, revocation, denial OK')
    finally:
        if m.session:m.session.close()
        if agent:agent.stop_flag.set()
        proc.terminate();proc.wait(timeout=10)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as data:run(data)
