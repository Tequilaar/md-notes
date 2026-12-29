// 一个标签页：一个窗口加一个网页视图。几个标签页由系统合在同一个窗口里，也可以拖出去并排看。
import AppKit
import WebKit

/// 服务还没起来、或者起不来时盖在页面上的一层。用系统自带的控件，不是网页。
final class StatusView: NSView {
    enum Mode { case hidden, starting, failed }
    private(set) var mode = Mode.hidden
    let head = NSTextField(labelWithString: "")
    let body = NSTextField(wrappingLabelWithString: "")
    let retry = NSButton(title: "重试", target: nil, action: nil)
    let log = NSButton(title: "在访达里显示日志", target: nil, action: nil)
    var onRetry: (() -> Void)?
    private let spin = NSProgressIndicator()
    private var row = NSStackView()
    private var col = NSStackView()
    private var later: DispatchWorkItem?

    override init(frame: NSRect) {
        super.init(frame: frame)
        autoresizingMask = [.width, .height]; isHidden = true
        spin.style = .spinning; spin.isDisplayedWhenStopped = false
        head.font = .systemFont(ofSize: 17, weight: .semibold); head.alignment = .center
        body.alignment = .center; body.textColor = .secondaryLabelColor; body.isSelectable = true
        retry.bezelStyle = .rounded; retry.target = self; retry.action = #selector(again)
        log.bezelStyle = .rounded; log.target = self; log.action = #selector(reveal)
        row = NSStackView(views: [retry, log]); row.spacing = 10
        col = NSStackView(views: [spin, head, body, row])
        col.orientation = .vertical; col.spacing = 12; col.translatesAutoresizingMaskIntoConstraints = false
        addSubview(col)
        NSLayoutConstraint.activate([col.centerXAnchor.constraint(equalTo: centerXAnchor), col.centerYAnchor.constraint(equalTo: centerYAnchor),
                                     body.widthAnchor.constraint(lessThanOrEqualToConstant: 520)])
    }
    required init?(coder: NSCoder) { fatalError() }

    override func draw(_ r: NSRect) { NSColor.windowBackgroundColor.setFill(); r.fill() }
    override func mouseDown(with e: NSEvent) {}                       // 不让点击漏到下面的页面上

    /// 服务本来在跑时只是确认一下，很快就好，所以字晚一点才显示，免得闪一下。
    /// cover：先用窗口的底色把网页盖住。网页画出东西之前是一片白，深色外观下会刺眼地闪一下。
    func starting(now: Bool, cover: Bool = false) {
        mode = .starting; head.stringValue = "正在启动…"; body.stringValue = ""; body.isHidden = true; row.isHidden = true; retry.keyEquivalent = ""
        later?.cancel()
        col.isHidden = true; isHidden = !cover
        let w = DispatchWorkItem { [weak self] in
            guard let self, self.mode == .starting else { return }
            self.col.isHidden = false; self.isHidden = false; self.spin.startAnimation(nil)
        }
        later = w
        if now { w.perform() } else { DispatchQueue.main.asyncAfter(deadline: .now() + 0.3, execute: w) }
    }
    func failed(_ why: String) {
        later?.cancel(); mode = .failed; spin.stopAnimation(nil)
        head.stringValue = "服务没有起来"; body.stringValue = why + "\n日志在 " + Config.logShown
        body.isHidden = false; row.isHidden = false; col.isHidden = false; retry.keyEquivalent = "\r"; isHidden = false
    }
    func hide() { later?.cancel(); mode = .hidden; spin.stopAnimation(nil); retry.keyEquivalent = ""; isHidden = true }

    @objc private func again() { onRetry?() }
    @objc private func reveal() { Desk.reveal(Config.log) }
}

/// 只接受当前工具主页面的选文件请求。网页不能传路径，也拿不到系统面板的选择结果。
@MainActor
private final class FilePickerBridge: NSObject, WKScriptMessageHandler {
    weak var tab: Tab?

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        let frame = message.frameInfo, origin = frame.securityOrigin
        guard message.name == "mdnotePick", message.body as? String == "pick",
              let tab, message.webView === tab.web, tab.ready, !tab.parked, tab.isPage,
              frame.isMainFrame, let page = tab.web.url, let source = frame.request.url,
              Policy.own(page, port: Config.port), Policy.own(source, port: Config.port),
              page.path == "/", source.path == "/", source.host == page.host,
              origin.protocol == "http", origin.host == page.host, origin.port == Config.port else { return }
        tab.app.pick(nil)
    }
}

final class Tab: NSObject, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    unowned let app: App
    let window: NSWindow
    let web: WKWebView
    let status = StatusView()
    weak var opener: Tab?                                              // 是从哪一页点出来的（比如批注里的图片）
    var parked = false                                                 // 最后一个窗口被关掉后收起来的那一页，点 Dock 图标时原样拿回来
    private(set) var wanted: URL?                                      // 服务起来以后要载入的地址
    private var watch: [NSKeyValueObservation] = []
    private var tries = 0
    private var blank = true                                           // 这一页还没有画出过东西
    private var printed: ((Bool) -> Void)?

    init(app: App, frame: NSRect) {
        self.app = app
        let c = WKWebViewConfiguration()
        let picker = FilePickerBridge()
        c.userContentController.add(picker, name: "mdnotePick")
        c.websiteDataStore = .default()                              // 页面记在本地的东西（草稿、折叠、目录开关）跨重启留着
        web = WKWebView(frame: NSRect(origin: .zero, size: frame.size), configuration: c)
        web.allowsBackForwardNavigationGestures = true
        web.allowsMagnification = true
        web.isInspectable = true
        web.pageZoom = Settings.zoom
        web.autoresizingMask = [.width, .height]
        window = Desk.window.init(contentRect: frame, styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        super.init()
        picker.tab = self
        window.setFrame(frame, display: false)
        window.title = Config.name
        window.isReleasedWhenClosed = false; window.isRestorable = false
        window.minSize = NSSize(width: 640, height: 420)
        window.tabbingMode = .preferred; window.tabbingIdentifier = "mdnote"
        let box = NSView(frame: NSRect(origin: .zero, size: frame.size))
        status.frame = box.bounds; box.addSubview(web); box.addSubview(status)
        window.contentView = box
        window.delegate = self
        web.navigationDelegate = self; web.uiDelegate = self
        status.onRetry = { [weak self] in self?.again() }
        watch.append(web.observe(\.title) { [weak self] _, _ in self?.retitle() })
        watch.append(web.observe(\.url) { [weak self] _, _ in self?.retitle() })
    }

    /// 现在显示的（或者正要显示的）地址。
    var address: URL? { wanted ?? web.url }
    /// 是不是工具的页面（首页或某个文件），不是单独打开的图片。
    var isPage: Bool { address.map { Policy.own($0, port: Config.port) && ($0.path.isEmpty || $0.path == "/") } ?? false }
    var doc: String? { isPage ? Policy.doc(address) : nil }
    /// 页面已经显示出来，菜单里的打印、导出、缩放可以用。
    var ready: Bool { status.mode == .hidden && web.url != nil }
    /// 上一次打印或导出还没做完。
    var printing: Bool { printed != nil }

    func show(_ url: URL) {
        wanted = url
        if status.mode != .starting { status.starting(now: app.server.state != .up, cover: blank) }
        app.server.ensure { [weak self] ok in
            guard let self, let u = self.wanted else { return }
            guard ok else { return self.status.failed(self.app.server.reason) }
            self.wanted = nil
            // 第一次载入先盖着，页面画出来（didFinish）再揭开；万一等不到，三秒后也揭开
            if self.blank { DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in self?.uncover() } } else { self.status.hide() }
            self.web.load(URLRequest(url: u))
        }
    }
    private func uncover() {
        guard blank else { return }
        blank = false
        if status.mode == .starting && wanted == nil { status.hide() }
    }
    func again() { tries = 0; show(wanted ?? web.url ?? Config.url("/#last")) }
    func reload() { if status.mode != .hidden || web.url == nil { again() } else { web.reload() } }

    private func retitle() {
        let t = web.title ?? ""
        window.title = !isPage && web.url != nil ? "图片" : t.isEmpty ? Config.name : t
    }

    // MARK: 窗口

    func windowDidMove(_ n: Notification) { app.moved(self) }
    func windowDidEndLiveResize(_ n: Notification) { app.moved(self) }
    func windowDidResize(_ n: Notification) { if !window.inLiveResize { app.moved(self) } }
    func windowDidBecomeMain(_ n: Notification) { app.front = self }
    func windowDidBecomeKey(_ n: Notification) { app.front = self; if window.firstResponder === window { window.makeFirstResponder(web) } }
    func windowWillClose(_ n: Notification) { app.closed(self) }

    /// 让页面把还没存的草稿交给服务（页面自己在 pagehide 时会做这件事），然后回调。
    func flush(_ done: @escaping () -> Void) {
        guard ready, isPage else { return done() }
        web.evaluateJavaScript("dispatchEvent(new Event('pagehide'))") { _, _ in done() }
    }

    // MARK: 跳转规则

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url else { return decisionHandler(.cancel) }
        guard let frame = a.targetFrame else { decisionHandler(.cancel); return app.route(u, from: self) }      // 要开新窗口的链接
        switch Policy.decide(u, port: Config.port, mainFrame: frame.isMainFrame) {
        case .inside: decisionHandler(.allow)
        case .browser, .system: decisionHandler(.cancel); Desk.outside(u)
        case .refuse: decisionHandler(.cancel); Desk.refused(u)
        }
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        decisionHandler(r.canShowMIMEType ? .allow : .cancel)
    }
    /// 页面里的 window.open：不把新窗口交给页面，按同一套规则自己处理。
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url { app.route(u, from: self) }
        return nil
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        tries = 0
        // 盖着「服务没有起来」的时候，页面从别的路载入成功了（比如按了「后退」）：不用等人点「重试」，把那一层收掉，地址和标题以现在这一页为准
        if status.mode == .failed { wanted = nil; status.hide(); retitle() }
        uncover()
        if window.firstResponder === window { window.makeFirstResponder(web) }
    }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { broke(e) }
    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { broke(e) }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { show(web.url ?? Config.url("/#last")) }
    private func broke(_ e: Error) {
        let x = e as NSError
        if x.domain == NSURLErrorDomain && x.code == NSURLErrorCancelled { return }
        if x.domain == "WebKitErrorDomain" && (x.code == 102 || x.code == 204) { return }      // 被上面的规则拦下的
        let u = x.userInfo[NSURLErrorFailingURLErrorKey] as? URL ?? web.url ?? Config.url("/#last")
        guard Policy.own(u, port: Config.port) else { return }
        tries += 1                                                    // 多半是服务停了：确认一次服务再载入；两次还不行就把原因摆出来
        if tries <= 2 { show(u) } else { wanted = u; status.failed("页面打不开：\(x.localizedDescription)") }
    }

    // MARK: 页面里的对话框和选文件（现在的页面没有用到，留着免得以后点了没反应）

    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping () -> Void) {
        ask(m, ["好"]) { _ in done() }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping (Bool) -> Void) {
        ask(m, ["确定", "取消"]) { done($0 == .alertFirstButtonReturn) }
    }
    func webView(_ w: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String, defaultText t: String?, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping (String?) -> Void) {
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24)); field.stringValue = t ?? ""
        ask(m, ["确定", "取消"], field) { done($0 == .alertFirstButtonReturn ? field.stringValue : nil) }
    }
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping ([URL]?) -> Void) {
        guard window.isVisible else { return done(nil) }
        let o = NSOpenPanel(); o.allowsMultipleSelection = p.allowsMultipleSelection; o.canChooseDirectories = p.allowsDirectories
        Desk.choose(o, window) { done($0.isEmpty ? nil : $0) }
    }
    private func ask(_ m: String, _ buttons: [String], _ extra: NSView? = nil, _ done: @escaping (NSApplication.ModalResponse) -> Void) {
        guard window.isVisible else { return done(.alertSecondButtonReturn) }      // 窗口没开着就当作取消，不让页面一直等
        let a = NSAlert(); a.messageText = m; buttons.forEach { a.addButton(withTitle: $0) }
        if let extra { a.accessoryView = extra; a.window.initialFirstResponder = extra }
        Desk.sheet(a, window, done)
    }

    // MARK: 打印和导出 PDF（都按纸张分页，用页面自己的打印样式）

    private func paper() -> NSPrintInfo {
        let i = NSPrintInfo.shared.copy() as! NSPrintInfo
        i.topMargin = 40; i.bottomMargin = 40; i.leftMargin = 40; i.rightMargin = 40
        i.horizontalPagination = .fit; i.verticalPagination = .automatic
        i.isHorizontallyCentered = false; i.isVerticallyCentered = false
        return i
    }
    func printPage() { run(paper(), panel: true, nil) }
    func exportPDF(to url: URL, _ done: ((Bool) -> Void)? = nil) {
        let i = paper()
        i.jobDisposition = .save
        i.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = url
        run(i, panel: false, done)
    }
    private func run(_ info: NSPrintInfo, panel: Bool, _ done: ((Bool) -> Void)?) {
        guard printed == nil else { done?(false); return }             // 上一次还没做完
        let op = web.printOperation(with: info)
        op.showsPrintPanel = panel; op.showsProgressPanel = true
        op.view?.frame = web.bounds                                   // 不设的话 WebKit 打出来是空白页
        printed = done ?? { _ in }
        Desk.print(op, window) { [weak self] ok in
            let done = self?.printed
            self?.printed = nil; done?(ok)
        }
    }
}
