# Windows Agent — Rack Live local plugin

Windows 10/11 PowerShell 5.1 agent for machines where installing the optional OpenSSH feature fails. No SSH, WinRM, inbound Windows ports, Python or third-party runtimes required. This provides a **command console, not screen sharing**.

Install the zip from Tools → Local plugins, review and enable its exact fingerprint. Open the plugin panel, create an invitation, run the generated command once in elevated PowerShell on the Windows PC. Installation creates the visible `RackLive Windows Agent` scheduled task (SYSTEM, at startup). There is no way to perform this first installation on an unauthenticated PC remotely.

Controller requirements: Python 3.9+, openssl, a free TCP 9997 port, and network reachability from the Windows PC to the controller LAN IP. This plugin is intended for LAN/VPN. Do not forward 9997 to the Internet. Initial command includes a pinned SHA256 certificate fingerprint; all installer, enrollment, polling and results use TLS. No certificate-verification bypass without a matching fingerprint. Controller LAN IP changes require reinstalling/rebinding the agent.

Control routes `/api/x/windows-agent/*` inherit Rack Live administrator authentication. Enrollment codes expire after 20 minutes and are single-use; agent tokens are independent and stored only hashed on the controller. Tokens and scripts on Windows are restricted to Administrators/SYSTEM. Commands are explicit, sequential, audited by job ID, limited to 120 seconds, and never automatically retried after uncertain delivery. Output is capped at 60,000 characters in the agent and 65,536 on the server. Agent status is live, not a guarantee of successful command execution. A crash during a command can leave its state `running`; do not automatically resubmit a command with side effects.

Revocation immediately blocks new requests; a command already running can finish. Disabling the plugin blocks all agent requests and closes the TLS listener. The named Windows task reconnects after restart/network interruptions. Remove the task and fixed ProgramData folder using the instructions in the panel to uninstall fully. Restart Rack Live after updating plugin code to release any previous listener.

Build: `python plugins/windows-agent/build.py`. Tests: `python plugins/windows-agent/test_agent.py`. The zip contains only plugin code, no enrollment codes, agent state, private keys or credentials.
