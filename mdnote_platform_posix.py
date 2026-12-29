"""macOS 的文件操作和本机程序。独立于文稿、批注及服务模块。"""
from __future__ import annotations

import contextlib
import ctypes
import os
import secrets
import shutil
import stat
import subprocess
import unicodedata
from pathlib import Path

if os.name == "posix":  # Windows 的资源检查也会逐个导入源文件
    import fcntl
    _libc = ctypes.CDLL(None, use_errno=True)

APP_PATH = "/Applications/MD 批注.app"
SF_DATALESS = 0x40000000

def default_data_dir():
    return Path.home() / ".local/share/md-notes"

def display_dir(path_str):
    path, home = str(path_str), str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path

def is_readonly_locked(path):
    return bool(getattr(os.stat(path), "st_flags", 0) & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE))

def is_reparse_or_link(path):
    return path.is_symlink()

def file_state(path: Path | str) -> str:
    """只用 stat，不触发 iCloud 下载。返回 ok / missing / denied / cloud / notfile。"""
    try:
        st = os.stat(path)
    except PermissionError:
        return "denied"
    except OSError:
        return "missing"
    if getattr(st, "st_flags", 0) & SF_DATALESS:
        return "cloud"
    return "ok" if os.path.isfile(path) else "notfile"

def canonical_path(path) -> Path:
    """磁盘上真正的写法。大小写打得不一样，也得是同一个文件、同一份批注。"""
    p = Path(os.path.realpath(os.path.expanduser(str(path))))
    try:
        fd = os.open(p.parent, os.O_RDONLY)
        try:
            home = Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024).split(b"\0")[0]))
        finally:
            os.close(fd)
        names = os.listdir(home)
    except (OSError, AttributeError):
        return p
    fold = lambda s: unicodedata.normalize("NFC", s).casefold()
    same = [n for n in names if n == p.name] or [n for n in names if fold(n) == fold(p.name)]
    return home / (same[0] if len(same) == 1 else p.name)

@contextlib.contextmanager
def file_lock(lock_path, *, error=None):
    # files.lock 原来私有，practice.lock 沿用 a+b 的权限。
    flags = os.O_RDWR | os.O_CREAT
    registry = lock_path.name == "files.lock"
    fd = os.open(lock_path, flags if registry else flags | os.O_APPEND, 0o600 if registry else 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)

def append_line_locked(path, lock_path, payload, *, error=None):
    """POSIX 锁住实际日志，和旧进程使用同一把锁。独立锁路径留给其他平台。"""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        size = os.fstat(fd).st_size
        if size and os.pread(fd, 1, size - 1) != b"\n":
            payload = b"\n" + payload
        view = memoryview(payload)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    finally:
        os.close(fd)

def _write_tmp(path: Path, data: bytes) -> Path:
    tmp = path.with_name(f".{path.name[:80]}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return tmp

def _swap(a: Path, b: Path) -> bool:
    try:
        return _libc.renamex_np(os.fsencode(a), os.fsencode(b), ctypes.c_uint(2)) == 0
    except AttributeError:
        return False


def _copy_meta(src: Path, dst: Path) -> None:
    """把标签、扩展属性和权限带过去（copyfile 的 METADATA）。"""
    try:
        _libc.copyfile(os.fsencode(src), os.fsencode(dst), None, ctypes.c_uint(7))
        os.utime(dst)
    except (AttributeError, OSError):
        pass

def exchange_write(doc, data, base, *, error):
    """对调后检查换下来的原件。遇到并发写时先恢复，返回 False 交由调用方重读。"""
    if doc.path.stat().st_dev != doc.home.stat().st_dev:
        raise error("无法在同一磁盘保留原文件，请先用本机副本编辑", 409)
    # 对调前先独立保存本次输出。外部稍后写回旧内容也能找回这些字。
    # 包括对调遇到冲突而未成为正文的尝试，不能把它当作写入成功的凭据。
    doc._archive(data, doc.home / "versions" / "writes")
    tmp = doc._put(data)
    try:
        got = doc._read_bytes(tmp)
    except (error, OSError):
        doc._restore_exchange(tmp, data)
        raise
    if got == base:
        doc._retain(tmp, "正文已写入")
        return True
    # 保留被换下的文件本身。其他程序可能还拿着它的文件描述符。
    doc._restore_exchange(tmp, data)
    if not got:
        raise error("别的程序正在重写正文，已放回原文件。请稍后核对再保存", 409)
    return False

def replace_export(tmp, dst, approved, *, check, identity, error):
    path = dst
    try:
        check({path: approved})
        own = identity(tmp)
        if not _swap(tmp, path):
            raise error("这个磁盘不能安全替换导出文件，请另起文件名", 409)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    # 从这里起，临时位置上可能是别人刚刚写的版本，不能无条件清理。
    try:
        if identity(tmp) == approved:
            tmp.unlink()
            return
        if identity(path) == own and _swap(tmp, path) and identity(tmp) == own:
            tmp.unlink()
            raise error("导出时目标被换过，已放回后来文件。请核对后重试", 409)
    except (OSError, error) as err:
        if not tmp.exists() and isinstance(err, error):
            raise
    raise error(f"导出时同时发生保存。请核对 {path} 和保留的文件 {tmp}", 409)

def heic_jpeg(path, target):
    return subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(path), "--out", str(target)],
                          capture_output=True, timeout=60).returncode == 0

def hydrate_cloud(path, timeout=25):
    subprocess.run(["/bin/cat", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)

def pick_md_file(*, error) -> str | None:
    fake = os.environ.get("MDNOTE_PICK_FAKE")
    if fake is not None:
        return fake or None
    script = ["activate", 'POSIX path of (choose file of type {"net.daringfireball.markdown", "md", "markdown"} with prompt "选一个 Markdown 文件")']
    try:
        r = subprocess.run(["osascript", *[x for l in script for x in ("-e", l)]], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise error("选择文件的窗口一直没有关，已放弃", 408)
    if r.returncode:
        if "-128" in r.stderr:
            return None
        raise error("打不开选择文件的窗口：" + r.stderr.strip()[:200], 500)
    return r.stdout.strip() or None

def reveal_path(path):
    subprocess.Popen(["open", "-R", str(path)])

def open_url(url, app=None, *, quiet=False):
    if quiet:
        subprocess.run(["open", "-g", "-a", str(app), url, "--args", "--quiet"], check=False)
    elif not app or subprocess.run(["open", "-a", str(app), url], check=False).returncode:
        subprocess.run(["open", url], check=False)

def spawn_daemon(cmd, logf, cwd):
    with open(logf, "ab") as f:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True, cwd=str(cwd))

def stop_server(port, pid, token_path, *, error=None):
    """旧服务没有停服接口。上层已确认进程号和端口。"""
    os.kill(pid, 15)

JSC = ("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc",
       "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc",
       "/System/Library/Frameworks/JavaScriptCore.framework/Helpers/jsc")
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

def find_js_engine(use="", *, jsc=JSC):
    """用哪个程序跑 render.js：PATH 里有 node 就用它，没有就用系统自带的 jsc。use 指定其中一个（测试用）。"""
    node = shutil.which("node") if use != "jsc" else None
    if node:
        return "node", node
    if use != "node":
        for j in jsc:
            if os.access(j, os.X_OK):
                return "jsc", j
    return None

def find_pdf_browser() -> str | None:
    for c in ([os.environ["MDNOTE_CHROME"]] if os.environ.get("MDNOTE_CHROME") is not None else CHROME):      # MDNOTE_CHROME：测试用
        c = os.path.expanduser(c)
        if c and os.access(c, os.X_OK):
            return c
    return None

# openin_any 拦不住 XeTeX 用绝对路径读文件，所以交给系统的沙盒：读不到用户的文件，也不能写到别处、不能联网
SANDBOX = """(version 1)
(allow default)
(deny network*)
(deny file-read-data (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/etc")
  (subpath "/private/var/folders") (subpath "/private/var/tmp") (subpath "/private/var/log") (subpath "/private/var/root"))
(allow file-read-data (subpath "{t}") (subpath "{home}/Library/Fonts") (subpath "{home}/Library/texlive") (subpath "{home}/Library/texmf"))
(deny file-write*)
(allow file-write* (subpath "{t}") (subpath "{home}/Library/texlive") (subpath "/dev"))
"""
PATHS = "/Library/TeX/texbin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

def tikz_sandbox(cmd, tmpdir, *, error=None):
    policy = SANDBOX.format(t=os.path.realpath(tmpdir), home=Path.home())
    return ["/usr/bin/sandbox-exec", "-p", policy, *cmd] if os.path.exists("/usr/bin/sandbox-exec") else cmd
