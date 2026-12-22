import tempfile,time,urllib.request,zipfile,io
from rdstream_test import Api,start_server
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
    proc,port=start_server(data)
    base=f'http://127.0.0.1:{port}'
    api=Api(base)
    try:
        for i in range(100):
            try: api.call('/api/state'); break
            except OSError: time.sleep(.15)
        assert api.call('/api/setup',{'password':'test-only-pass'})[0]==200
        api.call('/api/rdagent/enable',{'on':True})
        api.call('/api/tour',{})
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.set_default_timeout(5000)
        page.context.add_cookies([dict(name=c.name,value=c.value,url=base) for c in api.jar])
        errors=[]
        page.on('pageerror',lambda e: errors.append(type(e).__name__))
        for os in ['Mac','Windows']:
            page.goto(base+'/?add=1')
            page.get_by_text('Добавить '+os+' без SSH',exact=True).click()
            page.locator('input.input:visible').last.fill('Test '+os)
            with page.expect_response(lambda r:r.url==base+'/api/devices' and r.request.method=='POST') as res:
                page.get_by_text('Сохранить карточку',exact=True).click()
            dev=res.value.json()['device']
            assert dev['driver']=='agentpc' and dev['platform']==('macos' if os=='Mac' else 'windows')
            page.goto(base+'/?device='+dev['id']+'&tab=plugins&plugin=fastdesktop')
            page.get_by_text('Подключить и скачать агент',exact=True).click()
            page.get_by_text('Создать ссылку',exact=True).wait_for()
            assert page.locator('select').filter(has=page.locator('option[value="'+dev['id']+'"]')).first.input_value()==dev['id']
            inv=api.call('/api/rdagent/invite',{'deviceId':dev['id']})[1]
            assert inv['device']['id']==dev['id']
            page.goto(inv['url'])
            assert page.locator('a[download]').count()==3
            assert page.locator('#mac' if os=='Mac' else '#win').is_visible()
            pair = {'code':inv['url'].split('code=')[1], 'info':{'os':'Darwin' if os=='Mac' else 'Windows'}}
            assert api.call('/api/rdagent/enroll',pair,anon=True)[0]==200
            page.goto(base+'/?device='+dev['id']+'&tab=plugins&plugin=fastdesktop')
            revoke = page.get_by_text('Отвязать компьютер',exact=True)
            revoke.click()
            page.get_by_text('Отвязать компьютер?',exact=True).wait_for()
            page.get_by_text('Отмена',exact=True).last.click()
            assert any(a['device']==dev['id'] for a in api.call('/api/rdagent/status',{})[1]['agents'])
            revoke.click()
            with page.expect_response(lambda r:r.url==base+'/api/rdagent/revoke') as result:
                page.get_by_text('Отвязать',exact=True).click()
            assert result.value.ok
            page.get_by_text('Подключить и скачать агент',exact=True).wait_for()
            assert not any(a['device']==dev['id'] for a in api.call('/api/rdagent/status',{})[1]['agents'])
            print(os,'card + join + cancel + revoke OK')
        for path,prefix in [('RackLiveAgent.exe',b'MZ'),('RackLiveAgent.zip',b'PK'),('racklive-ssh.ps1',b'#Requires'),('racklive-ssh.command',b'#!/bin/bash')]:
            with urllib.request.urlopen(base+'/'+path) as r: assert r.read().startswith(prefix),path
        assert not errors,errors
        print('downloads OK')
        browser.close()
    finally: proc.terminate();proc.wait(timeout=10)
