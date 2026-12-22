"""Installation of the fast-desktop agent on a computer: the agent's own code from THIS Rack Live, plus two third-party runtimes that are
downloaded straight from their publishers and checked against SHA-256 values pinned here (a changed file is refused, never run).

Windows:  install.ps1 → %LOCALAPPDATA%\\RackLiveAgent  (Python runtime + ffmpeg.exe + the agent), bound with a one-time code, started at sign-in.
macOS:    install.sh  → ~/Library/Application Support/RackLiveAgent, LaunchAgent; ffmpeg is taken from the system (Homebrew) — see MAC_FFMPEG.
No administrator rights are needed on either system. Nothing is installed system-wide, uninstall = `rl_agent.py uninstall` + delete the folder."""
import io
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_DIR = os.environ.get('RL_AGENT_DIR', os.path.join(ROOT, 'agent'))

PBS = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261201/'
VENDOR = {
    'python-windows': {'url': PBS + 'cpython-3.12.16%2B20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz',
                       'sha256': '952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97'},
    'python-macos-arm64': {'url': PBS + 'cpython-3.12.16%2B20261201-aarch64-apple-darwin-install_only_stripped.tar.gz',
                           'sha256': '36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65'},
    'python-macos-x64': {'url': PBS + 'cpython-3.12.16%2B20261201-x86_64-apple-darwin-install_only_stripped.tar.gz',
                         'sha256': '67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607'},
    # gyan.dev «essentials» 9.1 (GPL build: libx264, NVENC, AMF, QSV, ddagrab), published as a GitHub release asset
    'ffmpeg-windows': {'url': 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip',
                       'sha256': 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'},
}
MAC_FFMPEG = 'brew install ffmpeg'          # no pinned static arm64 build has been chosen and checked yet


def private_host(host):
    import ipaddress
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host.endswith('.local') or host == 'localhost'
    return ip.is_private or ip.is_loopback or ip.is_link_local


def commands(base, code, insecure=False, service=False):
    url = f'{base}/api/rdagent'
    flag = ' (незащищённая домашняя сеть)' if insecure else ''
    return {
        'windows': ("powershell -NoProfile -ExecutionPolicy Bypass -Command \"[Net.ServicePointManager]::SecurityProtocol='Tls12'; "
                    f"irm '{url}/install.ps1?code={code}' | iex\""),
        'macos': f"curl -fsSL '{url}/install.sh?code={code}' | bash",
        'note': 'Код действует 15 минут и срабатывает один раз.' + flag + (' Служебный режим: PowerShell нужно запустить от имени администратора.' if service else ''),
    }


_PACKAGE = {}


def package_zip(version):
    """the agent's code (+ the framing module it shares with the server) as one zip; cached per version"""
    if version in _PACKAGE:
        return _PACKAGE[version]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(AGENT_DIR):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for name in sorted(files):
                if name.endswith(('.pyc', '.md')) and name != 'README.md':
                    continue
                full = os.path.join(base, name)
                z.write(full, os.path.relpath(full, AGENT_DIR).replace(os.sep, '/'))
        z.write(os.path.join(ROOT, 'rackd', 'wsutil.py'), 'rlagent/wsutil.py')
        z.writestr('rlagent/_version.py', f"VERSION = {version!r}\n")
    _PACKAGE.clear()
    _PACKAGE[version] = buf.getvalue()
    return _PACKAGE[version]


def _q(s):
    return "'" + str(s).replace("'", "''") + "'"


def windows_bundle(base, code):
    """The executable is unchanged. Only the single-use invitation varies."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(ROOT, 'web', 'RackLiveAgent.exe'), 'RackLiveAgent.exe')
        z.writestr('racklive-invite.json', json.dumps({'url': base + '/api/rdagent/join?code=' + code}))
    return buf.getvalue()


def install_ps1(base, code, platform='windows', insecure=False, version='dev', service=False):
    if platform != 'windows':
        return "Write-Host 'Эта команда для Windows. Для Mac используй команду для macOS из Rack Live.'; exit 1\n"
    if service:
        return install_service_ps1(base, code, insecure)
    py, ff = VENDOR['python-windows'], VENDOR['ffmpeg-windows']
    lan = ' --allow-insecure-lan' if insecure else ''
    return f'''# Rack Live — установка агента быстрого рабочего стола (Windows). Права администратора не нужны.
param([string]$ConfirmedServer = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$base = {_q(base)}
$code = {_q(code)}
$dir = Join-Path $env:LOCALAPPDATA 'RackLiveAgent'
function Get-Verified($url, $sha, $file) {{
  Write-Host ("Скачиваю " + [IO.Path]::GetFileName($file) + " …")
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
  $actual = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
  if ($actual -ne $sha) {{ Remove-Item $file -Force; throw "Контрольная сумма не совпала для $url — файл отклонён." }}
}}
if ($ConfirmedServer -and $ConfirmedServer -ne $base) {{ throw 'Адрес сервера изменился.' }}
if (-not $ConfirmedServer) {{
Add-Type -AssemblyName System.Windows.Forms
$answer = [System.Windows.Forms.MessageBox]::Show("Install Rack Live from $base and start at sign-in? Its operator can see and control your desktop. This replaces any previous pairing.", "Rack Live", "YesNo", "Warning", "Button2")
if ($answer -ne 'Yes') {{ throw 'Установка отменена.' }}
}}
Write-Output 'RL_STEP:download'
New-Item -ItemType Directory -Force $dir | Out-Null
$tmp = Join-Path $env:TEMP ('rlagent-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $tmp | Out-Null
try {{
  # 1. the agent itself, from this Rack Live (the one-time code opens the download)
  Invoke-WebRequest -UseBasicParsing -Uri "$base/api/rdagent/pkg.zip?code=$code" -OutFile "$tmp\\agent.zip"
  Expand-Archive "$tmp\\agent.zip" "$tmp\\app" -Force
Write-Output 'RL_STEP:runtime'
  # 2. Python runtime (python-build-standalone), pinned
  if (-not (Test-Path "$dir\\python\\python.exe")) {{
    Get-Verified {_q(py['url'])} {_q(py['sha256'])} "$tmp\\python.tar.gz"
    tar -xzf "$tmp\\python.tar.gz" -C $dir
    if (-not (Test-Path "$dir\\python\\python.exe")) {{ throw 'Python не распакован' }}
  }}
Write-Output 'RL_STEP:ffmpeg'
  # 3. ffmpeg (capture and H.264 encoder), pinned
  if (-not (Test-Path "$dir\\ffmpeg.exe")) {{
    Get-Verified {_q(ff['url'])} {_q(ff['sha256'])} "$tmp\\ffmpeg.zip"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead("$tmp\\ffmpeg.zip")
    try {{ foreach ($e in $z.Entries) {{ if ($e.Name -eq 'ffmpeg.exe') {{ [IO.Compression.ZipFileExtensions]::ExtractToFile($e, "$dir\\ffmpeg.exe", $true) }} }} }} finally {{ $z.Dispose() }}
    if (-not (Test-Path "$dir\\ffmpeg.exe")) {{ throw 'ffmpeg.exe не найден в архиве' }}
  }}
  $py = "$dir\\python\\python.exe"
Write-Output 'RL_STEP:enroll'
  & $py -I "$tmp\\app\\rl_agent.py" enroll --server $base --code $code{lan}
  if ($LASTEXITCODE -ne 0) {{ throw 'Привязка не удалась. Проверьте приглашение.' }}
Write-Output 'RL_STEP:autostart'
Get-ScheduledTask -TaskName RackLiveAgent -ErrorAction SilentlyContinue | Stop-ScheduledTask -ErrorAction SilentlyContinue
Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -like "$dir\\*" }} | Stop-Process -Force -ErrorAction SilentlyContinue
  if (Test-Path "$dir\\app") {{ Move-Item "$dir\\app" "$tmp\\previous" }}
  Move-Item "$tmp\\app" "$dir\\app"
}} finally {{ Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }}
& $py -I "$dir\\app\\rl_agent.py" install
if ($LASTEXITCODE -ne 0) {{ throw 'Автозапуск не настроен.' }}
Write-Host ''
Write-Output 'RL_STEP:done'
Write-Host 'Готово. Компьютер появится в Rack Live как «в сети» через несколько секунд.'
Write-Host 'Проверка:  & "$dir\\python\\python.exe" -I "$dir\\app\\rl_agent.py" doctor'
'''


def install_sh(base, code, platform='macos', insecure=False, version='dev', service=False):
    if platform != 'macos':
        return "echo 'Эта команда для Mac. Для Windows используй команду для Windows из Rack Live.'; exit 1\n"
    lan = ' --allow-insecure-lan' if insecure else ''
    arm, x64 = VENDOR['python-macos-arm64'], VENDOR['python-macos-x64']
    return f'''#!/bin/bash
# Rack Live — установка агента быстрого рабочего стола (macOS). Права администратора не нужны.
set -euo pipefail
[ "$(uname -s)" = Darwin ] || {{ echo 'Это скрипт для macOS'; exit 1; }}
BASE={_sh(base)}
CODE={_sh(code)}
DIR="$HOME/Library/Application Support/RackLiveAgent"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DIR"
echo 'Rack Live: установка агента быстрого рабочего стола'
curl -fsSL "$BASE/api/rdagent/pkg.zip?code=$CODE" -o "$TMP/agent.zip"
unzip -q "$TMP/agent.zip" -d "$TMP/app"
if [ "$(uname -m)" = arm64 ]; then PY_URL={_sh(arm['url'])}; PY_SHA={_sh(arm['sha256'])}; else PY_URL={_sh(x64['url'])}; PY_SHA={_sh(x64['sha256'])}; fi
if [ ! -x "$DIR/python/bin/python3" ]; then
  echo 'Скачиваю Python …'
  curl -fsSL "$PY_URL" -o "$TMP/python.tar.gz"
  [ "$(shasum -a 256 "$TMP/python.tar.gz" | cut -d' ' -f1)" = "$PY_SHA" ] || {{ echo 'Контрольная сумма Python не совпала — файл отклонён.'; exit 1; }}
  tar -xzf "$TMP/python.tar.gz" -C "$DIR"
fi
PY="$DIR/python/bin/python3"
if [ ! -x "$DIR/ffmpeg" ] && [ ! -x /opt/homebrew/bin/ffmpeg ] && [ ! -x /usr/local/bin/ffmpeg ]; then
  if [ "$(uname -m)" = arm64 ]; then
    URL=https://files.pythonhosted.org/packages/40/5c/f3d8a657d362cc93b81aab8feda487317da5b5d31c0e1fdfd5e986e55d17/imageio_ffmpeg-0.6.0-py3-none-macosx_11_0_arm64.whl
    SHA=b1ae3173414b5fc5f538a726c4e48ea97edc0d2cdc11f103afee655c463fa742
  else
    URL=https://files.pythonhosted.org/packages/da/58/87ef68ac83f4c7690961bce288fd8e382bc5f1513860fc7f90a9c1c1c6bf/imageio_ffmpeg-0.6.0-py3-none-macosx_10_9_intel.macosx_10_9_x86_64.whl
    SHA=9d2baaf867088508d4a3458e61eeb30e945c4ad8016025545f66c4b5aaef0a61
  fi
  curl -fsSL "$URL" -o "$TMP/ff.zip"
  [ "$(shasum -a 256 "$TMP/ff.zip" | cut -d' ' -f1)" = "$SHA" ] || exit 1
  unzip -p "$TMP/ff.zip" 'imageio_ffmpeg/binaries/ffmpeg-*' > "$TMP/ffmpeg"
  install -m 700 "$TMP/ffmpeg" "$DIR/ffmpeg"
fi
"$PY" -I "$TMP/app/rl_agent.py" enroll --server "$BASE" --code "$CODE"{lan}
launchctl bootout "gui/$(id -u)/ru.racklive.agent" >/dev/null 2>&1 || true
if [ -d "$DIR/app" ]; then mv "$DIR/app" "$TMP/previous"; fi
mv "$TMP/app" "$DIR/app"
"$PY" -I "$DIR/app/rl_agent.py" install
touch "$DIR/setup-request"
echo 'Откройте настройки конфиденциальности и разрешите агенту запись экрана и универсальный доступ.'
'''


def _sh(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def install_service_ps1(base, code, insecure=False):
    """SERVICE mode: the agent runs as SYSTEM inside the console session, so the sign-in / lock screen and UAC prompts can be seen and driven from the phone.
    Needs administrator rights; replaces the ordinary (per-user) agent of the same computer."""
    py, ff = VENDOR['python-windows'], VENDOR['ffmpeg-windows']
    lan = ' --allow-insecure-lan' if insecure else ''
    return f'''# Rack Live — СЛУЖЕБНЫЙ режим агента (Windows): экран входа, блокировки и запросы UAC. Нужны права администратора.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {{ throw 'Служебный режим ставится от имени администратора: закрой это окно, запусти PowerShell через «Запуск от имени администратора» и повтори команду.' }}
$base = {_q(base)}
$code = {_q(code)}
$dir = Join-Path $env:ProgramData 'RackLiveAgent'
function Get-Verified($url, $sha, $file) {{
  Write-Host ("Скачиваю " + [IO.Path]::GetFileName($file) + " …")
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
  $actual = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
  if ($actual -ne $sha) {{ Remove-Item $file -Force; throw "Контрольная сумма не совпала для $url — файл отклонён." }}
}}
Write-Host 'Rack Live: установка СЛУЖЕБНОГО режима агента'
Write-Host 'Агент будет работать с системными правами: он увидит экран входа и сможет нажимать кнопки в запросах UAC. Удаление: python.exe rl_agent.py uninstall-service.'
New-Item -ItemType Directory -Force $dir | Out-Null
icacls $dir /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null          # the secret never lies where an ordinary user could read it
Get-ScheduledTask -TaskName RackLiveAgentService -ErrorAction SilentlyContinue | Stop-ScheduledTask -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -like "*$dir*rl_agent.py*" }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}
Start-Sleep 1
$tmp = Join-Path $env:TEMP ('rlagent-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $tmp | Out-Null
try {{
  Invoke-WebRequest -UseBasicParsing -Uri "$base/api/rdagent/pkg.zip?code=$code" -OutFile "$tmp\\agent.zip"
  if (Test-Path "$dir\\app") {{ Remove-Item "$dir\\app" -Recurse -Force }}
  Expand-Archive "$tmp\\agent.zip" "$dir\\app" -Force
  if (-not (Test-Path "$dir\\python\\python.exe")) {{
    Get-Verified {_q(py['url'])} {_q(py['sha256'])} "$tmp\\python.tar.gz"
    tar -xzf "$tmp\\python.tar.gz" -C $dir
    if (-not (Test-Path "$dir\\python\\python.exe")) {{ throw 'Python не распакован' }}
  }}
  if (-not (Test-Path "$dir\\ffmpeg.exe")) {{
    Get-Verified {_q(ff['url'])} {_q(ff['sha256'])} "$tmp\\ffmpeg.zip"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead("$tmp\\ffmpeg.zip")
    try {{ foreach ($e in $z.Entries) {{ if ($e.Name -eq 'ffmpeg.exe') {{ [IO.Compression.ZipFileExtensions]::ExtractToFile($e, "$dir\\ffmpeg.exe", $true) }} }} }} finally {{ $z.Dispose() }}
    if (-not (Test-Path "$dir\\ffmpeg.exe")) {{ throw 'ffmpeg.exe не найден в архиве' }}
  }}
}} finally {{ Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }}
$py = "$dir\\python\\python.exe"
$env:RL_AGENT_HOME = $dir
& $py -I "$dir\\app\\rl_agent.py" enroll --server $base --code $code{lan}
if ($LASTEXITCODE -ne 0) {{ throw 'Привязка не удалась (код мог истечь — создай новый в Rack Live).' }}
# the ordinary per-user agent of this computer is replaced (Rack Live already dropped its binding): no second agent
Get-ScheduledTask -TaskName RackLiveAgent -ErrorAction SilentlyContinue | ForEach-Object {{ Stop-ScheduledTask -TaskName RackLiveAgent -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName RackLiveAgent -Confirm:$false }}
Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -like '*\\RackLiveAgent\\*rl_agent.py*' -and $_.CommandLine -notlike "*$dir*" }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}
$a = New-ScheduledTaskAction -Execute $py -Argument "-I `"$dir\\app\\rl_agent.py`" service" -WorkingDirectory $dir
$t = New-ScheduledTaskTrigger -AtStartup
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName RackLiveAgentService -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
Start-ScheduledTask -TaskName RackLiveAgentService
Write-Host ''
Write-Host 'Готово. Служебный режим запущен: компьютер появится в Rack Live «в сети» через несколько секунд и будет доступен на экране входа.'
Write-Host 'Проверка:  Get-ScheduledTask RackLiveAgentService ;  Get-Content "$dir\\agent.log" -Tail 5'
'''


def join_page(base, code, until, name='', insecure=False, platform=None):
    """what the invited person opens: plain words about what will be installed, and the command to paste (Windows and macOS); works only while the code lives"""
    import html
    import time
    cmds = commands(base, code, insecure)
    e = html.escape
    when = time.strftime('%d.%m.%Y %H:%M', time.localtime(until))
    chosen = {'windows': 'win', 'macos': 'mac'}.get(platform, '')
    who = e(name) if name else 'владелец Rack Live'
    win_un = '& "$env:LOCALAPPDATA\\RackLiveAgent\\python\\python.exe" -I "$env:LOCALAPPDATA\\RackLiveAgent\\app\\rl_agent.py" uninstall'
    mac_un = '"$HOME/Library/Application Support/RackLiveAgent/python/bin/python3" -I "$HOME/Library/Application Support/RackLiveAgent/app/rl_agent.py" uninstall'
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Подключение компьютера к Rack Live</title>
<style>:root{{color-scheme:light dark;--bg:#f4f5f8;--card:#fff;--text:#1a1c22;--dim:#5d6270;--accent:#147aff;--line:#d9dce4;--code:#0f1115;--codefg:#e8ecf5}}
@media(prefers-color-scheme:dark){{:root{{--bg:#101216;--card:#1b1e25;--text:#eef0f5;--dim:#a4a9b6;--line:#2c313c}}}}
body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}main{{max-width:680px;margin:0 auto;padding:20px 16px 48px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;margin:14px 0}}h1{{font-size:22px;margin:8px 0 4px}}h2{{font-size:17px;margin:0 0 8px}}
.dim{{color:var(--dim);font-size:14px}}pre{{background:var(--code);color:var(--codefg);padding:12px;border-radius:10px;overflow:auto;white-space:pre-wrap;word-break:break-all;font:13px/1.4 ui-monospace,Menlo,Consolas,monospace}}
button{{font:inherit;border:0;border-radius:12px;padding:11px 16px;background:var(--accent);color:#fff;font-weight:600;cursor:pointer}}button.alt{{background:transparent;color:var(--accent);border:1px solid var(--accent)}}
.tabs{{display:flex;gap:8px;margin-bottom:10px}}.tabs button{{flex:1}}ol{{padding-left:20px}}li{{margin:4px 0}}.warn{{border-left:4px solid #e0a100}}</style></head><body><main>
<h1>Подключить компьютер к Rack Live</h1>
<p class="dim">Приглашение от: {who}. Действует до {e(when)} и срабатывает один раз.</p>
<div class="card warn"><h2>Что это даст</h2>
<p>Установщик добавит небольшую программу-агент. Пока она работает, <b>оператор Rack Live сможет видеть экран этого компьютера и управлять мышью и клавиатурой</b> по защищённому соединению (HTTPS). Открывать порты и менять настройки роутера не нужно.
Агент ставится только для твоего пользователя, права администратора не нужны. Если не уверен — не запускай установку.</p></div>
<div class="tabs"><button id="t-win" type="button">Windows</button><button id="t-mac" type="button" class="alt">macOS</button></div>
<div id="win" class="card"><h2>Windows</h2><a download="RackLive-Windows.zip" href="/api/rdagent/windows.zip?code={e(code)}">Скачать для Windows (.zip)</a><ol><li>В Проводнике нажми «Извлечь всё» и открой полученную папку.</li><li>Запусти <b>RackLiveAgent.exe</b> рядом с файлом приглашения. Ссылка уже внутри.</li><li>Проверь сервер, подтверди доступ и нажми «Подключить».</li></ol><p>Архив содержит личное одноразовое приглашение. Не пересылай его другим людям. После установки удали архив и распакованную папку.</p><details><summary>Вариант для PowerShell</summary><a download="RackLive.ps1" href="/api/rdagent/install.ps1?code={e(code)}">Скачать установщик Windows (.ps1)</a><p>Запусти через PowerShell от своего имени. Не отключай системные ограничения запуска.</p></details><details><summary>Установка через консоль</summary><ol><li>Нажми «Пуск», набери <b>PowerShell</b> и нажми Enter.</li><li>Скопируй команду и вставь её в окно (правая кнопка мыши).</li><li>Нажми Enter и подожди 1–2 минуты. Окно можно закрыть, когда напишет «Готово».</li></ol>
<pre id="c-win">{e(cmds['windows'])}</pre><button type="button" data-copy="c-win">Копировать команду</button></details>
<p class="dim">Удалить агента потом: <code>{e(win_un)}</code></p></div>
<div id="mac" class="card" hidden><h2>macOS</h2><a download href="/RackLiveAgent.zip">Скачать Rack Live Agent для Mac</a><p>Распакуй архив, открой приложение и вставь ссылку приглашения.</p><span hidden id="invite">{e(base)}/api/rdagent/join?code={e(code)}</span><button data-copy="invite">Скопировать приглашение</button><details><summary>Установка через консоль</summary><ol><li>Открой программу <b>Терминал</b> (Spotlight → «Терминал»).</li><li>Скопируй команду, вставь и нажми Enter.</li><li>После установки macOS попросит разрешения «Запись экрана» и «Универсальный доступ» — их нужно включить в «Системные настройки → Конфиденциальность».</li></ol>
<pre id="c-mac">{e(cmds['macos'])}</pre><button type="button" data-copy="c-mac">Копировать команду</button></details>
<p class="dim">Удалить агента потом: <code>{e(mac_un)}</code></p></div>
<p class="dim" id="note"></p>
<script>
const $=id=>document.getElementById(id);
function show(os){{ $('win').hidden=os!=='win'; $('mac').hidden=os!=='mac'; $('t-win').className=os==='win'?'':'alt'; $('t-mac').className=os==='mac'?'':'alt'; }}
const ua=navigator.userAgent, chosen='{chosen}';
show(chosen || (/Macintosh|Mac OS X/.test(ua)&&!/iPhone|iPad/.test(ua)?'mac':'win'));
if(chosen) $('t-'+(chosen==='win'?'mac':'win')).hidden=true;
$('t-win').onclick=()=>show('win'); $('t-mac').onclick=()=>show('mac');
if(/iPhone|iPad|Android/.test(ua)) $('note').textContent='Эта страница открыта на телефоне. Установку нужно запустить на компьютере: отправь себе эту ссылку и открой её на нём.';
document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{{ const t=$(b.dataset.copy).textContent; try{{ await navigator.clipboard.writeText(t); b.textContent='Скопировано ✓'; }}catch(e){{ const r=document.createRange(); r.selectNodeContents($(b.dataset.copy)); const s=getSelection(); s.removeAllRanges(); s.addRange(r); b.textContent='Выделено — нажми «Копировать»'; }} }});
</script></main></body></html>'''


def join_gone_page():
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Rack Live</title></head>'
            '<body style="font:16px system-ui;max-width:560px;margin:40px auto;padding:0 16px"><h1>Ссылка недействительна</h1>'
            '<p>Приглашение уже использовано, отменено или истекло. Попроси владельца Rack Live создать новое.</p></body></html>')
