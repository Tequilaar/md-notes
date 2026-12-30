// 图形安装器和隔离演练走同一条路径。版本替换、回退点和应用构建仍归 install.sh。
import Foundation

struct InstallFailure: LocalizedError {
    let detail: String
    var errorDescription: String? { detail }
}

func install(archive: URL, environment: [String: String]) throws -> String {
    let files = FileManager.default
    let work = files.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try files.createDirectory(at: work, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    defer { try? files.removeItem(at: work) }

    @discardableResult
    func run(_ executable: String, _ arguments: [String]) throws -> String {
        let task = Process(), pipe = Pipe()
        task.executableURL = URL(fileURLWithPath: executable)
        task.arguments = arguments
        task.currentDirectoryURL = work
        task.environment = environment
        task.standardInput = FileHandle.nullDevice
        task.standardOutput = pipe
        task.standardError = pipe
        try task.run()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        let output = String(decoding: data, as: UTF8.self)
        guard task.terminationStatus == 0 else {
            throw InstallFailure(detail: output.isEmpty ? "安装中断，请核对已装版本。" : output)
        }
        return output
    }

    do {
        try run("/usr/bin/xcode-select", ["-p"])
        try run("/usr/bin/xcrun", ["--find", "swiftc"])
    } catch {
        throw InstallFailure(detail: "需要 Apple 命令行开发者工具。请在终端运行 xcode-select --install，装好后重新打开安装器。")
    }
    try run("/usr/bin/tar", ["-xzf", archive.path])
    return try run("/bin/bash", ["./install.sh"])
}
