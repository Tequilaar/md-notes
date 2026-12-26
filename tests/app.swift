// 只编进测试用的那一份应用（「MD 批注 Test」，标识 local.md-notes.test），正式的那一份里没有这个文件。
// tests/app.sh 用环境变量 MDNOTE_TEST_SCENARIO 选一段来跑；结果一行一行写到 MDNOTE_TEST_OUT，然后正常退出应用。
//
// 平时是「安静」地跑，不打扰正在用电脑的人（开关是 MDNOTE_TEST_FRONT：不设就是安静）：
//   · 应用不上 Dock，系统也不许它到最前面（.prohibited）。有谁想把它叫到最前面，只记一笔，不照办。
//   · 窗口几乎全透明（不透明度 0.01）、点不到、排在所有窗口后面，不会成为当前窗口。
//   · 提示框、对话框、选文件和打印的面板、「关于」、浏览器、访达，都只记下来不摆出来，由测试替人回答。
//   · 不读也不写系统的剪贴板；不发系统级的按键和鼠标（按键是直接交给窗口的）。
//   · 应用启动的服务在演练模式（MDNOTE_OPEN_DRYRUN、MDNOTE_PICK_FAKE，由 tests/app.sh 设好，没设就不肯跑）：
//     页面上「在 Finder 里显示」「打开别的 MD 文件…」是服务去做的，演练时它只应一声，不打开访达、不弹选文件的面板。
//   · 隐藏、最小化、缩放、全屏、前置全部窗口这几个系统自带的动作不经过 app/Desk.swift，所以在这里直接拦住：谁叫都不照办，只记一笔。
// 要窗口真的在最前面、或者真的要用剪贴板才测得了的那几项（下面的 needFront）只在 MDNOTE_TEST_FRONT=1 时跑。
// 那时窗口会出现在屏幕上并拿走键盘，所以要先问过正在用电脑的人。
import AppKit
import Carbon.HIToolbox
import PDFKit
import UniformTypeIdentifiers
import WebKit

/// 测试用的应用对象。安静时：谁想把应用叫到最前面都不照办；网页没处理、退回来的按键只记下来（平时接下来轮到菜单）。
final class TestApplication: NSApplication {
    var quiet = true
    var asked = 0                                                      // 有谁想把应用叫到最前面，没有照办。应用自己的那几处已经换成只记下来，剩下的是系统叫的（比如交文件过来时）
    var came = 0                                                       // 应用真的到了最前面几次。安静时应该一直是 0
    var back: [NSEvent] = []                                           // 网页没处理、退回给应用的按键
    var stuck = false                                                  // 装作正常的退出走不通（平时是有对话框挡着的时候）
    var held = 0                                                       // 隐藏、显示、前置全部窗口：安静时不照办，记在这里
    override func hide(_ sender: Any?) { if quiet { held += 1 } else { super.hide(sender) } }
    override func hideOtherApplications(_ sender: Any?) { if quiet { held += 1 } else { super.hideOtherApplications(sender) } }      // 照办的话会把用户正在用的程序全藏起来
    override func unhideAllApplications(_ sender: Any?) { if quiet { held += 1 } else { super.unhideAllApplications(sender) } }
    override func arrangeInFront(_ sender: Any?) { if quiet { held += 1 } else { super.arrangeInFront(sender) } }
    override func activate(ignoringOtherApps flag: Bool) { if quiet { refuse() } else { super.activate(ignoringOtherApps: flag) } }
    override func activate() { if quiet { refuse() } else { super.activate() } }
    private func refuse() {                                            // 记下是谁叫的，好查
        asked += 1
        print("  有谁想把应用叫到最前面，没有照办：" + Thread.callStackSymbols.dropFirst(2).prefix(2).map { $0.split(separator: " ", omittingEmptySubsequences: true).dropFirst(3).joined(separator: " ") }.joined(separator: " ← "))
    }
    override func sendEvent(_ e: NSEvent) {
        if e.type == .keyDown { Trace.add("应用收到按键") }
        if quiet && e.type == .keyDown { back.append(e) } else { super.sendEvent(e) }
    }
    override func sendAction(_ action: Selector, to target: Any?, from sender: Any?) -> Bool {
        let r = super.sendAction(action, to: target, from: sender)
        Trace.add("动作 \(NSStringFromSelector(action)) \(r ? "有人接" : "没人接")")
        return r
    }
    override func terminate(_ sender: Any?) { if !stuck { super.terminate(sender) } }
}

/// 安静时的窗口：几乎全透明、点不到，不会成为当前窗口；被别的窗口挡住时里面的页面照常跑。
final class QuietWindow: NSWindow {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
    override init(contentRect: NSRect, styleMask: NSWindow.StyleMask, backing: NSWindow.BackingStoreType, defer flag: Bool) {
        super.init(contentRect: contentRect, styleMask: styleMask, backing: backing, defer: flag)
        alphaValue = 0.01; ignoresMouseEvents = true; hasShadow = false
    }
    /// 最小化会在 Dock 里多出一个小图，全屏会把屏幕切走，缩放会改窗口的大小：都不照办，只记一笔。
    nonisolated(unsafe) static var held = 0
    override func miniaturize(_ sender: Any?) { QuietWindow.held += 1 }
    override func performMiniaturize(_ sender: Any?) { QuietWindow.held += 1 }
    override func zoom(_ sender: Any?) { QuietWindow.held += 1 }
    override func performZoom(_ sender: Any?) { QuietWindow.held += 1 }
    override func toggleFullScreen(_ sender: Any?) { QuietWindow.held += 1 }
    override var contentView: NSView? { didSet { (contentView?.subviews ?? []).compactMap { $0 as? WKWebView }.forEach(QuietWindow.awake) } }
    /// 选中一长段字时，系统会在旁边摆出「写作工具」的小图标：一个不透明、点得到的小窗口，在测试进程名下。
    /// 网页视图的「不要写作工具」设置拦不住它（试过），所以让系统「过一会儿摆出图标」那一步什么都不做。
    /// 用的是系统没有公开的类；哪天它改了名字，这里就不起作用，下面「冒出不透明窗口」的检查会如实报出来。
    static func noWritingTools() {
        dlopen("/System/Library/PrivateFrameworks/WritingToolsUI.framework/WritingToolsUI", RTLD_LAZY)
        guard let c: AnyClass = NSClassFromString("WTWritingTools"),
              let m = class_getInstanceMethod(c, NSSelectorFromString("scheduleShowAffordanceForSelectionRect:ofView:forDelegate:")) else { return }
        let nothing: @convention(block) (AnyObject, NSRect, AnyObject?, AnyObject?) -> Void = { _, _, _, _ in }
        method_setImplementation(m, imp_implementationWithBlock(nothing))
    }
    /// 页面被挡住时 WebKit 会把它当成看不见的，放慢甚至停掉里面的定时和重画。测试的窗口总是被挡着，所以关掉这个判断。
    static func awake(_ web: WKWebView) {
        let s = NSSelectorFromString("_setWindowOcclusionDetectionEnabled:")
        guard web.responds(to: s), let m = web.method(for: s) else { return }
        unsafeBitCast(m, to: (@convention(c) (AnyObject, Selector, Bool) -> Void).self)(web, s, false)
    }
}

/// 到最前面那一组没过时查原因用：一个按键都问过谁、谁说「我处理了」。只记不改；安静时不装。
@MainActor enum Trace {
    static var on = false, lines: [String] = [], t0 = 0.0
    static func start() { lines = []; t0 = ProcessInfo.processInfo.systemUptime }
    static func add(_ s: String) { if on { lines.append("\(Int((ProcessInfo.processInfo.systemUptime - t0) * 1000))毫秒 \(s)") } }
    static func take() -> String { let s = lines.joined(separator: "；"); lines = []; return s.isEmpty ? "什么也没记到" : s }
    static var staged = 0
    /// 一步一步装：1 只记应用收到的按键和送出的动作；2 再记菜单；3 再记窗口；4 再记网页视图。
    static func stage(_ n: Int) {
        on = true
        if n >= 2 && staged < 2 { swap(NSMenu.self, NSSelectorFromString("performKeyEquivalent:"), #selector(NSMenu.mdt_menuPerformKeyEquivalent(with:))) }
        if n >= 3 && staged < 3 { swap(NSWindow.self, NSSelectorFromString("performKeyEquivalent:"), #selector(NSWindow.mdt_performKeyEquivalent(with:))) }
        if n >= 4 && staged < 4 {
            swap(WKWebView.self, NSSelectorFromString("performKeyEquivalent:"), #selector(WKWebView.mdt_webPerformKeyEquivalent(with:)))
            swap(WKWebView.self, NSSelectorFromString("keyDown:"), #selector(WKWebView.mdt_webKeyDown(with:)))
        }
        staged = max(staged, n)
    }
    static func hook() { stage(4) }
    /// 把 c 的 a 换成 b，b 里再叫 b 就是原来的 a。a 是从上一级继承来的也行：先给 c 自己加一份，不动上一级的。
    private static func swap(_ c: AnyClass, _ a: Selector, _ b: Selector) {
        guard let m1 = class_getInstanceMethod(c, a), let m2 = class_getInstanceMethod(c, b) else { return }
        if class_addMethod(c, a, method_getImplementation(m2), method_getTypeEncoding(m2)) {
            class_replaceMethod(c, b, method_getImplementation(m1), method_getTypeEncoding(m1))
        } else { method_exchangeImplementations(m1, m2) }
    }
}
extension NSWindow {
    @MainActor @objc dynamic func mdt_performKeyEquivalent(with e: NSEvent) -> Bool {
        let r = mdt_performKeyEquivalent(with: e)
        Trace.add("窗口 \(type(of: self))\(self === NSApp.keyWindow ? "（当前窗口）" : "") 答 \(r)")
        return r
    }
}
extension NSMenu {
    @MainActor @objc dynamic func mdt_menuPerformKeyEquivalent(with e: NSEvent) -> Bool {
        let r = mdt_menuPerformKeyEquivalent(with: e)
        Trace.add("菜单\(self === NSApp.mainMenu ? "栏" : "「\(title)」") 答 \(r)")
        return r
    }
}
extension WKWebView {
    @MainActor @objc dynamic func mdt_webPerformKeyEquivalent(with e: NSEvent) -> Bool {
        let r = mdt_webPerformKeyEquivalent(with: e)
        Trace.add("网页视图 答 \(r)")
        return r
    }
    @MainActor @objc dynamic func mdt_webKeyDown(with e: NSEvent) { Trace.add("网页视图收到普通按键"); mdt_webKeyDown(with: e) }
}

@MainActor
final class TestHook {
    static var shared: TestHook?
    nonisolated(unsafe) static var plug: Int32 = -1                    // 「端口被占」那一段用来占住端口的套接字
    let app: App, me: TestApplication
    let env = ProcessInfo.processInfo.environment
    var ok = 0, bad = 0
    var out: [String] = []
    // 记下来的：本来要摆到屏幕上、交给别的程序的东西
    var opened: [URL] = [], refused: [URL] = [], revealed: [URL] = []
    var raised: [NSWindow] = [], activations = 0                       // 应用要过几次「把窗口拿到前面」「到最前面去」
    var alerts: [(String, String)] = []
    var abouts: [[NSApplication.AboutPanelOptionKey: Any]] = []
    struct Ask { let text: String; let buttons: [String]; let field: NSTextField?; let window: NSWindow; let done: (NSApplication.ModalResponse) -> Void }
    var asks: [Ask] = []                                               // 贴在窗口上等人回答的对话框
    var panels: [(NSSavePanel, NSWindow?)] = [], answers: [[URL]] = [] // 选文件、选保存位置的面板；测试替人选好的答案
    var prints: [NSPrintOperation] = []
    var loud: [String] = []                                            // 安静时冒出来的不透明窗口。应该一直是空的
    var downs = 0, undos = 0                                           // 应用收到几次「按下」、窗口做了几次撤销（查按键走到哪一步用）
    var restore: (() -> Void)?                                         // 把剪贴板放回原样（测真的拷贝粘贴时才有）
    var covered: Set<String> = []
    var dir: String { env["MDNOTE_TEST_DIR"] ?? "" }
    var scenario: String { env["MDNOTE_TEST_SCENARIO"] ?? "" }

    /// 要窗口真的在最前面、成为当前窗口，或者真的要用系统剪贴板才测得了的那几项，后面是安静时为什么测不了。
    /// 只在 MDNOTE_TEST_FRONT=1 时跑（场景 front）；平时只报有几项没测。
    static let needFront: [(String, String)] = [
        ("点图标（open -a）：应用到了最前面，窗口成了当前窗口", "这一项测的就是「到最前面」本身。安静时只能核对应用提出了这个要求"),
        ("窗口成为当前窗口后，正在用的视图是网页，能直接按键", "要窗口真的成为当前窗口，系统才会走到这一步"),
        ("编辑 › 全选，由系统去找对象：页面上的字都选中了", "不指定对象的菜单项，系统是从当前窗口里找对象的。安静时没有当前窗口，只能把动作直接交给网页"),
        ("编辑 › 拷贝：选中的字到了剪贴板", "要读系统的剪贴板"),
        ("编辑 › 粘贴：字进了输入框", "要写、要读系统的剪贴板"),
        ("编辑 › 粘贴一张图：页面收到了图片", "要写、要读系统的剪贴板。安静时用页面里合成的粘贴事件代替"),
        ("按 ⌘K，从应用收到按键开始：页面自己的搜索拿到了光标", "真的按键是系统先交给应用、应用再交给当前窗口的。安静时没有当前窗口，从窗口那一步开始测"),
        ("输入框里按 ⌘Z：撤销的是刚打的字", "网页不处理的按键退回应用后，是菜单把「撤销」交给当前窗口的。安静时只能分两半测：按键退回来了；把「撤销」直接交给窗口有效"),
        ("输入框里用 编辑 › 撤销：一样", "同上，菜单从当前窗口里找对象"),
        ("输入框外按 ⌘Z，从应用收到按键开始：页面撤销了那次改动", "同 ⌘K，真的按键要先经过应用和当前窗口"),
        ("打印…：系统的打印面板真的贴在窗口上，取消后收起来", "面板要摆到屏幕上。安静时只核对要摆出来的是带面板、分页的打印"),
        ("页面问「确定 / 取消」：对话框真的出来，点确定后页面收到了", "对话框要摆到屏幕上。安静时由测试直接回答"),
        ("有对话框开着时被 kill：服务停好了再退", "对话框要摆到屏幕上。安静时用「正常的退出走不通」来代替"),
    ]

    nonisolated static func install(_ app: App) {
        let env = ProcessInfo.processInfo.environment
        let front = env["MDNOTE_TEST_FRONT"] == "1"
        // 这一份只许对着临时的数据文件夹和端口跑，免得碰到真的笔记；要到最前面的那一组只在明说了的时候跑
        // 服务也要在演练模式：不然页面上「在 Finder 里显示」「打开别的 MD 文件…」会真的打开访达、弹出选文件的面板
        guard let s = env["MDNOTE_TEST_SCENARIO"], env["MDNOTE_DATA"] != nil, env["MDNOTE_TEST_OUT"] != nil, env["MDNOTE_APP_PREFS"] != nil, Config.port != 8802, front == (s == "front"),
              env["MDNOTE_OPEN_DRYRUN"] == "1", env["MDNOTE_PICK_FAKE"] == "" else {
            FileHandle.standardError.write(Data("这是测试用的应用，只能由 tests/app.sh 启动。\n".utf8)); exit(64)
        }
        setvbuf(stdout, nil, _IOLBF, 0)
        if s == "port" {                                              // 只看端口这一个设置：不开窗口、不起服务，写下结果就退出
            let good = (1...65535).contains(Config.port)              // 不对的端口拼不出地址，所以先看端口再拼
            try? "port=\(Config.port) url=\(good ? Config.url("/api/ping").absoluteString : "-")\n".write(toFile: env["MDNOTE_TEST_OUT"]!, atomically: true, encoding: .utf8)
            exit(0)
        }
        if s == "blocked" {                                           // 在应用去找服务之前先把端口占住（占着不应答）
            plug = socket(AF_INET, SOCK_STREAM, 0)
            var on: Int32 = 1
            setsockopt(plug, SOL_SOCKET, SO_REUSEADDR, &on, socklen_t(MemoryLayout<Int32>.size))      // 上一段的服务刚退，端口还在冷却
            var a = sockaddr_in(); a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size); a.sin_family = sa_family_t(AF_INET)
            a.sin_port = in_port_t(Config.port).bigEndian; a.sin_addr.s_addr = inet_addr("127.0.0.1")
            let r = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(plug, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } }
            if r != 0 || listen(plug, 8) != 0 { FileHandle.standardError.write(Data("占不住端口\n".utf8)); exit(65) }
        }
        MainActor.assumeIsolated {
            let me = TestApplication.shared as! TestApplication       // 要赶在别处用到 NSApplication.shared 之前，应用对象才是这一种
            me.quiet = !front
            // 安静时是「不许到最前面」这一档（测试用的那一份启动时就是，见 app/build.sh 的 LSBackgroundOnly），这里再明说一遍。
            // 光是「不上 Dock」（.accessory）不够：最前面的程序退出、隐藏时，系统照样会挑中它（tests/wk.swift 2026-12-26 遇到过一次）。
            me.setActivationPolicy(front ? .regular : .prohibited)
            let h = TestHook(app, me); shared = h
            h.wire()
            DispatchQueue.main.async { MainActor.assumeIsolated { _ = Task { @MainActor in await h.run(s) } } }
            DispatchQueue.main.asyncAfter(deadline: .now() + 170) { MainActor.assumeIsolated { h.check("没有超时", false); h.finish() } }
        }
    }
    init(_ app: App, _ me: TestApplication) { self.app = app; self.me = me }

    /// 万一被系统推到了最前面：把位置交给本来该轮到的程序（屏幕上最靠前的那个别人的普通窗口的主人；一个都没有就交给访达）。
    static func passOn() {
        let me = ProcessInfo.processInfo.processIdentifier
        let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        var next: NSRunningApplication? = nil
        for x in list {
            guard (x[kCGWindowLayer as String] as? Int) == 0, let pid = x[kCGWindowOwnerPID as String] as? pid_t, pid != me,
                  (x[kCGWindowAlpha as String] as? Double ?? 1) > 0.05,
                  let r = NSRunningApplication(processIdentifier: pid), r.activationPolicy == .regular, !r.isHidden else { continue }
            next = r; break
        }
        guard let to = next ?? NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.finder").first else { NSApp.deactivate(); return }
        NSApp.yieldActivation(to: to); to.activate(from: .current, options: [])
    }

    /// 把应用往屏幕上摆东西的那几个口子（app/Desk.swift）换掉。浏览器、邮件、访达两种跑法都只记下来；其余的只在安静时换。
    func wire() {
        Desk.outside = { self.opened.append($0) }
        Desk.refused = { self.refused.append($0) }
        Desk.reveal = { self.revealed.append($0) }
        NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: nil) { _ in
            MainActor.assumeIsolated { self.me.came += 1; if self.me.quiet { TestHook.passOn() } }      // 安静时万一到了最前面：马上让给本来该轮到的程序，并算这一段不对
        }
        guard me.quiet else {
            NSEvent.addLocalMonitorForEvents(matching: .keyDown) { e in self.downs += 1; return e }
            NotificationCenter.default.addObserver(forName: .NSUndoManagerWillUndoChange, object: nil, queue: nil) { _ in MainActor.assumeIsolated { self.undos += 1; Trace.add("撤销开始") } }
            return
        }
        Desk.window = QuietWindow.self
        QuietWindow.noWritingTools()
        if env["MDNOTE_TEST_TRACE"] == "1" { Trace.hook() }             // 只为确认记录器本身不碍事：安静地带着它跑一遍
        Desk.raise = { w in
            self.raised.append(w)
            if let g = w.tabGroup, g.windows.count > 1 { g.selectedWindow = w }
            w.orderBack(nil)                                           // 要在屏幕上页面才会排版，但排在所有窗口后面
        }
        Desk.activate = { self.activations += 1 }
        Desk.alert = { self.alerts.append(($0.messageText, $0.informativeText)) }
        Desk.sheet = { a, w, done in self.asks.append(Ask(text: a.messageText, buttons: a.buttons.map { $0.title }, field: a.accessoryView as? NSTextField, window: w, done: done)) }
        Desk.choose = { p, w, done in self.panels.append((p, w)); done(self.answers.isEmpty ? [] : self.answers.removeFirst()) }
        Desk.about = { self.abouts.append($0) }
        let real = Desk.print
        Desk.print = { op, w, done in
            self.prints.append(op)
            if op.showsPrintPanel { done(false) } else { op.showsProgressPanel = false; real(op, w, done) }      // 带面板的不做，当作人点了取消；存成文件的照做，不显示进度
        }
        // 多一道保险：不管哪里冒出来一个不透明的窗口，马上弄成透明的，并算这一段不对
        NotificationCenter.default.addObserver(forName: NSWindow.didUpdateNotification, object: nil, queue: nil) { n in
            MainActor.assumeIsolated {
                guard let w = n.object as? NSWindow, w.isVisible, w.alphaValue > 0.011 else { return }
                self.loud.append("\(type(of: w))「\(w.title)」"); w.alphaValue = 0.01; w.ignoresMouseEvents = true
            }
        }
    }

    // MARK: 工具

    func say(_ s: String) { print(s); out.append(s) }
    func check(_ n: String, _ c: Bool, _ x: Any? = nil) { if c { ok += 1; print("  好  \(n)") } else { bad += 1; say("FAIL \(n) \(x.map { "\($0)" } ?? "")") } }
    func nap(_ ms: UInt64) async { try? await Task.sleep(nanoseconds: ms * 1_000_000) }
    func until(_ sec: Double = 10, _ c: () async -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(sec)
        while Date() < end { if await c() { return true }; await nap(50) }
        return await c()
    }
    /// 在页面里运行一段脚本。页面卡住（比如有对话框没答）时不一直等，20 秒后当作没有结果。
    func js(_ t: Tab, _ s: String) async -> Any? {
        await withCheckedContinuation { (k: CheckedContinuation<Any?, Never>) in
            var open = true
            t.web.callAsyncJavaScript("return await (async()=>{\(s)})()", arguments: [:], in: nil, in: .page) { r in
                guard open else { return }
                open = false
                switch r {
                case .success(let v): k.resume(returning: v is NSNull ? nil : v)
                case .failure(let e): self.say("JS 出错 \((e as NSError).userInfo["WKJavaScriptExceptionMessage"] ?? e.localizedDescription)：\(s.prefix(100))"); k.resume(returning: nil)
                }
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 20) { if open { open = false; self.say("JS 没有回应：\(s.prefix(100))"); k.resume(returning: nil) } }
        }
    }
    func text(_ t: Tab, _ s: String) async -> String { await js(t, s) as? String ?? "" }
    func num(_ t: Tab, _ s: String) async -> Double { (await js(t, s) as? NSNumber)?.doubleValue ?? -1 }
    /// 写下结果。quit 为 false 时不退出，留给 tests/app.sh 从外面结束它。
    func finish(quit: Bool = true) {
        restore?()
        if me.quiet {
            let cur = NSApp.windows.filter { $0.isKeyWindow || $0.isMainWindow }.count
            check("这一段没有打扰人：应用没到过最前面，没有不透明的窗口，没有窗口成为当前窗口", me.came == 0 && loud.isEmpty && cur == 0,
                  "到最前面 \(me.came) 次（另有 \(me.asked) 次被叫去，没有照办），不透明的窗口 \(loud)，当前窗口 \(cur) 个")
        }
        say("RESULT \(scenario) ok=\(ok) bad=\(bad) front=\(me.quiet ? Self.needFront.count : 0)")
        try? (out.joined(separator: "\n") + "\n").write(toFile: env["MDNOTE_TEST_OUT"]!, atomically: true, encoding: .utf8)
        if quit { app.leave() }
    }
    func sh(_ exe: String, _ args: [String], env more: [String: String] = [:]) async -> String {
        await withCheckedContinuation { k in
            DispatchQueue.global().async {
                let p = Process(), o = Pipe()
                p.executableURL = URL(fileURLWithPath: exe); p.arguments = args
                p.environment = ProcessInfo.processInfo.environment.merging(more) { $1 }
                p.standardInput = FileHandle.nullDevice; p.standardOutput = o; p.standardError = o
                var t = ""
                do { try p.run(); t = String(decoding: o.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self); p.waitUntilExit() } catch { t = "\(error)" }
                k.resume(returning: t.trimmingCharacters(in: .whitespacesAndNewlines))
            }
        }
    }
    /// 运行 mdnote 命令。它要打开东西时用的是 tests/app.sh 放的假 open：交给应用的那一种真的交出去（不让应用到前面），别的只记下来。
    func cli(_ args: [String]) async -> String {
        // 应用自己的环境是演练模式（给它启动的服务用的）；这条命令要真的走到「打开」那一步，所以这里把演练关掉，接着的是那个假 open
        await sh(Config.python ?? "/usr/bin/python3", [Config.script] + args, env: ["MDNOTE_APP": Bundle.main.bundlePath, "MDNOTE_OPEN_DRYRUN": "", "PATH": (env["MDNOTE_TEST_BIN"] ?? "") + ":/usr/bin:/bin"])
    }
    /// 系统那条路：Finder 的「打开方式」、把文件拖到图标上、点 Dock 图标，都是系统这样把事情交给应用的。-g：不让应用到前面。
    func handOver(_ what: [String]) async { _ = await sh("/usr/bin/open", ["-g", "-a", Bundle.main.bundlePath] + what) }
    /// 按名字找菜单项。「撤销」「重做」系统会跟着内容改名（比如「撤销键入」），所以这两项认开头。
    func item(_ menu: String, _ title: String) -> NSMenuItem? {
        let all = NSApp.mainMenu?.items.first { $0.submenu?.title == menu }?.submenu?.items ?? []
        return all.first { $0.title == title } ?? (["撤销", "重做"].contains(title) ? all.first { $0.title.hasPrefix(title) } : nil)
    }
    /// 查问题用：编辑菜单前两项现在的名字和能不能用，窗口的撤销记录是什么状态。
    func undoState(_ t: Tab) -> String {
        let two = (NSApp.mainMenu?.items.first { $0.submenu?.title == "编辑" }?.submenu?.items.prefix(2) ?? []).map { "\($0.title)(\($0.isEnabled ? "可用" : "不可用"))" }
        let u = t.window.firstResponder?.undoManager
        return "\(two) 可撤销=\(u?.canUndo ?? false) 可重做=\(u?.canRedo ?? false)"
    }
    /// 应用在最前面、这一页是当前窗口（只有 MDNOTE_TEST_FRONT=1 那一组才会成立）。
    func front(_ t: Tab) -> Bool { NSApp.isActive && t.window.isKeyWindow }
    /// 不指定对象的菜单项，动作会落到谁身上：照系统的办法，从窗口里正在用的视图往上找。
    func target(_ t: Tab, _ i: NSMenuItem) -> NSResponder? {
        guard let a = i.action else { return nil }
        var r: NSResponder? = t.window.firstResponder
        while let x = r, !x.responds(to: a) { r = x.nextResponder }
        return r
    }
    /// 选一个菜单项。指定了对象的（应用自己的那些）就让菜单去做：先问能不能用，再把动作送出去，和用鼠标点一样。
    /// 不指定对象的（编辑菜单的标准动作）：安静时没有当前窗口，系统找不到对象，所以直接交给这一页里正在用的视图；
    /// 到最前面的那一组里也让菜单去做，由系统自己找对象。安静时不要用它选拷贝、剪切、粘贴：那会动系统的剪贴板。
    @discardableResult
    func act(_ t: Tab, _ menu: String, _ title: String) -> Bool {
        guard let i = item(menu, title), let m = i.menu, let a = i.action else { return false }
        if me.quiet && i.target == nil { return target(t, i).map { NSApp.sendAction(a, to: $0, from: i) } ?? false }
        if me.quiet && app.front !== t { app.present(t) }             // 应用自己的动作作用在「现在这一页」上
        m.update(); m.performActionForItem(at: m.index(of: i)); return true
    }
    /// 把搜索框清空并让它失去光标，免得里面剩下的字影响后面的步骤。
    func clear(_ t: Tab) async {
        _ = await js(t, "const i = document.querySelector('#bar input'); if (i.value) { i.value = ''; i.dispatchEvent(new Event('input', {bubbles: true})) } document.activeElement.blur()")
    }
    /// 菜单项现在能不能用。网页会先答「可以」，随后才把真的结果写回菜单项，所以等一下再看。只是问一声，不动剪贴板。
    func enabled(_ t: Tab, _ menu: String, _ title: String) async -> Bool {
        guard let i = item(menu, title), let r = target(t, i) else { return false }
        guard let v = r as? NSUserInterfaceValidations else { return true }
        i.isEnabled = v.validateUserInterfaceItem(i)
        await nap(400)
        return i.isEnabled
    }
    /// 现在这种键盘布局下，打出这个字母的是哪个键（美式的 Z 键在德式布局上打出来的是 Y，菜单认的是布局）。
    func code(_ ch: String, _ usual: UInt16) -> UInt16 {
        guard let src = TISCopyCurrentKeyboardLayoutInputSource()?.takeRetainedValue(), let raw = TISGetInputSourceProperty(src, kTISPropertyUnicodeKeyLayoutData) else { return usual }
        let data = Unmanaged<CFData>.fromOpaque(raw).takeUnretainedValue() as Data
        return data.withUnsafeBytes { p -> UInt16 in
            guard let layout = p.bindMemory(to: UCKeyboardLayout.self).baseAddress else { return usual }
            for k in [usual] + Array(0..<UInt16(127)) {
                var dead: UInt32 = 0, n = 0
                var got = [UniChar](repeating: 0, count: 4)
                if UCKeyTranslate(layout, k, UInt16(kUCKeyActionDown), 0, UInt32(LMGetKbdType()), OptionBits(kUCKeyTranslateNoDeadKeysBit), &dead, 4, &n, &got) == noErr,
                   n == 1, String(utf16CodeUnits: got, count: 1) == ch { return k }
            }
            return usual
        }
    }
    /// 按一个带 ⌘ 的键。这个按键只在应用里面走，不经过系统：安静时直接交给这一页的窗口（系统平时也是交到这里），
    /// 网页不处理就退回应用，记在 me.back 里；到最前面的那一组里从应用收到按键那一步开始走。
    func key(_ t: Tab, _ ch: String, _ usual: UInt16, _ mods: NSEvent.ModifierFlags = .command) {
        // 按着 ⌘ 时系统本来就不送「松开」这一下，所以只送「按下」
        let e = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: mods, timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: t.window.windowNumber,
                                 context: nil, characters: ch, charactersIgnoringModifiers: ch, isARepeat: false, keyCode: code(ch, usual))!
        if me.quiet { _ = t.window.performKeyEquivalent(with: e) }
        else if env["MDNOTE_TEST_KEYS"] == "post" { NSApp.postEvent(e, atStart: false) }      // 排进应用的事件队列，由应用自己取出来再分发：真的按键走的就是这条路
        else { NSApp.sendEvent(e) }                                   // 直接交给应用，不经过队列
    }
    func button(_ w: NSWindow?, _ title: String) -> NSButton? {
        var all: [NSView] = w?.contentView.map { [$0] } ?? [], i = 0
        while i < all.count { all += all[i].subviews; i += 1 }
        return all.compactMap { $0 as? NSButton }.first { $0.title == title }
    }
    /// 不等结果地运行一段脚本（会弹对话框的那种：对话框不答，结果就回不来）。
    func fire(_ t: Tab, _ s: String) { t.web.evaluateJavaScript(s) { _, _ in } }
    /// 页面显示出来了（载入前窗口标题是应用的名字，载入后是文件名或「MD 批注」）。
    func shown(_ t: Tab, _ sec: Double = 20) async -> Bool { await until(sec) { t.ready && !t.web.isLoading && t.window.title != Config.name } }
    func loaded(_ t: Tab, _ title: String, _ sec: Double = 20) async -> Bool { await until(sec) { t.ready && t.window.title == title } }
    /// 网页视图现在画出来的东西里有没有一块这种颜色。
    func sees(_ t: Tab, _ r: Int, _ g: Int, _ b: Int) async -> Bool {
        guard let i = try? await t.web.takeSnapshot(configuration: nil), let cg = i.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return false }
        let w = cg.width, h = cg.height
        guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard let p = ctx.data?.bindMemory(to: UInt8.self, capacity: w * h * 4) else { return false }
        var n = 0
        for k in stride(from: 0, to: w * h * 4, by: 4) where abs(Int(p[k]) - r) < 16 && abs(Int(p[k + 1]) - g) < 16 && abs(Int(p[k + 2]) - b) < 16 { n += 1 }
        return n >= 40
    }
    /// 给了截图文件夹才截。截的是应用自己画出来的内容，不是屏幕：平时截网页那一块；frame 为 true 时截整个窗口（连标题栏、标签栏和盖在页面上的那一层）。
    func shot(_ t: Tab, _ name: String, frame: Bool = false) async {
        guard let d = env["MDNOTE_TEST_SHOTS"], !d.isEmpty else { return }
        var rep: NSBitmapImageRep?
        if frame, let v = t.window.contentView?.superview, let r = v.bitmapImageRepForCachingDisplay(in: v.bounds) { v.cacheDisplay(in: v.bounds, to: r); rep = r }
        else if let i = try? await t.web.takeSnapshot(configuration: nil), let x = i.tiffRepresentation { rep = NSBitmapImageRep(data: x) }
        try? rep?.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: d + "/" + name + ".png"))
    }

    // MARK: 场景

    func run(_ s: String) async {
        var quit = true
        switch s {
        case "main": await main()
        case "again": await again()
        case "adopt": await adopt()
        case "takeover": await takeover()
        case "blocked": await blocked()
        case "background": await background(); quit = false
        case "orphan": await orphan(); quit = false
        case "kept": await kept()
        case "stale": await stale()
        case "wake": await wake()
        case "cold": await cold()
        case "front": await frontGroup(); quit = false
        default: check("认识这个场景 \(s)", false)
        }
        finish(quit: quit)
    }

    /// 第一次启动：服务由应用启动，窗口、文件、链接、图片、导出、菜单、按键。
    func main() async {
        let f1 = dir + "/Test_CheatSheet.md", f2 = dir + "/长文.md", f3 = dir + "/第三个.md", p = Config.port
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t1 = app.tabs.first else { return check("启动后有一个窗口", false) }
        check("服务还没起来时，窗口里是「正在启动…」", t1.status.mode == .starting && t1.status.head.stringValue == "正在启动…", t1.status.mode)
        check("启动时应用要把窗口拿到前面、自己到最前面去（测试时只记下来，不照办）", raised.first === t1.window && activations >= 1 && t1.window.isVisible, "\(raised.count) \(activations)")
        check("页面载入了", await loaded(t1, "MD 批注", 30) && t1.status.isHidden, t1.window.title)
        check("服务是这个应用启动的", app.server.owns && app.server.state == .up)
        check("系统自带的面板和菜单是中文的", Bundle.main.preferredLocalizations.first?.hasPrefix("zh") == true, Bundle.main.preferredLocalizations)

        // 打开文件：标题跟着文件走
        app.openFiles([f1])
        check("打开文件后，窗口标题是文件名", await loaded(t1, "Test_CheatSheet"), t1.window.title)
        check("停在首页的那一页直接拿来显示文件，不多开", app.tabs.count == 1)
        check("公式排出来了", await until(15) { await num(t1, "return document.querySelectorAll('#doc .katex').length") > 10 })
        check("被别的窗口挡着，页面也照常在跑（测试的窗口排在最后面）", await text(t1, "return document.visibilityState") == "visible")

        // 第二个文件走系统那条路：Finder 的「打开方式」、把文件拖到图标上，都是它
        await handOver([f2])
        check("第二个文件开在新标签页", await until(20) { app.tabs.count == 2 && app.tabs[1].ready && app.tabs[1].window.title == "长文" },
              "\(app.tabs.map { "\($0.window.title) \($0.web.url?.absoluteString ?? "-") 看得见=\($0.window.isVisible)" }) 原来那一页=\(t1.web.url?.absoluteString ?? "-") 看得见=\(t1.window.isVisible) 应用隐藏=\(NSApp.isHidden) 窗口数=\(NSApp.windows.count)")
        guard app.tabs.count == 2 else { return }
        let t2 = app.tabs[1]
        check("两个标签页在同一个窗口里", t1.window.tabbedWindows?.count == 2 && t1.window.tabbedWindows?.contains(t2.window) == true, t1.window.tabbedWindows?.count)
        check("第一个文件那一页还在", t1.window.title == "Test_CheatSheet" && t1.doc != nil && t1.doc != t2.doc)
        await shot(t2, "应用-长文"); await shot(t2, "应用-窗口外框", frame: true)
        app.openFiles([f1])
        check("已经开着的文件：切到那一页，不多开", await until(10) { app.front === t1 } && app.tabs.count == 2)

        // 命令行
        let u3 = await cli(["open", f3])
        check("mdnote open 文件：出现在应用窗口里", await until(20) { app.tabs.count == 3 && app.tabs[2].ready && app.tabs[2].window.title == "第三个" }, app.tabs.map { $0.window.title })
        check("mdnote open 照旧打印地址", URL(string: u3).map { Policy.own($0, port: p) && Policy.doc($0) != nil } == true, u3)
        _ = await cli(["open", "--browser", f3]); _ = await cli(["open", "--no-browser", f3]); await nap(500)
        check("mdnote open --browser 和 --no-browser：不动应用窗口", app.tabs.count == 3)
        guard app.tabs.count == 3 else { return }
        let t3 = app.tabs[2]

        // 跳转规则
        let table: [(String, Verdict)] = [
            ("http://127.0.0.1:\(p)/?f=x", .inside), ("http://localhost:\(p)/", .inside), ("http://127.0.0.1:\(p)/img?f=x&p=y.png", .inside),
            ("http://127.0.0.1:\(p + 1)/", .browser), ("http://127.0.0.1/", .browser), ("https://127.0.0.1:\(p)/", .browser), ("http://x@127.0.0.1:\(p)/", .browser),
            ("http://127.0.0.1.example.com:\(p)/", .browser), ("https://example.com/a", .browser), ("mailto:someone@example.com", .system),
            ("file:///etc/hosts", .refuse), ("javascript:alert(1)", .refuse), ("data:text/html,x", .refuse), ("about:blank", .refuse), ("ftp://example.com/", .refuse), ("x-apple.systempreferences:", .refuse)]
        for (u, want) in table { check("规则 \(u)", Policy.decide(URL(string: u)!, port: p) == want, Policy.decide(URL(string: u)!, port: p)) }
        check("内嵌框架里的外部地址不放行", Policy.decide(URL(string: "https://example.com/")!, port: p, mainFrame: false) == .refuse)

        app.present(t2)
        let here = t2.web.url
        _ = await js(t2, "location.href='https://example.com/a'")
        check("页面想去外面的网址：交给浏览器，窗口里不动", await until(5) { opened.contains { $0.absoluteString == "https://example.com/a" } } && t2.web.url == here, opened)
        _ = await js(t2, "document.querySelector('#doc a[data-href^=\"https://example.org\"]').click()")
        check("点正文里的外部链接：交给浏览器", await until(5) { opened.contains { $0.host == "example.org" } }, opened)
        _ = await js(t2, "document.querySelector('#doc a[data-href^=\"mailto:\"]').click()")
        check("点邮件链接：交给系统", await until(5) { opened.contains { $0.scheme == "mailto" } }, opened)
        _ = await js(t2, "location.href='http://127.0.0.1:\(p + 1)/'")
        check("本机别的端口：交给浏览器", await until(5) { opened.contains { $0.port == p + 1 } }, opened)
        _ = await js(t2, "location.href='x-mdnote-test://go'")
        check("别的协议：不理", await until(5) { refused.contains { $0.scheme == "x-mdnote-test" } } && t2.web.url == here, refused)
        _ = await js(t2, "location.href='file:///etc/hosts'"); await nap(500)
        check("本机文件的地址：打不开", t2.web.url == here && !opened.contains { $0.isFileURL } && t2.window.title == "长文", t2.web.url)

        // 页面用 window.open 开一张本机图片（点批注里的图片就是这样）
        _ = await js(t2, "window.open('/img?f=\(t2.doc ?? "")&p=pic.png','_blank','noopener')")
        check("页面开本机图片：开在新标签页", await until(10) { app.tabs.count == 4 && app.tabs[3].web.url?.path == "/img" }, app.tabs.map { $0.address?.absoluteString ?? "" })
        if app.tabs.count == 4 {
            let ti = app.tabs[3]
            // 单独打开的图片那一页不让运行脚本，所以看两样：网页给它起的标题里有图片的尺寸，画面上有图片的颜色
            check("图片显示出来了", await until(10) { ti.web.title?.contains("24") == true && ti.web.title?.contains("16") == true }, ti.web.title)
            let blue = await sees(ti, 40, 120, 200)
            check("画面上有图片的颜色", blue)
            await shot(ti, "应用-图片", frame: true)
            check("图片那一页的标题", ti.window.title == "图片", ti.window.title)
            check("原来那一页没有被换掉", t2.web.url == here && t2.window.title == "长文")
            ti.window.performClose(nil)
            check("关掉图片，回到点出它的那一页", await until(5) { app.tabs.count == 3 && !ti.window.isVisible && t2.window.tabGroup?.selectedWindow === t2.window }, t2.window.tabGroup?.selectedWindow?.title)
        }

        // 缩放、窗口位置（下一段「again」重开以后核对）
        app.zoomIn(nil); app.zoomIn(nil)
        check("放大两次，每一页都跟着变", abs(t1.web.pageZoom - 1.2) < 0.001 && abs(t2.web.pageZoom - 1.2) < 0.001 && abs(Settings.zoom - 1.2) < 0.001, t2.web.pageZoom)
        let v = (t2.window.screen ?? NSScreen.main!).visibleFrame
        let want = NSRect(x: v.minX + 70, y: v.minY + 50, width: min(1250, v.width - 110), height: min(800, v.height - 90))
        t2.window.setFrame(want, display: true); await nap(300)
        try? NSStringFromRect(t2.window.frame).write(toFile: dir + "/frame.txt", atomically: true, encoding: .utf8)
        check("窗口大小和位置记下来了", Settings.frame.map { NSEqualRects($0, t2.window.frame) } == true, Settings.frame)

        // 导出 PDF：按纸张分页
        let pdf = URL(fileURLWithPath: dir + "/导出.pdf")
        var done: Bool?
        t2.exportPDF(to: pdf) { done = $0 }
        check("导出 PDF 做完了", await until(60) { done != nil } && done == true, done)
        if let d = PDFDocument(url: pdf), let box = d.page(at: 0)?.bounds(for: .mediaBox) {
            let all = (0..<d.pageCount).compactMap { d.page(at: $0)?.string }.joined()
            check("PDF 分成了好几页，每页是一张纸的大小", d.pageCount >= 3 && box.height < 1300 && box.width < 1000, "\(d.pageCount) 页 \(box)")
            check("PDF 里从头到尾的字都在", all.contains("第 0 段") && all.contains("第 59 段"), all.count)
        } else { check("PDF 打得开", false) }
        // 从菜单走：先问存到哪里（测试时面板只记下来，由测试来答），再存
        let pdf2 = URL(fileURLWithPath: dir + "/菜单导出.pdf"), np = panels.count
        answers = [[pdf2]]
        act(t2, "文件", "导出 PDF…")
        let saving = panels.count == np + 1 ? panels.last : nil
        check("文件 › 导出 PDF…：先问存到哪里，默认的名字是文件名", saving.map { !($0.0 is NSOpenPanel) && $0.0.nameFieldStringValue == "长文.pdf" && $0.0.allowedContentTypes == [.pdf] && $0.1 === t2.window } == true, saving?.0.nameFieldStringValue)
        check("选了位置以后，PDF 存到了那里，也是分页的", await until(60) { (PDFDocument(url: pdf2)?.pageCount ?? 0) >= 3 }, PDFDocument(url: pdf2)?.pageCount)
        _ = await until(10) { t2.printing == false }

        // 打印…（面板只记下来；真的摆出来的那一项在要到最前面的那一组里）
        let n0 = prints.count
        act(t2, "文件", "打印…")
        check("文件 › 打印…：要摆出来的是系统的打印面板，打的是这一页，按纸张分页",
              prints.count == n0 + 1 && prints.last.map { $0.showsPrintPanel && $0.view != nil && $0.printInfo.verticalPagination == .automatic && $0.printInfo.horizontalPagination == .fit } == true, prints.count - n0)
        act(t2, "文件", "打印…")
        check("取消一次打印以后，还能再打印", prints.count == n0 + 2, prints.count - n0)

        // 菜单
        let bar = NSApp.mainMenu?.items.compactMap { $0.submenu } ?? []
        check("菜单齐了", bar.map { $0.title } == [Config.name, "文件", "编辑", "显示", "窗口"], bar.map { $0.title })
        // 「关闭」不在这里按名字找：有标签页时系统会把它改叫「关闭标签页」
        check("文件菜单里有「关闭」，用的是系统的标准动作", bar.first { $0.title == "文件" }?.items.contains { $0.action == #selector(NSWindow.performClose(_:)) && $0.keyEquivalent == "w" && $0.target == nil } == true)
        for (m, titles) in [("文件", ["新标签页", "新窗口", "打开 MD 文件…", "在浏览器里打开", "导出 PDF…", "打印…"]), ("编辑", ["撤销", "重做", "剪切", "拷贝", "粘贴", "全选", "查找…"]),
                            ("显示", ["重新载入", "后退", "前进", "放大", "缩小", "实际大小"]), (Config.name, ["关于 \(Config.name)", "总是在浏览器里打开", "隐藏 \(Config.name)", "退出 \(Config.name)（服务也会停）"])] {
            check("「\(m)」菜单里的项", titles.allSatisfy { item(m, $0) != nil }, titles.filter { item(m, $0) == nil })
        }
        // 编辑菜单这几项：系统的标准动作、不指定对象、带平时的快捷键。这样系统才会把它们交给当前窗口里正在用的视图（网页）
        let std: [(String, String, String, NSEvent.ModifierFlags)] = [("撤销", "undo:", "z", .command), ("重做", "redo:", "z", [.command, .shift]), ("剪切", "cut:", "x", .command),
                                                                      ("拷贝", "copy:", "c", .command), ("粘贴", "paste:", "v", .command), ("全选", "selectAll:", "a", .command)]
        check("编辑菜单用的是系统的标准动作，不指定对象，快捷键是平时那几个", std.allSatisfy { s in item("编辑", s.0).map { $0.action == Selector((s.1)) && $0.target == nil && $0.keyEquivalent == s.2 && $0.keyEquivalentModifierMask == s.3 } == true },
              std.filter { s in item("编辑", s.0).map { $0.action == Selector((s.1)) && $0.target == nil && $0.keyEquivalent == s.2 && $0.keyEquivalentModifierMask == s.3 } != true }.map { $0.0 })
        let every = bar.flatMap { $0.items }
        check("没有菜单项占用 ⌘K", !every.contains { $0.keyEquivalent.lowercased() == "k" })
        check("⌘Z 只给了「撤销」和「重做」", every.filter { $0.keyEquivalent.lowercased() == "z" }.map { $0.title } == ["撤销", "重做"])
        say("编辑菜单里系统自己加的项：" + (item("编辑", "查找…").flatMap { f in f.menu.map { m in m.items.suffix(from: m.index(of: f) + 1).filter { !$0.isSeparatorItem && !$0.isHidden && !$0.isAlternate }.map { $0.title } } } ?? []).joined(separator: "、"))

        // 关于、打开文件的面板、打不开时的提示：都只记下来
        act(t1, Config.name, "关于 \(Config.name)")
        let credits = (abouts.last?[.credits] as? NSAttributedString)?.string ?? ""
        check("关于：要摆出来的面板里写着工具的版本", abouts.count == 1 && !app.server.version.isEmpty && credits.contains("工具版本 \(app.server.version)"), credits)
        let np2 = panels.count
        answers = [[URL(fileURLWithPath: f3)]]
        act(t1, "文件", "打开 MD 文件…")
        check("文件 › 打开 MD 文件…：出来的是选文件的面板，只让选 Markdown", panels.count == np2 + 1 && panels.last.map { ($0.0 as? NSOpenPanel)?.allowsMultipleSelection == true && $0.0.message == "选一个 Markdown 文件" && $0.0.allowedContentTypes.contains { $0.preferredFilenameExtension == "md" } && $0.1 == nil } == true)
        check("选了一个已经开着的文件：切到它那一页，不多开", await until(10) { app.front === t3 } && app.tabs.count == 3)
        app.openFiles([dir + "/没有这个文件.md"])
        check("打不开的文件：提示里说了原因", await until(10) { alerts.contains { $0.0 == "打不开这个文件" && !$0.1.isEmpty } } && app.tabs.count == 3, alerts)

        // 编辑菜单的动作到了网页。安静时没有当前窗口，动作是直接交给这一页里正在用的视图的
        app.present(t1)
        check("窗口里正在用的视图是网页", t1.window.firstResponder === t1.web || (t1.window.firstResponder as? NSView)?.isDescendant(of: t1.web) == true, t1.window.firstResponder)
        act(t1, "编辑", "全选")
        check("把「全选」交给网页：页面上的字都选中了", await until(4) { await num(t1, "return getSelection().toString().length") > 200 })
        check("有字选中时「拷贝」可用", await enabled(t1, "编辑", "拷贝"))
        await shot(t1, "应用-全选")
        _ = await js(t1, "getSelection().removeAllRanges(); document.activeElement.blur()")
        check("没有字选中时「拷贝」不可用", !(await enabled(t1, "编辑", "拷贝")))
        check("开着文件、没点输入框时「粘贴」可用（贴图靠它）", await enabled(t1, "编辑", "粘贴"))

        // ⌘K 到了页面
        let inSearch = "return document.activeElement.closest('#bar') ? document.activeElement.tagName : ''"
        me.back = []
        key(t1, "k", 40)
        check("⌘K：页面自己的「查找或跳转」拿到了光标，按键没有被别的东西接走", await until(4) { await text(t1, inSearch) == "INPUT" } && me.back.isEmpty, me.back.count)
        await clear(t1)
        check("开着文件时「查找…」可用", item("编辑", "查找…").map { app.validateMenuItem($0) } == true)
        act(t1, "编辑", "查找…")
        check("编辑 › 查找…：打开的是页面自己的搜索", await until(4) { await text(t1, inSearch) == "INPUT" })

        // 输入框里的 ⌘Z 页面不管，于是退回应用，平时接下来由编辑菜单的「撤销」交给当前窗口。这里分两半核对
        _ = await js(t1, "document.execCommand('insertText', false, 'abc')")
        check("搜索框里打了字", await text(t1, "return document.activeElement.value") == "abc")
        await nap(400)                                                // 人打完字到按 ⌘Z 总要隔一会儿
        me.back = []
        key(t1, "z", 6)
        let returned = await until(4) { !me.back.isEmpty }
        check("输入框里按 ⌘Z：页面不拦，按键退回给应用（平时接下来轮到编辑菜单的「撤销」）",
              returned && me.back.count == 1 && me.back[0].charactersIgnoringModifiers == "z" && me.back[0].modifierFlags.contains(.command), me.back.count)
        check("这时字还在，页面自己的撤销没有动", await text(t1, "return document.activeElement.value") == "abc")
        if let u = item("编辑", "撤销"), let a = u.action, let r = target(t1, u) {
            NSApp.sendAction(a, to: r, from: u)
            check("把「撤销」交给窗口里正在用的视图：撤销的是输入框里刚打的字", await until(4) { await text(t1, "return document.activeElement.value") == "" }, "值=\(await text(t1, "return document.activeElement.value")) \(undoState(t1))")
        } else { check("「撤销」在这一页里找得到对象", false) }
        await clear(t1)

        // 输入框外的 ⌘Z 归页面：撤销刚才那一次改动
        _ = await js(t1, "document.querySelector('[data-k=\"L-03\"] .chip').click(); await new Promise(r => setTimeout(r, 200)); [...document.querySelectorAll('.menu button')].find(b => b.textContent.trim().startsWith('必抄')).click()")
        check("改了一个标签", await until(6) { await text(t1, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent") == "必抄" })
        me.back = []
        key(t1, "z", 6)
        check("输入框外按 ⌘Z：页面撤销了那次改动，按键没有退回应用", await until(6) { await text(t1, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent") == "可删" } && me.back.isEmpty, await text(t1, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent"))

        // 贴图：不经过剪贴板，在页面里合成一次粘贴（真的从剪贴板贴在要到最前面的那一组里）
        _ = await js(t1, "const c = document.createElement('canvas'); c.width = 80; c.height = 50; c.getContext('2d').fillRect(0, 0, 80, 50); const f = await new Promise(r => c.toBlob(r)); const d = new DataTransfer(); d.items.add(new File([f], 'image.png', {type: 'image/png'})); document.body.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true}))")
        check("页面收到一张贴进来的图：先拿着，问放在哪里", await until(8) { await text(t1, "const y = document.querySelector('#tray'); return y.hidden ? '' : y.textContent").contains("图片") }, await text(t1, "return document.querySelector('#toast').textContent"))
        _ = await js(t1, "[...document.querySelectorAll('#tray button')].find(b => b.textContent.includes('不放了'))?.click()")

        // 总是在浏览器里打开
        act(t1, Config.name, "总是在浏览器里打开")
        let n = opened.count
        app.showMain(nil); app.openFiles([f3])
        check("打开「总是在浏览器里打开」后：点 Dock 图标、打开文件都交给浏览器", await until(10) { opened.count >= n + 2 } && opened.suffix(2).contains { $0.fragment == "last" } && opened.suffix(2).contains { Policy.doc($0) == t3.doc } && app.tabs.count == 3, opened.suffix(2))
        check("这个开关在菜单里打了勾，下次启动还记得", app.validateMenuItem(item(Config.name, "总是在浏览器里打开")!) && item(Config.name, "总是在浏览器里打开")?.state == .on && Settings.browser)
        act(t1, Config.name, "总是在浏览器里打开")
        check("关掉以后恢复", !Settings.browser)
        act(t1, "文件", "在浏览器里打开")
        check("文件 › 在浏览器里打开：把这一页交给浏览器", opened.last == t1.web.url, opened.last)

        // 页面上「在 Finder 里显示」和「打开别的 MD 文件…」是服务去做的。测试时服务在演练模式：只应一声（有没有真的去做，tests/app.sh 在应用退出后核对）
        let dry = await js(t1, "const k = document.querySelector('meta[name=mdnote-token]').content, post = async (u, b) => (await fetch(u, {method: 'POST', headers: {'X-Mdnote-Token': k, 'Content-Type': 'application/json'}, body: JSON.stringify(b)})).json(); const a = await post('/api/reveal', {f: __mdnote.S.id}), b = await post('/api/open', {}); return [a.ok === true, b.ok === true, b.id === null]") as? [Bool]
        check("页面叫服务「在 Finder 里显示」「选一个文件」：测试时服务只应一声", dry == [true, true, true], dry)

        // 写到一半就退出：草稿要交到服务手里（tests/app.sh 在应用退出后去数据文件夹里看）
        _ = await js(t1, "const p = document.querySelector('[data-k=\"P-01\"] .bd'), r = document.createRange(); r.selectNodeContents(p); getSelection().removeAllRanges(); getSelection().addRange(r); document.dispatchEvent(new KeyboardEvent('keydown', {metaKey: true, altKey: true, code: 'KeyM', key: 'µ', bubbles: true}))")
        check("⌥⌘M 那条路开了一条批注", await until(5) { await text(t1, "return document.activeElement.tagName") == "TEXTAREA" })
        _ = await js(t1, "document.execCommand('insertText', false, '退出前写到一半的字')")
    }

    /// 重开一次：缩放、窗口位置还在；新窗口、新标签页；关掉最后一个窗口再点 Dock；页面里的对话框。
    func again() async {
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first else { return check("启动后有一个窗口", false) }
        check("重开以后回到上次的文件", await until(30) { t.ready && t.doc != nil && t.window.title == "第三个" }, t.window.title)
        check("缩放还是上次的", abs(t.web.pageZoom - 1.2) < 0.001, t.web.pageZoom)
        let want = (try? String(contentsOfFile: dir + "/frame.txt", encoding: .utf8)).map(NSRectFromString)
        check("窗口还在上次的位置、上次的大小", want.map { NSEqualRects($0, t.window.frame) } == true, "\(t.window.frame) 应为 \(String(describing: want))")
        act(t, "显示", "实际大小")
        check("实际大小", t.web.pageZoom == 1 && Settings.zoom == 1)
        act(t, "显示", "缩小")
        check("缩小", abs(t.web.pageZoom - 0.9) < 0.001)
        act(t, "显示", "实际大小")

        act(t, "文件", "新标签页")
        check("新标签页：同一个窗口里多了一页，停在首页", await until(15) { app.tabs.count == 2 && app.tabs[1].ready && app.tabs[1].doc == nil } && t.window.tabbedWindows?.count == 2, app.tabs.count)
        if app.tabs.count == 2 {
            let home = app.tabs[1]
            check("首页上没有文件可贴，「粘贴」不可用", !(await enabled(home, "编辑", "粘贴")))
            check("首页上没有文件可找，「查找…」不可用", app.front === home && item("编辑", "查找…").map { !app.validateMenuItem($0) } == true)
            home.window.performClose(nil); _ = await until(5) { app.tabs.count == 1 }
        }
        act(t, "文件", "新窗口")
        check("新窗口：是另一个窗口，不并进标签页", await until(15) { app.tabs.count == 2 && app.tabs[1].ready } && (t.window.tabbedWindows?.count ?? 1) == 1 && app.tabs.last.map { !NSEqualRects($0.window.frame, t.window.frame) } == true, t.window.tabbedWindows?.count)
        if app.tabs.count == 2 { app.tabs[1].window.performClose(nil); _ = await until(5) { app.tabs.count == 1 } }

        // 隐藏、最小化、缩放、全屏、前置全部窗口是系统自带的动作，不经过 app/Desk.swift。安静时谁叫都不照办
        if let w = t.window as? QuietWindow, me.quiet {
            let h0 = me.held + QuietWindow.held, f0 = w.frame
            w.performMiniaturize(nil); w.performZoom(nil); w.toggleFullScreen(nil); me.hide(nil); me.arrangeInFront(nil)
            await nap(300)
            check("安静时，最小化、缩放、全屏、隐藏、前置全部窗口都不照办，只记下来", !w.isMiniaturized && NSEqualRects(w.frame, f0) && !w.styleMask.contains(.fullScreen) && !me.isHidden && w.isVisible && me.held + QuietWindow.held == h0 + 5,
                  "记了 \(me.held + QuietWindow.held - h0) 次")
        } else { check("安静时用的是安静的窗口", false, type(of: t.window)) }

        // 后退、前进
        _ = await js(t, "history.pushState({y: 0}, '', location.href)")
        check("页面里跳过一次以后「后退」可用", await until(4) { t.web.canGoBack } && app.validateMenuItem(item("显示", "后退")!))

        // 页面里的对话框（现在的页面没有用到，以后用到时不能没反应）。对话框只记下来，由测试来答
        fire(t, "setTimeout(() => { window.__answer = confirm('要继续吗') }, 50)")
        if await until(6, { asks.count == 1 }), let q = asks.last {
            check("页面问「确定 / 取消」：要摆出来的对话框贴在这一页上，有这两个钮", q.text == "要继续吗" && q.buttons == ["确定", "取消"] && q.window === t.window, "\(q.text) \(q.buttons)")
            q.done(.alertFirstButtonReturn)
            check("答了确定，页面收到了", await until(6) { (await js(t, "return window.__answer") as? Bool) == true })
        } else { check("页面问「确定 / 取消」时要摆出一个对话框", false, asks.count) }
        fire(t, "setTimeout(() => { window.__name = prompt('叫什么', '原来的') }, 50)")
        if await until(6, { asks.count == 2 }), let q = asks.last {
            check("页面要人填字：对话框里带着原来的字", q.text == "叫什么" && q.field?.stringValue == "原来的", q.field?.stringValue)
            q.field?.stringValue = "新填的"; q.done(.alertFirstButtonReturn)
            check("填了字点确定，页面收到了", await until(6) { await text(t, "return window.__name || ''") == "新填的" })
        } else { check("页面要人填字时要摆出一个对话框", false, asks.count) }

        // 关掉最后一个窗口再点 Dock 图标：原样回来
        app.openFiles([dir + "/长文.md"])
        check("再开一个长的文件", await until(20) { app.tabs.count == 2 && app.tabs[1].ready && app.tabs[1].window.title == "长文" }, app.tabs.map { $0.window.title })
        guard app.tabs.count == 2 else { return }
        let long = app.tabs[1]
        t.window.performClose(nil)
        check("关掉一页，另一页还在", await until(5) { app.tabs.count == 1 } && app.tabs.first === long && long.window.isVisible)
        _ = await js(long, "scrollTo(0, 420)"); await nap(300)
        let y = await num(long, "return scrollY")
        long.window.performClose(nil)
        check("关掉最后一个窗口：应用不退出，服务还在", await until(4) { !long.window.isVisible } && app.tabs.count == 1 && app.server.owns)
        let r0 = raised.count, a0 = activations
        _ = app.applicationShouldHandleReopen(NSApp, hasVisibleWindows: false)
        let back = await until(5) { long.window.isVisible }, y2 = await num(long, "return scrollY")
        check("再点 Dock 图标：原来那一页回来了，还停在刚才读的地方", back && app.tabs.count == 1 && app.tabs.first === long && y > 100 && abs(y2 - y) < 2, "\(y) \(y2)")
        check("点 Dock 图标时应用要把这个窗口拿到前面、自己到最前面去（测试时只记下来）", raised.count == r0 + 1 && raised.last === long.window && activations == a0 + 1, "\(raised.count - r0) \(activations - a0)")
        let dock = app.applicationDockMenu(NSApp)?.items.map { $0.title } ?? []
        check("Dock 图标的菜单", dock.contains("新窗口") && dock.contains("打开 MD 文件…") && dock.contains("总是在浏览器里打开"), dock)
    }

    /// 已经有一个服务在跑（tests/app.sh 启动的）：直接用它，退出时不动它。
    func adopt() async {
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first else { return check("启动后有一个窗口", false) }
        check("用的是已经在跑的服务", await until(30) { t.ready && app.server.state == .up } && !app.server.owns && app.server.child == nil)
        let there = await shown(t), reach = await js(t, "return (await fetch('/api/ping')).ok") as? Bool
        check("页面照常显示", there && reach == true, t.window.title)

        // 一次交过来三个文件（在访达里选中几个用「打开方式」，或者一起拖到图标上）：每个都要打得开
        let three = ["甲", "乙", "丙"]
        func pages() -> [Tab] { app.tabs.filter { three.contains($0.window.title) } }
        await handOver(three.map { dir + "/" + $0 + ".md" })
        check("一次交过来三个文件：各开一页，标题是各自的文件名", await until(25) { pages().count == 3 && pages().allSatisfy { $0.ready } } && Set(pages().map { $0.window.title }).count == 3, app.tabs.map { $0.window.title })
        var docs = 0
        for x in pages() { if await until(8, { (await js(x, "return !!(window.__mdnote && __mdnote.S.doc)") as? Bool) == true }) { docs += 1 } }
        check("三页都显示出了文件，没有哪一页写着「还没有打开过这个文件」", docs == 3 && alerts.isEmpty, "\(docs) 页有文件，一共 \(app.tabs.count) 页，提示 \(alerts)")
    }

    /// 用着别人启动的服务，它停了：应用自己启动一个，页面接着能用。
    func takeover() async {
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first, let pid = Int32(env["MDNOTE_TEST_FOREIGN"] ?? "") else { return check("启动后有一个窗口", false) }
        let there = await shown(t, 30)
        check("先用着已经在跑的服务", there && app.server.state == .up && !app.server.owns)
        kill(pid, SIGTERM)
        check("那个服务停了以后，应用自己启动了一个", await until(25) { app.server.owns && app.server.state == .up })
        check("页面接着能用", await until(10) { (await js(t, "return (await fetch('/api/ping')).ok") as? Bool) == true })
    }

    /// 端口被别的程序占着：说清原因、给「重试」和日志的位置；腾出端口后点重试就好。
    func blocked() async {
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first else { return check("启动后有一个窗口", false) }
        check("服务起不来：窗口里说了原因", await until(30) { t.status.mode == .failed } && !t.status.isHidden && t.status.head.stringValue == "服务没有起来" && t.status.body.stringValue.contains("端口 \(Config.port)"), t.status.body.stringValue)
        check("说了日志在哪里，有「重试」", t.status.body.stringValue.contains("日志在") && t.status.body.stringValue.contains("server.log") && !t.status.retry.isHidden && t.status.retry.title == "重试", t.status.body.stringValue)
        check("这时没有留下半截的服务", !app.server.owns)
        await shot(t, "应用-服务没起来", frame: true)
        t.status.log.performClick(nil)
        check("「在访达里显示日志」：指的是日志那个文件（测试时只记下来，不打开访达）", revealed == [Config.log], revealed)
        // 再开一页，它也起不来。等一下不点它的「重试」，看它从别的路载入成功以后会不会自己收拾好
        act(t, "文件", "新标签页")
        let t2 = app.tabs.last
        check("第二页也说服务没有起来", await until(30) { app.tabs.count == 2 && t2 !== t && t2?.status.mode == .failed }, t2?.status.mode)
        act(t, "文件", "新标签页")                                    // 第三页留给最后那一步：点 Dock 图标
        let t3 = app.tabs.last
        check("第三页也说服务没有起来", await until(30) { app.tabs.count == 3 && t3 !== t && t3 !== t2 && t3?.status.mode == .failed }, t3?.status.mode)
        close(Self.plug)
        t.status.retry.performClick(nil)
        check("腾出端口后点「重试」：页面出来了", await until(30) { t.ready && t.status.isHidden && app.server.owns && !t.window.title.isEmpty }, t.status.body.stringValue)
        if let t2, t2 !== t {
            check("没点「重试」的那一页还盖着「服务没有起来」", t2.status.mode == .failed && !t2.status.isHidden && t2.wanted != nil)
            t2.web.load(URLRequest(url: Config.url("/")))             // 不经过「重试」的一次载入（平时比如按了「后退」）
            check("那一页从别的路载入成功了：盖着的那一层自己收掉，标题跟上", await until(15) { t2.ready && t2.status.isHidden && t2.wanted == nil && t2.window.title == "MD 批注" },
                  "盖着=\(!t2.status.isHidden) 还等着载入=\(t2.wanted?.absoluteString ?? "没有") 标题=\(t2.window.title)")
        }
        if let t3, t3 !== t {
            check("第三页还盖着「服务没有起来」", t3.status.mode == .failed)
            app.present(t3)
            app.showMain(nil)                                         // 点 Dock 图标走的就是这里
            check("服务已经好了，点一下 Dock 图标：这一页自己载入，不用再点「重试」", await until(30) { t3.ready && t3.status.isHidden }, t3.status.mode)
        }
    }

    /// 带 --quiet 启动（命令行和别的工具这样叫它）：只起服务、不开窗口。服务被外面停掉会自己再起；再点图标才开窗口。
    func background() async {
        check("带 --quiet 启动：服务起来了，没有开窗口，也没有要到最前面去", await until(30) { app.server.state == .up } && app.server.owns && app.tabs.isEmpty && raised.isEmpty && activations == 0, app.tabs.count)
        let old = app.server.child?.processIdentifier
        check("mdnote stop 停得掉它", (await cli(["stop"])).contains("已停止"))
        check("服务被外面停掉以后，应用又把它启动了（换版本时靠这个）", await until(20) { app.server.owns && app.server.state == .up && app.server.child?.processIdentifier != old }, app.server.state)
        await handOver([])
        check("再点一次图标：窗口出来了", await until(20) { app.tabs.count == 1 && app.tabs[0].ready && app.tabs[0].window.isVisible }, app.tabs.count)
        guard let t = app.tabs.first, await shown(t) else { return check("页面载入了", false) }
        // 页面卡在一个没人答的对话框上，正常的退出又走不通：tests/app.sh 接下来从外面 kill 这个应用，它也得把服务停好再退
        fire(t, "setTimeout(() => confirm('这个对话框留着不答'), 50)")
        check("页面有一个对话框等着回答", await until(8) { asks.count == 1 })
        me.stuck = true
    }

    /// 带 --quiet 启动，服务起来以后不退出：tests/app.sh 接下来用 kill -9 结束这个应用，它启动的服务会留下来。
    func orphan() async {
        check("服务是这个应用启动的", await until(30) { app.server.state == .up } && app.server.owns && app.server.child != nil)
    }

    /// 上一次应用被强行结束，它启动的服务留了下来。这一次启动：接着用它，并且认得那是自己启动的，退出时一并停掉。
    func kept() async {
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first else { return check("启动后有一个窗口", false) }
        check("接着用上一次留下来的服务，没有另起一个", await until(30) { t.ready && app.server.state == .up } && app.server.child == nil)
        check("认得那是自己以前启动的：退出时会把它也停掉", app.server.owns)
        check("页面照常显示", await shown(t), t.window.title)
    }

    /// 反过来：应用记着上一次自己启动过一个服务，可现在在跑的是别人启动的另一个。不能认成自己的，退出时不动它。
    func stale() async {
        check("应用记着上一次自己启动过一个服务", Settings.server != nil)
        check("现在在跑的是别人启动的另一个：接着用，但不算自己的", await until(30) { app.server.state == .up } && !app.server.owns && app.server.child == nil && app.server.kept == 0)
    }

    /// 带 --quiet 启动、用着别人启动的服务，后来那个服务停了。这时命令行来叫应用把服务起起来（mdnote.py 的 start）：
    /// 应用只起服务，不开窗口，也不要求到最前面。
    func wake() async {
        guard let pid = Int32(env["MDNOTE_TEST_FOREIGN"] ?? "") else { return check("有一个不是应用启动的服务", false) }
        let ping = Config.url("/api/ping").absoluteString
        check("带 --quiet 启动：用着已经在跑的服务，没有开窗口", await until(30) { app.server.state == .up } && !app.server.owns && app.tabs.isEmpty)
        kill(pid, SIGTERM)
        check("那个服务停了", await until(10) { await sh("/usr/bin/curl", ["-s", "-m", "1", ping]).isEmpty })
        await handOver([ping])                                         // 命令行就是这样叫的：open -g -a 应用 这个地址
        check("命令行来叫：应用自己启动了一个服务", await until(20) { app.server.owns && app.server.state == .up }, app.server.state)
        await nap(800)
        check("只起服务：没有开窗口，没有把窗口拿到前面，也没有要到最前面去", app.tabs.isEmpty && raised.isEmpty && activations == 0, "窗口 \(app.tabs.count) 个，拿到前面 \(raised.count) 次，到最前面 \(activations) 次")
    }

    /// 应用没开着，命令行来叫它把服务起起来（mdnote.py 的 start：open -g -a 应用 那个地址 --args --quiet）。
    /// 这一段是系统启动的应用，不是 tests/app.sh 直接运行的。只起服务，不开窗口，也不要求到最前面。
    func cold() async {
        check("应用是带着 --quiet 被叫起来的", app.quiet, CommandLine.arguments.dropFirst())
        check("应用没开着时命令行来叫：服务起来了，是这个应用启动的", await until(30) { app.server.state == .up } && app.server.owns, app.server.state)
        await nap(800)
        check("只起服务：没有开窗口，没有把窗口拿到前面，也没有要到最前面去", app.tabs.isEmpty && raised.isEmpty && activations == 0, "窗口 \(app.tabs.count) 个，拿到前面 \(raised.count) 次，到最前面 \(activations) 次")
    }

    // MARK: 要到最前面的那一组

    /// needFront 里的一项。名字要和表里的一样。
    /// 到最前面那一组没过时查原因用：这时屏幕上是什么局面。
    func scene(_ t: Tab) -> String {
        let vis = NSApp.windows.filter { $0.isVisible }.map { "\(type(of: $0))" }.joined(separator: ",")
        let kids = (t.window.childWindows ?? []).map { "\(type(of: $0))" }.joined(separator: ",")
        let client = NSTextInputContext.current.map { "\(type(of: $0.client))" } ?? "无"
        return "看得见的窗口=\(vis) 子窗口=\(kids.isEmpty ? "无" : kids) 当前窗口=\(NSApp.keyWindow.map { "\(type(of: $0))" } ?? "无") 有模态=\(NSApp.modalWindow != nil) 输入对象=\(client)"
    }
    /// 按一下 ⌘Z，最多等 sec 秒看搜索框空了没有；带回这个按键的经过。
    func pressZ(_ t: Tab, _ sec: Double = 3) async -> (Bool, String) {
        downs = 0; undos = 0; Trace.start()
        let before = scene(t)
        key(t, "z", 6)
        let done = await until(sec) { await text(t, "return document.activeElement.value") == "" }
        return (done, "\(done ? "撤销了" : "没撤销") 收到按下 \(downs) 次 撤销 \(undos) 次｜\(before)｜经过：\(Trace.take())")
    }
    /// 查「输入框里第一下 ⌘Z 有时不撤销」用（再加 MDNOTE_TEST_STUDY=1）：同一件事换着条件多试几次，每次都重新进搜索框打字。
    func undoStudy(_ t: Tab, _ inSearch: String, first: Bool) async {
        say("研究 开头那一下（什么都没装）：\(first ? "撤销了" : "没撤销")")
        func go(_ label: String, _ ms: UInt64 = 400, pre: (() -> Void)? = nil) async {
            await clear(t); key(t, "k", 40)
            _ = await until(3) { await text(t, inSearch) == "INPUT" }
            _ = await js(t, "document.execCommand('insertText', false, 'abc')")
            await nap(ms)
            pre?()
            downs = 0; undos = 0; Trace.start()
            key(t, "z", 6)
            let done = await until(1.5) { await text(t, "return document.activeElement.value") == "" }
            say("研究 \(label)：\(done ? "撤销了" : "没撤销") 按下 \(downs) 撤销 \(undos)\(Trace.on ? "｜" + Trace.take() : "")\(done ? "" : "｜" + scene(t))")
        }
        for n in 2...4 { await go("什么都没装 第 \(n) 次") }
        Trace.stage(1); for n in 1...2 { await go("只记应用收到的按键和动作 第 \(n) 次") }
        Trace.stage(2); for n in 1...2 { await go("再记菜单 第 \(n) 次") }
        Trace.stage(3); for n in 1...2 { await go("再记窗口 第 \(n) 次") }
        Trace.stage(4); for n in 1...2 { await go("再记网页视图 第 \(n) 次") }
        for ms in [0, 100, 200, 800, 1500] as [UInt64] { await go("打完等 \(ms) 毫秒", ms) }
        for n in 1...2 { await go("按之前先看一眼屏幕上有哪些窗口 第 \(n) 次") { _ = self.scene(t) } }
        for n in 1...2 { await go("按之前先问一下输入法对象 第 \(n) 次") { _ = NSTextInputContext.current } }
        for n in 1...3 { await go("最后再照原样 第 \(n) 次") }
    }
    func need(_ name: String, _ c: Bool, _ x: Any? = nil) {
        if Self.needFront.contains(where: { $0.0 == name }) { covered.insert(name) } else { check("表里有这一项：\(name)", false) }
        check(name, c, x)
    }

    /// 只在 MDNOTE_TEST_FRONT=1 时跑。窗口真的到最前面，真的用按键、编辑菜单、剪贴板和面板。
    /// 到最前面只走一次平时那条路（点图标）；中途被别的程序拿走了最前面，不再抢回来，剩下的几项如实算不对。
    func frontGroup() async {
        let f1 = dir + "/Test_CheatSheet.md", names = Self.needFront.map { $0.0 }
        _ = await until(5) { !app.tabs.isEmpty }
        guard let t = app.tabs.first, await loaded(t, "MD 批注", 30) else { return check("启动后有一个窗口，页面载入了", false) }
        app.openFiles([f1])
        guard await loaded(t, "Test_CheatSheet"), await until(15, { await num(t, "return document.querySelectorAll('#doc .katex').length") > 10 }) else { return check("文件打开了", false) }

        _ = await sh("/usr/bin/open", ["-a", Bundle.main.bundlePath])      // 平时点 Dock 图标就是这条路
        let there = await until(8) { front(t) }
        need(names[0], there, "应用在最前面=\(NSApp.isActive) 是当前窗口=\(t.window.isKeyWindow)")
        guard there else { return say("没能到最前面，这一组剩下的没法测") }
        /// 还在最前面才测；不在了就如实算不对，不抢回来。
        func still(_ i: Int) -> Bool { if front(t) { return true }; need(names[i], false, "不在最前面了（被别的程序拿走，这一组不抢回来）"); return false }

        need(names[1], t.window.firstResponder === t.web || (t.window.firstResponder as? NSView)?.isDescendant(of: t.web) == true, t.window.firstResponder)

        if still(2) {
            act(t, "编辑", "全选")
            need(names[2], await until(4) { await num(t, "return getSelection().toString().length") > 200 })
            _ = await js(t, "getSelection().removeAllRanges(); document.activeElement.blur()")
        }

        await clipboard(t, names)

        let inSearch = "return document.activeElement.closest('#bar') ? document.activeElement.tagName : ''"
        if still(6) {
            await clear(t)
            key(t, "k", 40)
            need(names[6], await until(4) { await text(t, inSearch) == "INPUT" })
        }
        // 输入框里的 ⌘Z 页面不管，于是轮到编辑菜单的「撤销」，撤销的是输入框里的字
        for (i, how) in [(7, "key"), (8, "menu")] where still(i) {
            await clear(t)
            key(t, "k", 40)
            let inside = await until(3) { await text(t, inSearch) == "INPUT" }
            _ = await js(t, "document.execCommand('insertText', false, 'abc')")
            let typed = await text(t, "return document.activeElement.value") == "abc"
            await nap(400)                                            // 人打完字到按 ⌘Z 总要隔一会儿
            downs = 0; undos = 0
            if how == "key" { key(t, "z", 6) } else { act(t, "编辑", "撤销") }
            let undone = await until(3) { await text(t, "return document.activeElement.value") == "" }
            let said = "光标进了搜索框=\(inside) 字打进去了=\(typed) 值=\(await text(t, "return document.activeElement.value")) 收到按下 \(downs) 次 撤销 \(undos) 次 还在最前面=\(front(t)) \(undoState(t))"
            if how == "key" && !undone { say("诊断 第一下没撤销；三秒后再按一下：\((await pressZ(t)).1)") }
            if how == "key" && env["MDNOTE_TEST_STUDY"] == "1" { await undoStudy(t, inSearch, first: undone) }
            need(names[i], inside && typed && undone, said)
        }
        await clear(t)
        if still(9) {
            _ = await js(t, "document.querySelector('[data-k=\"L-03\"] .chip').click(); await new Promise(r => setTimeout(r, 200)); [...document.querySelectorAll('.menu button')].find(b => b.textContent.trim().startsWith('必抄')).click()")
            let changed = await until(6) { await text(t, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent") == "必抄" }
            key(t, "z", 6)
            let undone = await until(6) { await text(t, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent") == "可删" }
            need(names[9], changed && undone, await text(t, "return document.querySelector('[data-k=\"L-03\"] .chip').textContent"))
        }

        if still(10) {
            t.printPage()
            if await until(15, { t.window.attachedSheet != nil }), let sheet = t.window.attachedSheet {
                t.window.endSheet(sheet, returnCode: .cancel)
                need(names[10], await until(10) { t.window.attachedSheet == nil })
            } else { need(names[10], false, "打印面板没有出来") }
        }
        if still(11) {
            fire(t, "setTimeout(() => { window.__answer = confirm('要继续吗') }, 50)")
            if await until(6, { t.window.attachedSheet != nil }), let yes = button(t.window.attachedSheet, "确定") {
                yes.performClick(nil)
                let gone = await until(6) { t.window.attachedSheet == nil }, answer = await js(t, "return window.__answer") as? Bool
                need(names[11], gone && answer == true, answer)
            } else { need(names[11], false, "对话框没有出来") }
        }
        // 留一个没答的对话框：tests/app.sh 接下来从外面 kill 这个应用，它也得把服务停好再退（退没退好由 tests/app.sh 核对）
        fire(t, "setTimeout(() => confirm('这个对话框留着不答'), 50)")
        need(names[12], await until(8) { t.window.attachedSheet != nil })
        check("这一组的每一项都走到了", covered.count == names.count, names.filter { !covered.contains($0) })
    }

    /// 真的剪贴板（只在要到最前面的那一组里）。先把上面原来的东西整份存下来，用完原样放回去；系统会为读剪贴板问用户时就不做。
    func clipboard(_ t: Tab, _ names: [String]) async {
        var allowed = true
        if #available(macOS 15.4, *), NSPasteboard.general.accessBehavior != .alwaysAllow { allowed = false }
        guard allowed, front(t) else { for i in 3...5 { need(names[i], false, allowed ? "不在最前面了（被别的程序拿走，这一组不抢回来）" : "这台 Mac 上程序读剪贴板要先问用户，没有测") }; return }
        let pb = NSPasteboard.general
        let saved: [[(NSPasteboard.PasteboardType, Data)]] = pb.pasteboardItems?.map { i in i.types.compactMap { ty in i.data(forType: ty).map { (ty, $0) } } } ?? []
        restore = { [weak self] in                                    // 这一段走完就放回去；中途超时收场时也会放回去
            pb.clearContents()
            pb.writeObjects(saved.map { parts in let i = NSPasteboardItem(); parts.forEach { i.setData($0.1, forType: $0.0) }; return i })
            self?.restore = nil
        }
        defer { restore?() }
        _ = await js(t, "const h = document.querySelector('[data-k=\"P-01\"] .hd'), r = document.createRange(); r.selectNodeContents(h); getSelection().removeAllRanges(); getSelection().addRange(r)")
        let picked = await text(t, "return getSelection().toString().trim()")
        act(t, "编辑", "拷贝")
        let copied = await until(4) { pb.string(forType: .string)?.trimmingCharacters(in: .whitespacesAndNewlines) == picked }
        need(names[3], !picked.isEmpty && copied, picked)
        _ = await js(t, "getSelection().removeAllRanges()")
        pb.clearContents(); pb.setString("贴进来的字", forType: .string)
        key(t, "k", 40); _ = await until(3) { await text(t, "return document.activeElement.tagName") == "INPUT" }
        act(t, "编辑", "粘贴")
        need(names[4], await until(4) { await text(t, "return document.activeElement.value") == "贴进来的字" }, await text(t, "return document.activeElement.value"))
        await clear(t)
        // 剪贴板里是一张图（截图就是这样），没有点任何输入框
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 80, pixelsHigh: 50, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        pb.clearContents(); pb.setData(rep.representation(using: .png, properties: [:])!, forType: .png)
        act(t, "编辑", "粘贴")
        need(names[5], await until(8) { await text(t, "const y = document.querySelector('#tray'); return y.hidden ? '' : y.textContent").contains("图片") }, await text(t, "return document.querySelector('#toast').textContent"))
        _ = await js(t, "[...document.querySelectorAll('#tray button')].find(b => b.textContent.includes('不放了'))?.click()")
    }
}
