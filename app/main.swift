// MD 批注.app：自己的窗口。它启动本机的网页服务，在窗口里显示页面；功能都在页面和服务里，这里只管窗口、菜单和跳转规则。
// 退出它，服务也一起停。读文件的权限记在它名下，所以由它来启动服务。
import AppKit
import UniformTypeIdentifiers
import WebKit

final class App: NSObject, NSApplicationDelegate, NSMenuItemValidation {
    let server = Server()
    private(set) var tabs: [Tab] = []
    weak var front: Tab?
    let quiet = CommandLine.arguments.contains("--quiet")
    private var launched = false, leaving = false
    private var early: [URL] = []
    private var timer: Timer?

    // MARK: 启动、Dock、退出

    func applicationDidFinishLaunching(_ n: Notification) {
        menu()
        launched = true
        timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in
            if self?.tabs.isEmpty == false { self?.server.watch() }
        }
        if !early.isEmpty { let u = early; early = []; take(u) } else if quiet { server.ensure { _ in } } else { showMain(nil) }
    }
    func applicationShouldHandleReopen(_ a: NSApplication, hasVisibleWindows: Bool) -> Bool { showMain(nil); return false }
    func application(_ a: NSApplication, open urls: [URL]) { launched ? take(urls) : early.append(contentsOf: urls) }
    func applicationShouldTerminateAfterLastWindowClosed(_ a: NSApplication) -> Bool { false }
    /// 退出前让每一页把还没存的草稿交给服务，最多等一秒。
    func applicationShouldTerminate(_ a: NSApplication) -> NSApplication.TerminateReply {
        let pages = tabs.filter { $0.ready && $0.isPage }
        guard !leaving, !pages.isEmpty else { return .terminateNow }
        leaving = true
        var left = pages.count, said = false
        // 等的这一会儿系统跑的是另一种事件循环，所以用定时器，不用 DispatchQueue
        func after(_ sec: Double) { RunLoop.main.add(Timer(timeInterval: sec, repeats: false) { _ in if !said { said = true; NSApp.reply(toApplicationShouldTerminate: true) } }, forMode: .common) }
        pages.forEach { $0.flush { left -= 1; if left == 0 { after(0.15) } } }
        after(1)
        return .terminateLater
    }
    func applicationWillTerminate(_ n: Notification) { server.stopOwn() }
    /// 被 kill（比如换新版本时）：先按正常的路退出；有对话框开着、正常的路走不通时，三秒后把服务停好再退，不留下没人管的进程。
    func leave() {
        RunLoop.main.perform(inModes: [.common]) { NSApp.terminate(nil) }
        RunLoop.main.add(Timer(timeInterval: 3, repeats: false) { [weak self] _ in self?.server.stopOwn(); exit(0) }, forMode: .common)
    }

    /// Finder 的「打开方式」、拖到图标上的文件，还有 mdnote open 交过来的地址。
    /// 交过来的要是 /api/ping 这个地址，是命令行发现服务没在跑、来叫应用把它起起来（mdnote.py 的 start）：只起服务，不开窗口，也不到前面去。
    private func take(_ urls: [URL]) {
        let files = urls.filter { $0.isFileURL }.map { $0.path }
        if !files.isEmpty { openFiles(files) }
        for u in urls where !u.isFileURL {
            if !Policy.own(u, port: Config.port) { Desk.refused(u) } else if u.path == "/api/ping" { server.ensure { _ in } } else { openPage(u) }
        }
    }

    // MARK: 打开

    /// 点 Dock 图标：有窗口就拿到前面（关掉的最后一个窗口原样回来），没有就开一个，回到上次的文件。
    @objc func showMain(_ s: Any?) {
        if Settings.browser { return server.ensure { ok in ok ? Desk.outside(Config.url("/#last")) : self.down() } }
        if let t = front ?? tabs.last { revisit(t) } else { add(Config.url("/#last")) }      // 服务要是停了，顺手把它启动起来
    }

    func openFiles(_ paths: [String]) {
        server.ensure { ok in
            guard ok else { return self.down() }
            for p in paths {
                self.cli(["open", "--no-browser", p]) { out in
                    let last = out.split(separator: "\n").last.map { $0.trimmingCharacters(in: .whitespaces) } ?? ""
                    if let u = URL(string: last), Policy.own(u, port: Config.port) { self.openPage(u) } else { self.alert("打不开这个文件", out) }
                }
            }
        }
    }

    /// 把工具的一个地址显示出来：这个文件已经开着就切过去；有一页还停在首页就用它；否则开新标签页。
    func openPage(_ u: URL) {
        if Settings.browser { return Desk.outside(u) }
        guard u.path.isEmpty || u.path == "/" else { add(u); return }
        guard let id = Policy.doc(u) else { if let t = front ?? tabs.last { revisit(t) } else { add(u) }; return }
        if let t = tabs.first(where: { $0.doc == id }) { return revisit(t) }
        if let t = ([front].compactMap { $0 } + tabs).first(where: { $0.isPage && $0.doc == nil }) { t.show(u); return present(t) }
        add(u)
    }

    /// 页面想开新窗口（window.open，比如点了批注里的图片）：本工具的地址开在旁边的新标签页，关掉就回到原来那一页。
    func route(_ u: URL, from t: Tab) {
        switch Policy.decide(u, port: Config.port) {
        case .inside: add(u).opener = t
        case .browser, .system: Desk.outside(u)
        case .refuse: Desk.refused(u)
        }
    }

    @discardableResult
    func add(_ u: URL, separate: Bool = false) -> Tab {
        for old in tabs where old.parked { old.web.navigationDelegate = nil; old.web.uiDelegate = nil; old.window.delegate = nil }
        tabs.removeAll { $0.parked }                                 // 之前收起来的最后一个窗口：既然开了新的，就不留了
        let host = separate ? nil : (front.flatMap { t in tabs.contains { $0 === t } ? t : nil } ?? tabs.last)
        var frame = host?.window.frame ?? startFrame()
        if host == nil, let other = tabs.last { frame = other.window.frame.offsetBy(dx: 26, dy: -26) }
        let t = Tab(app: self, frame: frame)
        let alone = tabs.isEmpty
        tabs.append(t)
        if let host {
            host.window.addTabbedWindow(t.window, ordered: .above)
        } else if !alone {                                           // 「新窗口」：这一次不让系统把它并进已有的窗口
            t.window.tabbingMode = .disallowed
            DispatchQueue.main.async { t.window.tabbingMode = .preferred }
        }
        t.show(u)
        present(t)
        return t
    }

    /// 把已经开着的一页拿到前面，并确认服务在跑。它还盖着「服务没有起来」、服务现在又好了：替人点一次「重试」。别的时候不重新载入。
    func revisit(_ t: Tab) {
        present(t)
        server.ensure { [weak t] ok in if ok, let t, t.status.mode == .failed { t.again() } }
    }

    func present(_ t: Tab) {
        t.parked = false
        Desk.raise(t.window)
        front = t
        Desk.activate()
    }

    func closed(_ t: Tab) {
        let others = tabs.filter { $0 !== t && !$0.parked }
        if others.isEmpty && t.isPage && t.ready && !leaving { t.parked = true; return t.flush {} }      // 最后一个窗口只是收起来，读到哪里都留着
        tabs.removeAll { $0 === t }
        if front === t { front = others.last }
        if let o = t.opener, others.contains(where: { $0 === o }), !leaving { DispatchQueue.main.async { Desk.raise(o.window) } }
        t.flush { t.web.navigationDelegate = nil; t.web.uiDelegate = nil; t.window.delegate = nil }
    }

    func moved(_ t: Tab) {
        guard launched, t.window.isVisible, !t.window.styleMask.contains(.fullScreen) else { return }
        Settings.frame = t.window.frame
    }

    private func startFrame() -> NSRect {
        let screens = NSScreen.screens.map { $0.visibleFrame }
        if let r = Settings.frame, r.width >= 640, r.height >= 420,
           screens.contains(where: { $0.intersection(r).width >= 120 && $0.intersection(r).height >= 80 }) { return r }
        let v = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let w = min(1360, v.width - 80), h = min(940, v.height - 40)                 // 够宽，目录、正文、批注三栏都摆得下
        return NSRect(x: v.midX - w / 2, y: v.midY - h / 2, width: w, height: h)
    }

    /// 菜单动作作用在哪一页上。
    var current: Tab? {
        let w = NSApp.mainWindow ?? NSApp.keyWindow
        return tabs.first { $0.window === w && !$0.parked } ?? front.flatMap { $0.parked ? nil : $0 }
    }

    // MARK: 菜单里的动作

    @objc func newTab(_ s: Any?) { add(Config.url("/")) }
    @objc func newWindow(_ s: Any?) { add(Config.url("/"), separate: true) }
    @objc func newWindowForTab(_ s: Any?) { newTab(s) }               // 标签栏右边的「＋」
    @objc func pick(_ s: Any?) {
        let p = NSOpenPanel()
        p.allowedContentTypes = ["md", "markdown"].compactMap { UTType(filenameExtension: $0) }
        p.allowsMultipleSelection = true; p.message = "选一个 Markdown 文件"
        Desk.activate()
        Desk.choose(p, nil) { urls in if !urls.isEmpty { self.openFiles(urls.map { $0.path }) } }
    }
    @objc func inBrowser(_ s: Any?) { if let u = current?.web.url { Desk.outside(u) } }
    @objc func exportPDF(_ s: Any?) {
        guard let t = current, t.ready else { return }
        let p = NSSavePanel()
        p.allowedContentTypes = [.pdf]; p.canCreateDirectories = true
        p.nameFieldStringValue = t.window.title.replacingOccurrences(of: "/", with: "-") + ".pdf"
        Desk.choose(p, t.window) { urls in
            guard let u = urls.first else { return }
            DispatchQueue.main.async { t.exportPDF(to: u) { ok in if !ok { self.alert("没能导出 PDF", u.path) } } }
        }
    }
    @objc func printPage(_ s: Any?) { current?.printPage() }
    /// 查找用页面自己的「查找或跳转」（和 ⌘K 一样）：它连收起来的题目、解答和批注都找得到，系统的查找栏找不到。
    @objc func find(_ s: Any?) {
        guard let t = current, t.ready, t.doc != nil else { return }
        t.window.makeFirstResponder(t.web)
        t.web.evaluateJavaScript("document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',metaKey:true,bubbles:true,cancelable:true}))", completionHandler: nil)
    }
    @objc func reload(_ s: Any?) { current?.reload() }
    @objc func back(_ s: Any?) { current?.web.goBack() }
    @objc func forward(_ s: Any?) { current?.web.goForward() }
    @objc func zoomIn(_ s: Any?) { zoom(Settings.zoom + 0.1) }
    @objc func zoomOut(_ s: Any?) { zoom(Settings.zoom - 0.1) }
    @objc func zoomReset(_ s: Any?) { zoom(1); tabs.forEach { $0.web.magnification = 1 } }
    private func zoom(_ z: Double) {
        let v = min(3, max(0.5, (z * 100).rounded() / 100))
        Settings.zoom = v
        tabs.forEach { $0.web.pageZoom = v }
    }
    @objc func toggleBrowser(_ s: Any?) { Settings.browser.toggle() }
    @objc func about(_ s: Any?) {
        let tool = server.version.isEmpty ? "" : "工具版本 \(server.version)。"
        let note = NSAttributedString(string: tool + "上面是窗口这一层自己的版本，和工具版本分开算。\n只在本机运行，不联网。",
                                      attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.secondaryLabelColor])
        Desk.activate()
        Desk.about([.credits: note])
    }

    func validateMenuItem(_ m: NSMenuItem) -> Bool {
        switch m.action {
        case #selector(toggleBrowser(_:)): m.state = Settings.browser ? .on : .off; return true
        case #selector(back(_:)): return current?.web.canGoBack == true
        case #selector(forward(_:)): return current?.web.canGoForward == true
        case #selector(reload(_:)): return current != nil
        case #selector(find(_:)): return current?.ready == true && current?.doc != nil      // 页面自己的搜索只在开着文件时有；首页上没有东西可找
        case #selector(inBrowser(_:)), #selector(exportPDF(_:)), #selector(printPage(_:)),
             #selector(zoomIn(_:)), #selector(zoomOut(_:)), #selector(zoomReset(_:)): return current?.ready == true
        default: return true
        }
    }

    // MARK: 小工具

    /// 服务起不来，又没有窗口可以摆原因的时候。
    private func down() { alert("服务没有起来", server.reason + "\n日志在 " + Config.logShown) }
    /// 运行一条 mdnote 命令。一条跑完才跑下一条：一次交过来几个文件时，几条命令要是同时去登记文件，
    /// 会互相盖掉（登记是把 files.json 读出来、改、整份写回），结果只有一个文件打得开。
    private let oneByOne = DispatchQueue(label: "mdnote.cli")
    private func cli(_ args: [String], _ done: @escaping (String) -> Void) {
        guard let py = Config.python else { return done("这台 Mac 上没找到 python3。") }
        oneByOne.async {
            let p = Process(), o = Pipe()
            p.executableURL = URL(fileURLWithPath: py); p.arguments = [Config.script] + args
            p.standardInput = FileHandle.nullDevice; p.standardOutput = o; p.standardError = o
            var t = ""
            do { try p.run(); t = String(decoding: o.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self); p.waitUntilExit() } catch { t = error.localizedDescription }
            DispatchQueue.main.async { done(t) }
        }
    }
    func alert(_ a: String, _ b: String) {
        let x = NSAlert(); x.messageText = a; x.informativeText = String(b.prefix(600))
        Desk.activate(); Desk.alert(x)
    }

    // MARK: 菜单

    private func menu() {
        let bar = NSMenu()
        func sub(_ title: String) -> NSMenu { let i = NSMenuItem(), m = NSMenu(title: title); i.submenu = m; bar.addItem(i); return m }
        @discardableResult
        func add(_ m: NSMenu, _ title: String, _ action: Selector?, _ key: String = "", _ mods: NSEvent.ModifierFlags = .command, mine: Bool = false) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            if mine { i.target = self }                              // 其余的不指定对象：系统会交给正在用的那个视图（网页）
            m.addItem(i); return i
        }
        let a = sub(Config.name)
        add(a, "关于 \(Config.name)", #selector(about(_:)), mine: true)
        a.addItem(.separator())
        add(a, "总是在浏览器里打开", #selector(toggleBrowser(_:)), mine: true)
        a.addItem(.separator())
        add(a, "隐藏 \(Config.name)", #selector(NSApplication.hide(_:)), "h")
        add(a, "隐藏其他", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        add(a, "全部显示", #selector(NSApplication.unhideAllApplications(_:)))
        a.addItem(.separator())
        add(a, "退出 \(Config.name)（服务也会停）", #selector(NSApplication.terminate(_:)), "q")

        let f = sub("文件")
        add(f, "新标签页", #selector(newTab(_:)), "t", mine: true)
        add(f, "新窗口", #selector(newWindow(_:)), "n", mine: true)
        add(f, "打开 MD 文件…", #selector(pick(_:)), "o", mine: true)
        f.addItem(.separator())
        add(f, "在浏览器里打开", #selector(inBrowser(_:)), "b", [.command, .shift], mine: true)
        f.addItem(.separator())
        add(f, "导出 PDF…", #selector(exportPDF(_:)), "e", [.command, .shift], mine: true)
        add(f, "打印…", #selector(printPage(_:)), "p", mine: true)
        f.addItem(.separator())
        add(f, "关闭", #selector(NSWindow.performClose(_:)), "w")

        // 这几项必须是系统的标准动作：⌘C、⌘V、⌘A、贴图，还有输入框里的 ⌘Z，都靠它们送到网页。
        // 页面自己的 ⌘Z（输入框外）和 ⌘K 不受影响：按键先到网页，网页不处理才轮到菜单。
        let e = sub("编辑")
        add(e, "撤销", Selector(("undo:")), "z")
        add(e, "重做", Selector(("redo:")), "z", [.command, .shift])
        e.addItem(.separator())
        add(e, "剪切", #selector(NSText.cut(_:)), "x")
        add(e, "拷贝", #selector(NSText.copy(_:)), "c")
        add(e, "粘贴", #selector(NSText.paste(_:)), "v")
        add(e, "全选", #selector(NSText.selectAll(_:)), "a")
        e.addItem(.separator())
        add(e, "查找…", #selector(find(_:)), "f", mine: true)

        let v = sub("显示")
        add(v, "重新载入", #selector(reload(_:)), "r", mine: true)
        add(v, "后退", #selector(back(_:)), "[", mine: true)
        add(v, "前进", #selector(forward(_:)), "]", mine: true)
        v.addItem(.separator())
        add(v, "放大", #selector(zoomIn(_:)), "+", mine: true)
        let eq = add(v, "放大", #selector(zoomIn(_:)), "=", mine: true)      // 不按 Shift 的 ⌘= 也算放大
        eq.isHidden = true; eq.allowsKeyEquivalentWhenHidden = true
        add(v, "缩小", #selector(zoomOut(_:)), "-", mine: true)
        add(v, "实际大小", #selector(zoomReset(_:)), "0", mine: true)

        let w = sub("窗口")
        add(w, "最小化", #selector(NSWindow.performMiniaturize(_:)), "m")
        add(w, "缩放", #selector(NSWindow.performZoom(_:)))
        w.addItem(.separator())
        add(w, "前置全部窗口", #selector(NSApplication.arrangeInFront(_:)))
        NSApp.windowsMenu = w
        NSApp.mainMenu = bar
    }

    func applicationDockMenu(_ s: NSApplication) -> NSMenu? {
        let m = NSMenu()
        m.addItem(withTitle: "新窗口", action: #selector(newWindow(_:)), keyEquivalent: "").target = self
        m.addItem(withTitle: "打开 MD 文件…", action: #selector(pick(_:)), keyEquivalent: "").target = self
        m.addItem(.separator())
        let b = m.addItem(withTitle: "总是在浏览器里打开", action: #selector(toggleBrowser(_:)), keyEquivalent: "")
        b.target = self; b.state = Settings.browser ? .on : .off
        return m
    }
}

let delegate = App()
#if MDNOTE_TEST
TestHook.install(delegate)                                           // 只有测试用的那一份才有，见 tests/app.swift。平时安静地跑：不上 Dock、不到最前面
#else
NSApplication.shared.setActivationPolicy(.regular)
#endif
NSApplication.shared.delegate = delegate
signal(SIGTERM, SIG_IGN)
let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
term.setEventHandler { delegate.leave() }
term.resume()
NSApplication.shared.run()
