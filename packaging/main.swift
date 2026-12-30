// 仅在用户从镜像启动安装器并明确选择安装后执行。测试用 tests/dmg.sh，不启动界面。
import AppKit

final class Installer: NSObject, NSApplicationDelegate {
    private let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
    private let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 400, height: 100),
                                styleMask: [.titled], backing: .buffered, defer: false)
    private var running = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate()
        let ask = NSAlert()
        ask.messageText = "安装 MD 批注 \(version)"
        ask.informativeText = """
        将在这台 Mac 上构建应用，放入「应用程序」，命令和程序文件放入 ~/.local。需要 Apple 命令行开发者工具和 Python 3.9 或更新版本。

        如果正在使用旧版，请先保存并退出。更新会切换本机服务，保留原来的笔记和批注。
        """
        ask.addButton(withTitle: "安装")
        ask.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
        guard ask.runModal() == .alertFirstButtonReturn else { NSApp.terminate(nil); return }
        guard let archive = Bundle.main.url(forResource: "source", withExtension: "tar.gz") else {
            finish("镜像内缺少程序文件，请重新取得完整的镜像。")
            return
        }
        running = true
        panel.title = "MD 批注 \(version)"
        let label = NSTextField(labelWithString: "正在本机安装，请稍候…")
        label.frame = NSRect(x: 24, y: 54, width: 350, height: 22)
        let bar = NSProgressIndicator(frame: NSRect(x: 24, y: 24, width: 352, height: 16))
        bar.isIndeterminate = true
        panel.contentView?.addSubview(label)
        panel.contentView?.addSubview(bar)
        panel.center()
        panel.makeKeyAndOrderFront(nil)
        bar.startAnimation(nil)
        let env = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin",
                   "TMPDIR": NSTemporaryDirectory(), "LANG": "zh_CN.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"]
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try install(archive: archive, environment: env) }
            DispatchQueue.main.async {
                switch result {
                case .success: self.finish(nil)
                case .failure(let e): self.finish(e.localizedDescription)
                }
            }
        }
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        running ? .terminateCancel : .terminateNow
    }

    private func finish(_ failure: String?) {
        running = false
        panel.orderOut(nil)
        let alert = NSAlert()
        if let message = failure {
            alert.alertStyle = .warning
            alert.messageText = "安装未全部完成"
            let detail = NSScrollView(frame: NSRect(x: 0, y: 0, width: 395, height: 160))
            let text = NSTextView(frame: detail.bounds)
            text.isEditable = false
            text.string = message
            text.font = .systemFont(ofSize: 12)
            detail.hasVerticalScroller = true
            detail.documentView = text
            alert.accessoryView = detail
        } else {
            alert.messageText = "MD 批注 \(version) 已安装"
            alert.informativeText = "请从「应用程序」打开「MD 批注」。在首页或正文的「更多」中可以打开新手导览。现在可以推出磁盘镜像。"
        }
        alert.addButton(withTitle: "完成")
        alert.runModal()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let installer = Installer()
app.setActivationPolicy(.regular)
app.delegate = installer
app.run()
