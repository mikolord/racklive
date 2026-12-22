// «Удалённый ПК по ссылке»: создаёшь приглашение → отправляешь ссылку владельцу компьютера (за серым IP, у друга) → он открывает её, копирует команду в терминал →
// компьютер появляется в списке и открывается как быстрый рабочий стол. Компьютеров может быть сколько угодно. Сервер: rackd/rdstream.py (приглашения), страница по ссылке — rackd/rdinstall.join_page.
function RemotePcInvite({ onClose, initialDevice }) {
  const toast = useToast(), confirm = useConfirm();
  const { data } = useApp();
  const [deviceId, setDeviceId] = useState(() => initialDevice || new URLSearchParams(location.search).get('remoteDevice') || '');
  const [st, setSt] = useState(null), [name, setName] = useState(''), [plat, setPlat] = useState('auto'), [hours, setHours] = useState(24);
  const target = (data.devices || []).find(d => d.id === deviceId);
  const targetOS = target && (target.driver === 'ssh' ? 'macos' : target.driver === 'site_node' ? target.origDriver : target.driver === 'agentpc' ? target.platform : target.driver);
  const fixedOS = ['macos','windows'].includes(targetOS) ? targetOS : '';
  const [made, setMade] = useState(null), [busy, setBusy] = useState(false), [err, setErr] = useState('');
  const call = (path, body) => api(path, { method: 'POST', body: body || {} });
  const load = async () => { try { setSt(await call('/api/rdagent/status')); } catch (e) { /* the next tick */ } };
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, []);
  const enable = async () => { setBusy(true); setErr(''); try { await call('/api/rdagent/enable', { on: true }); await load(); } catch (e) { setErr(e.message || String(e)); } finally { setBusy(false); } };
  const create = async () => {
    setBusy(true); setErr('');
    try { const previous = (st.agents || []).find(a => a.device === deviceId); const result = await call('/api/rdagent/invite', { name: name.trim(), platform: fixedOS || plat, hours, deviceId }); setMade({...result, previous: previous && previous.id}); setName(''); await load(); }
    catch (e) { setErr(e.message || String(e)); } finally { setBusy(false); }
  };
  const cancel = async iid => {
    if (!await confirm('Ссылка перестанет работать. Существующая карточка сохранится.', { title: 'Отменить приглашение?', ok: 'Отменить', danger: true })) return;
    try { await call('/api/rdagent/invite/cancel', { iid }); if (made && made.iid === iid) setMade(null); await load(); } catch (e) { setErr(e.message || String(e)); }
  };
  const fmt = t => new Date(t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  const message = made ? `Привет! Открой эту ссылку на компьютере, который нужно подключить: ${made.url}\nОткрой ссылку и следуй инструкции. Ссылка действует до ${fmt(made.until)} и срабатывает один раз.` : '';
  const copy = async text => { try { await navigator.clipboard.writeText(text); toast('Скопировано'); } catch (e) { toast('Выдели текст и скопируй вручную'); } };
  const share = async () => { if (navigator.share) { try { await navigator.share({ text: message }); return; } catch (e) { return; } } copy(message); };
  const joined = made && st ? (st.agents || []).find(a => a.device === made.device.id && a.id !== made.previous) : null;
  const remote = st ? (st.agents || []).slice().sort((a,b) => (b.created || 0) - (a.created || 0)) : [];
  return <Modal title="Удалённый компьютер по ссылке" onClose={onClose} icon={<Icon name="pc" size={20} />}>
    <div className="col" style={{ gap: 12 }}>
      <div className="device-setup-note">Для компьютера у друга или в другом месте, даже за серым IP. Ты создаёшь ссылку и отправляешь её, человек открывает её на своём компьютере и следует инструкции, после чего компьютер появляется в списке устройств, и им можно управлять с телефона. Роутер настраивать не нужно.</div>
      {err ? <div className="err-note">{err}</div> : null}
      {st && !st.enabled ? <div className="device-setup-note"><b>Быстрый рабочий стол выключен.</b> Пока он выключен, Rack Live не принимает ни одного агента.<div className="row wrap" style={{ marginTop: 8 }}><Btn kind="primary" busy={busy} onClick={enable}>Включить быстрый рабочий стол</Btn></div></div> : null}
      {st && st.enabled && !st.https ? <div className="err-note">Rack Live открыт по обычному http://. Ссылку для внешнего компьютера можно создать только на защищённом HTTPS-адресе (домен). Открой Rack Live по нему и повтори.</div> : null}
      {st && st.enabled && !made ? <div className="col" style={{ gap: 10 }}>
        <label className="col" style={{ gap: 4 }}><b>Карточка</b><select className="input" value={deviceId} onChange={e => setDeviceId(e.target.value)}><option value="">Новый компьютер</option>{(data.devices || []).filter(d => ['windows', 'macos', 'agentpc'].includes(d.driver) || (d.driver === 'ssh' && ((st.macosSsh || []).includes(d.id) || initialDevice === d.id)) || (d.driver === 'site_node' && ['windows', 'macos', 'agentpc'].includes(d.origDriver))).map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
        {!deviceId && <label className="col" style={{ gap: 4 }}><b>Как назвать компьютер</b><input className="input" value={name} maxLength={60} placeholder="Например: ПК Армена" onChange={e => setName(e.target.value)} /></label>}
        <div className="row wrap" style={{ gap: 12 }}>
          <label className="col" style={{ gap: 4 }}><b>Система</b><select className="input" value={fixedOS || plat} disabled={!!fixedOS} onChange={e => setPlat(e.target.value)}><option value="auto">Определить сама</option><option value="windows">Windows</option><option value="macos">macOS</option></select></label>
          <label className="col" style={{ gap: 4 }}><b>Ссылка действует</b><select className="input" value={hours} onChange={e => setHours(Number(e.target.value))}><option value={1}>1 час</option><option value={24}>1 день</option><option value={168}>7 дней</option></select></label>
        </div>
        <div className="row wrap"><Btn kind="primary" icon="plus" busy={busy} disabled={busy || (!deviceId && !name.trim()) || !st.https} onClick={create}>Создать ссылку</Btn></div>
        <small className="dim3">Ссылка работает один раз и до выбранного срока. Тот, у кого она есть, может подключить к Rack Live свой компьютер, поэтому отправляй её только тому, кому доверяешь.</small>
      </div> : null}
      {made ? <div className="col" style={{ gap: 10 }}>
        <div className={'device-setup-note'}>
          {joined ? <><span className={'badge ' + (joined.online ? 'online' : 'warning')}>{joined.online ? 'подключился ✓' : 'был подключён, сейчас не в сети'}</span> <b>{joined.name}</b>
            <div className="row wrap" style={{ marginTop: 8 }}><a className="btn primary" href={'/desktop.html?device=' + encodeURIComponent(made.device.id) + '&engine=stream'} target={navigator.standalone ? '_self' : '_blank'} rel="noopener"><Icon name="pc" size={17} />Открыть рабочий стол</a>
              <Btn onClick={() => { setMade(null); }}>Добавить ещё</Btn></div></>
            : <><div className="row dim"><span className="spin-dot" />Жду подключения «{made.device.name}». Ссылка действует до {fmt(made.until)}.</div></>}
        </div>
        {!joined ? <div className="col" style={{ gap: 8 }}>
          <a className="btn primary" href={made.url} target="_blank" rel="noopener noreferrer">Открыть страницу установки</a>
          <b>Передать ссылку владельцу компьютера</b>
          <textarea className="input mono" readOnly value={message} style={{ width: '100%', boxSizing: 'border-box', minHeight: 110, fontSize: 13 }} onFocus={e => e.target.select()} />
          <div className="row wrap"><Btn kind="primary" icon="send" onClick={share}>Поделиться</Btn><Btn onClick={() => copy(message)}>Копировать текст</Btn><Btn onClick={() => copy(made.url)}>Только ссылку</Btn>
            <Btn kind="danger" onClick={() => cancel(made.iid)}>Отменить</Btn></div>
        </div> : null}
      </div> : null}
      {st && (st.invites || []).filter(i => !made || i.iid !== made.iid).length ? <div className="col" style={{ gap: 6 }}>
        <b>Ожидают подключения</b>
        {st.invites.filter(i => !made || i.iid !== made.iid).map(i => <div key={i.iid} className="row" style={{ gap: 8, alignItems: 'center' }}><span className="grow">{i.name} <span className="dim3">до {fmt(i.until)}</span></span><Btn size="sm" onClick={() => cancel(i.iid)}>Отменить</Btn></div>)}
      </div> : null}
      {remote.length ? <div className="col" style={{ gap: 6 }}>
        <b>Подключённые компьютеры · {remote.length}</b>
        {remote.map(a => <div key={a.id} className="row" style={{ gap: 8, alignItems: 'center' }}>
          <span className={'badge ' + (a.online ? 'online' : 'warning')}>{a.online ? 'в сети' : 'не в сети'}</span><span className="grow">{a.name} <span className="dim3">{a.platform === 'macos' ? 'macOS' : a.platform === 'windows' ? 'Windows' : a.platform}{a.service ? ' · служебный' : ''}</span></span>
          {a.online && a.device ? <a className="btn btn-sm" href={'/desktop.html?device=' + encodeURIComponent(a.device) + '&engine=stream'} target={navigator.standalone ? '_self' : '_blank'} rel="noopener">Открыть</a> : null}
        </div>)}
      </div> : null}
    </div>
  </Modal>;
}
