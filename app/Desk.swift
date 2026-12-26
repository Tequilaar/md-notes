// 应用自己的代码往屏幕上摆东西、交给别的程序去开的那几件事，都从这里走。这里写的就是平时的做法。
// 只有测试用的那一份应用会把它们换掉（见 tests/app.swift）：窗口不显眼、不到最前面，面板和对话框只记下来不摆出来，
// 这样跑测试不打扰正在用电脑的人。正式的那一份里没有任何地方改它们。
// 不从这里走的只有菜单里直接连到系统的那几项（隐藏、隐藏其他、全部显示、最小化、缩放、前置全部窗口，还有系统自己加的全屏）：
// 它们是系统自带的动作，没有我们的代码。测试用的那一份在 tests/app.swift 里把它们拦住。
import AppKit

enum Desk {
    /// 窗口用哪一种。
    static var window: NSWindow.Type = NSWindow.self

    /// 把窗口拿到前面、成为当前窗口（收在 Dock 里的先放出来）；让应用到最前面。
    static var raise: (NSWindow) -> Void = { if $0.isMiniaturized { $0.deminiaturize(nil) }; $0.makeKeyAndOrderFront(nil) }
    static var activate: () -> Void = { NSApp.activate() }

    /// 交给系统去开（浏览器、邮件）；被跳转规则拦下的地址；在访达里把一个文件指给人看。
    static var outside: (URL) -> Void = { NSWorkspace.shared.open($0) }
    static var refused: (URL) -> Void = { _ in }
    static var reveal: (URL) -> Void = { NSWorkspace.shared.activateFileViewerSelecting([$0]) }

    /// 提示框：单独弹出来、点了才往下走的；贴在某个窗口上、等人回答的。
    static var alert: (NSAlert) -> Void = { $0.runModal() }
    static var sheet: (NSAlert, NSWindow, @escaping (NSApplication.ModalResponse) -> Void) -> Void = { $0.beginSheetModal(for: $1, completionHandler: $2) }

    /// 选文件、选保存位置的面板。给了窗口就贴在那个窗口上。回调里是选中的地址，取消了就是空的。
    static var choose: (NSSavePanel, NSWindow?, @escaping ([URL]) -> Void) -> Void = { p, w, done in
        let end = { (r: NSApplication.ModalResponse) in done(r != .OK ? [] : (p as? NSOpenPanel)?.urls ?? [p.url].compactMap { $0 }) }
        if let w { p.beginSheetModal(for: w, completionHandler: end) } else { end(p.runModal()) }
    }

    static var about: ([NSApplication.AboutPanelOptionKey: Any]) -> Void = { NSApp.orderFrontStandardAboutPanel(options: $0) }

    /// 打印：带面板的是「打印…」，不带面板、直接存成文件的是「导出 PDF…」。做完（或者取消）回调一次。
    static var print: (NSPrintOperation, NSWindow, @escaping (Bool) -> Void) -> Void = { op, w, done in
        op.runModal(for: w, delegate: PrintEnd(done), didRun: #selector(PrintEnd.ran(_:success:contextInfo:)), contextInfo: nil)
    }
}

/// 等一次打印做完。系统不替我们留着它，所以它自己留着自己，回调过就放手。
final class PrintEnd: NSObject {
    private var done: ((Bool) -> Void)?
    private var keep: PrintEnd?
    init(_ done: @escaping (Bool) -> Void) { self.done = done; super.init(); keep = self }
    @objc func ran(_ op: NSPrintOperation, success: Bool, contextInfo: UnsafeMutableRawPointer?) {
        let d = done; done = nil; keep = nil
        d?(success)
    }
}
