// MD 批注.app：Dock 上的入口。它启动本机的网页服务，再用默认浏览器打开页面；自己没有窗口。
// 退出它，服务也一起停。读文件的权限记在它名下，所以由它来启动服务。
import AppKit

let port = 8802
let script = Bundle.main.object(forInfoDictionaryKey: "MDNoteScript") as? String ?? ""
let python = "/opt/homebrew/bin/python3"

final class App: NSObject, NSApplicationDelegate {
    var server: Process?
    var files: [String] = []
    var launched = false
    let quiet = CommandLine.arguments.contains("--quiet")

    func applicationDidFinishLaunching(_ n: Notification) {
        menu()
        launched = true
        if files.isEmpty { quiet ? up { _ in } : show() } else { let f = files; files = []; open(f) }
    }
    func applicationShouldHandleReopen(_ a: NSApplication, hasVisibleWindows: Bool) -> Bool { show(); return false }
    func application(_ a: NSApplication, open urls: [URL]) {          // Finder 里“打开方式 › MD 批注”，或把文件拖到图标上
        let f = urls.filter { $0.isFileURL }.map { $0.path }
        launched ? open(f) : files.append(contentsOf: f)
    }
    func applicationWillTerminate(_ n: Notification) {
        guard let s = server, s.isRunning else { return }
        s.terminate()                                                 // 服务会把正在写的那一次写完再退
        s.waitUntilExit()
    }

    @objc func show() { up { ok in if ok { self.browse("/#last") } } }
    @objc func pick() { up { ok in if ok { self.panel() } } }
    func panel() {
        let p = NSOpenPanel()
        p.allowedContentTypes = [.init(filenameExtension: "md")!, .init(filenameExtension: "markdown")!]
        p.message = "选一个 Markdown 文件"
        NSApp.activate(ignoringOtherApps: true)
        if p.runModal() == .OK, let u = p.url { open([u.path]) }
    }
    func open(_ paths: [String]) {
        up { ok in
            guard ok else { return }
            for p in paths { self.cli(["open", "--no-browser", p]) { out in
                if let u = URL(string: out.trimmingCharacters(in: .whitespacesAndNewlines)), u.scheme == "http" { NSWorkspace.shared.open(u) } else { self.alert("打不开这个文件", out) }
            } }
        }
    }
    func browse(_ p: String) { NSWorkspace.shared.open(URL(string: "http://127.0.0.1:\(port)\(p)")!) }

    /// 确认服务在跑；不在就启动，最多等 8 秒。
    func up(_ done: @escaping (Bool) -> Void) {
        ping { ok in
            if ok { return done(true) }
            if self.server?.isRunning != true {
                let s = Process()
                s.executableURL = URL(fileURLWithPath: python)
                s.arguments = [script, "serve", "--port", String(port)]
                let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/share/md-notes")
                try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
                let log = dir.appendingPathComponent("server.log")
                if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil) }
                if let h = try? FileHandle(forWritingTo: log) { h.seekToEndOfFile(); s.standardOutput = h; s.standardError = h }
                do { try s.run() } catch { self.alert("服务启动不了", error.localizedDescription); return done(false) }
                self.server = s
            }
            self.wait(80, done)
        }
    }
    func wait(_ n: Int, _ done: @escaping (Bool) -> Void) {
        ping { ok in
            if ok { return done(true) }
            if n == 0 { self.alert("服务没有起来", "看看 ~/.local/share/md-notes/server.log"); return done(false) }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.wait(n - 1, done) }
        }
    }
    func ping(_ done: @escaping (Bool) -> Void) {
        var r = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/ping")!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 0.8)
        r.httpMethod = "GET"
        URLSession.shared.dataTask(with: r) { d, _, _ in
            let ok = d.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["app"] as? String == "mdnote"
            DispatchQueue.main.async { done(ok) }
        }.resume()
    }
    func cli(_ args: [String], _ done: @escaping (String) -> Void) {
        DispatchQueue.global().async {
            let p = Process(), o = Pipe()
            p.executableURL = URL(fileURLWithPath: python); p.arguments = [script] + args
            p.standardOutput = o; p.standardError = o
            var t = ""
            do { try p.run(); t = String(decoding: o.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self); p.waitUntilExit() } catch { t = error.localizedDescription }
            DispatchQueue.main.async { done(t) }
        }
    }
    func alert(_ a: String, _ b: String) {
        let x = NSAlert(); x.messageText = a; x.informativeText = String(b.prefix(600))
        NSApp.activate(ignoringOtherApps: true); x.runModal()
    }
    func menu() {
        let bar = NSMenu(), a = NSMenuItem(), f = NSMenuItem()
        bar.addItem(a); bar.addItem(f)
        let am = NSMenu(); am.addItem(withTitle: "隐藏", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        am.addItem(withTitle: "退出 MD 批注（服务也会停）", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"); a.submenu = am
        let fm = NSMenu(title: "文件"); fm.addItem(withTitle: "打开网页", action: #selector(show), keyEquivalent: "n").target = self
        fm.addItem(withTitle: "打开 MD 文件…", action: #selector(pick), keyEquivalent: "o").target = self; f.submenu = fm
        NSApp.mainMenu = bar
    }
    func applicationDockMenu(_ s: NSApplication) -> NSMenu? {
        let m = NSMenu(); m.addItem(withTitle: "打开网页", action: #selector(show), keyEquivalent: "").target = self
        m.addItem(withTitle: "打开 MD 文件…", action: #selector(pick), keyEquivalent: "").target = self; return m
    }
}
let d = App()
NSApplication.shared.delegate = d
NSApplication.shared.setActivationPolicy(.regular)
NSApplication.shared.run()
