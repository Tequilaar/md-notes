// 安静检查：一边跑一条测试命令，一边每 0.1 秒看一眼屏幕，证明测试没有打扰正在用电脑的人。
// 用法（在仓库根目录）：
//   swiftc -O -o app/build.noindex/quiet tests/quiet.swift
//   app/build.noindex/quiet [--root 文件夹]… [--log 记录.txt] 命令 [参数…]      比如 app/build.noindex/quiet tests/app.sh
// 每次取样看两样：
//   一、最前面的程序是谁（lsappinfo front）。另外还听系统的通知，两次取样之间换过又换回去的也算。
//   二、屏幕上的窗口（CGWindowListCopyWindowInfo，只看在屏幕上的；不需要任何权限）：是谁的、在哪一层、有多透明、多大。
// 「测试进程」指：程序文件在 --root 给的文件夹里的进程（不给就是当前文件夹，也就是这个仓库），还有那条命令启动的所有进程。
// 算安静要同时满足：最前面的程序从来没有换成测试进程；测试进程在屏幕上的窗口，不透明度都不超过 0.05。
// 它自己不开窗口、不到最前面、不碰剪贴板。退出码：命令不是 0 就照它的；命令是 0 但不安静是 3。
import AppKit
import Darwin

var roots: [String] = [], logPath: String?, cmd: [String] = []
var args = Array(CommandLine.arguments.dropFirst())
while let a = args.first {
    if a == "--root", args.count > 1 { roots.append(args[1]); args.removeFirst(2) }
    else if a == "--log", args.count > 1 { logPath = args[1]; args.removeFirst(2) }
    else if a == "--" { cmd = Array(args.dropFirst()); break }
    else { cmd = args; break }
}
guard !cmd.isEmpty else { FileHandle.standardError.write(Data("用法：quiet [--root 文件夹]… [--log 记录.txt] 命令 [参数…]\n".utf8)); exit(64) }
if roots.isEmpty { roots = [FileManager.default.currentDirectoryPath] }
roots = roots.map { URL(fileURLWithPath: $0).resolvingSymlinksInPath().path }.map { $0.hasSuffix("/") ? $0 : $0 + "/" }

@Sendable func exe(_ pid: pid_t) -> String {
    var b = [CChar](repeating: 0, count: 4096)
    return proc_pidpath(pid, &b, UInt32(b.count)) > 0 ? String(cString: b) : ""
}
@Sendable func parent(_ pid: pid_t) -> pid_t {
    var i = proc_bsdinfo()
    return proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &i, Int32(MemoryLayout<proc_bsdinfo>.size)) > 0 ? pid_t(i.pbi_ppid) : 0
}
func run(_ tool: String, _ a: [String]) -> String {
    let p = Process(), o = Pipe()
    p.executableURL = URL(fileURLWithPath: tool); p.arguments = a
    p.standardInput = FileHandle.nullDevice; p.standardOutput = o; p.standardError = FileHandle.nullDevice
    guard (try? p.run()) != nil else { return "" }
    let d = o.fileHandleForReading.readDataToEndOfFile(); p.waitUntilExit()
    return String(decoding: d, as: UTF8.self)
}

let child = Process()
child.executableURL = URL(fileURLWithPath: "/usr/bin/env"); child.arguments = cmd
do { try child.run() } catch { FileHandle.standardError.write(Data("启动不了这条命令：\(error.localizedDescription)\n".utf8)); exit(64) }
let root = child.processIdentifier, me = getpid()

/// 是不是测试进程：程序文件在仓库里，或者是那条命令一路启动出来的。
var known: [pid_t: Bool] = [:]
func ours(_ pid: pid_t) -> Bool {
    if pid <= 1 || pid == me { return false }
    if let k = known[pid] { return k }
    let e = URL(fileURLWithPath: exe(pid)).resolvingSymlinksInPath().path
    var yes = !e.isEmpty && roots.contains { e.hasPrefix($0) }
    var p = pid, hops = 0
    while !yes && p > 1 && hops < 32 { if p == root { yes = true }; p = parent(p); hops += 1 }
    known[pid] = yes
    return yes
}

struct Seen { var t = 0.0; var who = ""; var what = "" }
let began = Date()
var samples = 0, frontBad: [Seen] = [], noted: [Seen] = [], winBad: [Seen] = [], fronts: [String: Int] = [:]
var most = 0, topAlpha = 0.0, topAlphaOther = 0.0, asn: [String: (pid_t, String)] = [:]
var logLines: [String] = []
let lock = NSLock()

func front() -> (pid_t, String) {
    let a = run("/usr/bin/lsappinfo", ["front"]).trimmingCharacters(in: .whitespacesAndNewlines)
    if a.isEmpty { return (0, "（没有）") }
    if let k = asn[a] { return k }
    let info = run("/usr/bin/lsappinfo", ["info", "-only", "pid", a])
    var pid: pid_t = 0
    if let r = info.range(of: #"pid = [0-9]+"#, options: .regularExpression) { pid = pid_t(info[r].dropFirst(6)) ?? 0 }
    let name = pid > 0 ? URL(fileURLWithPath: exe(pid)).lastPathComponent : a
    if pid > 0 { asn[a] = (pid, name) }
    return (pid, name.isEmpty ? a : name)
}

func sample() {
    let t = Date().timeIntervalSince(began)
    let (fp, fn) = front()
    var line = String(format: "%7.2f 最前面=%@(%d)", t, fn, fp)
    lock.lock(); defer { lock.unlock() }
    samples += 1
    fronts[fn, default: 0] += 1
    if ours(fp) { frontBad.append(Seen(t: t, who: "\(fn)(\(fp))")) }
    var n = 0
    for w in (CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]]) ?? [] {
        guard let pid = (w[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value, ours(pid) else { continue }
        let layer = (w[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0, alpha = (w[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1
        let b = w[kCGWindowBounds as String] as? [String: Any] ?? [:]
        let box = ["X", "Y", "Width", "Height"].map { String(Int((b[$0] as? NSNumber)?.doubleValue ?? 0)) }.joined(separator: ",")
        let name = w[kCGWindowOwnerName as String] as? String ?? "?"
        n += 1
        if layer == 0 { topAlpha = max(topAlpha, alpha) } else { topAlphaOther = max(topAlphaOther, alpha) }
        let what = "层 \(layer) 不透明度 \(alpha) 位置 \(box)"
        if alpha > 0.05 { winBad.append(Seen(t: t, who: "\(name)(\(pid))", what: what)) }
        line += " | \(name)(\(pid)) \(what)"
    }
    most = max(most, n)
    if logPath != nil { logLines.append(line) }
}

// 系统的通知：哪个程序到了最前面。取样之间一闪而过的也能听到。
NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) { n in
    guard let a = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
    let t = Date().timeIntervalSince(began)
    lock.lock(); defer { lock.unlock() }
    if ours(a.processIdentifier) { noted.append(Seen(t: t, who: "\(a.localizedName ?? "?")(\(a.processIdentifier))")) }
    if logPath != nil { logLines.append(String(format: "%7.2f 系统通知：到最前面的是 %@(%d)", t, a.localizedName ?? "?", a.processIdentifier)) }
}

let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "quiet.sample"))
timer.schedule(deadline: .now(), repeating: 0.1, leeway: .milliseconds(5))
timer.setEventHandler { sample() }
timer.resume()

func finish() -> Never {
    timer.cancel()
    sample()                                                          // 收尾再看一眼：命令退出以后不该还有它的窗口留在屏幕上
    lock.lock()
    let secs = Date().timeIntervalSince(began), rc = child.terminationStatus
    func list(_ a: [Seen]) -> String { a.prefix(12).map { String(format: "    第 %.1f 秒 %@ %@", $0.t, $0.who, $0.what) }.joined(separator: "\n") + (a.count > 12 ? "\n    ……一共 \(a.count) 次" : "") }
    print(String(format: "安静检查：命令跑了 %.1f 秒，取样 %d 次（每 0.1 秒一次），命令的退出码 %d", secs, samples, rc))
    print("最前面的程序：" + fronts.sorted { $0.value > $1.value }.map { "\($0.key) \($0.value) 次" }.joined(separator: "，"))
    print("最前面的程序换成测试进程：取样里 \(frontBad.count) 次，系统通知里 \(noted.count) 次")
    if !frontBad.isEmpty { print(list(frontBad)) }
    if !noted.isEmpty { print(list(noted)) }
    print("测试进程在屏幕上的窗口：最多同时 \(most) 个；普通窗口那一层最不透明的是 \(topAlpha)，别的层是 \(topAlphaOther)；超过 0.05 的有 \(winBad.count) 次")
    if !winBad.isEmpty { print(list(winBad)) }
    let quiet = frontBad.isEmpty && noted.isEmpty && winBad.isEmpty
    print(quiet ? "结果：安静" : "结果：不安静")
    if let p = logPath { try? (logLines.joined(separator: "\n") + "\n").write(toFile: p, atomically: true, encoding: .utf8) }
    exit(rc != 0 ? rc : quiet ? 0 : 3)
}

child.terminationHandler = { _ in DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { finish() } }
if !child.isRunning { DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { finish() } }      // 命令一眨眼就退出了，上面那一行可能没赶上
for s in [SIGINT, SIGTERM] {                                          // 被中途叫停：把那条命令也停掉，照样报结果
    signal(s, SIG_IGN)
    let src = DispatchSource.makeSignalSource(signal: s, queue: .main)
    src.setEventHandler { child.terminate() }
    src.resume()
    withExtendedLifetime(src) { _ = Unmanaged.passRetained(src) }
}
RunLoop.main.run()
