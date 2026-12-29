"""系统接口。导出文件的确认凭据由两端共用，底层不反向导入 core。"""
from __future__ import annotations

import hashlib
import os
import stat
import sys
from functools import partial
from pathlib import Path


class NoteError(Exception):
    def __init__(self, msg: str, status: int = 400, **extra):
        super().__init__(msg)
        self.status, self.extra = status, extra


def identity(path: Path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise NoteError("输出位置已经换了，请重新导出", 409)
    with path.open('rb') as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            raise NoteError("输出位置刚被替换，请重新导出", 409)
        content = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b''):
            content.update(block)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, content.digest())


def check(files):
    for path, approved in files.items():
        try:
            if identity(path) == approved:
                continue
        except OSError:
            pass
        raise NoteError(f"排版时输出文件变了，已停止替换。请核对 {path.name}", 409)


if sys.platform == "win32":
    try:
        import mdnote_platform_win as backend
    except ModuleNotFoundError as e:
        if e.name != "mdnote_platform_win":
            raise
        raise SystemExit("当前版本缺少 Windows 系统模块 mdnote_platform_win.py，请使用完整的 Windows 版本。") from None
else:
    import mdnote_platform_posix as backend

# 两端都从这里取得公共异常和导出核对函数，底层无需反向导入。
file_lock = partial(backend.file_lock, error=NoteError)
append_line_locked = partial(backend.append_line_locked, error=NoteError)
exchange_write = partial(backend.exchange_write, error=NoteError)
replace_export = partial(backend.replace_export, check=check, identity=identity, error=NoteError)
pick_md_file = partial(backend.pick_md_file, error=NoteError)
stop_server = partial(backend.stop_server, error=NoteError)
tikz_sandbox = partial(backend.tikz_sandbox, error=NoteError)

default_data_dir = backend.default_data_dir
canonical_path = backend.canonical_path
file_state = backend.file_state
is_readonly_locked = backend.is_readonly_locked
is_reparse_or_link = backend.is_reparse_or_link
hydrate_cloud = backend.hydrate_cloud
reveal_path = backend.reveal_path
open_url = backend.open_url
spawn_daemon = backend.spawn_daemon
find_pdf_browser = backend.find_pdf_browser
display_dir = backend.display_dir
JSC = getattr(backend, "JSC", ())


def find_js_engine(use="", *, jsc=JSC):
    if jsc is not JSC:  # 保留 Mac 导出测试替换 jsc 候选路径的入口。
        return backend.find_js_engine(use, jsc=jsc)
    return backend.find_js_engine(use)
