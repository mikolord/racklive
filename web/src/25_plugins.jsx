/* Device plugins: Entware guide, AWG native (AmneziaWG from a .conf), installers (soon) */
function PluginsTab({ device }) {
  const toast = useToast();
  const [st, setSt] = useState(null);
  const [err, setErr] = useState('');
  const [open, setOpen] = useState(() => new URLSearchParams(location.search).get('plugin'));      // ?…&tab=plugins&plugin=awg
  const load = async () => {
    setErr('');
    try { const r = await api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { op: 'status' } }); setSt(r); }
    catch (e) { setErr(e.message); }
  };
  useEffect(() => { load(); }, [device.id]);
  if (err) return <Card><div style={{ color: 'var(--red)' }}>Не удалось связаться с устройством: {err}</div><Btn style={{ marginTop: 10 }} icon="refresh" onClick={load}>Повторить</Btn></Card>;
  if (!st) return <div className="dim row" style={{ gap: 8 }}><span className="spin-dot" />Проверяю, что уже установлено на устройстве…</div>;
  return <>
    <Hint id="plugins">Дополнения, которые ставятся прямо на это устройство. Rack Live сам проверяет, что уже есть, и подсказывает, чего не хватает.
      Перед любым изменением спросит подтверждение и покажет журнал установки.</Hint>
    {st.entwareAccess && st.entwareAccess.entware ? <EntwareAccess a={st.entwareAccess} device={device} reload={load} /> : null}
    {st.plugins.filter(p => p.kind !== 'desktop' || !st.plugins.some(x => x.kind === 'fastdesktop')).map(p => <PluginCard key={p.id} p={p} st={st} device={device} open={open === p.id || (open === 'desktop' && p.id === 'fastdesktop')} toggle={() => setOpen(open === p.id || (open === 'desktop' && p.id === 'fastdesktop') ? null : p.id)}
      reload={load} openPlugin={setOpen} />)}
  </>;
}

/* One place for the Entware login of a router: the status of every plugin and every install use it */
function EntwareAccess({ a, device, reload }) {
  const toast = useToast();
  const [edit, setEdit] = useState(false);
  const [cred, setCred] = useState({ host: a.host || '', port: a.port || 222, user: a.user || 'root', password: '' });
  const [busy, setBusy] = useState(false);
  const save = async () => { setBusy(true);
    try { const r = await api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'awgmanager', op: 'ssh', ...cred } });
      toast(r.message); setCred(c => ({ ...c, password: '' })); setEdit(false); reload(); }
    catch (e) { toast(e.message, true); } finally { setBusy(false); } };
  if (a.ok && !edit) return <div className="card row wrap" style={{ gap: 8 }}><Icon name="check" size={16} />
    <span className="grow">Доступ к Entware: <span className="mono">{a.user}@{a.host || a.defaultHost}:{a.port}</span></span>
    <Btn size="sm" onClick={() => setEdit(true)}>Изменить</Btn></div>;
  return <div className="card awg-form">
    <div className="card-title">Доступ к Entware по SSH</div>
    <div className="dim" style={{ fontSize: 13, lineHeight: 1.45 }}>Без него Rack Live не видит, что установлено в Entware, и не может ставить плагины. Укажите один раз: доступ нужен всем плагинам этого роутера.
      Пароль хранится на сервере Rack Live и в браузер не передаётся.</div>
    {a.error ? <div style={{ color: 'var(--red)', fontSize: 13 }}>{a.error}</div> : null}
    <div className="row wrap" style={{ gap: 8, alignItems: 'flex-end' }}>
      <div className="grow" style={{ minWidth: 170 }}><Field label="Адрес"><input className="input" value={cred.host} placeholder={a.defaultHost} onChange={e => setCred({ ...cred, host: e.target.value })} /></Field></div>
      <div style={{ width: 90 }}><Field label="Порт"><input className="input" value={cred.port} onChange={e => setCred({ ...cred, port: e.target.value })} /></Field></div>
      <div style={{ width: 120 }}><Field label="Логин"><input className="input" value={cred.user} onChange={e => setCred({ ...cred, user: e.target.value })} /></Field></div>
      <div className="grow" style={{ minWidth: 150 }}><Field label="Пароль"><input className="input" type="password" value={cred.password} placeholder={a.set ? '•••••••• (сохранён)' : ''} onChange={e => setCred({ ...cred, password: e.target.value })} autoComplete="off" /></Field></div>
    </div>
    <div className="row wrap"><Btn kind="primary" busy={busy} disabled={!cred.password && !a.set} onClick={save}>Проверить и сохранить</Btn>
      {a.ok ? <Btn onClick={() => setEdit(false)}>Отмена</Btn> : null}</div>
  </div>;
}

function PluginBadge({ p }) {
  if (p.installed === null && p.ssh && !p.ssh.ok) return <span className="badge warning">{p.detected ? 'похоже, установлено' : 'нет доступа к Entware'}</span>;
  if (p.kind === 'snapshot') return (p.mine || []).length ? <span className="badge online"><Icon name="check" size={12} />слепков: {p.mine.length}, последний {snapDate(p.mine[0].t)}</span> : null;
  if (p.installed) return <span className="badge online"><Icon name="check" size={12} />{p.id === 'awg' ? 'подключено' : 'установлено'}</span>;
  if (p.soon) return <span className="badge">скоро</span>;
  if (p.kind === 'guide') return <span className="badge warning">не установлено</span>;
  return null;
}

function Checks({ checks }) {
  return <div className="checks">{checks.map((c, i) => <div key={i} className={'check' + (c.ok ? ' ok' : c.optional ? ' opt' : ' no')}>
    <span className="check-ico"><Icon name={c.ok ? 'check' : c.optional ? 'other' : 'x'} size={13} stroke={2.4} /></span>
    <span className="grow">{c.label}{c.optional && !c.ok ? <span className="dim3"> · по желанию</span> : null}</span>
    {c.hint ? <span className="dim mono" style={{ fontSize: 11.5 }}>{c.hint}</span> : null}</div>)}</div>;
}

function PluginCard({ p, st, device, open, toggle, reload, openPlugin }) {
  return <div className={'card plugin' + (open ? ' open' : '')}>
    <button type="button" className="plugin-head" onClick={toggle}>
      <div className="ico-circle"><Icon name={p.icon} size={18} /></div>
      <div className="grow" style={{ minWidth: 0, textAlign: 'left' }}><div className="row" style={{ gap: 8 }}><b>{p.kind === 'fastdesktop' ? 'Удалённый рабочий стол' : p.title}</b><PluginBadge p={p} /></div>
        <div className="dim" style={{ fontSize: 12.5, lineHeight: 1.4, marginTop: 2 }}>{p.description}</div></div>
      <Icon name="chevron" size={16} style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform .2s', flexShrink: 0 }} />
    </button>
    {open ? <div className="plugin-body">
      {p.id === 'entware' ? <EntwareGuide p={p} reload={reload} /> : null}
      {p.id === 'awg' ? <AwgPlugin p={p} device={device} reload={reload} openPlugin={openPlugin} /> : null}
      {p.kind === 'installer' ? <InstallerPlugin p={p} device={device} reload={reload} openPlugin={openPlugin} /> : null}
      {p.kind === 'vless' ? <VlessPlugin p={p} device={device} reload={reload} openPlugin={openPlugin} /> : null}
      {p.kind === 'modem' ? <ModemPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'meshnode' ? <MeshNodePlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'portal' ? <PortalPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'remote' ? <RemotePlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'panel' ? <PanelPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'agents' ? <AgentsPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'collector' ? <CollectorPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'community' ? <CommunityPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'snapshot' ? <SnapshotPlugin p={p} device={device} reload={reload} /> : null}
      {p.kind === 'fastdesktop' ? <FastDesktopPlugin p={p} device={device} reload={reload} legacy={st.plugins.find(x => x.kind === 'desktop')} /> : null}
      {p.kind === 'desktop' ? (p.platform === 'macos' ? <MacDesktopPlugin p={p} device={device} reload={reload} /> : <DesktopPlugin p={p} device={device} reload={reload} />) : null}
    </div> : null}
  </div>;
}

function DesktopPlugin({ p, device, reload }) {
  const confirm = useConfirm(), toast = useToast();
  const { data } = useApp();
  const [busy, setBusy] = useState(false), [stage, setStage] = useState(''), [result, setResult] = useState(null);
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'desktop', ...body } });
  const prepareApp = async () => {
    setBusy(true);
    try {
      const label = (data.labels || {})['d:' + device.id] || device.name || 'Компьютер';
      const icons = await desktopAppIcons(device, data, label);
      const r = await api('/api/desktop/app', { method: 'POST', body: { device: device.id, name: nameNoFlag(label), icons } });
      const url = r.installUrl || r.url.replace('/desktop-app/', '/desktop-install/');
      setAppLink(new URL(url, location.origin).href);
      toast('Ссылка готова: скопируй её и открой в Safari или другом браузере');
    } catch (e) { toast(e.message || 'Не удалось подготовить приложение', true); }
    finally { setBusy(false); }
  };
  const [appLink, setAppLink] = useState('');
  const [network, setNetwork] = useState(null);
  const networkCheck = async setup => {
    if (setup && !(await confirm('Сохранить Host и Origin в существующем правиле Rack Live на домашнем Keenetic? Новые порты и правила не создаются. Остальные сайты и настройки роутера не меняются.', { ok: 'Настроить' }))) return;
    setBusy(true);
    try { const r = await call({ op: setup ? 'network-setup' : 'network-status' }); setNetwork(r); toast(r.message); }
    catch (e) { setNetwork({ ok: false, message: e.message }); toast(e.message, true); }
    finally { setBusy(false); }
  };
  const run = async op => {
    if (!(await confirm(op === 'install' ? 'Установить сервер рабочего стола на этот ПК? Администратор Rack Live сможет видеть экран и управлять мышью и клавиатурой. VNC будет закрыт для сети, соединение пойдёт через SSH.' : 'Удалить наш сервер рабочего стола с ПК? Открытые подключения закроются. SSH и мониторинг останутся.', { danger: op === 'remove', ok: op === 'install' ? 'Установить' : 'Удалить' }))) return;
    setBusy(true); setResult(null); setStage('Подключаюсь к ПК…');
    try {
      let r = await call({ op });
      if (r.job) {
        const until = Date.now() + 6 * 60000;
        while (Date.now() < until) {
          await new Promise(resolve => setTimeout(resolve, 1000));
          const j = await call({ op: 'job', job: r.job }); setStage(j.stage || 'Работаю…');
          if (j.done) { if (j.error) throw new Error(j.error); r = j.result; break; }
        }
        if (!r?.ok) throw new Error('Установка ещё не завершена. Нажми «Обновить состояние» позже.');
      }
      setResult(r); toast(r.message || 'Готово'); reload();
    } catch (e) { setResult({ ok: false, message: e.message }); toast(e.message, true); }
    finally { setBusy(false); setStage(''); }
  };
  return <div className="col" style={{ gap: 12 }}>
    <div className="device-setup-note">Рабочий стол Windows, мышь, клавиатура и текстовый буфер обмена. Подключение из браузера, без отдельного приложения на телефоне.</div>
    <div className="dim" style={{ fontSize: 13 }}>На ПК нужен рабочий SSH с правами администратора. Устанавливается только сервер TightVNC; VNC принимает подключения только внутри ПК. Экран идёт через зашифрованный SSH-канал.</div>
    {p.warning ? <div className="err-note">{p.warning}</div> : null}
    <div className="row wrap">
      {p.ready ? <a className="btn primary" href={'/desktop.html?device=' + encodeURIComponent(device.id) + '&engine=vnc'} target={navigator.standalone || window.matchMedia('(display-mode: standalone)').matches ? '_self' : '_blank'} rel="noopener"><Icon name="pc" size={17} />Открыть рабочий стол</a> : null}
      {(!p.installed || p.managed) ? <Btn icon="download" kind={p.ready ? '' : 'primary'} busy={busy} disabled={p.demo || busy} onClick={() => run('install')}>{p.installed ? 'Восстановить' : 'Установить'}</Btn> : null}
      {p.managed && p.installed ? <Btn icon="trash" kind="danger" disabled={busy} onClick={() => run('remove')}>Удалить</Btn> : null}
      <Btn icon="refresh" disabled={busy} onClick={reload}>Обновить состояние</Btn>
      <Btn icon="phone" disabled={p.demo || busy || !p.ready} busy={busy} onClick={prepareApp}>Установить рабочий стол отдельно</Btn>
    </div>
    {appLink ? <div className="device-setup-note"><b>Установить на экран «Домой»</b><p>Скопируй ссылку, открой Safari отдельно и вставь её в адресную строку. Затем «Поделиться → На экран “Домой”». Rack Live не будет автоматически открывать Windows.</p><DesktopSnippet text={appLink} /><a className="btn" href={appLink} target="_blank" rel="noopener">Открыть страницу установки</a></div> : null}
    {p.demo ? <div className="dim3">В демо установка и подключение выключены.</div> : null}
    <small className="dim3">Отдельное приложение открывает только этот ПК. Имя и иконка берутся с карты при подготовке. На iPhone добавь открывшуюся страницу через «Поделиться → На экран “Домой”», на Android — «Установить приложение». Нужен HTTPS. После переименования или смены иконки подготовь приложение повторно; старый ярлык может потребоваться переустановить.</small>
    <DesktopAccessGuide />
    <div className="device-setup-note">
      <b>Доступ через домен Keenetic</b>
      <p>Если Rack Live открывается через KeenDNS, проверь настройки заголовков. Для автоматической настройки домашний Keenetic должен быть добавлен в устройства с доступом администратора и уже иметь правило racklive для Rack Live. При прямом доступе к NAS этот шаг не нужен.</p>
      <div className="row wrap">
        <Btn disabled={p.demo || busy} onClick={() => networkCheck(false)}>Проверить KeenDNS</Btn>
        <Btn disabled={p.demo || busy} onClick={() => networkCheck(true)}>Настроить автоматически</Btn>
      </div>
      {network ? <p className={network.ok && network.ready ? 'dim' : 'err-note'}>{network.message}</p> : null}
      <small className="dim3">Сохраняются только Host и Origin. Это не включает удалённый доступ и не открывает VNC в интернет. Успешное подключение проверяется через твой домен.</small>
    </div>
    {busy ? <div className="row dim"><span className="spin-dot" />{stage}</div> : null}
    {result ? <div className={result.ok ? 'device-setup-note' : 'err-note'}>{result.message}{result.rebootSuggested ? ' Windows рекомендует перезагрузку — автоматически она не выполняется.' : ''}</div> : null}
    <small className="dim3">Открытый движок: TightVNC 2.x (GPL) и noVNC (MPL). Передача файлов и звук в этой версии не включены.</small>
  </div>;
}

async function desktopAppIcons(device, data, label) {
  const spec = (data.icons || {})['d:' + device.id], kind = device.kind || 'pc';
  const brand = tagBrand(label) || (!spec ? brandOf(label, kind, device.mac) : ''), B = brand && BRANDS[brand], flag = flagOf(label);
  const url = flag ? '/flags/' + flag + '.svg' : isUpIcon(spec) ? iconUrl(spec.slice(3)) : '';
  let image;
  if (url) {
    image = new Image();
    await new Promise((resolve, reject) => { image.onload = resolve; image.onerror = () => reject(new Error('Иконка с карты не загрузилась. Проверь её в карточке устройства.')); image.src = url; });
  }
  const color = value => { const e = document.createElement('span'); e.style.color = value; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; };
  const result = {};
  for (const size of [192, 512]) {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');ctx.fillStyle = B && !image ? B.c : '#edf1f8';ctx.fillRect(0, 0, size, size);
    if (image) { const scale = size * .8 / Math.max(image.naturalWidth, image.naturalHeight), w = image.naturalWidth * scale, h = image.naturalHeight * scale; ctx.drawImage(image, (size - w) / 2, (size - h) / 2, w, h); }
    else if (B) {
      ctx.fillStyle = B.i;
      if (B.d) { ctx.save();ctx.translate(size * .2, size * .2);ctx.scale(size * .6 / 24, size * .6 / 24);ctx.fill(new Path2D(B.d));ctx.restore(); }
      else { ctx.textAlign = 'center';ctx.textBaseline = 'middle';ctx.font = `800 ${brandTextSize(B.t) * size}px system-ui`;ctx.fillText(B.t, size / 2, size / 2); }
      const role = tagRole(label);if(role){ctx.fillStyle='#fff';ctx.fillRect(size*.64,size*.76,size*.32,size*.19);ctx.fillStyle=B.c;ctx.font=`800 ${size*.105}px system-ui`;ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(role,size*.8,size*.86);}
    } else {
      const name = typeof spec === 'string' && spec.startsWith('std:') ? spec.slice(4) : kind;
      const path = THEME.icons[name] || ICON_PATHS[name] || PACK_PATHS[name] || ICON_PATHS.pc;
      ctx.save();ctx.translate(size * .2, size * .2);ctx.scale(size * .6 / 24, size * .6 / 24);ctx.strokeStyle=color(kindColor(kind));ctx.lineWidth=1.8;ctx.lineCap='round';ctx.lineJoin='round';ctx.stroke(new Path2D(path));ctx.restore();
    }
    result[String(size)] = canvas.toDataURL('image/png').split(',')[1];
  }
  return result;
}

function DesktopSnippet({ text }) {
  const toast = useToast(), ref = useRef(null);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); toast('Скопировано'); }
    catch { ref.current.focus(); ref.current.select(); toast('Выделено — выбери «Копировать»'); }
  };
  return <div className="device-setup-note" style={{ minWidth: 0 }}><textarea ref={ref} className="input mono" readOnly value={text} aria-label="Текст для копирования" style={{ width: '100%', boxSizing: 'border-box', minHeight: 90, fontSize: 12 }} /><Btn size="sm" icon="copy" onClick={copy}>Скопировать</Btn></div>;
}

function DesktopAccessGuide() {
  const [kind, setKind] = useState('unknown');
  return <details className="device-setup-note"><summary style={{ cursor: 'pointer' }}><b>Как подключаться из дома и через интернет</b></summary>
    <p><b>Схема одна:</b> телефон → Rack Live на NAS → ПК. ПК должен быть включён и доступен NAS по SSH. Монитор можно выключить. На телефоне нужен вход администратора Rack Live.</p>
    <Field label="Выбери свой вариант"><select className="input" value={kind} onChange={e => setKind(e.target.value)}>
      <option value="unknown">Не знаю, есть ли белый IP</option><option value="local">Только домашняя сеть</option><option value="keenetic">Keenetic / Netcraze и KeenDNS</option><option value="public">Другой роутер, есть белый IP</option><option value="private">Белого IP нет / CGNAT</option>
    </select></Field>
    {kind === 'local' ? <ol className="steps"><li>Подключи телефон к домашнему Wi-Fi и открой обычный адрес Rack Live на NAS.</li><li>Устройство ПК → «Плагины» → «Рабочий стол» → «Открыть рабочий стол».</li><li>Проброс портов, домен и белый IP для дома не нужны.</li></ol> : null}
    {kind === 'unknown' ? <><p><b>Не нужно угадывать.</b> Для начала выбери вариант без белого IP ниже: VPN-сеть Tailscale не требует публичного адреса.</p><p>Если хочешь открывать Rack Live по домену без VPN на телефоне, спроси провайдера:</p><DesktopSnippet text="Есть ли у меня публичный (белый) IPv4 без CGNAT и разрешены ли входящие подключения? Если нет — можно ли подключить эту услугу и сколько она стоит?" /><p>Сам по себе постоянный адрес не обязательно белый. Если WAN-адрес роутера отличается от внешнего адреса в интернете, возможны CGNAT или ещё один роутер. Попроси провайдера подтвердить. После ответа выбери подходящий вариант в списке.</p></> : null}
    {kind === 'keenetic' ? <ol className="steps"><li>В KeenDNS создай HTTPS-домен для Rack Live и правило <b>racklive</b>, ведущее на адрес NAS и опубликованный порт Rack Live (обычно 9998).</li><li>Для прямого доступа нужен белый IP. Если доступ идёт через облако KeenDNS, работу WebSocket нужно проверить отдельно; при отказе используй VPN-вариант ниже.</li><li>Добавь домашний Keenetic в устройства Rack Live с правами администратора. В блоке ниже нажми <b>«Проверить KeenDNS» → «Настроить автоматически»</b>. Автонастройка сохраняет Host и Origin в существующем правиле; домен и проброс портов она не создаёт.</li><li>Выключи Wi-Fi на телефоне, открой HTTPS-домен через мобильную сеть и подключись к ПК.</li></ol> : null}
    {kind === 'public' ? <><ol className="steps"><li>Закрепи локальный адрес NAS. Создай домен или DDNS-запись, указывающую на белый IP роутера. DDNS обновляет адрес при его смене, но не обходит CGNAT.</li><li>На NAS настрой HTTPS reverse proxy с действующим сертификатом: твой домен → HTTP-адрес NAS и порт Rack Live. На Synology: <b>Панель управления → Портал для входа → Дополнительно → Обратный прокси</b>.</li><li>В роутере направь внешний <b>TCP 443</b> на HTTPS-порт этого прокси. Если 443 занят другим сервисом, используй существующий прокси с отдельным доменом. Панель управления роутером для этого наружу открывать не нужно.</li><li>В прокси включи <b>WebSocket</b> (Synology: «Пользовательский заголовок → Создать → WebSocket»). Сохраняй исходные <b>Host вместе с портом</b> и <b>Origin</b>, передавай <b>Upgrade / Connection</b>. Страница и WebSocket должны открываться на одном домене.</li><li>Выключи Wi-Fi на телефоне, открой HTTPS-домен, войди в Rack Live и нажми «Открыть рабочий стол».</li></ol>
      <details><summary>Пример для уже настроенного HTTPS-сайта Nginx</summary><p>Замените NAS_HOST и RACKLIVE_PORT своими значениями. Это блок внутри существующего HTTPS server, а не готовый конфиг сертификата.</p><DesktopSnippet text={'location / {\n    proxy_pass http://NAS_HOST:RACKLIVE_PORT;\n    proxy_http_version 1.1;\n    proxy_set_header Host $http_host;\n    proxy_set_header Origin $http_origin;\n    proxy_set_header Upgrade $http_upgrade;\n    proxy_set_header Connection "upgrade";\n    proxy_read_timeout 3600s;\n}'} /></details></> : null}
    {kind === 'private' || kind === 'unknown' ? <><p><b>Без белого IP: частная VPN-сеть.</b> Например, Tailscale соединит телефон и NAS через интернет, даже если у провайдера CGNAT.</p><ol className="steps"><li>Установи Tailscale на NAS и телефон, подключи оба к одной своей сети Tailscale. На Synology используй пакет для своей модели и версии DSM.</li><li>Включи Tailscale на телефоне. Открой Rack Live по Tailscale-адресу NAS и опубликованному порту Rack Live. Разреши этот порт в правилах Tailscale и брандмауэре NAS только нужным пользователям.</li><li>ПК остаётся в домашней сети: к нему по SSH подключается NAS. Ставить Tailscale на ПК для этой схемы не обязательно.</li><li>Проверь подключение через мобильную сеть. Если страница не открывается — проверь VPN, доступ к опубликованному порту контейнера и брандмауэр NAS. Если страница есть, но экран закрывается — проверь SSH и состояние плагина ПК.</li></ol><p>Другой путь — заказать у провайдера белый IP и затем настроить HTTPS-домен. Обычный проброс портов за CGNAT не поможет.</p><a href="https://tailscale.com/docs/integrations/synology" target="_blank" rel="noreferrer">Инструкция Tailscale для Synology</a></> : null}
    <p><b>Для всех вариантов:</b> наружу нужен доступ к самому Rack Live. Порт VNC 5900 и SSH ПК в интернет не пробрасывай. Пароль администратора Rack Live обязателен. Открытие страницы ещё не гарантирует WebSocket: итоговая проверка — появление экрана через мобильную сеть.</p>
    <p className="dim3"><a href="https://kb.synology.com/en-my/DSM/help/DSM/AdminCenter/system_login_portal_advanced" target="_blank" rel="noreferrer">Synology: reverse proxy и WebSocket</a> · <a href="https://nginx.org/en/docs/http/websocket.html" target="_blank" rel="noreferrer">Nginx: WebSocket</a></p>
  </details>;
}

function EntwareGuide({ p, reload }) {
  return <>
    <Checks checks={p.checks} />
    {p.installed ? <div className="dim" style={{ fontSize: 13 }}>Entware установлен — можно ставить дополнения из каталога ниже.</div> : null}
    <ol className="steps">
      <li><b>Компоненты.</b> Веб-интерфейс роутера → «Управление» → «Общие настройки» (на новых прошивках — «Параметры системы») → <b>«Изменить набор компонентов»</b>.
        Включите <b>«Поддержка открытых пакетов»</b> и <b>«Модули ядра подсистемы Netfilter»</b> → «Установить». Роутер перезагрузится.</li>
      <li><b>Накопитель.</b> USB-флешка, отформатированная в <b>ext4</b>, или встроенная память, если роутер предлагает её в разделе OPKG.</li>
      <li><b>Установщик.</b> На накопителе создайте папку <code>install</code> и положите в неё файл
        {p.installer ? <> <a href={p.installer} target="_blank" rel="noreferrer">{p.installer.split('/').pop()}</a> (для вашего роутера — процессор {p.arch})</> : ' установщика Entware для процессора вашего роутера'}.</li>
      <li><b>Запуск.</b> Раздел <b>OPKG</b> (в меню «Управление» или «Приложения») → выберите накопитель → «Сохранить». Установка идёт 1–3 минуты,
        ход видно в «Диагностика» → «Системный журнал».</li>
      <li><b>Вход.</b> SSH на порт <code>222</code>, логин <code>root</code>, пароль <code>keenetic</code> — сразу смените его командой <code>passwd</code>.</li>
    </ol>
    <Btn icon="refresh" onClick={reload}>Проверить снова</Btn>
  </>;
}

function AwgPlugin({ p, device, reload, openPlugin }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const comp = (p.checks || [])[0] || {};
  const [name, setName] = useState('');
  const [conf, setConf] = useState('');
  const [prev, setPrev] = useState(null);
  const [prevErr, setPrevErr] = useState('');
  const [routing, setRouting] = useState(true);
  const [domains, setDomains] = useState('');
  const [domInfo, setDomInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [editDom, setEditDom] = useState(null);           // tunnel whose site list is being replaced
  const fileRef = useRef(null);
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'awg', ...body } });
  const preview = async (text, dom) => {
    if (!text.trim()) { setPrev(null); setPrevErr(''); return; }
    try { const r = await call({ op: 'preview', conf: text, domains: dom }); setPrev(r.preview); setPrevErr(''); setDomInfo(dom ? r : null); }
    catch (e) { setPrev(null); setPrevErr(e.message); }
  };
  const onFile = async e => {
    const f = e.target.files[0]; if (!f) return; const text = await f.text(); e.target.value = '';
    setConf(text); if (!name) setName(f.name.replace(/\.conf$/i, '').slice(0, 40)); preview(text, domains);
  };
  const install = async () => {
    const what = routing ? `Создать подключение «${name || 'AmneziaWG'}» и направить через него ${domInfo ? domInfo.domains : 'указанные'} сайтов?`
      : `Создать подключение «${name || 'AmneziaWG'}» без маршрутизации? Трафик в него сам не пойдёт, пока вы не направите нужные сайты.`;
    if (!(await confirm(what + ' Интернет при этом не прервётся.', { title: 'AWG native', ok: 'Создать' }))) return;
    setBusy(true); setResult(null);
    try { const r = await call({ op: 'install', conf, name, routing, domains: routing ? domains : '' }); setResult({ ...r, routing });
      toast(r.message, !r.up); setConf(''); setPrev(null); setDomains(''); setDomInfo(null); setName(''); reload(); refresh(); }
    catch (e) { setResult({ error: e.message }); toast(e.message, true); }
    finally { setBusy(false); }
  };
  const component = async () => {
    if (!(await confirm('Роутер скачает компонент WireGuard и перезагрузится — интернет пропадёт на 2–5 минут. Продолжить?', { danger: true, ok: 'Установить' }))) return;
    try { const r = await call({ op: 'component' }); toast(r.message); } catch (e) { toast(e.message + ' — установите компонент вручную: «Изменить набор компонентов» → «WireGuard VPN»', true); }
  };
  const remove = async t => {
    if (!(await confirm(`Удалить подключение «${t.name}» (${t.iface}) и его списки сайтов?`, { danger: true, ok: 'Удалить' }))) return;
    try { const r = await call({ op: 'remove', iface: t.iface }); toast(r.message); reload(); refresh(); } catch (e) { toast(e.message, true); }
  };
  const tunnels = p.tunnels || [];
  return <>
    <Checks checks={p.checks || []} />
    {!comp.ok ? <div className="row wrap"><Btn kind="primary" icon="download" onClick={component}>Установить компонент WireGuard</Btn>
      <span className="dim3" style={{ fontSize: 12.5 }}>роутер перезагрузится</span></div> : null}
    {tunnels.length ? <div>
      <div className="card-title" style={{ marginBottom: 4 }}>Подключения WireGuard на роутере</div>
      <div className="list">{tunnels.map(t => <div className="li" key={t.iface}>
        <div className="ico-circle"><Icon name="shield" size={16} /></div>
        <div className="grow" style={{ minWidth: 0 }}><b style={{ fontSize: 14 }}>{t.name}</b>
          <div className="dim" style={{ fontSize: 12 }}>{t.iface}{t.managed ? ' · создано Rack Live' : ''}{t.managed ? (t.groups ? ` · ${t.domains} сайтов через туннель` : ' · без маршрутизации') : ''}</div></div>
        {t.managed ? <><Btn size="sm" onClick={() => setEditDom(t)}>Сайты</Btn><Btn size="sm" kind="danger" icon="trash" onClick={() => remove(t)} title="Удалить" /></> : null}
      </div>)}</div></div> : null}
    {comp.ok ? <div className="awg-form">
      <div className="card-title">Новое подключение из файла</div>
      <div className="row wrap" style={{ gap: 8 }}>
        <Btn icon="upload" onClick={() => fileRef.current.click()}>Выбрать файл .conf</Btn>
        <span className="dim3" style={{ fontSize: 12.5 }}>или вставьте текст конфига ниже</span>
        <input ref={fileRef} type="file" accept=".conf,text/plain" style={{ display: 'none' }} onChange={onFile} />
      </div>
      <textarea className="input mono" rows={4} value={conf} placeholder={'[Interface]\nPrivateKey = …\nJc = 4 …\n[Peer]\nEndpoint = …'}
        onChange={e => setConf(e.target.value)} onBlur={() => preview(conf, domains)} style={{ fontSize: 12 }} />
      {prevErr ? <div style={{ color: 'var(--red)', fontSize: 13 }}>{prevErr}</div> : null}
      {prev ? <div className="awg-prev">
        <KV rows={[['Тип', prev.type], ['Сервер', <span className="mono">{prev.server}</span>], ['Адрес в туннеле', <span className="mono">{prev.address}</span>],
          ['MTU', prev.mtu], ...(prev.psk ? [['Общий ключ (PSK)', 'есть']] : []),
          ...(prev.dns ? [['DNS из конфига', <span className="dim">{prev.dns} — не используется, роутер оставит свой DNS</span>]] : [])]} />
        {prev.awg3 ? <div className="dim3" style={{ fontSize: 12 }}>В конфиге есть поля AmneziaWG 3.x (защита заголовков) — прошивка роутера их не понимает, туннель будет работать без них (как AWG 1.0/2.0).</div> : null}
        {prev.ipv6Skipped ? <div className="dim3" style={{ fontSize: 12 }}>IPv6-адрес из конфига пропущен — туннель будет работать по IPv4.</div> : null}
      </div> : null}
      <Field label="Название подключения"><input className="input" value={name} maxLength={40} placeholder="Например: AWG Нидерланды" onChange={e => setName(e.target.value)} /></Field>
      <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={routing} onChange={setRouting} />
        <div className="grow"><div>Маршрутизация по доменам</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>{routing ? 'Через туннель пойдут только сайты из списка ниже — для всех устройств в сети. Остальное как обычно.'
            : 'Только создать подключение — трафик в него сам не пойдёт.'}</div></div></div>
      {routing ? <Field label="Сайты, которые пойдут через туннель" hint={domInfo ? `Распознано: ${domInfo.domains}${domInfo.skipped.length ? ' · пропущено: ' + domInfo.skipped.join(', ') : ''}`
        : 'По одному на строку: домены (youtube.com — со всеми поддоменами), IP или подсети (1.2.3.0/24). Можно вставить готовый список.'}>
        <textarea className="input mono" rows={6} value={domains} placeholder={'youtube.com\ngooglevideo.com\nytimg.com'} style={{ fontSize: 12 }}
          onChange={e => setDomains(e.target.value)} onBlur={() => conf.trim() && preview(conf, domains)} /></Field>
        : <div className="awg-suggest"><Icon name="globe2" size={18} /><div className="grow">Для удобной маршрутизации — готовые списки сайтов, веб-панель, несколько туннелей — поставьте
          <b> HydraRoute Neo</b>. <button type="button" className="linkbtn" onClick={() => openPlugin('hydraroute')}>Открыть плагин</button></div></div>}
      <Btn kind="primary" busy={busy} disabled={!prev || (routing && !domains.trim())} onClick={install} style={{ padding: 12 }}>
        {busy ? 'Создаю подключение…' : 'Создать подключение'}</Btn>
    </div> : null}
    {result ? <PluginResult r={result} openPlugin={openPlugin} /> : null}
    {editDom ? <DomainsEditor t={editDom} call={call} onClose={() => setEditDom(null)} onDone={() => { setEditDom(null); reload(); }} /> : null}
  </>;
}

/* one-click installers (HydraRoute Neo, AWG Manager): the authors' official script, run over SSH in Entware */
function InstallerPlugin({ p, device, reload, openPlugin }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const ssh = p.ssh || {};
  const [busy, setBusy] = useState('');
  const [result, setResult] = useState(null);
  const [opts, setOpts] = useState(() => Object.fromEntries((p.options || []).map(o => [o.id, o.on])));
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: p.id, ...opts, ...body } });
  const run = async op => {
    const text = op === 'remove' ? `Удалить ${p.title} с роутера? Его настройки будут удалены.`
      : `Rack Live скачает официальный установщик ${p.title} (автор — ${p.author}) и запустит его в Entware. Это займёт 1–5 минут, интернет не прервётся. Продолжить?`;
    if (!(await confirm(text, { title: p.title, ok: op === 'remove' ? 'Удалить' : p.installed ? 'Обновить' : 'Установить', danger: op === 'remove' }))) return;
    setBusy(op); setResult(null);
    try { const r = await call({ op }); setResult({ ...r, routing: true, up: r.ok, kept: true }); toast(r.message, !r.ok); reload(); refresh(); }
    catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
    finally { setBusy(''); }
  };
  const required = (p.checks || []).filter(c => !c.optional && !/SSH/.test(c.label));
  const ready = required.every(c => c.ok) && ssh.ok;
  return <>
    <Checks checks={p.checks || []} />
    {!required.find(c => /Entware/.test(c.label)) || required.find(c => /Entware/.test(c.label)).ok ? null
      : <div className="dim" style={{ fontSize: 13 }}>Сначала установите Entware — <button type="button" className="linkbtn" onClick={() => openPlugin('entware')}>инструкция</button></div>}
    {!ssh.ok ? <div className="dim" style={{ fontSize: 13 }}>Укажите доступ к Entware вверху этой страницы (по умолчанию порт 222, логин root, пароль <code>keenetic</code>, если его не меняли).</div> : null}
    {p.installed ? <div className="plugin-result">
      <div className="row" style={{ gap: 8, alignItems: 'flex-start' }}><Icon name="check" size={18} />
        <div className="grow"><b>{p.title}{p.version ? ' ' + p.version : ''} установлен.</b> Панель: <a href={p.url} target="_blank" rel="noreferrer">{p.url}</a>
          <div className="dim" style={{ fontSize: 12.5 }}>Вход: {p.login}{p.singbox ? ' · ' + p.singbox.replace('sing-box version ', 'sing-box ') : ''}</div></div></div></div> : null}
    {p.warning ? <div className="err-note" style={{ marginTop: 0 }}>{p.warning}</div> : null}
    {(p.options || []).map(o => <div className="row" key={o.id} style={{ alignItems: 'flex-start' }}><Switch on={!!opts[o.id]} onChange={v => setOpts({ ...opts, [o.id]: v })} />
      <div className="grow"><div>{o.label}</div>{o.hint ? <div className="dim3" style={{ fontSize: 12.5 }}>{o.hint}</div> : null}</div></div>)}
    <div className="row wrap">
      <Btn kind="primary" icon={p.installed ? 'refresh' : 'download'} busy={busy === 'install'} disabled={!ready || !!busy} onClick={() => run('install')}>
        {busy === 'install' ? 'Устанавливаю… (до 5 минут)' : p.installed ? 'Обновить / переустановить' : 'Установить'}</Btn>
      {p.installed && ssh.ok ? <Btn kind="danger" icon="trash" busy={busy === 'remove'} disabled={!!busy} onClick={() => run('remove')}>Удалить</Btn> : null}
      {p.home ? <a className="btn" href={p.home} target="_blank" rel="noreferrer"><Icon name="link" size={16} />О проекте</a> : null}
    </div>
    {!ready && !p.installed ? <div className="dim3" style={{ fontSize: 12.5 }}>Кнопка станет активной, когда все пункты выше будут отмечены зелёным.</div> : null}
    {result ? <PluginResult r={result} openPlugin={openPlugin} /> : null}
    {['forkop', 'tachyon', 'podkop'].includes(p.id) && p.installed ? <ForkopSplit device={device} pid={p.id} title={p.title} /> : null}
  </>;
}

/* «Раздельный VPN» for Forkop / Tachyon / Podkop (rackd/forkop_split.py, rackd/vpn_engines.py): paste an AmneziaWG / WireGuard config,
   server links or a subscription. Mode «split» — Russian sites straight, everything else of the router's network through it;
   mode «sites» — only the ticked lists (blocked in Russia, YouTube…) and own domains through it. Several servers — auto pick of the fastest.
   Keys and links are not kept by Rack Live. */
function ForkopSplit({ device, pid = 'forkop', title = 'Forkop' }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const [st, setSt] = useState(null);
  const [text, setText] = useState('');
  const [net, setNet] = useState('');
  const [replace, setReplace] = useState(true);
  const [mode, setMode] = useState('split');
  const [lists, setLists] = useState(['russia_inside']);
  const [domains, setDomains] = useState('');
  const [auto, setAuto] = useState(true);
  const [prev, setPrev] = useState(null);
  const [job, setJob] = useState(null);
  const [res, setRes] = useState(null);
  const fileRef = useRef(null);
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: pid, ...body } });
  const load = () => call({ op: 'split_status' }).then(setSt).catch(e => setSt({ error: e.message }));
  useEffect(() => { load(); }, [device.id, pid]);
  const allLists = (st && st.lists) || [];
  const ruAll = lists.includes('russia_inside');
  const PODKOP_RU = ['russia_inside', 'meta', 'twitter', 'discord', 'telegram', 'cloudflare', 'google_ai', 'google_play', 'roblox'];
  const inside = id => pid === 'podkop' && ruAll && !PODKOP_RU.includes(id);       // Podkop: already in «всё заблокированное»
  const tick = id => setLists(l => l.includes(id) ? l.filter(x => x !== id) : [...l, id]);
  const many = prev && !prev.error && (prev.type === 'subscription' || (prev.type === 'links' && prev.count > 1));
  const preview = async (v, n = net) => { setText(v); setRes(null); if (!v.trim()) return setPrev(null);
    try { setPrev((await call({ op: 'split_preview', text: v, net: n })).preview); } catch (e) { setPrev({ error: e.message }); } };
  const onFile = e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; const r = new FileReader(); r.onload = () => preview(String(r.result || '')); r.readAsText(f); };
  useEffect(() => {
    if (!job || job.done) return;
    const t = setInterval(async () => {
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : j.result.message, !!j.error); setRes(j.error ? { error: j.error } : j.result);
          if (!j.error) { setText(''); setPrev(null); if (j.result.split) setSt(j.result.split); } refresh(); } } catch (e) { }
    }, 2500);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  const others = (st && st.sections || []).filter(s => !s.ours);
  const apply = async () => {
    const what = prev.type === 'tunnel' ? `туннель ${prev.kind === 'amneziawg' ? 'AmneziaWG' : 'WireGuard'} «${prev.name}» (${prev.server})`
      : prev.type === 'links' ? `серверы по ссылкам (${prev.count})` : `подписку ${prev.host}`;
    const picked = allLists.filter(x => lists.includes(x.id) && !inside(x.id)).map(x => x.label);
    const doms = domains.split(/[\s,;]+/).filter(Boolean).length;
    const how = mode === 'split' ? `российские сайты — напрямую, всё остальное для сети ${net || (st && st.lan) || 'роутера'} — через ${what}`
      : `через ${what} пойдут: ${[...picked, ...(doms ? [`свои сайты (${doms})`] : [])].join(', ')}; остальное — напрямую`;
    const txt = `Настроить ${title}: ${how}?`
      + (replace && others.length ? ` Текущие секции ${title} будут заменены: ${others.map(s => '«' + s.name + '»').join(', ')}.` : '')
      + (pid === 'podkop' && prev.type === 'tunnel' ? ` Rack Live создаст на роутере интерфейс rl_awg${!st.awgProto && prev.kind === 'amneziawg' ? ' и попробует поставить пакеты AmneziaWG' : ''}.` : '')
      + ` Копия прежних настроек останется на роутере; если ${title} не запустится, Rack Live вернёт их сам. Интернет мигнёт на несколько секунд.`;
    if (!(await confirm(txt, { title: 'Раздельный VPN', ok: 'Настроить' }))) return;
    setRes(null);
    try { const r = await call({ op: 'split_apply', text, net, replace, mode, lists, domains, auto });
      if (r.job) setJob({ id: r.job, stage: 'Запуск…', done: false });
      else { toast(r.message); setRes(r); setText(''); setPrev(null); if (r.split) setSt(r.split); }
    } catch (e) { toast(e.message, true); setRes({ error: e.message }); }
  };
  const running = job && !job.done;
  return <div className="awg-form" style={{ marginTop: 14 }}>
    <div className="card-title">Раздельный VPN</div>
    <div className="dim" style={{ fontSize: 12.5 }}>Вставьте конфиг AmneziaWG / WireGuard, ссылки на серверы (vless://, vmess://, trojan://, ss://, hysteria2://, tuic:// — по одной в строке)
      или ссылку на подписку и выберите, что пускать через VPN. Ключи и ссылки Rack Live у себя не хранит.</div>
    <Seg value={mode} onChange={setMode} options={[{ value: 'split', label: 'Россия напрямую, остальное через VPN' }, { value: 'sites', label: 'Через VPN только выбранные сайты' }]} />
    {st && st.error ? <div className="err-note">{st.error}</div> : null}
    {st && st.applied ? <div className="plugin-result"><div className="row" style={{ gap: 8 }}><Icon name="check" size={18} />
      <div className="grow"><b>Уже настроено Rack Live</b>{st.running ? ` · ${title} работает` : ` · ${title} не запущен`}
        <div className="dim" style={{ fontSize: 12.5 }}>Вставьте новый конфиг или ссылки ниже, чтобы заменить VPN.</div></div></div></div> : null}
    {others.length ? <div className="dim3" style={{ fontSize: 12.5 }}>Сейчас в {title}: {others.map(s => `«${s.name}»${s.action === 'bypass' ? ' (напрямую)' : s.action === 'connection' ? ' (через сервер)' : ''}`).join(', ')}</div> : null}
    {mode === 'sites' ? <div className="col" style={{ gap: 6 }}>
      <div className="dim" style={{ fontSize: 12.5 }}>Что пойдёт через VPN (всё остальное — напрямую):</div>
      <div className="split-lists">{allLists.map(x => <label key={x.id} className={'check-row' + (inside(x.id) ? ' dim3' : '')}>
        <input type="checkbox" checked={lists.includes(x.id) || inside(x.id)} disabled={inside(x.id)} onChange={() => tick(x.id)} />
        <span><b style={{ fontWeight: x.id === 'russia_inside' ? 700 : 500 }}>{x.label}</b>{x.hint ? <span className="dim3"> — {x.hint}</span> : null}
          {inside(x.id) ? <span className="dim3"> · уже входит</span> : null}</span></label>)}</div>
      <Field label="Свои сайты" hint="По одному в строке или через пробел: example.com — со всеми поддоменами.">
        <textarea className="input mono" rows={3} value={domains} placeholder={'chatgpt.com\nopenai.com'} onChange={e => setDomains(e.target.value)} style={{ fontSize: 12 }} /></Field>
    </div> : <div className="dim3" style={{ fontSize: 12.5 }}>Российские сайты (.ru .su .рф и российские сервисы на других доменах) — напрямую, всё остальное от устройств сети — через VPN.</div>}
    <div className="row wrap" style={{ gap: 8 }}>
      <Btn icon="upload" onClick={() => fileRef.current.click()}>Файл .conf</Btn>
      <span className="dim3" style={{ fontSize: 12.5 }}>или вставьте текст ниже</span>
      <input ref={fileRef} type="file" accept=".conf,.txt,text/plain" style={{ display: 'none' }} onChange={onFile} />
    </div>
    <textarea className="input mono" rows={5} value={text} placeholder={'[Interface]\nPrivateKey = …\n[Peer]\nEndpoint = …\n\nили vless://…  или https://подписка'}
      onChange={e => setText(e.target.value)} onBlur={() => preview(text)} style={{ fontSize: 12 }} />
    {prev && prev.error ? <div style={{ color: 'var(--red)', fontSize: 13 }}>{prev.error}</div> : null}
    {prev && !prev.error ? <div className="awg-prev">
      {prev.type === 'tunnel' ? <KV rows={[['Тип', prev.kind === 'amneziawg' ? `AmneziaWG (параметров обфускации: ${prev.awgFields})` : 'WireGuard'], ['Название', prev.name],
        ['Сервер', <span className="mono">{prev.server}</span>], ['Адрес в туннеле', <span className="mono">{prev.address}</span>], ...(prev.mtu ? [['MTU', prev.mtu]] : []),
        ...(prev.psk ? [['Общий ключ (PSK)', 'есть']] : []), ...(prev.dns ? [['DNS из конфига', <span className="dim">не используется — DNS остаётся у {title}</span>]] : [])]} />
        : prev.type === 'links' ? <KV rows={prev.links.map(l => [l.name, <span className="mono">{l.scheme}://{l.host}</span>])} />
        : <KV rows={[['Подписка', <span className="mono">{prev.host}</span>], ['Обновление', pid === 'podkop' ? 'Podkop подписки не умеет — Rack Live прочитает её один раз и запишет серверы' : pid === 'tachyon' ? 'каждые 12 часов' : 'раз в сутки']]} />}
      {pid === 'podkop' && prev.type === 'tunnel' ? <div className="dim3" style={{ fontSize: 12 }}>Podkop работает с AmneziaWG / WireGuard через отдельный интерфейс — Rack Live создаст его (rl_awg){prev.kind === 'amneziawg' && st && !st.awgProto ? '; пакетов AmneziaWG на роутере нет — попробую поставить' : ''}.</div> : null}
      {prev.ipv6Skipped ? <div className="dim3" style={{ fontSize: 12 }}>IPv6-адрес из конфига пропущен — туннель будет работать по IPv4.</div> : null}
    </div> : null}
    {many ? <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={pid === 'forkop' || auto} onChange={v => pid !== 'forkop' && setAuto(v)} disabled={pid === 'forkop'} />
      <div className="grow"><div>{pid === 'tachyon' && prev.type === 'subscription' ? 'Основной сервер + запасной' : 'Авто — самый быстрый сервер'}</div>
        <div className="dim3" style={{ fontSize: 12.5 }}>{pid === 'tachyon' && prev.type === 'subscription' && auto ? 'Основной — Нидерланды, запасной — Германия (оба XHTTP). Роутер сам переключится на запасной, только если основной упадёт, и вернётся, когда тот оживёт.'
          : pid === 'forkop' || auto ? `${title} сам проверяет серверы каждые 3 минуты, берёт самый быстрый и переключается, если он упадёт.`
          : `Серверы будут списком — какой включить, выберете в панели ${title}.`}</div></div></div> : null}
    {mode === 'split' ? <Field label="Сеть, которая пойдёт через VPN" hint={`Пусто — вся сеть роутера${st && st.lan ? ' (' + st.lan + ')' : ''}. Можно указать свою, например 192.168.1.0/24.`}>
      <input className="input mono" value={net} placeholder={(st && st.lan) || '192.168.1.0/24'} onChange={e => setNet(e.target.value)} onBlur={() => text.trim() && preview(text, net)} /></Field> : null}
    {others.length ? <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={replace} onChange={setReplace} />
      <div className="grow"><div>Заменить текущие секции {title}</div>
        <div className="dim3" style={{ fontSize: 12.5 }}>{replace ? `Старые секции, туннели и ссылки уберутся — останется только эта схема (общие настройки ${title} не трогаются).`
          : 'Старые секции останутся — они могут перехватывать трафик раньше новых.'}</div></div></div> : null}
    <Btn kind="primary" busy={running} disabled={!prev || !!prev.error || running || (mode === 'sites' && !lists.length && !domains.trim())} onClick={apply} style={{ padding: 12 }}>
      {running ? (job.stage || 'Настраиваю…') : st && st.applied ? 'Заменить VPN' : 'Настроить VPN'}</Btn>
    {res ? res.error ? <div className="err-note">{res.error}</div>
      : <div className="plugin-result"><div className="row" style={{ gap: 8 }}><Icon name="check" size={18} /><div className="grow">{res.message}</div></div></div> : null}
  </div>;
}

/* VLESS on a Keenetic from a pasted link (rackd/keenetic_vless.py): XKeen or AWG Manager. The link is not stored: after a change it is pasted again. */
function VlessPlugin({ p, device, reload, openPlugin }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const ssh = p.ssh || {}; const isX = p.id === 'xkeen';
  const [link, setLink] = useState('');
  const [prev, setPrev] = useState(null);                     // {host, port, net, security, name} or {error}
  const [busy, setBusy] = useState('');
  const [job, setJob] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [result, setResult] = useState(null);
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: p.id, ...body } });
  const preview = async v => { setLink(v); setResult(null); if (!v.trim()) return setPrev(null);
    try { setPrev((await call({ op: 'preview', link: v })).preview); } catch (e) { setPrev({ error: e.message }); } };
  const startJob = async (op, extra) => { setResult(null);
    try { const r = await call({ op, ...extra }); setJob({ id: r.job, stage: 'Запуск…', done: false, t: Date.now() / 1000 }); } catch (e) { toast(e.message, true); } };
  useEffect(() => {
    if (!job || job.done) return;
    const t = setInterval(async () => { setNow(Date.now());
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : (j.result && j.result.message) || 'Готово', !!j.error);
          setResult(j.error ? { error: j.error, kept: true } : { ...j.result, up: true, kept: true }); if (!j.error) { setLink(''); setPrev(null); } reload(); refresh(); } } catch (e) { }
    }, 3000);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  const setup = async () => {
    const text = isX ? `${p.installed ? 'Заменить ключ XKeen' : 'Установить XKeen с Xray'}? Сервер: ${prev.host}:${prev.port}. Rack Live создаст пустую политику xkeen, проверит ключ отдельным Xray и только потом запустит XKeen. `
        + 'Через сервер пойдут только устройства, которых вы сами добавите в эту политику. Остальная сеть не затрагивается. Займёт до 10 минут.'
      : `Добавить подключение ${prev.host}:${prev.port} в AWG Manager? Трафик сам в него не пойдёт. Если нужно, AWG Manager установит sing-box.`;
    if (await confirm(text, { title: p.title, ok: p.installed && isX ? 'Заменить' : 'Продолжить' })) startJob('vless_setup', { link });
  };
  const control = async op => { setBusy(op); setResult(null);
    try { const r = await call({ op }); toast(r.message); reload(); } catch (e) { toast(e.message, true); } finally { setBusy(''); } };
  const removeX = async () => { if (await confirm('Удалить XKeen, Xray, все их настройки и политику xkeen? Устройства из политики вернутся к обычному интернету.', { title: p.title, ok: 'Удалить', danger: true })) startJob('vless_remove'); };
  const removeT = async t => { if (await confirm(`Удалить подключение ${t.name}?`, { title: p.title, ok: 'Удалить', danger: true })) startJob('vless_remove', { tag: t.tag }); };
  const running = job && !job.done;
  const required = (p.checks || []).filter(c => !c.optional);
  const ready = required.every(c => c.ok);
  const needAwg = !isX && ssh.ok && (p.checks || []).some(c => /AWG Manager/.test(c.label) && !c.ok);
  return <>
    <Checks checks={p.checks || []} />
    <div className="err-note" style={{ marginTop: 0 }}><b>Новый плагин.</b> На настоящем роутере целиком ещё не проверен: первый раз пробуйте там, где есть запасной доступ.</div>
    {!(p.checks || []).find(c => /Entware установлен/.test(c.label))?.ok ? <div className="dim" style={{ fontSize: 13 }}>Сначала установите Entware — <button type="button" className="linkbtn" onClick={() => openPlugin('entware')}>инструкция</button></div> : null}
    {needAwg ? <div className="dim" style={{ fontSize: 13 }}>Сначала установите AWG Manager — <button type="button" className="linkbtn" onClick={() => openPlugin('awgmanager')}>открыть плагин</button></div> : null}
    {!ssh.ok ? <div className="dim" style={{ fontSize: 13 }}>{isX && p.detected ? `Похоже, XKeen уже стоит (${p.detected}). ` : ''}Чтобы проверить и настроить, укажите доступ к Entware вверху этой страницы (по умолчанию порт 222, логин root, пароль <code>keenetic</code>, если его не меняли).</div> : null}
    {isX && p.installed && ssh.ok && p.mihomo ? <div className="err-note" style={{ marginTop: 0 }}>Этот XKeen работает на ядре Mihomo. Запуск и остановка доступны, а замена ключа нет: плагин настраивает только Xray.</div> : null}
    {isX && p.installed && ssh.ok && !p.mihomo && p.configured && !p.mine ? <div className="err-note" style={{ marginTop: 0 }}>XKeen настроен не через Rack Live. Замена ключа перепишет <code>04_outbounds.json</code> и <code>05_routing.json</code>, копии останутся рядом с окончанием <code>.rl-bak</code>.</div> : null}
    {isX && p.installed ? <div className="plugin-result"><div className="row" style={{ gap: 8, alignItems: 'flex-start' }}><Icon name="check" size={18} />
      <div className="grow"><b>XKeen{p.version ? ' ' + p.version : ''} {p.running ? 'работает' : 'остановлен'}</b>{p.core ? <span className="dim"> · Xray {p.core}</span> : null}
        <div className="dim" style={{ fontSize: 12.5, lineHeight: 1.45 }}>{p.policy ? (p.policy.hosts ? `В политике xkeen устройств: ${p.policy.hosts}.` : 'В политике xkeen пока нет устройств — через сервер никто не идёт. Добавьте их в настройках роутера.')
          : 'Политики xkeen нет: при запуске XKeen перехватит всех. Нажмите «Настроить», Rack Live создаст её.'}</div></div></div></div> : null}
    {!isX && (p.tunnels || []).length ? <div className="col" style={{ gap: 6 }}><div className="card-title">Подключения sing-box</div>
      {p.tunnels.map(t => <div key={t.tag} className="row" style={{ gap: 8 }}><span className="grow ellipsis">{t.name}{t.type ? <span className="dim"> · {t.type}</span> : null}</span>
        <Btn size="sm" kind="danger" icon="trash" disabled={running} onClick={() => removeT(t)} title="Удалить" /></div>)}</div> : null}
    <div className="awg-form">
      <Field label={isX && p.installed ? 'Новый ключ' : 'Ключ'} hint="Ссылка vless:// из панели или подписки. Rack Live её не хранит и не пишет в журнал.">
        <textarea className="input mono" rows={3} value={link} placeholder="vless://…" style={{ fontSize: 12 }} autoComplete="off" spellCheck={false} onChange={e => preview(e.target.value)} /></Field>
      {prev ? prev.error ? <div style={{ color: 'var(--red)', fontSize: 13 }}>{prev.error}</div>
        : <div className="check ok"><span className="check-ico"><Icon name="check" size={13} stroke={2.4} /></span>{prev.name ? prev.name + ' · ' : ''}{prev.host}:{prev.port} · {prev.net} · {prev.security}</div> : null}
      <Btn kind="primary" icon="download" busy={running} disabled={!ready || running || !prev || !!prev.error || (isX && p.mihomo)} onClick={setup} style={{ padding: 12 }}>
        {running ? 'Настраиваю…' : isX ? (p.installed ? 'Заменить ключ' : 'Установить и подключить') : 'Добавить подключение'}</Btn>
      {!ready && !running ? <div className="dim3" style={{ fontSize: 12.5 }}>Кнопка станет активной, когда все пункты выше будут отмечены зелёным.</div> : null}
    </div>
    {running ? <div className="job"><span className="spin-dot" /><div className="grow"><b>{job.stage}</b>
      <div className="dim3" style={{ fontSize: 12 }}>идёт {Math.max(0, Math.round(now / 1000 - job.t))} с · окно можно закрыть, настройка продолжится на сервере Rack Live</div></div></div> : null}
    {result ? <PluginResult r={result} openPlugin={openPlugin} /> : null}
    <div className="row wrap">
      {isX && p.installed && ssh.ok ? (p.running ? <Btn icon="x" busy={busy === 'stop'} disabled={running || !!busy} onClick={() => control('stop')}>Остановить</Btn>
        : <Btn icon="refresh" busy={busy === 'start'} disabled={running || !!busy || !p.configured} onClick={() => control('start')}>Запустить</Btn>) : null}
      {isX && p.installed && ssh.ok ? <Btn kind="danger" icon="trash" disabled={running || !!busy} onClick={removeX}>Удалить XKeen</Btn> : null}
      {p.home ? <a className="btn" href={p.home} target="_blank" rel="noreferrer"><Icon name="link" size={16} />О проекте</a> : null}
    </div>
  </>;
}

/* OpenWrt router as a Keenetic mesh access point */
function MeshNodePlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm();
  const [busy, setBusy] = useState('');
  const [result, setResult] = useState(null);
  const [adv, setAdv] = useState(false);
  const devHost = (device.fields && device.fields.host) || device.host || '';
  const [dumbIp, setDumbIp] = useState('');
  const [gw, setGw] = useState('');
  const [sugg, setSugg] = useState('');                    // '' | 'loading' | 'done' | 'fail'
  const toggleAdv = async on => {
    setAdv(on);
    if (!on || dumbIp || sugg === 'loading') return;
    setSugg('loading');
    try { const r = await call({ op: 'suggest_ip' }); if (r.ip) setDumbIp(r.ip); if (r.gw) setGw(r.gw); setSugg(r.ip ? 'done' : 'fail'); }
    catch (e) { setSugg('fail'); }
  };
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: p.id, ...body } });
  const [stage, setStage] = useState('');
  const [reset, setReset] = useState(null);           // {left} — обратный отсчёт полного сброса
  useEffect(() => { if (!reset || reset.left <= 0) return;
    const t = setTimeout(() => setReset(r => r && { left: r.left - 1 }), 1000); return () => clearTimeout(t); }, [reset]);
  const pollJob = async id => {                      // установка идёт фоном — ждём её, обновляя строку состояния
    for (let i = 0; i < 300; i++) {
      await new Promise(r => setTimeout(r, 2000));
      let j; try { j = await call({ op: 'job', job: id }); } catch (e) { continue; }
      if (j.stage) setStage(j.stage);
      if (j.done) return j.error ? { ok: false, error: j.error } : { ...(j.result || {}), ok: (j.result || {}).ok !== false };
    }
    return { ok: false, error: 'установка заняла слишком долго' };
  };
  const run = async op => {
    if (op === 'remove') {
      const ok = await confirm('Убрать точку Keenetic с этого роутера? Наша служба Mesh снимется, роутеру вернётся его собственный Wi-Fi. '
        + 'Адрес роутера, root-пароль и остальные настройки сохранятся — он останется на связи. '
        + 'В приложении Keenetic эту точку (станет офлайн) удалите вручную. Продолжить?',
        { title: 'Убрать точку', ok: 'Убрать', danger: true });
      if (!ok) return;
      setBusy('remove'); setResult(null);
      try { const r = await call({ op: 'remove' }); setResult({ ...r, up: r.ok, kept: true }); toast(r.message, !r.ok); reload(); }
      catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
      finally { setBusy(''); }
      return;
    }
    if (op === 'acquire') {
      setBusy('acquire'); setResult(null); setStage('Запускаю захват…');
      try {
        let r = await call({ op: 'acquire' });
        if (r.job) r = await pollJob(r.job);
        setResult({ ...r, up: r.ok, kept: true }); toast(r.message || (r.ok ? 'Готово' : r.error) || '', !r.ok); reload();
      } catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
      finally { setBusy(''); setStage(''); }
      return;
    }
    if (op === 'factory') {
      const ok = await confirm('Полный сброс до чистого OpenWrt? Это сотрёт на роутере ВСЕ настройки (адрес, пароль, Wi-Fi) и перезагрузит его. '
        + 'После сброса роутер вернётся на заводской адрес 192.168.1.1 — а это адрес вашего Keenetic, поэтому СРАЗУ по окончании отсчёта '
        + 'выньте кабель роутера из коммутатора, иначе он помешает всей сети. Продолжить?',
        { title: 'Полный сброс', ok: 'Сбросить', danger: true });
      if (!ok) return;
      setBusy('factory'); setResult(null);
      try { const r = await call({ op: 'factory' }); if (r.reset) setReset({ left: r.delay || 20 }); toast(r.message, !r.ok); }
      catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
      finally { setBusy(''); }
      return;
    }
    const text = 'Rack Live поставит на роутер небольшую службу (Python), и роутер появится в системе Keenetic как точка доступа. '
      + (dumbIp ? `Роутер будет переведён в режим точки доступа с адресом ${dumbIp} — его веб-интерфейс потом будет на этом адресе. ` : '')
      + 'Займёт 1–3 минуты. Продолжить?';
    if (!(await confirm(text, { title: p.title, ok: p.installed ? 'Переустановить' : 'Сделать точкой' }))) return;
    setBusy(op); setResult(null); setStage('Ставлю службу на роутер…');
    try {
      let r = await call({ op, dumbIp, gw });
      if (r.job) r = await pollJob(r.job);                 // фоновая установка — дожидаемся
      setResult({ ...r, up: r.ok, kept: true }); toast(r.message || (r.ok ? 'Готово' : r.error) || '', !r.ok); reload();
    } catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
    finally { setBusy(''); setStage(''); }
  };
  if (reset) return <div className={'plugin-result' + (reset.left <= 0 ? ' bad' : ' warn')}>
    <div className="row" style={{ gap: 10, alignItems: 'center' }}>
      <div style={{ fontSize: 34, fontWeight: 800, minWidth: 54, textAlign: 'center' }}>{reset.left > 0 ? reset.left : '0'}</div>
      <div className="grow">{reset.left > 0
        ? <><b>Роутер сбрасывается…</b><div style={{ fontSize: 13.5, lineHeight: 1.45 }}>Приготовьтесь. Когда отсчёт дойдёт до нуля — <b>выньте кабель роутера из коммутатора</b>.</div></>
        : <><b style={{ color: 'var(--red)' }}>Выньте кабель роутера сейчас!</b><div style={{ fontSize: 13.5, lineHeight: 1.45 }}>Роутер стирает настройки и перезагружается в чистый OpenWrt (192.168.1.1).
          Пока он подключён к коммутатору, он мешает сети. В приложении Keenetic удалите эту точку (офлайн).</div></>}</div>
    </div>
  </div>;
  const required = (p.checks || []).filter(c => !c.optional);
  const ready = required.every(c => c.ok);
  return <>
    {p.author ? <div className="dim3" style={{ fontSize: 12, marginBottom: 6 }}>Автор способа: {p.author}</div> : null}
    <details className="guide" open={!p.installed}>
      <summary>Как подготовить роутер</summary>
      <ol style={{ margin: '6px 0 4px', paddingLeft: 20, fontSize: 13.5, lineHeight: 1.5 }}>
        <li><b>Подсеть.</b> Посмотрите, какая подсеть у вашего основного роутера (например, 192.168.1.x), и поставьте новому роутеру такую же. Адрес выберите свободный из вашего пула.</li>
        <li><b>Wi-Fi.</b> Включите вещание Wi-Fi в обоих диапазонах (2,4 и 5 ГГц), если они есть.</li>
        <li><b>DNS.</b> Укажите IP-адрес вашего основного роутера.</li>
        <li><b>Шлюз.</b> Тоже укажите IP-адрес основного роутера.</li>
        <li><b>Сохраните</b> настройки и подключите кабель от вашей сети в <b>LAN-порт</b> нового роутера (не в WAN).</li>
        <li>Добавьте роутер в Rack Live как OpenWrt, затем здесь нажмите «Сделать точкой Keenetic», а после установки — «Захватить в Keenetic».</li>
      </ol>
      <div className="dim3" style={{ fontSize: 12.5 }}>Поле «Broadcast» (широковещательный адрес) оставьте пустым — если там адрес роутера, новый роутер не увидит сеть.</div>
    </details>
    <Checks checks={p.checks || []} />
    {p.installed ? <div className={'plugin-result' + (p.member ? '' : ' warn')}>
      <div className="row" style={{ gap: 8, alignItems: 'flex-start' }}><Icon name={p.member ? 'check' : 'bulb'} size={18} />
        <div className="grow"><b>{p.member ? 'Роутер работает точкой Keenetic.' : 'Служба запущена — осталось принять точку в Keenetic.'}</b>
          {p.member && (p.ssids || []).length ? <div className="dim" style={{ fontSize: 12.5 }}>Раздаёт: {p.ssids.join(', ')}</div> : null}
          {!p.member ? <div className="dim" style={{ fontSize: 12.5, lineHeight: 1.45 }}>Нажмите «Захватить в Keenetic» ниже — Rack Live сам примет точку (без приложения). Или примите вручную в приложении Keenetic → Wi-Fi-система.</div> : null}</div></div></div> : null}
    {p.installed && !p.member ? <div className="row wrap" style={{ marginTop: 8 }}>
      <Btn kind="primary" icon="wifi" busy={busy === 'acquire'} disabled={!!busy} onClick={() => run('acquire')}>{busy === 'acquire' ? 'Захватываю…' : 'Захватить в Keenetic'}</Btn>
      <Btn icon="refresh" disabled={!!busy} onClick={reload}>Обновить статус</Btn>
    </div> : null}
    {busy === 'acquire' && stage ? <div className="dim row" style={{ gap: 8, fontSize: 12.5, marginTop: 6 }}><span className="spin-dot" />{stage}</div> : null}
    {!p.installed ? <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={adv} onChange={toggleAdv} />
      <div className="grow"><div>Перевести роутер в режим точки доступа</div>
        <div className="dim3" style={{ fontSize: 12.5 }}>Включите, только если это НОВЫЙ роутер со своей отдельной сетью. Rack Live отключит на нём интернет-порт, DHCP и файрвол (адреса будет раздавать Keenetic)
          и даст роутеру свободный адрес в вашей сети. {devHost ? `Этот роутер уже в вашей сети (${devHost}) — можно не включать, просто нажмите «Сделать точкой».` : 'Если роутер уже как точка доступа — не включайте.'}</div></div></div> : null}
    {adv && !p.installed ? <div className="awg-form">
      <div className="row wrap" style={{ gap: 8, alignItems: 'flex-end' }}>
        <div className="grow" style={{ minWidth: 150 }}><Field label="Свободный адрес для роутера"><input className="input" value={dumbIp} placeholder={sugg === 'loading' ? 'ищу свободный…' : 'например 192.168.1.250'} onChange={e => setDumbIp(e.target.value)} /></Field></div>
        <div style={{ width: 150 }}><Field label="Шлюз (обычно .1)"><input className="input" value={gw} placeholder="192.168.1.1" onChange={e => setGw(e.target.value)} /></Field></div>
      </div>
      <div className="dim3" style={{ fontSize: 12.5 }}>{sugg === 'loading' ? 'Rack Live ищет в сети свободный адрес…'
        : sugg === 'done' ? 'Rack Live подобрал свободный адрес (проверил, что он не занят). Можно оставить так или вписать другой.'
        : sugg === 'fail' ? 'Не удалось подобрать адрес автоматически — впишите свободный адрес вручную (который точно никем не занят).'
        : 'Укажите свободный адрес в вашей сети — такой, который никому не выдан.'}</div>
    </div> : null}
    <div className="row wrap">
      <Btn kind="primary" icon={p.installed ? 'refresh' : 'wifi'} busy={busy === 'install'} disabled={!ready || !!busy} onClick={() => run('install')}>
        {busy === 'install' ? 'Устанавливаю…' : p.installed ? 'Переустановить' : 'Сделать точкой Keenetic'}</Btn>
      {p.installed ? <Btn kind="danger" icon="trash" busy={busy === 'remove'} disabled={!!busy} onClick={() => run('remove')}>Убрать точку</Btn> : null}
    </div>
    {p.installed ? <div className="row wrap" style={{ marginTop: 2 }}>
      <button type="button" className="linkbtn" style={{ color: 'var(--red)', fontSize: 12.5 }} disabled={!!busy} onClick={() => run('factory')}>Полный сброс до чистого OpenWrt (с перезагрузкой)</button>
    </div> : null}
    {busy === 'install' && stage ? <div className="dim row" style={{ gap: 8, fontSize: 12.5, marginTop: 6 }}><span className="spin-dot" />{stage}</div> : null}
    {!ready && !p.installed ? <div className="dim3" style={{ fontSize: 12.5 }}>Кнопка станет активной, когда все пункты выше будут зелёными.</div> : null}
    {result ? <PluginResult r={result} /> : null}
  </>;
}

/* USB modem drivers: what is plugged in → suggested variant; any variant can be installed, removed, and another one tried */
function ModemPlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const [busy, setBusy] = useState('');
  const [result, setResult] = useState(null);
  const run = async (m, op) => {
    const text = op === 'remove' ? `Удалить драйверы варианта «${m.title}»? Общие пакеты, нужные другим вариантам, останутся.`
      : `Установить «${m.title}»? Пакеты: ${m.packages.join(', ')}. Интернет не прервётся.`;
    if (!(await confirm(text, { title: 'USB-модем', ok: op === 'remove' ? 'Удалить' : 'Установить', danger: op === 'remove' }))) return;
    setBusy(m.id + op); setResult(null);
    try { const r = await api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'modem', op, profile: m.id } });
      setResult({ ...r, kept: true, routing: true, up: r.ok }); toast(r.message, !r.ok); reload(); refresh(); }
    catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
    finally { setBusy(''); }
  };
  const sug = (p.profiles || []).find(m => m.suggested);
  const modeswitch = async () => {
    setBusy('ms'); setResult(null);
    try { const r = await api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'modem', op: 'modeswitch' } });
      setResult({ ...r, kept: true }); toast(r.message || r.error, !r.ok); reload(); }
    catch (e) { setResult({ error: e.message, kept: true }); toast(e.message, true); }
    finally { setBusy(''); }
  };
  return <>
    {(p.storage || []).length ? <div className="awg-prev" style={{ padding: '10px 12px', fontSize: 13.5, lineHeight: 1.45, borderColor: 'var(--orange, #ff9f0a)' }}>
      <b>Модем включился как флешка</b> ({p.storage.map(s => s.name).join('; ')}). Так многие 4G-модемы показывают диск с драйверами,
      сетевой карты пока нет — интерфейс создать не на чем. Rack Live переключит его в режим модема и запишет правило, чтобы после перезагрузки это происходило само.
      <div style={{ marginTop: 8 }}><Btn size="sm" kind="primary" icon="refresh" busy={busy === 'ms'} disabled={!!busy} onClick={modeswitch}>Переключить в режим модема</Btn></div>
    </div> : null}
    <div className="awg-prev" style={{ padding: '10px 12px', fontSize: 13.5, lineHeight: 1.45 }}>
      {(p.usb || []).length ? <><b>Подключено к USB:</b> {p.usb.join('; ')}
        {(p.drivers || []).length ? <div className="dim" style={{ fontSize: 12.5 }}>Работающие драйверы: {p.drivers.join(', ')}{(p.devs || []).length ? ' · ' + p.devs.join(', ') : ''}</div> : null}
        <div style={{ marginTop: 4 }}>{sug ? <>Похоже, подойдёт: <b>{sug.title}</b>.</> : 'Определить тип модема не удалось — начните с первого варианта.'}</div></>
        : 'К USB ничего не подключено. Вставьте модем и нажмите «Обновить» — Rack Live подскажет вариант.'}
    </div>
    <div className="list">{(p.profiles || []).map(m => <div className={'li modem-opt' + (m.suggested ? ' sug' : '')} key={m.id} style={{ alignItems: 'flex-start' }}>
      <div className="grow" style={{ minWidth: 0 }}>
        <div className="row wrap" style={{ gap: 6 }}><b style={{ fontSize: 14 }}>{m.title}</b>
          {m.installed ? <span className="badge online">установлено</span> : null}{m.suggested ? <span className="badge info">подходит</span> : null}</div>
        <div className="dim" style={{ fontSize: 12.5, lineHeight: 1.4 }}>{m.note}</div>
        <div className="dim3 mono" style={{ fontSize: 11 }}>{m.packages.join(' · ')}</div></div>
      {m.installed ? <Btn size="sm" kind="danger" icon="trash" busy={busy === m.id + 'remove'} disabled={!!busy} onClick={() => run(m, 'remove')}>Удалить</Btn>
        : <Btn size="sm" kind={m.suggested ? 'primary' : ''} icon="download" busy={busy === m.id + 'install'} disabled={!!busy} onClick={() => run(m, 'install')}>Установить</Btn>}
    </div>)}</div>
    <div className="row"><Btn size="sm" icon="refresh" onClick={reload}>Обновить</Btn>
      <span className="dim3" style={{ fontSize: 12.5 }}>Не заработало — удалите вариант и попробуйте следующий; иногда помогает переподключить модем.</span></div>
    {result ? <PluginResult r={result} /> : null}
    {p.net ? <ModemNet key={(p.net.iface || {}).name + ':' + p.net.prio + ':' + p.net.pick} p={p} device={device} reload={reload} /> : null}
  </>;
}

/* USB-modem add-on: the router interface for the modem (by the installed driver variant) and who wins the internet — the modem or the cable */
const MODEM_PROTO_T = { hilink: 'DHCP-клиент', mm: 'ModemManager', qmi: 'QMI', ppp: 'UMTS/3G (PPP)' };
const MODEM_DEV_T = { hilink: 'Сетевая карта модема', mm: 'Модем (USB-устройство)', qmi: 'Порт управления', ppp: 'Последовательный порт' };
function ModemNet({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const n = p.net, cur = n.iface, wan = n.wan;
  const inst = (p.profiles || []).filter(m => m.installed);
  const [prof, setProf] = useState(n.pick || (inst[0] || {}).id || '');
  const cands = (n.cands || {})[prof] || [];
  const devOf = pf => (cur && cur.profile === pf && cur.device) || ((n.cands || {})[pf] || [])[0] || '';
  const [dev, setDev] = useState(devOf(n.pick));
  const [apn, setApn] = useState((cur && cur.apn) || '');
  const [pin, setPin] = useState('');
  const [prio, setPrio] = useState(n.prio === 'main' ? 'main' : 'backup');
  const [busy, setBusy] = useState('');
  const [stage, setStage] = useState('');
  const [result, setResult] = useState(null);
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'modem', ...body } });
  const pickProf = v => { setProf(v); setDev(devOf(v)); };
  const go = async (op, body, text, ok, danger) => {
    if (!(await confirm(text, { title: 'Интерфейс модема', ok, danger }))) return;
    setBusy(op); setResult(null); setStage('');
    try {
      let r = await call({ op, ...body });
      if (r.job) {
        const id = r.job; r = { ok: false, error: 'роутер долго не отвечает — нажмите «Обновить»' };
        for (let i = 0; i < 60; i++) {
          await new Promise(res => setTimeout(res, 2000));
          let j; try { j = await call({ op: 'job', job: id }); } catch (e) { continue; }
          if (j.stage) setStage(j.stage);
          if (j.done) { r = j.error ? { ok: false, error: j.error, message: j.error } : { ...(j.result || {}), ok: (j.result || {}).ok !== false }; break; }
        }
      }
      setResult(r); toast(r.message || 'Готово', r.ok === false); reload(); refresh();
    } catch (e) { setResult({ error: e.message }); toast(e.message, true); }
    finally { setBusy(''); setStage(''); }
  };
  const needApn = prof && prof !== 'hilink';
  const save = () => go('iface', { profile: prof, device: dev, apn: needApn ? apn : '', pin: needApn ? pin : '', prio },
    `${cur ? 'Перенастроить' : 'Создать'} интерфейс «${(cur && cur.name) || 'modem'}»: ${MODEM_PROTO_T[prof]}, ${dev}${needApn ? ', APN ' + apn : ''}, зона wan. `
    + (prio === 'main' ? 'Модем станет основным каналом, кабель — запасным. ' : 'Кабель останется основным, модем — запасной. ')
    + 'Сеть роутера перезапустится — интернет пропадёт на несколько секунд.', cur ? 'Сохранить' : 'Создать');
  const setOnlyPrio = () => go('prio', { prio }, prio === 'main' ? 'Сделать модем основным каналом, а кабель — запасным? Интернет мигнёт на пару секунд.'
    : 'Сделать кабель основным, а модем — запасным? Интернет мигнёт на пару секунд.', 'Применить');
  const remove = () => go('iface_remove', {}, `Удалить интерфейс «${cur.name}»? Драйверы останутся, проводной WAN вернётся к прежнему приоритету.`, 'Удалить', true);
  const live = x => x ? (x.up ? <span className="badge online">в сети{x.ip ? ' · ' + x.ip : ''}</span> : <span className="badge offline">не в сети</span>) : null;
  if (!inst.length) return null;
  return <div className="card pad" style={{ background: 'var(--fill)', border: 0, marginTop: 4 }}>
    <div className="card-title" style={{ marginBottom: 6 }}>Дополнение: интерфейс и приоритет</div>
    <div className="col" style={{ gap: 4, fontSize: 13.5 }}>
      <div className="row wrap" style={{ gap: 6 }}><span className="dim" style={{ minWidth: 92 }}>Модем</span>
        {cur ? <><b>{cur.name}</b><span className="dim">{MODEM_PROTO_T[cur.profile] || cur.proto} · {cur.ifname || cur.device} · метрика {cur.metric}</span>{live(cur)}</>
          : <span className="dim">интерфейса ещё нет</span>}</div>
      <div className="row wrap" style={{ gap: 6 }}><span className="dim" style={{ minWidth: 92 }}>Кабель (WAN)</span>
        {wan ? <><b>wan</b><span className="dim">{wan.device} · метрика {wan.metric}</span>{live(wan)}</> : <span className="dim">интерфейса wan нет</span>}</div>
      {cur && wan ? <div style={{ marginTop: 2 }}>Сейчас: <b>{n.prio === 'main' ? 'модем — основной, кабель — запасной' : n.prio === 'backup' ? 'кабель — основной, модем — запасной' : 'приоритет одинаковый — роутер выберет сам'}</b></div> : null}
    </div>
    <div className="col" style={{ gap: 10, marginTop: 10 }}>
      {inst.length > 1 ? <Field label="Драйверы"><Seg value={prof} onChange={pickProf} options={inst.map(m => ({ value: m.id, label: MODEM_PROTO_T[m.id] }))} /></Field> : null}
      <Field label={MODEM_DEV_T[prof] || 'Устройство'} hint={cands.length ? null : 'Rack Live не нашёл подходящее устройство — модем вставлен? Можно вписать вручную.'}>
        {cands.length ? <select className="select" value={dev} onChange={e => setDev(e.target.value)}>
          {[...new Set([...cands, ...(dev && !cands.includes(dev) ? [dev] : [])])].map(c => <option key={c} value={c}>{c}</option>)}</select>
          : <input className="input mono" value={dev} onChange={e => setDev(e.target.value.trim())} placeholder={prof === 'hilink' ? 'usb0' : prof === 'qmi' ? '/dev/cdc-wdm0' : prof === 'ppp' ? '/dev/ttyUSB0' : '/sys/devices/…'} />}
      </Field>
      {needApn ? <Field label="APN оператора" hint="Точка доступа SIM-карты. Не знаете — выберите оператора.">
        <input className="input mono" value={apn} onChange={e => setApn(e.target.value.trim())} placeholder="internet" />
        <div className="row wrap" style={{ gap: 4, marginTop: 6 }}>{(n.apns || []).map(a => <Btn key={a.id} size="sm" kind={apn === a.id ? 'primary' : ''} onClick={() => setApn(a.id)}>{a.label}</Btn>)}</div>
      </Field> : null}
      {needApn ? <Field label="PIN SIM-карты" hint="Только если на SIM включён PIN-код; обычно пусто."><input className="input mono" style={{ maxWidth: 140 }} inputMode="numeric" value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, '').slice(0, 8))} /></Field> : null}
      <Field label="Приоритет" hint={wan ? 'Работает основной канал; пропал он (кабель вынут, модем отключён) — роутер сам уходит на запасной и возвращается, когда основной снова в сети. Если кабель воткнут, но у провайдера нет интернета, переключения не будет.' : 'Проводного WAN нет — приоритет ни на что не влияет.'}>
        <Seg value={prio} onChange={setPrio} options={[{ value: 'main', label: 'Модем выше кабеля' }, { value: 'backup', label: 'Модем ниже кабеля' }]} /></Field>
      {stage ? <div className="dim" style={{ fontSize: 12.5 }}>{stage}</div> : null}
      <div className="row wrap" style={{ gap: 6 }}>
        <Btn kind="primary" icon={cur ? 'check' : 'plus'} busy={busy === 'iface'} disabled={!!busy || !prof || !dev || (needApn && !apn)} onClick={save}>{cur ? 'Сохранить интерфейс' : 'Создать интерфейс'}</Btn>
        {cur && wan && prio !== n.prio ? <Btn icon="refresh" busy={busy === 'prio'} disabled={!!busy} onClick={setOnlyPrio}>Только приоритет</Btn> : null}
        {cur ? <Btn kind="danger" icon="trash" busy={busy === 'iface_remove'} disabled={!!busy} onClick={remove}>Удалить интерфейс</Btn> : null}
      </div>
    </div>
    {result ? <PluginResult r={result} /> : null}
  </div>;
}

/* VPS panels (3x-ui, Remnawave): optional domain (waits for the A record), optional inbounds + test user; installs as a background job */
function CopyRow({ k, v, mono = true }) {
  const toast = useToast();
  return <div className="copy-row"><span className="dim">{k}</span><span className={'grow ellipsis' + (mono ? ' mono' : '')} title={v}>{v}</span>
    <Btn size="sm" icon="copy" title="Скопировать" onClick={() => { try { navigator.clipboard.writeText(v); toast('Скопировано'); } catch (e) { toast('Не удалось скопировать', true); } }} /></div>;
}
function PanelInfo({ info, title }) {
  return <div className="plugin-result">
    <div className="row" style={{ gap: 8, alignItems: 'flex-start', marginBottom: 8 }}><Icon name="check" size={18} /><b className="grow">{title} работает</b></div>
    <div className="col" style={{ gap: 6 }}>
      <div className="copy-row"><span className="dim">Панель</span><a className="grow ellipsis" href={info.url} target="_blank" rel="noreferrer">{info.url}</a></div>
      <CopyRow k="Логин" v={info.user} /><CopyRow k="Пароль" v={info.password} />
      {info.note ? <div className="dim3" style={{ fontSize: 12.5 }}>{info.note}</div> : null}
      {(info.links || []).length ? <><div className="card-title" style={{ marginTop: 6 }}>{info.domain ? 'Тестовый пользователь' : 'Готовый пользователь'}</div>
        {info.links.map((l, i) => <CopyRow key={i} k={l.name} v={l.url} />)}
        <div className="dim3" style={{ fontSize: 12.5 }}>Вставьте ссылку в клиент (v2rayN, Hiddify, Streisand, v2RayTun) — подключение должно заработать сразу.</div></> : null}
    </div></div>;
}

function PanelPlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const [withDomain, setWithDomain] = useState(!!p.needsDomain);
  const [domain, setDomain] = useState('');
  const [inbounds, setInbounds] = useState(true);
  const canInbounds = withDomain || p.id === '3xui';          // 3x-ui without a domain: one XHTTP+TLS user on the IP certificate
  const [dns, setDns] = useState(null);                       // {match, records, ip, domain}
  const [waiting, setWaiting] = useState(false);
  const [job, setJob] = useState(null);                       // {id, stage, done, error, result, t}
  const [now, setNow] = useState(Date.now());
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: p.id, ...body } });
  const checkDns = async () => { try { const r = await call({ op: 'dns', domain, ip: p.ip }); setDns(r); return r; } catch (e) { setDns({ error: e.message }); return null; } };
  const startJob = async op => {
    try { const r = await call({ op, withDomain, domain, inbounds: canInbounds && inbounds }); setJob({ id: r.job, stage: 'Запуск…', done: false, t: Date.now() / 1000 }); }
    catch (e) { toast(e.message, true); }
  };
  useEffect(() => {                                            // poll the background job
    if (!job || job.done) return;
    const t = setInterval(async () => { setNow(Date.now());
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : (j.result && j.result.message) || 'Готово', !!j.error); reload(); refresh(); } } catch (e) { }
    }, 3000);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  useEffect(() => {                                            // waiting for the A record: check every 20 s, then install by itself
    if (!waiting) return;
    let alive = true;
    const tick = async () => { const r = await checkDns(); if (!alive) return;
      if (r && r.match) { setWaiting(false); toast('Домен заработал — начинаю установку'); startJob('install'); } };
    const t = setInterval(tick, 20000); return () => { alive = false; clearInterval(t); };
  }, [waiting]);
  const install = async () => {
    const what = `Установить ${p.title}${withDomain ? ` на ${domain}` : ''}? Будут поставлены ${withDomain ? 'nginx с сайтом-заглушкой, сертификат Let\'s Encrypt с автопродлением, ' : ''}`
      + `${p.title}${withDomain && inbounds ? `, инбаунды VLESS TCP (${8443}) и XHTTP (${2053}) и тестовый пользователь` : canInbounds && inbounds ? `, инбаунд VLESS XHTTP TLS (${2053}) и готовый пользователь` : ''}. Займёт ${p.id === 'remnawave' ? '5–15' : '2–5'} минут.`
      + (withDomain ? ' Если домен ещё не указывает на сервер, Rack Live дождётся этого и начнёт сам.' : '');
    if (!(await confirm(what, { title: p.title, ok: 'Установить' }))) return;
    if (withDomain) {
      const r = await checkDns(); if (!r) return;
      if (!r.match) { setWaiting(true); return; }        // the 20-second loop starts the install when the A record appears
    }
    startJob('install');
  };
  const remove = async () => {
    if (!(await confirm(`Удалить ${p.title} с сервера?${p.id === 'remnawave' ? ' База данных (пользователи, подписки) будет удалена безвозвратно.' : ' Пользователи и инбаунды будут удалены.'}`,
      { title: p.title, ok: 'Удалить', danger: true }))) return;
    startJob('remove');
  };
  const required = (p.checks || []).filter(c => !c.optional);
  const ready = required.every(c => c.ok) && (!withDomain || domain.trim());
  const running = job && !job.done;
  return <>
    <Checks checks={p.checks || []} />
    {p.installed && p.info ? <PanelInfo info={p.info} title={p.title} /> : p.installed ? <div className="plugin-result"><Icon name="check" size={16} /> {p.title} уже установлен на сервере{p.version ? ' (' + p.version + ')' : ''} — не через Rack Live, поэтому данных для входа здесь нет.</div> : null}
    {!p.installed ? <div className="awg-form">
      <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={withDomain} onChange={v => !p.needsDomain && setWithDomain(v)} disabled={p.needsDomain} />
        <div className="grow"><div>Установить с доменом{p.needsDomain ? ' (обязательно)' : ''}</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>nginx с сайтом-заглушкой, сертификат Let's Encrypt с автопродлением, панель — за HTTPS на вашем домене.
            {!withDomain && !p.needsDomain ? ' Без домена панель получит сертификат на IP (продлевается сам).' : ''}</div></div></div>
      {withDomain ? <Field label="Домен" hint={p.ip ? `Нужна A-запись: домен → ${p.ip} (IP этого сервера)` : 'Нужна A-запись на IP этого сервера'}>
        <div className="row" style={{ gap: 8 }}><input className="input grow" value={domain} placeholder="vpn.example.com" onChange={e => { setDomain(e.target.value); setDns(null); setWaiting(false); }} />
          <Btn onClick={checkDns} disabled={!domain.trim()}>Проверить DNS</Btn></div></Field> : null}
      {dns ? dns.error ? <div style={{ color: 'var(--red)', fontSize: 13 }}>{dns.error}</div>
        : dns.match ? <div className="check ok"><span className="check-ico"><Icon name="check" size={13} stroke={2.4} /></span>{dns.domain} → {dns.ip} — всё готово</div>
        : <div className="err-note" style={{ marginTop: 0 }}><b>Домен пока не указывает на этот сервер.</b> {dns.records.length ? `Сейчас ${dns.domain} → ${dns.records.join(', ')}.` : `У ${dns.domain} нет A-записи.`}
          {' '}У регистратора домена (reg.ru, Cloudflare…) создайте <b>A-запись</b>: имя <code>{dns.domain}</code>, значение <code>{dns.ip}</code>. Обычно начинает работать через 5–30 минут.</div> : null}
      {waiting ? <div className="row" style={{ gap: 8, fontSize: 13.5 }}><span className="spin-dot" /><span className="grow">Жду, когда {dns && dns.domain} начнёт указывать на {p.ip} — проверяю каждые 20 секунд, установка начнётся сама. Можно закрыть окно и вернуться позже.</span>
        <Btn size="sm" onClick={() => setWaiting(false)}>Отмена</Btn></div> : null}
      <div className="row" style={{ alignItems: 'flex-start', opacity: canInbounds ? 1 : .55 }}><Switch on={canInbounds && inbounds} onChange={setInbounds} disabled={!canInbounds} />
        <div className="grow"><div>{withDomain || !canInbounds ? 'Создать инбаунды VLESS TCP + XHTTP и тестового пользователя' : 'Создать пользователя VLESS XHTTP TLS'}</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>{withDomain ? 'VLESS TCP+TLS на порту 8443 и VLESS XHTTP+TLS на порту 2053 на сертификате домена; ссылки тестового пользователя покажу здесь.'
            : canInbounds ? 'VLESS XHTTP+TLS на порту 2053 на сертификате IP-адреса сервера; ссылку готового пользователя покажу здесь.'
            : 'Нужен домен: инбаунды используют его сертификат.'}</div></div></div>
      <Btn kind="primary" icon="download" busy={running} disabled={!ready || running || waiting} onClick={install} style={{ padding: 12 }}>
        {running ? 'Устанавливаю…' : waiting ? 'Жду DNS…' : 'Установить ' + p.title}</Btn>
      {!ready && !running ? <div className="dim3" style={{ fontSize: 12.5 }}>{withDomain && !domain.trim() ? 'Укажите домен.' : 'Кнопка станет активной, когда все пункты выше будут отмечены зелёным.'}</div> : null}
    </div> : null}
    {running ? <div className="job"><span className="spin-dot" /><div className="grow"><b>{job.stage}</b>
      <div className="dim3" style={{ fontSize: 12 }}>идёт {Math.max(0, Math.round(now / 1000 - job.t))} с · окно можно закрыть, установка продолжится на сервере Rack Live</div></div></div> : null}
    {job && job.done ? (job.error ? <PluginResult r={{ error: job.error, kept: true, log: [] }} />
      : <>{job.result && job.result.info ? <PanelInfo info={job.result.info} title={p.title} /> : <PluginResult r={{ ...job.result, kept: true, up: true }} />}
        {job.result && (job.result.log || []).length ? <PluginResult r={{ message: `Журнал (${Math.round(job.dur / 60)} мин)`, log: job.result.log, kept: true, up: true }} /> : null}</>) : null}
    <div className="row wrap">
      {p.installed ? <Btn kind="danger" icon="trash" disabled={running} onClick={remove}>Удалить {p.title}</Btn> : null}
      {p.home ? <a className="btn" href={p.home} target="_blank" rel="noreferrer"><Icon name="link" size={16} />О проекте</a> : null}
    </div>
  </>;
}

/* «Слепок сервера» (rackd/snapshots.py): a whole VPS copied to Rack Live, and laid onto another VPS */
const snapSize = n => { n = +n || 0; const u = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ']; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return (i < 2 ? Math.round(n) : n.toFixed(1)).toString().replace('.', ',') + ' ' + u[i]; };
const snapDate = t => new Date(t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
function SnapshotPlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const [stopDocker, setStopDocker] = useState(true);
  const [pick, setPick] = useState('');
  const [job, setJob] = useState(null);
  const [now, setNow] = useState(Date.now());
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'snapshot', ...body } });
  const start = async body => {
    try { const r = await call(body); setJob({ id: r.job, stage: 'Запуск…', done: false, t: Date.now() / 1000, op: body.op }); }
    catch (e) { toast(e.message, true); }
  };
  useEffect(() => {
    if (!job || job.done) return;
    const t = setInterval(async () => { setNow(Date.now());
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : (j.result && j.result.message) || 'Готово', !!j.error); reload(); refresh(); } } catch (e) { }
    }, 3000);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  const srv = p.server || {};
  const required = (p.checks || []).filter(c => !c.optional);
  const ready = required.every(c => c.ok);
  const running = (job && !job.done) || !!p.busy;
  const take = async () => {
    if (!(await confirm(`Снять полный слепок «${nameNoFlag(device.name)}»? Rack Live скопирует по SSH все файлы сервера (система, программы, настройки, Docker с данными, базы, сайты, сертификаты) — на сервере занято ${snapSize(srv.used)}.`
      + (srv.docker && stopDocker ? ` На время копирования остановятся запущенные контейнеры (${srv.docker}) — их сервисы будут недоступны, потом они запустятся сами.` : '')
      + ' Копирование может занять от нескольких минут до часа — зависит от объёма и скорости канала.', { title: 'Слепок сервера', ok: 'Снять слепок' }))) return;
    start({ op: 'take', stopDocker });
  };
  const restore = async () => {
    const m = (p.all || []).find(x => x.id === pick); if (!m) return;
    const self = m.device === device.id;
    if (!(await confirm(`${self ? 'Вернуть этот сервер к слепку' : 'Перенести слепок «' + m.deviceName + '» на этот сервер'} от ${snapDate(m.t)}?\n\n`
      + `Все файлы «${nameNoFlag(device.name)}» будут ЗАМЕНЕНЫ файлами из слепка: программы, настройки, данные, пользователи и пароли станут как на ${self ? 'момент слепка' : 'старом сервере'}. `
      + 'Своими останутся только загрузчик, ядро, диски и сетевые настройки этого сервера — чтобы он поднялся у своего хостера. '
      + `Потом сервер перезагрузится. Вернуть то, что сейчас на нём, будет нельзя${self ? '' : ' — если там есть что-то нужное, сначала снимите с него слепок'}.`,
      { title: 'Восстановление из слепка', ok: self ? 'Вернуть к слепку' : 'Перенести сюда', danger: true }))) return;
    start({ op: 'restore', snapshot: m.id });
  };
  const del = async m => {
    if (!(await confirm(`Удалить слепок «${m.deviceName}» от ${snapDate(m.t)} (${snapSize(m.size)})? Восстановить из него будет уже нельзя.`, { title: 'Слепок сервера', ok: 'Удалить', danger: true }))) return;
    try { await call({ op: 'delete', snapshot: m.id }); toast('Слепок удалён'); reload(); } catch (e) { toast(e.message, true); }
  };
  const fits = (p.all || []).filter(m => m.compatible);
  const other = (p.all || []).filter(m => !m.compatible);
  return <>
    <Checks checks={p.checks || []} />
    <div className="card-title" style={{ marginTop: 4 }}>Слепки этого сервера</div>
    {!(p.mine || []).length ? <div className="dim3" style={{ fontSize: 13 }}>Пока нет. Слепок хранится на Rack Live (на вашем главном сервере), а не на самом VPS — его не потерять вместе с VPS.</div>
      : <div className="col" style={{ gap: 6 }}>{p.mine.map(m => <div key={m.id} className="copy-row">
        <Icon name="download" size={15} /><span className="grow">{snapDate(m.t)} · {snapSize(m.size)}<span className="dim3"> · {m.os}{m.stoppedContainers ? ` · контейнеры останавливались (${m.stoppedContainers})` : ''}</span></span>
        <Btn size="sm" kind="danger" icon="trash" disabled={running} onClick={() => del(m)}>Удалить</Btn></div>)}</div>}
    <div className="awg-form">
      {srv.docker ? <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={stopDocker} onChange={setStopDocker} />
        <div className="grow"><div>Остановить контейнеры на время копирования ({srv.docker})</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>Надёжнее для баз данных (Remnawave, сайты): они скопируются целыми. Сервисы будут недоступны, пока идёт копирование, потом запустятся сами.</div></div></div> : null}
      <Btn kind="primary" icon="download" busy={running && job && job.op === 'take'} disabled={!ready || running} onClick={take} style={{ padding: 12 }}>
        {running && job && job.op === 'take' ? 'Снимаю слепок…' : 'Снять слепок'}</Btn>
    </div>
    <div className="card-title" style={{ marginTop: 10 }}>Восстановить на этот сервер</div>
    {!(p.all || []).length ? <div className="dim3" style={{ fontSize: 13 }}>Сначала снимите слепок со старого сервера, затем откройте здесь новый VPS (с той же системой) и выберите слепок.</div> : <>
      <div className="dim3" style={{ fontSize: 12.5, lineHeight: 1.5 }}>Новый VPS должен быть с той же системой той же версии ({srv.os || 'как у старого'}) и с местом на диске не меньше, чем было занято на старом.
        Вход на сервер после переноса — как на старом (Rack Live обновит его сам), IP — новый: домены нужно будет перенаправить.</div>
      <select className="input" value={pick} onChange={e => setPick(e.target.value)} disabled={running}>
        <option value="">— выберите слепок —</option>
        {fits.map(m => <option key={m.id} value={m.id}>{m.deviceName} · {snapDate(m.t)} · {snapSize(m.size)}{m.device === device.id ? ' (этот сервер)' : ''}</option>)}
        {other.length ? <optgroup label="Не подходят этому серверу">{other.map(m => <option key={m.id} value={m.id} disabled>{m.deviceName} · {snapDate(m.t)} — {m.why}</option>)}</optgroup> : null}
      </select>
      <Btn kind="danger" icon="refresh" busy={running && job && job.op === 'restore'} disabled={!pick || running || !ready} onClick={restore} style={{ padding: 12 }}>
        {running && job && job.op === 'restore' ? 'Восстанавливаю…' : 'Восстановить сюда'}</Btn></>}
    {job && !job.done ? <div className="job"><span className="spin-dot" /><div className="grow"><b>{job.stage}</b>
      <div className="dim3" style={{ fontSize: 12 }}>идёт {Math.round(Math.max(0, now / 1000 - job.t) / 60)} мин · окно можно закрыть, работа продолжится на сервере Rack Live</div></div></div>
      : p.busy && !job ? <div className="job"><span className="spin-dot" /><div className="grow"><b>С этим сервером уже идёт {p.busy}</b></div></div> : null}
    {job && job.done ? <PluginResult r={job.error ? { error: job.error, kept: true, log: [] } : { message: job.result && job.result.message, kept: true, up: true, log: [] }} /> : null}
  </>;
}

/* «Сборщик площадки»: a whole Rack Live in collector mode on this server / mini PC, installed over SSH (rackd/collector_install.py) */
const COLLECTOR_LEVELS = [['view', 'Только смотреть'], ['actions', 'Смотреть и нажимать кнопки устройств'], ['terminal', 'Смотреть, нажимать кнопки и открывать терминал']];
function CollectorInfo({ info, site, title }) {
  const level = (COLLECTOR_LEVELS.find(l => l[0] === info.level) || [])[1];
  return <div className="plugin-result">
    <div className="row" style={{ gap: 8, alignItems: 'flex-start', marginBottom: 8 }}><Icon name="check" size={18} /><b className="grow">{title}</b></div>
    <div className="col" style={{ gap: 6 }}>
      <div className="copy-row"><span className="dim">Панель там</span><a className="grow ellipsis" href={info.url} target="_blank" rel="noreferrer">{info.url}</a></div>
      {info.password ? <CopyRow k="Пароль администратора" v={info.password} /> : <div className="dim3" style={{ fontSize: 12.5 }}>Пароль администратора задан при прошлой установке — здесь он не показывается.</div>}
      {!info.siteName ? <div className="dim3" style={{ fontSize: 12.5 }}>Данные на эту панель не присылаются. Включить: на панели машины «Инструменты → Удалённые площадки и агенты → Эта установка — сборщик» (ключ площадки берётся здесь же, в «Удалённые площадки»).</div> : null}
      {info.siteName ? <div className="copy-row"><span className="dim">Площадка</span><span className="grow">{info.siteName}{site ? <> · {site.alive ? <span style={{ color: 'var(--green)' }}>на связи</span> : <span className="dim3">{site.last ? 'давно не отвечает' : 'ждём первого сообщения (до минуты)'}</span>}{site.devices ? ` · устройств: ${site.devices}` : ''}</> : null}</span></div> : null}
      {info.version ? <div className="copy-row"><span className="dim">Версия</span><span className="grow">{info.version}</span></div> : null}
      {level ? <div className="copy-row"><span className="dim">Управление отсюда</span><span className="grow">{level}</span></div> : null}
      {info.tz ? <div className="copy-row"><span className="dim">Часовой пояс</span><span className="grow">{info.tz}</span></div> : null}
      {info.ap ? <><div className="card-title" style={{ marginTop: 6 }}>Wi-Fi-точка для телефона</div>
        <div className="row wrap" style={{ gap: 14, alignItems: 'flex-start' }}>
          <div className="col grow" style={{ gap: 6, minWidth: 220 }}>
            <CopyRow k="Сеть" v={info.ap.ssid} mono={false} /><CopyRow k="Пароль Wi-Fi" v={info.ap.password} />
            <div className="copy-row"><span className="dim">Панель</span><span className="grow mono ellipsis">{info.ap.url}</span></div>
            <div className="dim3" style={{ fontSize: 12.5 }}>Подключите телефон к этой сети (или наведите камеру на QR) и откройте адрес панели в браузере — он постоянный и не зависит от сетей клиентов.</div></div>
          <div className="col" style={{ alignItems: 'center', gap: 4 }}><QrCode text={`WIFI:T:WPA;S:${wifiEsc(info.ap.ssid)};P:${wifiEsc(info.ap.password)};;`} size={130} /><span className="dim3" style={{ fontSize: 11.5 }}>QR: подключиться к сети</span></div></div></> : null}
      {(info.warnings || []).length ? <div className="cam-warn">{info.warnings.join('. ')}</div> : null}
      <div className="dim3" style={{ fontSize: 12.5 }}>Откройте панель по ссылке, войдите этим паролем — это обычный Rack Live: «Инструменты → Устройства → Сканировать сеть» найдёт всё в сети площадки, «Камеры» настроит камеры.
        {info.siteName ? 'Все найденные устройства сами появятся на этой панели в «Инструменты → Удалённые площадки и агенты».' : ''}</div>
    </div></div>;
}

function CollectorPlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm(); const { refresh } = useApp();
  const [name, setName] = useState(device.name || '');
  const [server, setServer] = useState(p.serverUrl || '');
  const [port, setPort] = useState(String(p.defaultPort || 9998));
  const [level, setLevel] = useState('view');
  const [insecure, setInsecure] = useState(false);
  const [report, setReport] = useState(!p.rcos);              // a plain collector exists to report here; ReckController OS works on its own unless asked
  const [dropSite, setDropSite] = useState(false);
  const [tz, setTz] = useState(() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Moscow'; } catch (e) { return 'Europe/Moscow'; } });
  const [ap, setAp] = useState(true); const [apSsid, setApSsid] = useState('ReckController'); const [apPw, setApPw] = useState('');
  const [job, setJob] = useState(null);
  const [now, setNow] = useState(Date.now());
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: p.id, ...body } });
  const start = async (op, extra) => {
    try { const r = await call({ op, ...extra }); setJob({ id: r.job, stage: 'Запуск…', done: false, t: Date.now() / 1000 }); }
    catch (e) { toast(e.message, true); }
  };
  useEffect(() => {
    if (!job || job.done) return;
    const t = setInterval(async () => { setNow(Date.now());
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : (j.result && j.result.message) || 'Готово', !!j.error); reload(); refresh(); } } catch (e) { }
    }, 3000);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  const required = (p.checks || []).filter(c => !c.optional);
  const ready = required.every(c => c.ok) && (!report || server.trim()) && name.trim() && /^\d+$/.test(port);
  const running = job && !job.done;
  const install = async () => {
    const local = report && /^https?:\/\/(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(server.trim());
    if (!(await confirm(`Поставить ${p.rcos ? 'ReckController OS' : 'Rack Live'} на «${nameNoFlag(device.name)}»? Rack Live по SSH сначала проверит связь, потом установит пакеты (python3, ssh, ping, curl), скачает себя с этой панели по домашней сети и создаст службу racklive на порту ${port}.`
      + (report ? ` Данные будут приходить сюда (${server.trim()}) как площадка «${name.trim()}».` : ' Данные сюда не присылаются — машина работает сама по себе (включить можно потом на её панели).')
      + (p.rcos ? ` Дополнительно: часовой пояс ${tz || 'без изменений'}, драйверы Wi-Fi и NetworkManager${ap ? `, Wi-Fi-точка «${apSsid}» с постоянным адресом` : ''}; включится режим разработчика на самой машине. Кабельная сеть и этот сеанс не затрагиваются.` : '')
      + ` Займёт ${p.rcos ? '3–8' : '1–4'} минут.`
      + (local ? ' Адрес для данных — из домашней сети: из других мест машина до него не достучится, для этого нужен домен.' : ''), { title: p.title, ok: 'Установить' }))) return;
    start('install', { name: name.trim(), server: report ? server.trim() : '', port: +port, level, insecure: report && insecure, ...(p.rcos ? { tz: tz.trim(), ap, ssid: apSsid.trim(), apPassword: apPw } : {}) });
  };
  const remove = async () => {
    if (!(await confirm(`Удалить ${p.rcos ? 'ReckController OS (вместе с Wi-Fi-точкой)' : 'сборщик'} с «${nameNoFlag(device.name)}»? Служба и программа будут удалены с сервера, данные останутся в /var/lib/racklive.${dropSite && p.info ? ` Площадка «${p.info.siteName}» и её устройства исчезнут с этой панели.` : ''}`,
      { title: p.title, ok: 'Удалить', danger: true }))) return;
    start('remove', { removeSite: dropSite });
  };
  const info = (job && job.done && job.result && job.result.info) || p.info;
  return <>
    <Checks checks={p.checks || []} />
    {info && p.installed ? <CollectorInfo info={info} site={p.site} title={p.rcos ? 'ReckController OS работает' : 'Сборщик работает'} />
      : p.installed ? <div className="plugin-result"><Icon name="check" size={16} /> Rack Live уже стоит на этом сервере{p.version ? ' (' + p.version + ')' : ''} — не через плагин, поэтому данных для входа здесь нет.</div> : null}
    {!p.installed ? <div className="awg-form">
      <Field label={p.rcos ? 'Название машины' : 'Название площадки'} hint={p.rcos ? 'Так она будет называться в своей панели (и здесь, если включить отправку данных).' : 'Так она будет называться на этой панели: например «Квартира Ивановых» или «Офис».'}>
        <input className="input" value={name} onChange={e => setName(e.target.value)} /></Field>
      <Field label="Порт панели на машине" hint="По этому порту откроется её собственная панель."><input className="input mono" style={{ maxWidth: 120 }} value={port} onChange={e => setPort(e.target.value.replace(/\D/g, ''))} /></Field>
      <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={report} onChange={setReport} />
        <div className="grow"><div>Присылать данные на эту панель</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>Rack Live скачается на машину с этой панели сам, по домашней сети — адрес вводить не нужно. Этот переключатель — чтобы машина и из других мест (у клиентов) присылала сюда, что видит; для этого нужен домен.
            {p.rcos ? ' Можно не включать: машина полностью работает сама, а отправку данных можно включить позже на её панели.' : ''}</div></div></div>
      {report ? <>
        <Field label="Адрес этой панели в интернете" hint={p.serverUrl ? 'Взят из «Настройки → Приложения».' : 'Домен вида https://racklive.example.com — создать его можно в «Настройки → Приложения».'}>
          <input className="input mono" value={server} placeholder="https://racklive.example.com" onChange={e => setServer(e.target.value)} /></Field>
        <Field label="Управление отсюда"><select className="input" value={level} onChange={e => setLevel(e.target.value)}>
          {COLLECTOR_LEVELS.map(l => <option key={l[0]} value={l[0]}>{l[1]}</option>)}</select></Field></> : null}
      {p.rcos ? <>
        <Field label="Часовой пояс машины" hint="Например Europe/Moscow, Asia/Tbilisi. Подставлен часовой пояс вашего браузера."><input className="input mono" value={tz} onChange={e => setTz(e.target.value)} /></Field>
        <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={ap} onChange={setAp} />
          <div className="grow"><div>Своя Wi-Fi-точка для телефона</div>
            <div className="dim3" style={{ fontSize: 12.5 }}>Машина раздаёт сеть с постоянным адресом (не пересекается с сетями клиентов): подключаетесь телефоном и открываете её панель. Нужен Wi-Fi-адаптер с режимом точки доступа.</div></div></div>
        {ap ? <div className="row wrap" style={{ gap: 8 }}>
          <Field label="Название сети"><input className="input" value={apSsid} onChange={e => setApSsid(e.target.value)} /></Field>
          <Field label="Пароль Wi-Fi" hint="Пусто — придумается сам и будет показан после установки."><input className="input mono" value={apPw} onChange={e => setApPw(e.target.value)} placeholder="придумается сам" /></Field></div> : null}</> : null}
      {report && /^https:/.test(server.trim()) ? <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={insecure} onChange={setInsecure} />
        <div className="grow"><div>Не проверять сертификат этой панели</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>Только для самоподписанного сертификата. С обычным доменом оставьте выключенным.</div></div></div> : null}
      <Btn kind="primary" icon="download" busy={running} disabled={!ready || running} onClick={install} style={{ padding: 12 }}>{running ? 'Устанавливаю…' : p.rcos ? 'Установить ReckController OS' : 'Установить сборщик'}</Btn>
      {!ready && !running ? <div className="dim3" style={{ fontSize: 12.5 }}>{report && !server.trim() ? 'Укажите адрес этой панели в интернете или выключите отправку данных.' : 'Кнопка станет активной, когда все пункты выше будут отмечены зелёным.'}</div> : null}
    </div> : null}
    {running ? <div className="job"><span className="spin-dot" /><div className="grow"><b>{job.stage}</b>
      <div className="dim3" style={{ fontSize: 12 }}>идёт {Math.max(0, Math.round(now / 1000 - job.t))} с · окно можно закрыть, установка продолжится</div></div></div> : null}
    {job && job.done ? (job.error ? <PluginResult r={{ error: job.error, kept: true, log: [] }} />
      : (job.result && (job.result.log || []).length ? <PluginResult r={{ message: `Журнал (${Math.round(job.dur / 60)} мин)`, log: job.result.log, kept: true, up: true }} /> : null)) : null}
    <div className="row wrap">
      {p.installed ? <Btn kind="danger" icon="trash" disabled={running} onClick={remove}>{p.rcos ? 'Удалить ReckController OS' : 'Удалить сборщик'}</Btn> : null}
      {p.installed && p.info ? <div className="row" style={{ gap: 8 }}><Switch on={dropSite} onChange={setDropSite} /><span className="dim" style={{ fontSize: 13 }}>вместе с площадкой на этой панели</span></div> : null}
    </div>
  </>;
}

/* AI agents on a server: Claude Code (+ Remote Control, autostart, «new chat»), Codex, Gemini CLI, OpenCode, Aider (rackd/agents.py) */
function AgentsPlugin({ p, device, reload }) {
  const toast = useToast(); const confirm = useConfirm();
  const cfg = p.config || {};
  const [sel, setSel] = useState(() => new Set(p.agents.some(a => a.installed) ? [] : ['claude']));
  const [rc, setRc] = useState(p.helper ? !!cfg.rc : true);
  const [auto, setAuto] = useState(p.helper ? !!cfg.auto : true);
  const [name, setName] = useState(cfg.name || device.name || 'server');
  const [model, setModel] = useState(cfg.model || '');
  const [auth, setAuth] = useState(cfg.auth === 'key' ? 'key' : 'sub');
  const [apiKey, setApiKey] = useState('');
  const [keys, setKeys] = useState({ codex: '', gemini: '' });
  const [chat, setChat] = useState('');
  const [job, setJob] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [term, setTerm] = useState(null);                   // '&run=agent-setup' | '&run=agent-attach&session=…'
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'agents', ...body } });
  const claudeOn = sel.has('claude') || p.agents.find(a => a.id === 'claude').installed;
  const useKey = auth === 'key' && !rc;
  const toggle = id => setSel(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const payload = () => ({ agents: [...sel], claude: { rc, auto, name, model, auth: useKey ? 'key' : 'sub', apiKey }, keys });
  const start = async op => {
    try { const r = await call(op === 'install' ? { op, ...payload() } : { op }); setJob({ id: r.job, stage: 'Запуск…', done: false, t: Date.now() / 1000 }); }
    catch (e) { toast(e.message, true); }
  };
  useEffect(() => {
    if (!job || job.done) return;
    const t = setInterval(async () => { setNow(Date.now());
      try { const j = await call({ op: 'job', job: job.id }); setJob(x => ({ ...x, ...j }));
        if (j.done) { toast(j.error ? 'Не получилось: ' + j.error : (j.result && j.result.message) || 'Готово', !!j.error); setApiKey(''); setKeys({ codex: '', gemini: '' }); setSel(new Set()); reload(); } } catch (e) { }
    }, 3000);
    return () => clearInterval(t);
  }, [job && job.id, job && job.done]);
  const quick = async (body, ok) => { try { const r = await call(body); toast(r.message || ok); reload(); } catch (e) { toast(e.message, true); } };
  const remove = async a => {
    if (!(await confirm(`Удалить ${a.title} с сервера?${a.id === 'claude' ? ' Вместе с ним уберу команду racklive-agent, автозапуск и сохранённые ключи; вход в аккаунт и история чатов Claude останутся в папке ~/.claude.' : ''}`,
      { title: a.title, ok: 'Удалить', danger: true }))) return;
    try { const r = await call({ op: 'remove', agent: a.id }); setJob({ id: r.job, stage: 'Удаление…', done: false, t: Date.now() / 1000 }); } catch (e) { toast(e.message, true); }
  };
  const running = job && !job.done;
  const loggedIn = /logged in|signed in|authenticated|email|account/i.test(p.claudeAuth || '') && !/not logged|not signed|no auth|not authenticated/i.test(p.claudeAuth || '');
  const needSetup = rc && claudeOn && !loggedIn;
  const noRoot = (p.checks || []).find(c => c.label.startsWith('Вход под root'));
  return <>
    <Checks checks={p.checks || []} />
    <div className="card-title" style={{ marginTop: 6 }}>Что установить</div>
    {p.agents.map(a => <div key={a.id} className="row" style={{ gap: 10, padding: '6px 0', alignItems: 'center' }}>
      <Switch on={a.installed || sel.has(a.id)} disabled={a.installed || running} onChange={() => toggle(a.id)} />
      <div className="grow" style={{ minWidth: 0 }}><b>{a.title}</b> <span className="dim3" style={{ fontSize: 12.5 }}>{a.by}{a.installed ? ` · установлен${a.version ? ' ' + a.version : ''}` : ''}</span></div>
      <a className="btn sm" href={a.home} target="_blank" rel="noreferrer" title="О проекте"><Icon name="link" size={14} /></a>
      {a.installed ? <Btn size="sm" kind="danger" icon="trash" disabled={running} onClick={() => remove(a)} /> : null}
    </div>)}
    {claudeOn ? <div className="awg-form" style={{ marginTop: 8 }}>
      <div className="card-title">Claude Code</div>
      <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={rc} onChange={setRc} />
        <div className="grow"><div>Remote Control — управлять с телефона и из браузера</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>Сессия появится в приложении Claude и на claude.ai/code. Работает только при входе по подписке Pro / Max / Team — ключ API для этого не подходит.</div></div></div>
      <div className="row" style={{ alignItems: 'flex-start' }}><Switch on={auto} onChange={setAuto} />
        <div className="grow"><div>Автозапуск после перезагрузки сервера</div>
          <div className="dim3" style={{ fontSize: 12.5 }}>{noRoot && !noRoot.ok ? 'Через cron @reboot.' : 'Службой systemd.'} Новые чаты тоже запоминаются и поднимаются сами.</div></div></div>
      <Field label="Название сессии" hint="Так она будет называться в приложении Claude"><input className="input" value={name} onChange={e => setName(e.target.value)} /></Field>
      <Field label="Модель"><select className="input" value={model} onChange={e => setModel(e.target.value)}>{p.models.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
      <Field label="Как входить" hint={rc ? 'С Remote Control — только подписка (вход один раз кнопкой ниже).' : undefined}>
        <select className="input" value={useKey ? 'key' : 'sub'} disabled={rc} onChange={e => setAuth(e.target.value)}>
          <option value="sub">Подписка claude.ai (вход один раз)</option><option value="key">Ключ API (платишь за токены)</option></select></Field>
      {useKey ? <Field label="Ключ API Anthropic" hint={(cfg.keys || []).includes('ANTHROPIC_API_KEY') ? 'Ключ уже сохранён на сервере. Оставьте пустым, чтобы не менять.' : 'Сохраняется только на сервере в ~/.racklive-agents/env (доступ 600), Rack Live его не хранит.'}>
        <input className="input" type="password" value={apiKey} autoComplete="off" placeholder="sk-ant-…" onChange={e => setApiKey(e.target.value)} /></Field> : null}
    </div> : null}
    {['codex', 'gemini'].filter(id => sel.has(id) || p.agents.find(a => a.id === id).installed).map(id => <Field key={id} label={`Ключ ${id === 'codex' ? 'OpenAI (Codex)' : 'Gemini'} — по желанию`}
      hint={(cfg.keys || []).includes(id === 'codex' ? 'OPENAI_API_KEY' : 'GEMINI_API_KEY') ? 'Ключ уже сохранён на сервере.' : 'Можно войти и внутри программы.'}>
      <input className="input" type="password" value={keys[id]} autoComplete="off" onChange={e => setKeys({ ...keys, [id]: e.target.value })} /></Field>)}
    <div className="row wrap" style={{ marginTop: 8 }}>
      <Btn kind="primary" icon="download" busy={running} disabled={running || (!sel.size && !claudeOn)} onClick={async () => {
        if (sel.size && !(await confirm(`Установить на «${nameNoFlag(device.name)}»: ${[...sel].map(id => p.agents.find(a => a.id === id).title).join(', ')}? Rack Live по SSH поставит программы${claudeOn ? ', настроит автозапуск и команду racklive-agent' : ''}. Займёт несколько минут.`, { title: 'ИИ-агенты', ok: 'Установить' }))) return;
        start('install'); }}>{running ? 'Работаю…' : sel.size ? 'Установить' : 'Сохранить настройки'}</Btn>
      {needSetup ? <Btn icon="terminal" disabled={running} onClick={() => setTerm('&run=agent-setup')}>Войти и запустить</Btn> : null}
      {needSetup && sshTarget(device) ? <Btn disabled={running} onClick={() => { copyText('racklive-agent setup'); toast('Команда «racklive-agent setup» скопирована — вставьте её в Termius после входа'); openInTermius(sshTarget(device), () => { }); }}>Войти через Termius</Btn> : null}
      {p.helper && claudeOn ? <Btn icon="refresh" disabled={running} onClick={() => quick({ op: 'restart' }, 'Перезапущено')}>Перезапустить сессии</Btn> : null}
    </div>
    {needSetup ? <div className="err-note" style={{ marginTop: 8 }}><b>Нужен один вход в аккаунт Claude.</b> Нажмите «Войти и запустить»: откроется терминал сервера, он покажет ссылку — откройте её на телефоне, войдите и вставьте код. Потом пройдите первые вопросы Claude Code (Enter), ответьте «да» на доверие к папке и Remote Control и наберите <code>/exit</code> — чат продолжится в фоне и после перезагрузки.
      Код из браузера вставляется кнопкой «Вставить» в терминале. Или в Termius («Войти через Termius» — команда <code>racklive-agent setup</code> уже будет скопирована). Это нужно один раз; дальше сессия сама поднимается после перезагрузки.</div> : null}
    {running ? <div className="job"><span className="spin-dot" /><div className="grow"><b>{job.stage}</b>
      <div className="dim3" style={{ fontSize: 12 }}>идёт {Math.max(0, Math.round(now / 1000 - job.t))} с · окно можно закрыть, работа продолжится</div></div></div> : null}
    {job && job.done ? (job.error ? <PluginResult r={{ error: job.error, kept: true, log: [] }} /> : <PluginResult r={{ ...job.result, kept: true, up: true }} />) : null}
    {p.helper ? <>
      <div className="card-title" style={{ marginTop: 12 }}>Чаты</div>
      {(p.sessions || []).length ? p.sessions.map(s => <div key={s.name} className="row" style={{ gap: 8, padding: '4px 0' }}>
        <div className="grow ellipsis"><b>{s.name.replace(/^rl-c-/, '').replace(/^rl-main$/, 'основная сессия')}</b> <span className="dim3" style={{ fontSize: 12 }}>{s.name}</span></div>
        <Btn size="sm" icon="terminal" onClick={() => setTerm('&run=agent-attach&session=' + encodeURIComponent(s.name))}>Открыть</Btn>
        <Btn size="sm" kind="danger" icon="x" onClick={() => quick({ op: 'stop', session: s.name }, 'Остановлено')} /></div>) : <div className="dim3" style={{ fontSize: 13 }}>Сейчас ни одна сессия не запущена.</div>}
      <div className="row" style={{ gap: 8, marginTop: 6 }}><input className="input grow" value={chat} placeholder="Название нового чата" onChange={e => setChat(e.target.value)} />
        <Btn icon="plus" onClick={async () => { await quick({ op: 'new_chat', name: chat.trim() || undefined }, 'Чат запущен'); setChat(''); }}>Новый чат</Btn></div>
      <div className="dim3" style={{ fontSize: 12.5, marginTop: 4 }}>Новый чат наследует модель и Remote Control{auto ? ' и автозапуск' : ''}. С Remote Control он сразу виден в приложении Claude; «Открыть» показывает его здесь, в терминале.</div>
    </> : null}
    {term ? <Modal title="Терминал сервера" wide onClose={() => { setTerm(null); reload(); }} icon={<Icon name="terminal" size={20} color="var(--accent)" />}>
      <TerminalView extra={`&device=${encodeURIComponent(device.id)}${term}`} ssh={sshTarget(device)} sshCmd={term === '&run=agent-setup' ? 'racklive-agent setup' : term.startsWith('&run=agent-attach') ? 'racklive-agent attach ' + decodeURIComponent(term.split('session=')[1] || '') : ''}
        onClose={() => { setTerm(null); reload(); }} /></Modal> : null}
  </>;
}

function PluginResult({ r, openPlugin }) {
  const [showLog, setShowLog] = useState(!!r.error);
  return <div className={'plugin-result' + (r.error ? ' bad' : r.up === false ? ' warn' : '')}>
    <div className="row" style={{ alignItems: 'flex-start', gap: 8 }}><Icon name={r.error ? 'x' : r.up === false ? 'alert' : 'check'} size={18} />
      <div className="grow">{r.error ? <><b>Не получилось.</b> {r.error}{r.kept ? '' : '. Всё созданное убрано, роутер в прежнем состоянии.'}</> : r.message}</div></div>
    {!r.error && !r.routing ? <div style={{ marginTop: 8, fontSize: 13 }}>Хотите направлять сайты через этот туннель удобно? <button type="button" className="linkbtn" onClick={() => openPlugin('hydraroute')}>HydraRoute Neo</button></div> : null}
    {(r.log || []).length ? <><button type="button" className="linkbtn" onClick={() => setShowLog(!showLog)}>{showLog ? 'Скрыть' : 'Показать'} журнал ({r.log.length})</button>
      {showLog ? <div className="plugin-log mono">{r.log.map((l, i) => <div key={i} className={l.ok ? '' : 'bad'}>{l.ok ? '✓' : '✗'} {l.cmd}{l.msg ? <span className="dim3"> — {l.msg}</span> : null}</div>)}</div> : null}</> : null}
  </div>;
}

function DomainsEditor({ t, call, onClose, onDone }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const save = async () => {
    try { const r = await call({ op: 'domains', iface: t.iface, name: t.name, domains: text }); toast(r.message); onDone(); } catch (e) { toast(e.message, true); }
  };
  return <Modal title={`Сайты через «${t.name}»`} onClose={onClose} footer={<><Btn onClick={onClose}>Отмена</Btn><Btn kind="primary" onClick={save}>Сохранить</Btn></>}>
    <div className="dim" style={{ fontSize: 13.5 }}>Новый список заменит текущий ({t.domains} сайтов). Пустой список — выключить маршрутизацию через этот туннель.</div>
    <textarea className="input mono" rows={10} value={text} onChange={e => setText(e.target.value)} placeholder={'youtube.com\ngooglevideo.com'} style={{ fontSize: 12 }} />
  </Modal>;
}

function MacDesktopPlugin({ p, device, reload }) {
  const { data } = useApp(); const toast = useToast(), confirm = useConfirm();
  const [password, setPassword] = useState(''), [busy, setBusy] = useState(false), [link, setLink] = useState('');
  const call = body => api(`/api/devices/${device.id}/plugins`, { method: 'POST', body: { plugin: 'desktop', ...body } });
  const setup = async () => {
    setBusy(true); try { const r = await call({ op: 'setup', password }); setPassword(''); toast(r.message); reload(); }
    catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!await confirm('Удалить подключение Mac из Rack Live? Общий экран на Mac останется включённым.', { danger: true, ok: 'Удалить' })) return;
    setBusy(true); try { const r = await call({ op: 'remove' }); toast(r.message); reload(); } catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  const app = async () => {
    setBusy(true); try { const label = (data.labels || {})['d:' + device.id] || device.name || 'Mac'; const icons = await desktopAppIcons(device, data, label);
      const r = await api('/api/desktop/app', { method: 'POST', body: { device: device.id, name: nameNoFlag(label), icons } }); setLink(new URL(r.installUrl, location.origin).href);
    } catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  return <div className="col" style={{ gap: 12 }}>
    <div className="device-setup-note"><b>Подготовь Mac</b><ol className="steps"><li>На Mac открой «Системные настройки → Основные → Общий доступ» и включи «Общий экран».</li><li>В настройках общего экрана включи доступ для VNC с отдельным паролем до 8 символов.</li><li>Введи этот пароль ниже. Подключение Rack Live к Mac идёт через SSH.</li></ol><small>Встроенный VNC macOS может быть доступен другим устройствам в локальной сети. Не открывай его порт в интернет и используй отдельный пароль.</small></div>
    {p.warning ? <div className="err-note">{p.warning}</div> : null}
    <Field label="Пароль VNC на Mac" hint="1–8 латинских символов, цифр или знаков ASCII. Пароль SSH не меняется."><input className="input" type="password" autoComplete="new-password" maxLength={8} value={password} onChange={e => setPassword(e.target.value)} /></Field>
    <div className="row wrap" style={{ gap: 8 }}><Btn kind="primary" disabled={busy || !password} onClick={setup}>{p.installed ? 'Обновить пароль' : 'Подключить'}</Btn>
      {p.ready ? <a className="btn primary" href={'/desktop.html?device=' + encodeURIComponent(device.id) + '&engine=vnc'} target={navigator.standalone || window.matchMedia('(display-mode: standalone)').matches ? '_self' : '_blank'} rel="noopener">Открыть рабочий стол</a> : null}
      {p.installed ? <Btn kind="danger" disabled={busy} onClick={remove}>Удалить подключение</Btn> : null}<Btn disabled={busy} onClick={reload}>Обновить состояние</Btn><Btn disabled={busy || !p.ready} onClick={app}>Установить отдельно</Btn></div>
    {link ? <div className="device-setup-note"><b>Открой ссылку в Safari и добавь на экран «Домой»</b><DesktopSnippet text={link} /></div> : null}
    <small className="dim3">noVNC · встроенный общий экран macOS · SSH. Звук и передача файлов не поддерживаются.</small>
  </div>;
}
