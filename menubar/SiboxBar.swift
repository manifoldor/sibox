import Cocoa
import Foundation
import WebKit

final class SiboxBarController: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private let apiBase = ProcessInfo.processInfo.environment["SIBOX_API_URL"] ?? "http://127.0.0.1:7870"
    private let statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private let session: URLSession
    private var timer: Timer?

    private enum BarState: Hashable {
        case offline
        case idle
        case deploying
        case running
        case warning
    }

    private var lastSnapshot: [String: Any]?
    private var serverOnline = false
    private var spawnedServerProcess: Process?
    private var autoStartAttempted = false
    private var iconCache: [BarState: NSImage] = [:]

    private var mainWindow: NSWindow?
    private var webView: WKWebView?
    private var pendingFragment: String?
    private var hasLoadedStudio = false
    private var allowTerminate = false
    private var activeDownloadDestinations: [ObjectIdentifier: URL] = [:]
    private let menubarOnly = CommandLine.arguments.contains("--menubar-only")

    private let launchAgentLabel = "dev.sibox.studio"

    override init() {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 4.0
        cfg.timeoutIntervalForResource = 6.0
        self.session = URLSession(configuration: cfg)
        super.init()
    }

    // MARK: - App Lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMainMenu()
        start()
        if isRunningInAppBundle() && !menubarOnly {
            openDesktopWindow()
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openDesktopWindow()
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if allowTerminate {
            return .terminateNow
        }
        guard activeSessionSummaryForQuit() != nil else {
            if let proc = spawnedServerProcess, proc.isRunning {
                proc.terminate()
            }
            return .terminateNow
        }
        DispatchQueue.main.async { [weak self] in
            self?.quitApp()
        }
        return .terminateCancel
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        sender.orderOut(nil)
        NSApp.setActivationPolicy(.accessory)
        return false
    }

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // App Menu
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu(title: "Sibox")
        appMenu.addItem(NSMenuItem(title: "打开 Sibox 窗口", action: #selector(openWorkbench), keyEquivalent: "o"))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(NSMenuItem(title: "隐藏 Sibox", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h"))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(NSMenuItem(title: "退出 Sibox", action: #selector(quitApp), keyEquivalent: "q"))
        appItem.submenu = appMenu

        // Edit Menu (enables Cmd+C/V/X/A/Z inside WKWebView inputs)
        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(NSMenuItem(title: "撤销", action: Selector(("undo:")), keyEquivalent: "z"))
        let redoItem = NSMenuItem(title: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        redoItem.keyEquivalentModifierMask = [.command, .shift]
        editMenu.addItem(redoItem)
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(NSMenuItem(title: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x"))
        editMenu.addItem(NSMenuItem(title: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c"))
        editMenu.addItem(NSMenuItem(title: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v"))
        editMenu.addItem(NSMenuItem(title: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a"))
        editItem.submenu = editMenu

        // View Menu
        let viewItem = NSMenuItem()
        mainMenu.addItem(viewItem)
        let viewMenu = NSMenu(title: "视图")
        viewMenu.addItem(NSMenuItem(title: "刷新界面", action: #selector(reloadDesktopWindow), keyEquivalent: "r"))
        viewItem.submenu = viewMenu

        // Window Menu
        let winItem = NSMenuItem()
        mainMenu.addItem(winItem)
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(NSMenuItem(title: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w"))
        winMenu.addItem(NSMenuItem(title: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m"))
        winItem.submenu = winMenu

        NSApp.mainMenu = mainMenu
    }

    // MARK: - Native Desktop Window (NSWindow + WKWebView)

    private func studioURL(fragment: String? = nil) -> URL? {
        if let frag = fragment, !frag.isEmpty {
            return URL(string: "\(apiBase)/#\(frag)")
        }
        return URL(string: apiBase)
    }

    private func isSameStudioOrigin(_ url: URL) -> Bool {
        guard let base = URL(string: apiBase),
              let urlHost = url.host?.lowercased(),
              let baseHost = base.host?.lowercased() else {
            return false
        }
        let localHosts: Set<String> = ["127.0.0.1", "localhost"]
        let hostMatch = (urlHost == baseHost) || (localHosts.contains(urlHost) && localHosts.contains(baseHost))
        let urlPort = url.port ?? (url.scheme == "https" ? 443 : 80)
        let basePort = base.port ?? (base.scheme == "https" ? 443 : 80)
        return url.scheme == base.scheme && hostMatch && urlPort == basePort
    }

    private func loadSplashHTML(in wv: WKWebView) {
        let html = """
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8" />
          <style>
            html, body {
              margin: 0; height: 100%; background: #F0F4F9; color: #1F1F1F;
              font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
              display: flex; align-items: center; justify-content: center;
            }
            .box { text-align: center; }
            .ring {
              width: 32px; height: 32px; margin: 0 auto 14px auto;
              border: 3px solid #D3E3FD; border-top-color: #0B57D0;
              border-radius: 9999px; animation: spin 0.9s linear infinite;
            }
            .title { font-size: 16px; font-weight: 500; }
            .sub { margin-top: 6px; font-size: 12.5px; color: #5F6368; }
            @keyframes spin { to { transform: rotate(360deg); } }
          </style>
        </head>
        <body>
          <div class="box">
            <div class="ring"></div>
            <div class="title">正在启动 Sibox…</div>
            <div class="sub">Starting local workspace at \(apiBase)</div>
          </div>
        </body>
        </html>
        """
        wv.loadHTMLString(html, baseURL: nil)
    }

    private func ensureDesktopWindow() -> (NSWindow, WKWebView) {
        if let win = mainWindow, let wv = webView {
            return (win, wv)
        }

        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1360, height: 860),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Sibox"
        win.minSize = NSSize(width: 1060, height: 680)
        win.titlebarAppearsTransparent = true
        win.backgroundColor = NSColor(calibratedRed: 0.941, green: 0.957, blue: 0.976, alpha: 1.0)
        win.appearance = NSAppearance(named: .aqua)
        win.isReleasedWhenClosed = false
        win.delegate = self
        win.center()
        win.setFrameAutosaveName("SiboxStudioWindow")

        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.preferences.javaScriptCanOpenWindowsAutomatically = true

        let wv = WKWebView(frame: win.contentView?.bounds ?? .zero, configuration: cfg)
        wv.autoresizingMask = [.width, .height]
        wv.navigationDelegate = self
        wv.uiDelegate = self
        wv.allowsBackForwardNavigationGestures = false
        win.contentView = wv

        mainWindow = win
        webView = wv
        return (win, wv)
    }

    func openDesktopWindow(fragment: String? = nil) {
        let (win, wv) = ensureDesktopWindow()
        NSApp.setActivationPolicy(.regular)
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        if serverOnline {
            if let cur = wv.url, isSameStudioOrigin(cur), hasLoadedStudio {
                if let frag = fragment, !frag.isEmpty {
                    wv.evaluateJavaScript("window.location.hash = '#\(frag)';", completionHandler: nil)
                }
            } else if let target = studioURL(fragment: fragment) {
                hasLoadedStudio = true
                pendingFragment = nil
                wv.load(URLRequest(url: target))
            }
        } else {
            pendingFragment = fragment
            hasLoadedStudio = false
            loadSplashHTML(in: wv)
            spawnBackendNow()
        }
    }

    @objc private func reloadDesktopWindow() {
        guard let wv = webView else {
            openDesktopWindow()
            return
        }
        if serverOnline {
            if let cur = wv.url, isSameStudioOrigin(cur) {
                wv.reload()
            } else if let target = studioURL(fragment: pendingFragment) {
                hasLoadedStudio = true
                pendingFragment = nil
                wv.load(URLRequest(url: target))
            }
        } else {
            pollStatus()
        }
    }

    // MARK: - Paths, LaunchAgent & Auth Helpers

    private func resolveSiboxRoot() -> URL? {
        let fm = FileManager.default
        if let envHome = ProcessInfo.processInfo.environment["SIBOX_HOME"], !envHome.isEmpty {
            let u = URL(fileURLWithPath: envHome)
            if fm.fileExists(atPath: u.appendingPathComponent("sibox.sh").path) {
                return u
            }
        }
        if let resPath = Bundle.main.resourcePath {
            let resURL = URL(fileURLWithPath: resPath)
            let bundledRuntime = resURL.appendingPathComponent("runtime")
            if fm.fileExists(atPath: bundledRuntime.appendingPathComponent("sibox.sh").path) {
                return bundledRuntime
            }
            let rootTxt = resURL.appendingPathComponent("sibox_root.txt")
            if let txt = try? String(contentsOf: rootTxt, encoding: .utf8) {
                let clean = txt.trimmingCharacters(in: .whitespacesAndNewlines)
                if !clean.isEmpty {
                    let u = URL(fileURLWithPath: clean)
                    if fm.fileExists(atPath: u.appendingPathComponent("sibox.sh").path) {
                        return u
                    }
                }
            }
        }
        if let exePath = Bundle.main.executablePath {
            var cur = URL(fileURLWithPath: exePath).deletingLastPathComponent()
            for _ in 0..<5 {
                if fm.fileExists(atPath: cur.appendingPathComponent("sibox.sh").path) {
                    return cur
                }
                cur.deleteLastPathComponent()
            }
        }
        return nil
    }

    private func isRunningInAppBundle() -> Bool {
        if ProcessInfo.processInfo.environment["SIBOX_AUTO_MANAGED_SERVER"] == "1" {
            return true
        }
        return Bundle.main.bundlePath.hasSuffix(".app")
    }

    private func logsDirectoryURL() -> URL {
        let home = FileManager.default.homeDirectoryForCurrentUser
        return home.appendingPathComponent("Library/Logs/Sibox")
    }

    private func launchAgentPlistURL() -> URL {
        let home = FileManager.default.homeDirectoryForCurrentUser
        return home.appendingPathComponent("Library/LaunchAgents/\(launchAgentLabel).plist")
    }

    private func isAutostartEnabled() -> Bool {
        return FileManager.default.fileExists(atPath: launchAgentPlistURL().path)
    }

    private func loadApiToken() -> String? {
        if let envTok = ProcessInfo.processInfo.environment["SIBOX_API_TOKEN"],
           !envTok.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return envTok.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        let home = FileManager.default.homeDirectoryForCurrentUser
        let candidates = [
            home.appendingPathComponent("Library/Application Support/Sibox/.api_token"),
            home.appendingPathComponent(".local/share/sibox/.api_token"),
        ]
        for url in candidates {
            if let text = try? String(contentsOf: url, encoding: .utf8) {
                let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
                if !clean.isEmpty {
                    return clean
                }
            }
        }
        return nil
    }

    private func applyAuthHeader(_ req: inout URLRequest) {
        if let tok = loadApiToken() {
            req.setValue(tok, forHTTPHeaderField: "X-Sibox-Token")
        }
    }

    // MARK: - Menu Bar Icon Rendering

    private func menuBarIcon(for state: BarState) -> NSImage {
        if let cached = iconCache[state] {
            return cached
        }
        let iconSize = NSSize(width: 18, height: 18)
        let image = NSImage(size: iconSize, flipped: false) { _ in
            let cx: CGFloat = 9.0
            let cy: CGFloat = 9.0
            let r: CGFloat = 6.9
            let dx = r * cos(CGFloat.pi / 6.0)
            let dy = r * sin(CGFloat.pi / 6.0)

            let top = NSPoint(x: cx, y: cy + r)
            let topRight = NSPoint(x: cx + dx, y: cy + dy)
            let botRight = NSPoint(x: cx + dx, y: cy - dy)
            let bot = NSPoint(x: cx, y: cy - r)
            let botLeft = NSPoint(x: cx - dx, y: cy - dy)
            let topLeft = NSPoint(x: cx - dx, y: cy + dy)
            let center = NSPoint(x: cx, y: cy)

            let baseAlpha: CGFloat = (state == .offline) ? 0.42 : 1.0

            if state != .offline {
                let topFace = NSBezierPath()
                topFace.move(to: top)
                topFace.line(to: topRight)
                topFace.line(to: center)
                topFace.line(to: topLeft)
                topFace.close()
                NSColor.black.withAlphaComponent(state == .idle ? 0.18 : 0.34).setFill()
                topFace.fill()
            }

            let hex = NSBezierPath()
            hex.move(to: top)
            hex.line(to: topRight)
            hex.line(to: botRight)
            hex.line(to: bot)
            hex.line(to: botLeft)
            hex.line(to: topLeft)
            hex.close()
            NSColor.black.withAlphaComponent(baseAlpha).setStroke()
            hex.lineWidth = 1.45
            hex.lineJoinStyle = .round
            hex.lineCapStyle = .round
            hex.stroke()

            let struts = NSBezierPath()
            struts.move(to: topLeft)
            struts.line(to: center)
            struts.line(to: topRight)
            struts.move(to: center)
            struts.line(to: bot)
            NSColor.black.withAlphaComponent(baseAlpha).setStroke()
            struts.lineWidth = 1.25
            struts.lineJoinStyle = .round
            struts.lineCapStyle = .round
            struts.stroke()

            let centerDot = NSBezierPath(ovalIn: NSRect(x: cx - 1.35, y: cy - 1.35, width: 2.7, height: 2.7))
            NSColor.black.withAlphaComponent(baseAlpha).setFill()
            centerDot.fill()

            if state == .deploying || state == .running || state == .warning {
                let bx: CGFloat = 14.8
                let by: CGFloat = 3.2
                let haloRadius: CGFloat = (state == .warning) ? 3.3 : 3.0
                NSGraphicsContext.saveGraphicsState()
                NSGraphicsContext.current?.compositingOperation = .copy
                NSColor.clear.setFill()
                NSBezierPath(ovalIn: NSRect(
                    x: bx - haloRadius,
                    y: by - haloRadius,
                    width: haloRadius * 2.0,
                    height: haloRadius * 2.0
                )).fill()
                NSGraphicsContext.restoreGraphicsState()

                if state == .deploying {
                    let ring = NSBezierPath(ovalIn: NSRect(x: bx - 1.9, y: by - 1.9, width: 3.8, height: 3.8))
                    NSColor.black.setStroke()
                    ring.lineWidth = 1.2
                    ring.stroke()
                } else {
                    let br: CGFloat = (state == .warning) ? 2.4 : 2.2
                    let badge = NSBezierPath(ovalIn: NSRect(x: bx - br, y: by - br, width: br * 2.0, height: br * 2.0))
                    NSColor.black.setFill()
                    badge.fill()
                }
            }
            return true
        }
        image.isTemplate = true
        iconCache[state] = image
        return image
    }

    // MARK: - Startup & Polling

    func start() {
        statusItem.length = NSStatusItem.squareLength
        if let button = statusItem.button {
            button.title = ""
            button.image = menuBarIcon(for: .idle)
            button.imagePosition = .imageOnly
            button.imageScaling = .scaleProportionallyDown
            button.toolTip = "Sibox"
            button.setAccessibilityTitle("Sibox")
        }
        rebuildMenu()
        if isRunningInAppBundle() {
            ensureManagedBackend()
        }
        pollStatus()
        timer = Timer.scheduledTimer(withTimeInterval: 8.0, repeats: true) { [weak self] _ in
            self?.pollStatus()
        }
    }

    private func ensureManagedBackend() {
        guard !autoStartAttempted else { return }
        autoStartAttempted = true
        guard let healthURL = URL(string: "\(apiBase)/api/health") else { return }
        session.dataTask(with: URLRequest(url: healthURL)) { [weak self] _, response, _ in
            guard let self = self else { return }
            if let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) {
                return
            }
            DispatchQueue.main.async {
                self.spawnBackendNow()
            }
        }.resume()
    }

    private func spawnBackendNow() {
        if let p = spawnedServerProcess, p.isRunning {
            return
        }
        guard let root = resolveSiboxRoot() else { return }
        let sh = root.appendingPathComponent("sibox.sh")
        guard FileManager.default.isExecutableFile(atPath: sh.path) else { return }

        let logsDir = logsDirectoryURL()
        try? FileManager.default.createDirectory(at: logsDir, withIntermediateDirectories: true)
        let logFile = logsDir.appendingPathComponent("siboxbar-server.log")
        if !FileManager.default.fileExists(atPath: logFile.path) {
            FileManager.default.createFile(atPath: logFile.path, contents: nil)
        }

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        proc.arguments = ["bash", sh.path, "--no-open", "--port", "7870"]
        proc.currentDirectoryURL = root
        proc.standardInput = FileHandle.nullDevice
        if let fh = try? FileHandle(forWritingTo: logFile) {
            fh.seekToEndOfFile()
            proc.standardOutput = fh
            proc.standardError = fh
        } else {
            proc.standardOutput = FileHandle.nullDevice
            proc.standardError = FileHandle.nullDevice
        }
        do {
            try proc.run()
            spawnedServerProcess = proc
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { [weak self] in
                self?.pollStatus()
            }
        } catch {
            spawnedServerProcess = nil
        }
    }

    private func pollStatus() {
        guard let url = URL(string: "\(apiBase)/api/status?force=0") else { return }
        var req = URLRequest(url: url)
        applyAuthHeader(&req)
        session.dataTask(with: req) { [weak self] data, response, _ in
            guard let self = self else { return }
            DispatchQueue.main.async {
                if let http = response as? HTTPURLResponse,
                   (200...299).contains(http.statusCode),
                   let data = data,
                   let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                    self.serverOnline = true
                    self.lastSnapshot = obj
                    if let win = self.mainWindow, win.isVisible,
                       let wv = self.webView, !self.hasLoadedStudio,
                       let target = self.studioURL(fragment: self.pendingFragment) {
                        self.hasLoadedStudio = true
                        self.pendingFragment = nil
                        wv.load(URLRequest(url: target))
                    }
                } else {
                    self.serverOnline = false
                    self.lastSnapshot = nil
                }
                self.updateBarAppearance()
                self.rebuildMenu()
            }
        }.resume()
    }

    private func formatDuration(_ sec: Int) -> String {
        let s = max(0, sec)
        let h = s / 3600
        let m = (s % 3600) / 60
        return String(format: "%02d:%02d", h, m)
    }

    private func updateBarAppearance() {
        guard let btn = statusItem.button else { return }
        guard serverOnline, let st = lastSnapshot else {
            statusItem.length = NSStatusItem.squareLength
            btn.image = menuBarIcon(for: .offline)
            btn.imagePosition = .imageOnly
            btn.title = ""
            btn.toolTip = "Sibox · 本地控制台离线 (:7870)"
            return
        }
        let cloud = st["cloud"] as? [String: Any] ?? [:]
        let billing = st["billing"] as? [String: Any] ?? [:]
        let guardInfo = st["idle_guard"] as? [String: Any] ?? [:]
        let runtimeBusy = (st["runtime_busy"] as? Bool) ?? false
        let vmActive = (cloud["vm_active"] as? Bool) ?? false
        let accel = (st["active_accelerator"] as? String) ?? (cloud["hardware"] as? String) ?? "GPU"

        if let warnActive = guardInfo["warning_active"] as? Bool, warnActive,
           let rem = guardInfo["auto_stop_in_sec"] as? Int {
            statusItem.length = NSStatusItem.variableLength
            btn.image = menuBarIcon(for: .warning)
            btn.imagePosition = .imageLeading
            btn.title = " \(rem)s"
            btn.toolTip = "Sibox · 空闲防忘停机倒计时 \(rem)s"
            return
        }
        if runtimeBusy {
            statusItem.length = NSStatusItem.squareLength
            btn.image = menuBarIcon(for: .deploying)
            btn.imagePosition = .imageOnly
            btn.title = ""
            btn.toolTip = "Sibox · 正在部署环境…"
            return
        }
        if vmActive {
            let up = billing["uptime_seconds"] as? Int ?? 0
            let sessions = st["sessions"] as? [[String: Any]] ?? []
            let extra = sessions.count > 1 ? " +\(sessions.count - 1)" : ""
            statusItem.length = NSStatusItem.variableLength
            btn.image = menuBarIcon(for: .running)
            btn.imagePosition = .imageLeading
            btn.title = " \(accel) \(formatDuration(up))\(extra)"
            btn.toolTip = "Sibox · 运行中 (\(accel) · \(formatDuration(up))\(extra))"
            return
        }
        statusItem.length = NSStatusItem.squareLength
        btn.image = menuBarIcon(for: .idle)
        btn.imagePosition = .imageOnly
        btn.title = ""
        btn.toolTip = "Sibox · 待命中 (0 算力占用)"
    }

    // MARK: - Menu Bar Popover

    private func rebuildMenu() {
        let menu = NSMenu()

        if !serverOnline {
            let offlineItem = NSMenuItem(title: "Sibox 本地控制台未启动 (:7870)", action: nil, keyEquivalent: "")
            offlineItem.isEnabled = false
            menu.addItem(offlineItem)

            let startSrv = NSMenuItem(title: "启动本地控制服务", action: #selector(startBackendAction), keyEquivalent: "")
            startSrv.target = self
            menu.addItem(startSrv)
        } else if let st = lastSnapshot {
            let cloud = st["cloud"] as? [String: Any] ?? [:]
            let billing = st["billing"] as? [String: Any] ?? [:]
            let sync = st["sync"] as? [String: Any] ?? [:]
            let vmActive = (cloud["vm_active"] as? Bool) ?? false
            let providerId = (st["provider_id"] as? String) ?? "colab"
            let profileId = (st["active_profile_id"] as? String) ?? "comfyui"
            let unit = (billing["billing_unit"] as? String) ?? (providerId == "autodl" ? "CNY" : "CU")
            let bal = billing["balance"] as? Double
            let balStr: String
            if let b = bal {
                balStr = unit == "CNY" ? String(format: "¥%.2f", b) : String(format: "%.2f CU", b)
            } else {
                balStr = unit == "CNY" ? "-- CNY" : "-- CU"
            }
            let balLabel = providerId == "autodl" ? "AutoDL 余额" : "Colab 余额"
            let syncStr = (sync["last_sync_str"] as? String) ?? "尚未同步"

            let header = vmActive
                ? "状态：运行中 (\(providerId) · \(profileId))"
                : "状态：待命中（0 算力占用）"
            let m1 = NSMenuItem(title: header, action: nil, keyEquivalent: "")
            m1.isEnabled = false
            menu.addItem(m1)

            let m2 = NSMenuItem(title: "\(balLabel)：\(balStr)  |  同步：\(syncStr)", action: nil, keyEquivalent: "")
            m2.isEnabled = false
            menu.addItem(m2)
        }

        menu.addItem(NSMenuItem.separator())

        let openUi = NSMenuItem(title: "打开 Sibox 窗口", action: #selector(openWorkbench), keyEquivalent: "o")
        openUi.target = self
        menu.addItem(openUi)

        let openBrowser = NSMenuItem(title: "在浏览器中打开", action: #selector(openInBrowser), keyEquivalent: "")
        openBrowser.target = self
        menu.addItem(openBrowser)

        let openPrimary = NSMenuItem(title: "打开主服务界面", action: #selector(openPrimaryService), keyEquivalent: "")
        openPrimary.target = self
        menu.addItem(openPrimary)

        let openDiag = NSMenuItem(title: "打开日志与诊断", action: #selector(openLogsAndWizard), keyEquivalent: "")
        openDiag.target = self
        menu.addItem(openDiag)

        if let st = lastSnapshot, let cloud = st["cloud"] as? [String: Any], (cloud["vm_active"] as? Bool) == true {
            menu.addItem(NSMenuItem.separator())

            let syncNow = NSMenuItem(title: "立即同步产物 (rsync)", action: #selector(triggerSync), keyEquivalent: "s")
            syncNow.target = self
            menu.addItem(syncNow)

            let snooze = NSMenuItem(title: "延后空闲停机 (+20m)", action: #selector(snoozeIdle), keyEquivalent: "")
            snooze.target = self
            menu.addItem(snooze)

            let sessions = st["sessions"] as? [[String: Any]] ?? []
            if sessions.count > 1 {
                menu.addItem(NSMenuItem.separator())
                let secHeader = NSMenuItem(title: "运行中实例 (\(sessions.count))", action: nil, keyEquivalent: "")
                secHeader.isEnabled = false
                menu.addItem(secHeader)
                for sess in sessions {
                    if let sid = sess["session_id"] as? String {
                        let sProf = (sess["profile_id"] as? String) ?? "runtime"
                        let sAcc = (sess["accelerator"] as? String) ?? ""
                        let sFocused = (sess["is_focused"] as? Bool) ?? false
                        let item = NSMenuItem(title: "  \(sProf) (\(sAcc))", action: #selector(switchSessionAction(_:)), keyEquivalent: "")
                        item.target = self
                        item.representedObject = sid
                        item.state = sFocused ? .on : .off
                        menu.addItem(item)
                    }
                }
            }

            let providerId = (st["provider_id"] as? String) ?? "colab"
            let stopTitle: String
            if providerId == "ssh_host" {
                stopTitle = "同步并释放当前服务"
            } else if providerId == "autodl" {
                stopTitle = "同步并安全关机 (保留 tmp)"
            } else {
                stopTitle = "同步并安全停机"
            }
            let stopItem = NSMenuItem(title: stopTitle, action: #selector(confirmStop), keyEquivalent: "")
            stopItem.target = self
            menu.addItem(stopItem)

            if sessions.count > 1 {
                let stopAllItem = NSMenuItem(title: "同步并停止全部实例 (\(sessions.count) 台)", action: #selector(confirmStopAll), keyEquivalent: "")
                stopAllItem.target = self
                menu.addItem(stopAllItem)
            }
        }

        menu.addItem(NSMenuItem.separator())

        let autostartItem = NSMenuItem(title: "登录时自动启动 (LaunchAgent)", action: #selector(toggleAutostart), keyEquivalent: "")
        autostartItem.target = self
        autostartItem.state = isAutostartEnabled() ? .on : .off
        menu.addItem(autostartItem)

        let openLogsItem = NSMenuItem(title: "打开本地日志目录", action: #selector(openLogsDir), keyEquivalent: "")
        openLogsItem.target = self
        menu.addItem(openLogsItem)

        menu.addItem(NSMenuItem.separator())
        let quit = NSMenuItem(title: "退出 Sibox", action: #selector(quitApp), keyEquivalent: "q")
        quit.target = self
        menu.addItem(quit)

        statusItem.menu = menu
    }

    // MARK: - WKNavigationDelegate & WKUIDelegate

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        if url.scheme == "about" || url.scheme == "data" {
            decisionHandler(.allow)
            return
        }
        if isSameStudioOrigin(url) {
            if url.path == "/api/diagnostics/bundle" {
                decisionHandler(.download)
                return
            }
            if navigationAction.targetFrame == nil {
                if let wv = self.webView {
                    wv.load(navigationAction.request)
                }
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
            return
        }
        NSWorkspace.shared.open(url)
        decisionHandler(.cancel)
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationResponse: WKNavigationResponse,
        decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
    ) {
        if let httpResp = navigationResponse.response as? HTTPURLResponse {
            let disp = (httpResp.value(forHTTPHeaderField: "Content-Disposition") ?? "").lowercased()
            if disp.contains("attachment") {
                decisionHandler(.download)
                return
            }
        }
        if !navigationResponse.canShowMIMEType {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        if let win = mainWindow {
            panel.beginSheetModal(for: win) { resp in
                completionHandler(resp == .OK ? panel.urls : nil)
            }
        } else {
            let resp = panel.runModal()
            completionHandler(resp == .OK ? panel.urls : nil)
        }
    }

    // MARK: - WKDownloadDelegate

    func download(
        _ download: WKDownload,
        decideDestinationUsing response: URLResponse,
        suggestedFilename: String,
        completionHandler: @escaping (URL?) -> Void
    ) {
        let fm = FileManager.default
        let downloadsDir = fm.urls(for: .downloadsDirectory, in: .userDomainMask).first
            ?? fm.homeDirectoryForCurrentUser.appendingPathComponent("Downloads")
        try? fm.createDirectory(at: downloadsDir, withIntermediateDirectories: true)

        let rawName = suggestedFilename.isEmpty ? "sibox-download" : URL(fileURLWithPath: suggestedFilename).lastPathComponent
        var dest = downloadsDir.appendingPathComponent(rawName)
        let stem = dest.deletingPathExtension().lastPathComponent
        let ext = dest.pathExtension
        var idx = 1
        while fm.fileExists(atPath: dest.path) {
            let nextName = ext.isEmpty ? "\(stem)-\(idx)" : "\(stem)-\(idx).\(ext)"
            dest = downloadsDir.appendingPathComponent(nextName)
            idx += 1
        }
        activeDownloadDestinations[ObjectIdentifier(download)] = dest
        completionHandler(dest)
    }

    func downloadDidFinish(_ download: WKDownload) {
        let key = ObjectIdentifier(download)
        if let dest = activeDownloadDestinations.removeValue(forKey: key) {
            NSWorkspace.shared.activateFileViewerSelecting([dest])
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        activeDownloadDestinations.removeValue(forKey: ObjectIdentifier(download))
    }

    // MARK: - Actions

    private func postJSON(_ path: String, body: [String: Any]? = nil, refreshAfter: Bool = true) {
        guard let url = URL(string: "\(apiBase)\(path)") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        applyAuthHeader(&req)
        if let body = body, let encoded = try? JSONSerialization.data(withJSONObject: body) {
            req.httpBody = encoded
        }
        session.dataTask(with: req) { [weak self] _, _, _ in
            if refreshAfter {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                    self?.pollStatus()
                }
            }
        }.resume()
    }

    @objc private func startBackendAction() {
        spawnBackendNow()
    }

    @objc private func openWorkbench() {
        openDesktopWindow()
    }

    @objc private func openInBrowser() {
        if let url = URL(string: apiBase) {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func openLogsAndWizard() {
        openDesktopWindow(fragment: "logs")
    }

    @objc private func openLogsDir() {
        let dir = logsDirectoryURL()
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(dir)
    }

    @objc private func openPrimaryService() {
        guard let st = lastSnapshot,
              let tunnel = st["tunnel"] as? [String: Any],
              let ports = tunnel["ports"] as? [[String: Any]] else {
            openWorkbench()
            return
        }
        let chosen = ports.first(where: { ($0["primary"] as? Bool) == true }) ?? ports.first
        if let urlStr = chosen?["url"] as? String, let url = URL(string: urlStr) {
            NSWorkspace.shared.open(url)
        } else {
            openWorkbench()
        }
    }

    @objc private func triggerSync() {
        postJSON("/api/sync/now")
    }

    @objc private func snoozeIdle() {
        postJSON("/api/idle/snooze?minutes=20")
    }

    @objc private func toggleAutostart() {
        let nextEnabled = !isAutostartEnabled()
        if serverOnline {
            postJSON("/api/autostart", body: ["enabled": nextEnabled])
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                self?.rebuildMenu()
            }
            return
        }

        let plistURL = launchAgentPlistURL()
        let fm = FileManager.default
        if !nextEnabled {
            let unload = Process()
            unload.executableURL = URL(fileURLWithPath: "/bin/launchctl")
            unload.arguments = ["unload", plistURL.path]
            try? unload.run()
            unload.waitUntilExit()
            try? fm.removeItem(at: plistURL)
        } else {
            try? fm.createDirectory(at: plistURL.deletingLastPathComponent(), withIntermediateDirectories: true)
            let logsDir = logsDirectoryURL()
            try? fm.createDirectory(at: logsDir, withIntermediateDirectories: true)
            let exePath = Bundle.main.executablePath ?? resolveSiboxRoot()?.appendingPathComponent("bin/sibox-menubar").path ?? ""
            if !exePath.isEmpty {
                let dict: [String: Any] = [
                    "Label": launchAgentLabel,
                    "ProgramArguments": [exePath, "--menubar-only"],
                    "RunAtLoad": true,
                    "KeepAlive": false,
                    "StandardOutPath": logsDir.appendingPathComponent("launchagent.out.log").path,
                    "StandardErrorPath": logsDir.appendingPathComponent("launchagent.err.log").path,
                ]
                if let data = try? PropertyListSerialization.data(fromPropertyList: dict, format: .xml, options: 0) {
                    try? data.write(to: plistURL)
                    let load = Process()
                    load.executableURL = URL(fileURLWithPath: "/bin/launchctl")
                    load.arguments = ["load", plistURL.path]
                    try? load.run()
                    load.waitUntilExit()
                }
            }
        }
        rebuildMenu()
    }

    @objc private func switchSessionAction(_ sender: NSMenuItem) {
        if let sid = sender.representedObject as? String {
            postJSON("/api/sessions/select", body: ["session_id": sid])
        }
    }

    @objc private func confirmStop() {
        let alert = NSAlert()
        alert.messageText = "确认同步产物并安全停机？"
        alert.informativeText = "将先通过 rsync/tar 拉回远端产物与 Checkpoint，随后安全关机或释放 Sibox 进程。"
        alert.alertStyle = .warning
        alert.addButton(withTitle: "确认并停机")
        alert.addButton(withTitle: "取消")
        NSApp.activate(ignoringOtherApps: true)
        if alert.runModal() == .alertFirstButtonReturn {
            postJSON("/api/runtime/stop", body: ["sync_first": true])
        }
    }

    @objc private func confirmStopAll() {
        let alert = NSAlert()
        alert.messageText = "确认同步并停止全部运行中实例？"
        alert.informativeText = "将同步所有在线会话的远端产物，随后停止/释放全部运行中的云端与 SSH 实例。"
        alert.alertStyle = .critical
        alert.addButton(withTitle: "停止全部")
        alert.addButton(withTitle: "取消")
        NSApp.activate(ignoringOtherApps: true)
        if alert.runModal() == .alertFirstButtonReturn {
            postJSON("/api/runtime/stop", body: ["sync_first": true, "stop_all": true])
        }
    }

    private func postJSONWithCompletion(_ path: String, body: [String: Any]? = nil, timeout: TimeInterval = 25.0, completion: @escaping () -> Void) {
        guard let url = URL(string: "\(apiBase)\(path)") else {
            DispatchQueue.main.async { completion() }
            return
        }
        var req = URLRequest(url: url, timeoutInterval: timeout)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        applyAuthHeader(&req)
        if let body = body, let encoded = try? JSONSerialization.data(withJSONObject: body) {
            req.httpBody = encoded
        }
        session.dataTask(with: req) { _, _, _ in
            DispatchQueue.main.async {
                completion()
            }
        }.resume()
    }

    private func activeSessionSummaryForQuit() -> (count: Int, desc: String)? {
        guard serverOnline, let st = lastSnapshot else { return nil }
        let sessions = st["sessions"] as? [[String: Any]] ?? []
        let cloud = st["cloud"] as? [String: Any] ?? [:]
        let vmActive = (cloud["vm_active"] as? Bool) ?? false
        if sessions.isEmpty && !vmActive {
            return nil
        }
        if sessions.isEmpty {
            let sname = (cloud["session_name"] as? String) ?? "active-vm"
            let hw = (cloud["hardware"] as? String) ?? (st["active_accelerator"] as? String) ?? "GPU"
            return (1, "\(sname) (\(hw))")
        }
        let labels = sessions.prefix(3).map { s -> String in
            let sname = (s["session_name"] as? String) ?? "instance"
            let accel = (s["accelerator"] as? String) ?? ""
            return accel.isEmpty ? sname : "\(sname) (\(accel))"
        }
        let suffix = sessions.count > 3 ? " 等 \(sessions.count) 个实例" : ""
        return (sessions.count, labels.joined(separator: "、") + suffix)
    }

    private func performQuit(terminateBackend: Bool) {
        allowTerminate = true
        if terminateBackend, let proc = spawnedServerProcess, proc.isRunning {
            proc.terminate()
        }
        NSApp.terminate(nil)
    }

    @objc private func quitApp() {
        guard let active = activeSessionSummaryForQuit() else {
            performQuit(terminateBackend: true)
            return
        }
        let alert = NSAlert()
        alert.messageText = "仍有 \(active.count) 个活跃算力实例正在运行"
        alert.informativeText = "当前在线：\(active.desc)。\n\n如果直接关闭后台，空闲自动停机护栏将停止工作，云端实例可能继续计费。请选择退出方式："
        alert.alertStyle = .warning
        alert.addButton(withTitle: "仅退出界面（保持后台与云机）")
        alert.addButton(withTitle: "同步停止全部并退出")
        alert.addButton(withTitle: "取消")
        NSApp.activate(ignoringOtherApps: true)
        let resp = alert.runModal()
        if resp == .alertFirstButtonReturn {
            performQuit(terminateBackend: false)
        } else if resp == .alertSecondButtonReturn {
            postJSONWithCompletion("/api/runtime/stop", body: ["sync_first": true, "stop_all": true], timeout: 30.0) { [weak self] in
                self?.performQuit(terminateBackend: true)
            }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let controller = SiboxBarController()
app.delegate = controller
app.run()
