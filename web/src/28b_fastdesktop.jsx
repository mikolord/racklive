// «Быстрый рабочий стол» — плагин устройства: агент на компьютере сам подключается к Rack Live (серый IP, без проброса портов).
// Сервер: rackd/rdstream.py, агент: agent/, экран: web/desktop.html + web/vendor/rlstream/stream.js.
function FastDesktopPlugin({ p, device, reload, legacy }) {
  const confirm = useConfirm(), toast = useToast();
  const [busy, setBusy] = useState(false), [err, setErr] = useState('');
  const [invite, setInvite] = useState(false);
  const platform = p.platform || device.platform || 'windows';
  const call = (path, body) => api(path, { method: 'POST', body: body || {} });
  const agent = p.agent;
  const grant = async access => {
    if (access && !await confirm('Один сеанс до 10 минут для «' + device.name + '». ' + (access === 'control' ? 'Просмотр и управление.' : 'Только просмотр.') + ' Файл допуска конфиденциален. Сохраните его на компьютере оператора. Владелец подтвердит сеанс на своём компьютере.', { title: 'Разрешить помощь MCP?' })) return;
    setBusy(true); setErr('');
    try {
      const result = await call('/api/rdagent/' + (access ? 'grant' : 'ungrant'), {deviceId: device.id, access});
      if (!access) { toast('Доступ MCP отозван'); return; }
      const href = URL.createObjectURL(new Blob([JSON.stringify(result)], {type:'application/json'}));
      const a = document.createElement('a'); a.href = href; a.download = 'racklive-grant.json';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(href), 30000);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const toggle = async on => {
    setBusy(true); setErr('');
    try { await call('/api/rdagent/enable', { on }); toast(on ? 'Быстрый рабочий стол включён' : 'Быстрый рабочий стол выключен'); reload(); }
    catch (e) { setErr(e.message || String(e)); } finally { setBusy(false); }
  };
  const revoke = async () => {
    if (!await confirm('Агент перестанет подключаться, быстрый рабочий стол этого компьютера закроется. Агент на самом компьютере лучше удалить командой uninstall.', { title: 'Отвязать компьютер?', ok: 'Отвязать', danger: true })) return;
    setBusy(true); setErr('');
    try { await call('/api/rdagent/revoke', { id: agent.id }); toast('Привязка удалена'); reload(); }
    catch (e) { setErr(e.message || String(e)); } finally { setBusy(false); }
  };
  const info = agent && agent.info || {};
  const seen = agent && agent.seen ? new Date(agent.seen * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
  return <div className="col" style={{ gap: 12 }}>
    <div className="device-setup-note">Видеопоток экрана Windows или Mac в браузере и PWA. Агент на компьютере <b>сам подключается</b> к Rack Live по HTTPS — серый IP, NAT и проброс портов не мешают. Все жесты, курсор, масштаб, ввод текста, доп. клавиши и буфер — те же, что в обычном рабочем столе.</div>
    {err ? <div className="err-note">{err}</div> : null}
    <label className="row" style={{ gap: 8, alignItems: 'center' }}>
      <input type="checkbox" checked={!!p.enabled} disabled={busy} onChange={e => toggle(e.target.checked)} />
      <span><b>Включить быстрый рабочий стол</b> <span className="dim3">{p.enabled ? '— включено: Rack Live принимает только привязанных агентов' : '— пока выключено, Rack Live не принимает ни одного агента'}</span></span>
    </label>
    {p.enabled && agent ? <div className="device-setup-note">
      <div className="row wrap" style={{ gap: 8, alignItems: 'center' }}>
        <span className={'badge ' + (agent.online ? 'online' : 'warning')}>{agent.online ? (agent.busy ? 'в сети · идёт сеанс' : 'в сети') : 'не в сети'}</span>
        <b>{agent.name}</b>
        <span className="dim">{info.os || agent.platform}{agent.service ? ' · служебный режим' : ''}{agent.ver ? ' · агент ' + agent.ver : ''}{info.enc ? ' · кодер ' + info.enc : info.codecs ? ' · ' + info.codecs.join(', ') : ''}</span>
      </div>
      {!agent.online && seen ? <div className="dim3">Последний раз на связи: {seen}. Компьютер выключен, спит или агент не запущен.</div> : null}
      {agent.online && info.screens && info.screens.length ? <div className="dim3">Экраны: {info.screens.map(s => s.w + '×' + s.h).join(', ')}{info.codecs && !info.codecs.includes('h264') ? ' · H.264 недоступен — только совместимый режим JPEG' : ''}</div> : null}
      <div className="row wrap" style={{ marginTop: 8 }}>
        <a className={'btn primary' + (agent.online ? '' : ' disabled')} aria-disabled={!agent.online} href={agent.online ? '/desktop.html?device=' + encodeURIComponent(device.id) + '&engine=stream' : undefined} target={navigator.standalone || window.matchMedia('(display-mode: standalone)').matches ? '_self' : '_blank'} rel="noopener"><Icon name="pc" size={17} />Открыть рабочий стол · агент</a>
        <Btn icon="refresh" disabled={busy} onClick={reload}>Обновить</Btn>
        <Btn disabled={busy || agent.busy} onClick={() => setInvite(true)}>Обновить или перепривязать агент</Btn>
        <Btn icon="trash" kind="danger" disabled={busy} onClick={revoke}>Отвязать компьютер</Btn>
      </div>
    </div> : null}
    {!p.demo && (agent || (legacy && legacy.ready)) ? <DesktopAppInstall key={device.id} device={device} /> : null}
    {p.enabled && !agent ? <Btn kind="primary" onClick={() => setInvite(true)}>Подключить и скачать агент</Btn> : null}
    {invite ? <RemotePcInvite initialDevice={device.id} onClose={() => {setInvite(false); reload();}} /> : null}
    <div className="device-setup-note">Дополнительный доступ по SSH <a href={platform === 'macos' ? '/racklive-ssh-mac.zip' : '/racklive-ssh.ps1'} download>{platform === 'macos' ? 'Скачать помощник Mac (.zip)' : 'Скачать PowerShell-скрипт для администратора'}</a>
      <p className="dim3">{platform === 'macos' ? 'Распакуйте архив и откройте помощник. Включите «Удалённый вход» только для нужной учётной записи.' : 'Запустите скрипт в PowerShell от имени администратора. Новое правило действует в частной локальной сети.'} SSH требует сетевой доступности компьютера и отдельной авторизации.</p></div>
    {agent ? <details className="device-setup-note"><summary>Помощь через MCP</summary>
      {agent.online && info.caps && info.caps.mcp_consent ? <>
        <p>Один сеанс до 10 минут, после подтверждения владельцем. Новый файл заменяет предыдущий допуск. Не отправляйте его в чат.</p>
        <div className="row wrap"><Btn disabled={busy || agent.busy || !p.https} onClick={() => grant('view')}>Только просмотр</Btn>
        <Btn disabled={busy || agent.busy || !p.https} onClick={() => grant('control')}>Просмотр и управление</Btn></div>
        {!p.https ? <p>Откройте панель по HTTPS.</p> : null}
      </> : <p>Требуется подключённый пользовательский агент с поддержкой подтверждения MCP.</p>}
      <Btn disabled={busy} onClick={() => grant(null)}>Отозвать доступ MCP</Btn>
    </details> : null}
    {legacy && (legacy.managed || legacy.ready) ? <details className="device-setup-note"><summary>Запасной режим SSH/VNC</summary>
      {legacy.platform === 'macos' ? <MacDesktopPlugin p={legacy} device={device} reload={reload} /> : <DesktopPlugin p={legacy} device={device} reload={reload} />}</details> : null}
    {!p.enabled ? <div className="dim3">Включи функцию — тогда можно будет создать приглашение. Существующий рабочий стол по SSH/VNC продолжит работать как раньше.</div> : null}
    <small className="dim3">Ограничения этой версии: без звука и передачи файлов; Ctrl+Alt+Del из быстрого режима отправить нельзя (для этого есть режим VNC).</small>
  </div>;
}
