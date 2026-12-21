"""Start the agent when its user signs in: a scheduled task on Windows, a LaunchAgent on macOS. User level, no administrator rights needed.
(A computer nobody signs in to has no desktop to share; a sign-in-screen service is a different, privileged component.)"""
import os
import plistlib
import subprocess
import sys

TASK = 'RackLiveAgent'
LABEL = 'ru.racklive.agent'


def _launcher(python, script):
    return python, os.path.abspath(script)


def install(python, script):
    python, script = _launcher(python, script)
    if sys.platform == 'win32':
        pythonw = os.path.join(os.path.dirname(python), 'pythonw.exe')
        runner = pythonw if os.path.exists(pythonw) else python
        ps = (f'$a=New-ScheduledTaskAction -Execute "{runner}" -Argument \'-I "{script}" run\' -WorkingDirectory "{os.path.dirname(script)}";'
              f'$t=New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\\$env:USERNAME";'
              '$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 '
              '-RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero);'
              '$p=New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\\$env:USERNAME" -LogonType Interactive -RunLevel Limited;'
              f'Register-ScheduledTask -TaskName {TASK} -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null;'
              f'Start-ScheduledTask -TaskName {TASK}')
        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, text=True)
        if r.returncode:
            print('Не удалось создать задачу автозапуска:', (r.stderr or r.stdout).strip()[:300])
            return 1
        print('Автозапуск при входе в Windows включён, агент запущен.')
        return 0
    if sys.platform == 'darwin':
        agents = os.path.expanduser('~/Library/LaunchAgents')
        os.makedirs(agents, exist_ok=True)
        plist = os.path.join(agents, LABEL + '.plist')
        log = os.path.join(os.path.dirname(script), 'launchd.log')
        with open(plist, 'wb') as f:
            plistlib.dump({'Label': LABEL, 'ProgramArguments': [python, '-I', script, 'run'], 'RunAtLoad': True, 'KeepAlive': True,
                           'ThrottleInterval': 10, 'StandardOutPath': log, 'StandardErrorPath': log, 'ProcessType': 'Interactive',
                           'LimitLoadToSessionType': 'Aqua'}, f)
        uid = str(os.getuid())
        subprocess.run(['launchctl', 'bootout', f'gui/{uid}/{LABEL}'], capture_output=True)
        r = subprocess.run(['launchctl', 'bootstrap', f'gui/{uid}', plist], capture_output=True, text=True)
        if r.returncode:
            print('Не удалось запустить LaunchAgent:', (r.stderr or r.stdout).strip()[:300])
            return 1
        print('Автозапуск при входе в macOS включён, агент запущен.')
        return 0
    print('Автозапуск для этой системы не настроен.')
    return 1


def uninstall():
    if sys.platform == 'win32':
        subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                        f'Stop-ScheduledTask -TaskName {TASK} -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName {TASK} -Confirm:$false -ErrorAction SilentlyContinue'],
                       capture_output=True)
    elif sys.platform == 'darwin':
        subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}/{LABEL}'], capture_output=True)
        try:
            os.remove(os.path.expanduser(f'~/Library/LaunchAgents/{LABEL}.plist'))
        except OSError:
            pass
    return 0


def uninstall_service():
    """removes the service mode (administrator): the SYSTEM task, its processes and the machine-wide data folder"""
    if sys.platform != 'win32':
        return 1
    ps = ('Stop-ScheduledTask -TaskName RackLiveAgentService -ErrorAction SilentlyContinue;'
          'Unregister-ScheduledTask -TaskName RackLiveAgentService -Confirm:$false -ErrorAction SilentlyContinue;'
          '$d=Join-Path $env:ProgramData "RackLiveAgent";'
          'Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$d*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue };'
          'Start-Sleep 1; Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue; Write-Output (Test-Path $d)')
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, text=True)
    left = r.stdout.strip().endswith('True')
    print('Служебный режим удалён.' if not left else 'Не всё удалилось (нужны права администратора или файлы заняты) — повтори от имени администратора.')
    return 1 if left else 0
