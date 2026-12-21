import AppKit

final class Setup: NSObject, NSApplicationDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 580, height: 420), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    let status = NSTextField(wrappingLabelWithString: "Проверяем разрешения…")
    let explanation = NSTextField(wrappingLabelWithString: "Разрешения нужны агенту Rack Live для передачи экрана и управления. Доступ подтверждает владелец Mac в системных настройках.")
    let button = NSButton(title: "Запросить разрешения", target: nil, action: nil)
    let root = NSHomeDirectory() + "/Library/Application Support/RackLiveAgent/"
    let installer = NSButton(title: "Подключить по ссылке", target: nil, action: nil)
    @objc func installAgent() {
        let prompt = NSAlert()
        prompt.messageText = "Подключить этот Mac"
        prompt.informativeText = "Вставьте одноразовую HTTPS-ссылку Rack Live от доверенного оператора."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 400, height: 24))
        prompt.accessoryView = field
        prompt.window.initialFirstResponder = field
        prompt.addButton(withTitle: "Продолжить")
        prompt.addButton(withTitle: "Отмена")
        guard prompt.runModal() == .alertFirstButtonReturn else { return }
        guard var url = URLComponents(string: field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)),
              url.scheme == "https", url.host != nil, url.user == nil, url.password == nil, url.path == "/api/rdagent/join",
              let code = url.queryItems?.first(where: {$0.name == "code"})?.value,
              code.range(of: "^[A-Za-z0-9_-]{16,128}$", options: .regularExpression) != nil else {
            prompt.accessoryView = nil; prompt.messageText = "Неверная ссылка"; prompt.informativeText = "Запросите новое приглашение."; prompt.runModal(); return
        }
        url.path = ""; url.query = nil; url.fragment = nil
        guard let base = url.string, let script = Bundle.main.path(forResource: "install", ofType: "sh") else { return }
        let confirm = NSAlert()
        confirm.messageText = "Доверяете серверу " + base + "?"
        confirm.informativeText = "С этого сервера будет установлена программа с автозапуском после входа. Оператор сможет видеть экран и управлять Mac. Если агент уже установлен, его привязка будет заменена."
        confirm.addButton(withTitle: "Отмена")
        confirm.addButton(withTitle: "Установить")
        guard confirm.runModal() == .alertSecondButtonReturn else { return }
        checking = true; installer.isEnabled = false; status.stringValue = "Загружаем компоненты и подключаем Mac…"
        let process = Process(), pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [script, base]; process.standardInput = pipe
        process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
        process.terminationHandler = { p in DispatchQueue.main.async {
            self.checking = false; self.installer.isEnabled = true
            if p.terminationStatus != 0 {
                let error = NSAlert(); error.messageText = "Установка не завершена"
                error.informativeText = "Проверьте интернет и срок приглашения. Если код уже использован, создайте новую ссылку."; error.runModal()
            } else {
                let fm = FileManager.default
                let folder = fm.homeDirectoryForCurrentUser.appendingPathComponent("Applications")
                let dest = folder.appendingPathComponent("Rack Live Agent.app")
                if !fm.fileExists(atPath: dest.path) {
                    do { try fm.createDirectory(at: folder, withIntermediateDirectories: true); try fm.copyItem(at: Bundle.main.bundleURL, to: dest) }
                    catch { self.status.stringValue = "Агент установлен. Перенесите приложение в Программы вручную." }
                }
            }
        }}
        do { try process.run(); pipe.fileHandleForWriting.write(Data((code + "\n").utf8)); pipe.fileHandleForWriting.closeFile() }
        catch { checking = false; installer.isEnabled = true; status.stringValue = "Не удалось запустить установщик." }
    }
    var checking = false
    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu(), edit = NSMenuItem(title: "Правка", action: nil, keyEquivalent: "")
        menu.addItem(edit); edit.submenu = NSMenu()
        edit.submenu?.addItem(withTitle: "Вставить", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.submenu?.addItem(withTitle: "Выбрать всё", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        NSApp.mainMenu = menu
        window.title = "Rack Live — доступ к Mac"
        window.center()
        let title = NSTextField(labelWithString: "Подключение рабочего стола")
        title.font = .boldSystemFont(ofSize: 22)
        explanation.font = .systemFont(ofSize: 13)
        status.font = .systemFont(ofSize: 15, weight: .medium)
        installer.target = self; installer.action = #selector(installAgent)
        button.target = self; button.action = #selector(requestAccess)
        let refresh = NSButton(title: "Обновить статус", target: self, action: #selector(refreshAccess))
        let settings = NSButton(title: "Открыть настройки конфиденциальности", target: self, action: #selector(openSettings))
        let stack = NSStackView(views: [title, explanation, status, installer, button, refresh, settings])
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 14; stack.translatesAutoresizingMaskIntoConstraints = false
        window.contentView!.addSubview(stack)
        NSLayoutConstraint.activate([stack.leadingAnchor.constraint(equalTo: window.contentView!.leadingAnchor, constant: 24), stack.trailingAnchor.constraint(equalTo: window.contentView!.trailingAnchor, constant: -24), stack.topAnchor.constraint(equalTo: window.contentView!.topAnchor, constant: 22)])
        window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        refreshAccess()
        Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.refreshAccess() }
    }
    @objc func requestAccess() {
        do { try Data().write(to: URL(fileURLWithPath: root + "setup-request"), options: .atomic); status.stringValue = "Запрос отправлен. Подтверди разрешения в системных настройках." }
        catch { status.stringValue = "Агент недоступен. Проверь, что Rack Live установлен." }
    }
    @objc func refreshAccess() { runCheck() }
    @objc func openSettings() { if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture") { NSWorkspace.shared.open(url) } }
    func runCheck() {
        guard !checking else { return }; checking = true
        defer { checking = false }
        let file = URL(fileURLWithPath: root + "setup-status.json")
        guard let data = try? Data(contentsOf: file), let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let updated = obj["updated"] as? Double, Date().timeIntervalSince1970 - updated < 15,
              let screen = obj["screen"] as? Bool, let access = obj["accessibility"] as? Bool,
              let online = obj["online"] as? Bool else {
            status.stringValue = "Для установки нажмите «Подключить по ссылке». Если агент установлен, проверьте его запуск."; button.isHidden = true; return
        }
        status.stringValue = "Запись экрана: \(screen ? "разрешена" : "нужно разрешить")\nУправление: \(access ? "разрешено" : "нужно разрешить")\nRack Live: \(online ? "подключён" : "нет подключения")" + (screen && access && online ? "\n\nВсё готово. Можно подключаться из Rack Live." : "")
        button.isHidden = screen && access
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}
let app = NSApplication.shared
let delegate = Setup(); app.delegate = delegate; app.setActivationPolicy(.regular); app.run()
