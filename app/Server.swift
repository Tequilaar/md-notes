// 本机服务：没有在跑就启动它，已经有一个好的就直接用；退出时只停自己启动的那一个。
import AppKit
import CryptoKit

/// 这一份应用的固定设置。构建时写进 Info.plist；环境变量 MDNOTE_PORT、MDNOTE_DATA 可以盖过（和 mdnote 命令一样，测试用）。
enum Config {
    static let info = Bundle.main.infoDictionary ?? [:]
    static let env = ProcessInfo.processInfo.environment
    static let name = info["CFBundleName"] as? String ?? "MD 批注"
    /// 端口要在 1 到 65535 之间。环境变量里写得不对就用构建时写进去的，那个也不对就用 8802（不对的端口连地址都拼不出来）。
    static let port: Int = {
        let fine = { (p: Int?) -> Int? in p.flatMap { (1...65535).contains($0) ? $0 : nil } }
        return fine(Int(env["MDNOTE_PORT"] ?? "")) ?? fine(info["MDNotePort"] as? Int) ?? 8802
    }()
    static let script = info["MDNoteScript"] as? String ?? ""
    static let home = env["HOME"] ?? NSHomeDirectory()
    /// 数据文件夹，写法和 mdnote_core.data_dir() 一致（服务用它的哈希表明自己是谁）。
    static let data: String = {
        guard let s = env["MDNOTE_DATA"], !s.isEmpty else { return home + "/.local/share/md-notes" }
        let lead = s.hasPrefix("//") && !s.hasPrefix("///") ? "//" : s.hasPrefix("/") ? "/" : ""
        guard !lead.isEmpty else { return home + "/" + s.split(separator: "/").filter { $0 != "." }.joined(separator: "/") }      // 相对路径：服务在家目录里启动，从那里算起
        let p = lead + s.split(separator: "/").filter { $0 != "." }.joined(separator: "/")
        return p
    }()
    static let dataHash = String(SHA256.hash(data: Data(data.utf8)).map { String(format: "%02x", $0) }.joined().prefix(16))
    static let log = URL(fileURLWithPath: data).appendingPathComponent("server.log")
    static var logShown: String { log.path.hasPrefix(home + "/") ? "~" + log.path.dropFirst(home.count) : log.path }
    /// 构建时写进去的解释器；它不在了就按常见的位置找。
    static var python: String? {
        ([info["MDNotePython"] as? String ?? ""] + ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"])
            .first { !$0.isEmpty && FileManager.default.isExecutableFile(atPath: $0) }
    }
    /// 工具自己的一个地址。path 只传写死在代码里的那几个（"/"、"/#last"、"/api/ping"），端口上面已经核对过，所以一定拼得出来。
    static func url(_ path: String = "/") -> URL { URL(string: "http://127.0.0.1:\(port)\(path)") ?? URL(string: "http://127.0.0.1:\(port)/")! }
}

/// 记住的几样：窗口位置、缩放、是不是总在浏览器里打开，还有自己最近启动的服务是哪一个。平时放在系统给应用的偏好设置里。
/// 测试时用 MDNOTE_APP_PREFS 指定一个文件，就只读写那个文件，不碰系统的偏好设置。
enum Settings {
    private static let file = Config.env["MDNOTE_APP_PREFS"].flatMap { $0.isEmpty ? nil : URL(fileURLWithPath: $0) }
    private static var kept = file.flatMap { NSDictionary(contentsOf: $0) as? [String: Any] } ?? [:]
    private static func get(_ k: String) -> Any? { file == nil ? UserDefaults.standard.object(forKey: k) : kept[k] }
    private static func put(_ k: String, _ v: Any?) {
        guard let file else { return UserDefaults.standard.set(v, forKey: k) }
        kept[k] = v
        (kept as NSDictionary).write(to: file, atomically: true)
    }
    static var zoom: Double {
        get { let z = get("pageZoom") as? Double ?? 1; return z >= 0.5 && z <= 3 ? z : 1 }
        set { put("pageZoom", newValue) }
    }
    static var browser: Bool {
        get { get("alwaysBrowser") as? Bool ?? false }
        set { put("alwaysBrowser", newValue) }
    }
    static var frame: NSRect? {
        get { (get("windowFrame") as? String).map(NSRectFromString) }
        set { put("windowFrame", newValue.map(NSStringFromRect)) }
    }
    /// 这个应用最近一次启动的服务（「进程号 启动时间」）。应用被强行结束时服务会留下来，下次启动靠这一条认出它是自己启动的。
    static var server: String? {
        get { get("ownServer") as? String }
        set { put("ownServer", newValue) }
    }
}

final class Server {
    enum State: Equatable { case idle, starting, up, failed(String) }
    private(set) var state = State.idle
    private(set) var child: Process?
    /// 上一次启动的服务，应用被强行结束后它留了下来，这一次接着用：它也是自己启动的，退出时一样要停。0 是没有。
    private(set) var kept: pid_t = 0
    private(set) var version = ""
    private var stamp = ""                                             // 正在应答的那个服务报的启动时间
    private var waiting: [(Bool) -> Void] = []
    private var quitting = false
    private var revived: [Date] = []
    private var logFrom: UInt64 = 0
    private var misses = 0
    private let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.connectionProxyDictionary = [:]; c.httpCookieStorage = nil; c.urlCache = nil
        return URLSession(configuration: c)
    }()

    /// 在跑的服务是这个应用启动的（这一次启动的，或者上一次启动、留下来的）：退出时归它停。
    var owns: Bool { child?.isRunning == true || (kept > 0 && kill(kept, 0) == 0) }
    var reason: String { if case .failed(let why) = state { return why }; return "" }

    /// 确认服务在跑；不在就启动，最多等 15 秒。几处同时问，只启动一次。
    func ensure(_ done: @escaping (Bool) -> Void) {
        waiting.append(done)
        guard waiting.count == 1 else { return }
        ping { ok in
            if ok { return self.finish(nil) }
            self.state = .starting
            self.kept = 0                                             // 留下来的那个不应答了：不再算自己的
            if !self.owns, let why = self.launch() { return self.finish(why) }
            self.wait(Date().addingTimeInterval(15))
        }
    }

    /// 页面开着的时候隔几秒看一眼：用的不是这一次启动的服务（别人启动的，或者上一次留下来的）、它又停了，就自己启动一个。
    func watch() {
        guard state == .up, child?.isRunning != true, waiting.isEmpty else { return }
        ping { ok in
            self.misses = ok ? 0 : self.misses + 1
            if self.misses >= 2 { self.misses = 0; self.ensure { _ in } }
        }
    }

    /// 退出应用时：只停自己启动的那一个。服务会把正在写的那一次写完再退。
    func stopOwn() {
        quitting = true
        let end = Date().addingTimeInterval(5)
        if let c = child, c.isRunning {
            c.terminate()
            while c.isRunning && Date() < end { usleep(20_000) }
        } else if kept > 0, let r = recorded(), r.pid == kept, r.id == Settings.server {      // 停之前再认一遍，免得停错
            kill(kept, SIGTERM)
            while kill(kept, 0) == 0 && Date() < end { usleep(20_000) }
        } else { return }
        Settings.server = nil
    }

    private func finish(_ why: String?) {
        state = why.map { .failed($0) } ?? .up
        if why == nil { claim() }
        let w = waiting; waiting = []
        w.forEach { $0(why == nil) }
    }

    private func wait(_ end: Date) {
        ping { ok in
            if ok { return self.finish(nil) }
            if let c = self.child, !c.isRunning { self.child = nil; return self.finish(self.exitReason(c)) }
            if Date() > end {
                if let c = self.child { self.child = nil; c.terminate() }      // 自己启动的那个卡住了：让它退，下次「重试」换一个新的
                return self.finish("等了 15 秒，服务还是没有回应。")
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.wait(end) }
        }
    }

    private func launch() -> String? {
        guard let py = Config.python else { return "这台 Mac 上没找到 python3。装好以后点「重试」。" }
        guard FileManager.default.isReadableFile(atPath: Config.script) else { return "找不到工具的程序文件：\(Config.script)\n把工具重新装一次（在它的文件夹里运行 ./install.sh）。" }
        let fm = FileManager.default
        // 源码文件夹里的那一份不碰真正的记录（规矩和 mdnote_core.data_dir 一样）：连记录文件夹和日志也不建
        let folder = URL(fileURLWithPath: Config.script).resolvingSymlinksInPath().deletingLastPathComponent()
        if (Config.env["MDNOTE_DATA"] ?? "").isEmpty, Config.env["MDNOTE_LIVE"] != "1", fm.fileExists(atPath: folder.appendingPathComponent(".git").path) {
            return "这个应用是直接在源码文件夹里构建的，不用你真正的记录。\n平时用：在源码文件夹里运行 ./install.sh，打开装好的那一个。"
        }
        try? fm.createDirectory(atPath: Config.data, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if !fm.fileExists(atPath: Config.log.path) { fm.createFile(atPath: Config.log.path, contents: nil, attributes: [.posixPermissions: 0o600]) }
        guard let h = try? FileHandle(forWritingTo: Config.log) else { return "写不了日志：\(Config.logShown)" }
        logFrom = h.seekToEndOfFile()
        let p = Process()
        p.executableURL = URL(fileURLWithPath: py)
        p.arguments = [Config.script, "serve", "--port", String(Config.port)]
        p.currentDirectoryURL = URL(fileURLWithPath: Config.home)
        p.standardInput = FileHandle.nullDevice; p.standardOutput = h; p.standardError = h
        p.terminationHandler = { [weak self] p in DispatchQueue.main.async { self?.ended(p) } }
        do { try p.run() } catch { return "启动不了 \(py)：\(error.localizedDescription)" }
        child = p
        return nil
    }

    /// 服务在用着的时候停了（比如装了新版本，或者有人运行了 mdnote stop）：再启动一次。一分钟里第四次就不再试，免得来回重启。
    private func ended(_ p: Process) {
        guard p === child, !quitting, state == .up else { return }
        child = nil
        let now = Date()
        revived = revived.filter { now.timeIntervalSince($0) < 60 }
        guard revived.count < 3 else { state = .failed("服务一分钟里停了好几次，先不再重启。\n" + exitReason(p)); return }
        revived.append(now)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { self.ensure { _ in } }
    }

    private func exitReason(_ p: Process) -> String {
        var tail = ""
        if let h = try? FileHandle(forReadingFrom: Config.log) {
            h.seek(toFileOffset: logFrom)
            tail = String(decoding: h.readDataToEndOfFile().suffix(1200), as: UTF8.self).split(separator: "\n").suffix(4).joined(separator: "\n")
        }
        if tail.contains("Address already in use") { return "端口 \(Config.port) 被别的程序占着，服务起不来。" }
        return tail.isEmpty ? "服务一启动就退出了（退出码 \(p.terminationStatus)）。" : "服务一启动就退出了：\n\(tail)"
    }

    private func ping(_ done: @escaping (Bool) -> Void) {
        let r = URLRequest(url: Config.url("/api/ping"), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 0.8)
        session.dataTask(with: r) { d, _, _ in
            let j = d.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async {
                // 同一个端口上可能是别的数据文件夹的服务（比如测试用的），那不是我们的
                let ok = j?["app"] as? String == "mdnote" && (j?["data"] as? String == Config.dataHash || self.mine())
                if ok { self.version = j?["version"] as? String ?? ""; self.stamp = j?["started_at"] as? String ?? "" }
                done(ok)
            }
        }.resume()
    }

    /// 数据文件夹的写法万一对不上：只要记下来的进程号就是自己启动的那个，也算。
    private func mine() -> Bool {
        guard let c = child, c.isRunning, let r = recorded() else { return false }
        return r.pid == c.processIdentifier
    }

    /// 服务自己记在 server.json 里的：进程号，还有「进程号 启动时间」（认它是哪一个用；进程号会被别的程序再用到，加上启动时间才不会认错）。
    private func recorded() -> (pid: pid_t, id: String)? {
        guard let d = try? Data(contentsOf: URL(fileURLWithPath: Config.data).appendingPathComponent("server.json")),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any], let pid = j["pid"] as? Int, pid > 1, pid <= Int(Int32.max),
              j["port"] as? Int == Config.port, let at = j["started_at"] as? String, !at.isEmpty else { return nil }
        return (pid_t(pid), "\(pid) \(at)")
    }

    /// 服务应答了。是这一次自己启动的：记下它是哪一个。不是：看它是不是上一次自己启动、应用被强行结束后留下来的那一个，
    /// 是的话退出时也归我们停。应答的、server.json 里记的、我们自己记的，三样对得上才算。
    private func claim() {
        guard let r = recorded(), r.id == "\(r.pid) \(stamp)" else { kept = 0; return }
        if let c = child, c.isRunning { kept = 0; if c.processIdentifier == r.pid, Settings.server != r.id { Settings.server = r.id } }
        else { kept = Settings.server == r.id && kill(r.pid, 0) == 0 ? r.pid : 0 }
    }
}
