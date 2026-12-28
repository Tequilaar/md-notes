"""导出的文件位置、命名、内容核对和原子替换。"""
from __future__ import annotations

import datetime as dt
import hashlib
import html as htmllib
import os
import re
import stat
import tempfile
from pathlib import Path

import mdnote_core as core
from mdnote_core import Doc, NoteError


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


def replace(tmp: Path, path: Path, approved) -> None:
    try:
        check({path: approved})
        own = identity(tmp)
        if not core._swap(tmp, path):
            raise NoteError("这个磁盘不能安全替换导出文件，请另起文件名", 409)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    # 从这里起，临时位置上可能是别人刚刚写的版本，不能无条件清理。
    try:
        if identity(tmp) == approved:
            tmp.unlink()
            return
        if identity(path) == own and core._swap(tmp, path) and identity(tmp) == own:
            tmp.unlink()
            raise NoteError("导出时目标被换过，已放回后来文件。请核对后重试", 409)
    except (OSError, NoteError) as err:
        if not tmp.exists() and isinstance(err, NoteError):
            raise
    raise NoteError(f"导出时同时发生保存。请核对 {path} 和保留的文件 {tmp}", 409)


def _stage(folder: Path, data: bytes, mode: int) -> Path:
    """先在同一个文件夹里写成一个临时文件。名字每次都不一样：两个导出同时进行也不会撞上。"""
    fd, tmp = tempfile.mkstemp(dir=str(folder), prefix=".mdnote-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return Path(tmp)


def exports_dir() -> Path:
    return core.ensure_dir(core.data_dir() / "exports")


GEN = '<meta name="generator" content="MD 批注 '                 # 每个导出的文件开头都有这一行：凭它认「这是这个工具导出的」
PAIR = '<meta name="mdnote-pdf" content="'                       # 和它一起做出来的那份 PDF：内容的指纹、空格、文件名（只有用 -o 点了名的才记）


def _write_new(folder: Path, stem: str, ext: str, data: bytes, mode: int, numbered: bool = True) -> Path:
    """在 folder 里起一个还没有人用的名字写进去，绝不盖掉已有的文件：stem.ext，有了就 stem-2.ext、stem-3.ext……
    名字是用「建硬链接」占的，已经有同名的就失败、换下一个；所以同一秒里同时导出几份，各得各的文件。
    numbered=False：只试 stem.ext 这一个名字，占不到就报错（用户点了名的新文件，在排版的这一会儿被别人占了）。"""
    tmp = _stage(folder, data, mode)
    try:
        for n in range(1, 100000 if numbered else 2):
            p = folder / f"{stem}{'' if n == 1 else f'-{n}'}{ext}"
            try:
                os.link(tmp, p)
                return p
            except FileExistsError:
                continue
            except OSError:                                    # 这个盘不支持硬链接：直接建，同样是「已经有了就失败」
                try:
                    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
                except FileExistsError:
                    continue
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                return p
        raise NoteError(f"这个文件夹里同名的文件太多了，换一个地方或者清理一下：{folder}" if numbered
                        else f"这个位置刚刚多出来一个同名的文件，所以没有动它：{folder / (stem + ext)}。换一个文件名再导一次", 409)
    finally:
        tmp.unlink(missing_ok=True)


def _print(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:32]


def _ours(p: Path) -> tuple[bool, str]:
    """p 是不是这个工具以前导出的 .html；和它一起做出来的那份 PDF 叫什么（没有、或者那份 PDF 已经不是当时做的那一份，就是空）。"""
    try:
        with open(p, "rb") as f:
            top = f.read(4096).decode("utf-8", "replace")
    except OSError:
        return False, ""
    m = re.search(re.escape(PAIR) + r'([0-9a-f]{32}) ([^"]*)">', top)
    mark, pdf = (m[1], htmllib.unescape(m[2])) if m else ("", "")
    if not re.fullmatch(re.escape(p.stem) + r"(-\d+)?\.pdf", pdf):      # 只认和它同名的（或者同名加了号的）那一份
        return GEN in top, ""
    q = p.parent / pdf
    try:                                                       # 内容得和当时做出来的一模一样：用户后来放在这个名字上的别的 PDF，不算
        same = q.is_file() and not q.is_symlink() and q.stat().st_size <= 512 * 1024 * 1024 and _print(q.read_bytes()) == mark
    except OSError:
        same = False
    return GEN in top, pdf if same else ""


def _place(d: Doc, out: str | None, when: dt.datetime) -> tuple[Path, str, str, bool | dict, str]:
    """写到哪里：（文件夹，起名用的词干，用户点名的文件名，那个位置上原来有没有一份导出，和它一起做的 PDF 叫什么）。
    没说就放进数据文件夹的 exports，不放在 MD 旁边。用户没点文件名时（没说、或者只给了文件夹），名字由工具起，不盖已有的。
    点了名的文件已经在了：是这个工具以前导出的才换掉，别的一律不动。"""
    stem = re.sub(r"[\x00-\x1f/:\\]", "_", d.path.stem).lstrip(".")[:80] or "导出"
    stem = f"{stem}-{when:%Y%m%d-%H%M%S}"
    if not out:
        return exports_dir(), stem, "", False, ""
    p = Path(out).expanduser()
    if p.is_dir():
        return Path(os.path.realpath(p)), stem, "", False, ""
    if p.suffix.lower() not in (".html", ".htm"):
        raise NoteError("输出的文件名要以 .html 结尾（给一个文件夹也行，文件名由工具起）")
    folder = Path(os.path.realpath(p.parent))
    if not folder.is_dir():
        raise NoteError(f"没有这个文件夹：{folder}")
    p = folder / p.name                                        # 只认到文件夹这一层；文件名本身是个链接的话，不跟着它走
    if p.is_symlink():
        raise NoteError(f"这个位置是一个指向别处的链接（替身），写进去会改到它指的那个文件，所以没有导出：{p}。换一个文件名")
    if not os.path.lexists(p):
        return folder, stem, p.name, False, ""
    if not p.is_file():
        raise NoteError(f"这个位置已经有一个同名的东西，不是文件：{p}")
    existing = {p: identity(p)}
    ours, pdf = _ours(p)
    if pdf:
        existing[folder / pdf] = identity(folder / pdf)
        if _ours(p) != (ours, pdf):
            raise NoteError("输出文件已变化，请重新核对", 409)
    check(existing)
    if not ours:
        raise NoteError(f"这个位置已经有一个文件，不是这个工具导出的，所以没有动它：{p}。换一个文件名，或者先把它挪开")
    return folder, stem, p.name, existing, pdf
