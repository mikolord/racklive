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
        shortcuts = []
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
            zip_url = inv['url'].replace('/join?', '/windows.zip?')
            req = urllib.request.Request(zip_url,headers={'X-Forwarded-Proto':'https'})
            def check_zip(status):
                try:
                    with urllib.request.urlopen(req) as response:
                        assert response.status == status
                        assert response.headers['Cache-Control']=='no-store'
                        with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
                            import json
                            assert sorted(archive.namelist()) == ['RackLiveAgent.exe','racklive-invite.json']
                            assert archive.read('RackLiveAgent.exe').startswith(b'MZ')
                            assert json.loads(archive.read('racklive-invite.json'))['url']==inv['url'].replace('http://','https://')
                except urllib.error.HTTPError as error:
                    assert error.code==status
            check_zip(200 if os=='Windows' else 400)
            if os=='Windows':
                assert page.locator('#win a[download]').first.get_attribute('href').startswith('/api/rdagent/windows.zip?')
                script=urllib.request.urlopen(inv['url'].replace('/join?', '/install.ps1?')).read()
                assert script.startswith(b'\xef\xbb\xbf') and b'RL_STEP:done' in script
            pair = {'code':inv['url'].split('code=')[1], 'info':{'os':'Darwin' if os=='Mac' else 'Windows'}}
            assert api.call('/api/rdagent/enroll',pair,anon=True)[0]==200
            page.goto(base+'/?device='+dev['id']+'&tab=plugins&plugin=fastdesktop')
            check_zip(403)
            page.get_by_text('Установить рабочий стол отдельно',exact=True).click()
            link=page.get_by_text('Открыть страницу установки',exact=True).get_attribute('href')
            assert link.startswith(base+'/desktop-app/') and link.endswith('/?install=1')
            shortcut=browser.new_page(viewport={'width':390,'height':844})
            opens=[]
            shortcut.on('request',lambda r:opens.append(r.post_data_json) if r.url.endswith('/api/desktop/open') else None)
            shortcut.goto(link)
            shortcut.locator('#install-popup').wait_for(state='visible',timeout=4000)
            assert not opens
            manifest=shortcut.locator('link[rel=manifest]').get_attribute('href')
            meta=shortcut.request.get(base+manifest).json()
            assert meta['id']==meta['scope']==meta['start_url'] and meta['name']==dev['name']
            assert meta['id'] not in shortcuts
            shortcuts.append(meta['id'])
            assert all(shortcut.request.get(base+icon['src']).ok for icon in meta['icons'])
            shortcut.evaluate("localStorage.setItem('rl-desktop-engine','vnc')")
            with shortcut.expect_response(lambda r:r.url.endswith('/api/desktop/open'),timeout=5000) as opened:
                shortcut.goto(base+meta['start_url'])
            assert opens==[{'device':dev['id'],'engine':'auto'}] and opened.value.status==401
            # Safari can save the current install URL as the home-screen launch URL.
            shortcut.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
            opens.clear()
            with shortcut.expect_response(lambda r:r.url.endswith('/api/desktop/open'),timeout=5000) as opened:
                shortcut.goto(link)
            assert opens==[{'device':dev['id'],'engine':'auto'}] and opened.value.status==401
            assert shortcut.locator('#install-popup').is_hidden()
            shortcut.close()
            print(os,'isolated PWA, login required OK')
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
        page.goto(base+'/?tsec=devices#tools')
        page.locator('.dev-card').first.wait_for()
        cards=page.locator('.dev-card').all_inner_texts()
        assert 'Test Windows' in cards[0] and 'Test Mac' in cards[1]
        print('newest first OK')
        for path,prefix in [('RackLiveAgent.exe',b'MZ'),('RackLiveAgent.zip',b'PK'),('racklive-ssh.ps1',b'#Requires'),('racklive-ssh.command',b'#!/bin/bash')]:
            with urllib.request.urlopen(base+'/'+path) as r: assert r.read().startswith(prefix),path
        assert not errors,errors
        print('downloads OK')
        browser.close()
    finally: proc.terminate();proc.wait(timeout=10)
