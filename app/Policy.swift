// 跳转规则：窗口里只显示本工具自己的页面，别的地址一律不在窗口里打开。
import Foundation

enum Verdict: Equatable {
    case inside      // 本工具自己的地址：留在窗口里
    case browser     // 别的 http、https：交给默认浏览器
    case system      // mailto：交给系统
    case refuse      // 其余一律不理（file、javascript、自定义协议……）
}

enum Policy {
    /// http://127.0.0.1:<本工具的端口> 或 http://localhost:<本工具的端口>，不带用户名和密码。
    static func own(_ u: URL, port: Int) -> Bool {
        guard u.scheme?.lowercased() == "http", let c = URLComponents(url: u, resolvingAgainstBaseURL: true),
              c.user == nil, c.password == nil, let h = c.host?.lowercased(), h == "127.0.0.1" || h == "localhost" else { return false }
        return (c.port ?? 80) == port
    }

    static func decide(_ u: URL, port: Int, mainFrame: Bool = true) -> Verdict {
        if own(u, port: port) { return .inside }
        switch u.scheme?.lowercased() {
        case "http", "https": return mainFrame && !(u.host ?? "").isEmpty ? .browser : .refuse
        case "mailto": return mainFrame ? .system : .refuse
        default: return .refuse
        }
    }

    /// 地址里的文件编号（?f=… 或 #f=…）；首页没有。
    static func doc(_ u: URL?) -> String? {
        guard let u, let c = URLComponents(url: u, resolvingAgainstBaseURL: true) else { return nil }
        if let f = c.queryItems?.first(where: { $0.name == "f" })?.value, !f.isEmpty { return f }
        if let h = c.fragment, h.hasPrefix("f="), h.count > 2 { return String(h.dropFirst(2)) }
        return nil
    }
}
