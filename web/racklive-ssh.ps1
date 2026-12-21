#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
$rule = 'OpenSSH-Server-In-TCP'
$cap = 'OpenSSH.Server~~~~0.0.1.0'
if ((Get-Service sshd -ErrorAction SilentlyContinue).Status -eq 'Running') {
    Write-Host 'OpenSSH is already running. Existing settings preserved.'
    return
}
Write-Host 'Enable SSH sign-in for existing Windows accounts at startup?'
Write-Host 'New firewall access will be limited to TCP 22, local subnet, Private profile.'
Write-Host 'Existing firewall rules and account permissions may allow other connections.'
if ((Read-Host 'Type ENABLE to continue') -cne 'ENABLE') { return }
$installed = (Get-WindowsCapability -Online -Name $cap).State -eq 'Installed'
$existing = Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue
if (!$installed) {
    $result = Add-WindowsCapability -Online -Name $cap
    if ($result.RestartNeeded) { throw 'Restart Windows and run setup again.' }
}
if (!$existing) {
    if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -Name $rule -Profile Private -RemoteAddress LocalSubnet -Enabled True
    } else {
        New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH Server (local subnet)' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
    }
} else { Write-Host 'Existing firewall policy preserved. Verify its scope.' }
Start-Service sshd
Set-Service sshd -StartupType Automatic
Get-Service sshd
Write-Host 'To stop SSH: Stop-Service sshd; Set-Service sshd -StartupType Disabled'
