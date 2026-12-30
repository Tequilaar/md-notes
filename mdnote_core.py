"""mdnote_core：MD 批注的底层，不联网，也不依赖网页服务。

一个 MD 文件旁边最多多出一个同名的「X.批注.jsonl」和一个 images/ 文件夹：
- MD 正文只由网页服务写（用户在页面里编辑、接受建议、合并 AI 新加的条目）。
- 批注、回复、AI 的建议都是往 .批注.jsonl 末尾追加一行，从不改旧行。
- 开着「先同意再改」时，另存一份用户认可的正文；别的程序直接改了 MD，页面仍显示认可的那一版并询问。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import threading
import unicodedata
from pathlib import Path

import mdnote_platform as platform
from mdnote_platform import NoteError, file_state, canonical_path as on_disk
from mdnote_anchors import CTX, _common_prefix, _common_suffix, find_all, locate

VERSION = "1.6.2"          # 唯一的版本号：mdnote --version、/api/ping、页面「更多」、CHANGELOG 最上面一条都跟它走
DEFAULT_PORT = 8802
SF_DATALESS = getattr(platform.backend, "SF_DATALESS", 0)
LABELS = ("必抄", "待定", "可删")
AGENTS = ("claude", "codex", "gemini")
LOG_SUFFIX = ".批注.jsonl"
MIRROR = "comments.mirror.jsonl"          # 批注的第二份，在本机的数据文件夹里
MAX_MD = 20 * 1024 * 1024
WLOCK = threading.RLock()          # 同一个服务里，所有「读 → 改 → 写」都在这把锁里


# ---------------------------------------------------------------- 小工具

def source_checkout() -> bool:
    """这份代码是不是源码文件夹（git 仓库）里的那一份，而不是 install.sh 装好的那一份。"""
    return (Path(__file__).resolve().parent / ".git").exists()


def data_dir() -> Path:
    """本机记录放在哪里。源码文件夹里的那一份不设 MDNOTE_DATA 就不肯用真正的记录：
    改代码、跑试验时漏设一次，写进去的就是用户自己的记录文件夹。"""
    p = os.environ.get("MDNOTE_DATA")
    if not p and os.environ.get("MDNOTE_LIVE") != "1" and source_checkout():
        raise NoteError("这是源码文件夹里的那一份，不是装好的那一份。不设 MDNOTE_DATA，它用的就是你真正的记录（~/.local/share/md-notes），所以先停在这里。\n"
                        "试验和测试：设一个临时的 MDNOTE_DATA（要启动服务的话，再设一个临时的 MDNOTE_PORT）。\n"
                        "平时用：运行 ./install.sh，装好以后用 mdnote 命令。\n"
                        "确实要让这一份用真正的记录：加上 MDNOTE_LIVE=1。")
    return Path(p) if p else platform.default_data_dir()


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(kind: str) -> str:
    return f"{kind}-{dt.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


def sha(s: str | bytes) -> str:
    return hashlib.sha256(s.encode("utf-8", "surrogatepass") if isinstance(s, str) else s).hexdigest()[:16]


def body_hash(raw: str) -> str:
    return sha(raw.rstrip())


def clean_text(s: str, limit: int = 200_000) -> str:
    if not isinstance(s, str):
        raise NoteError("内容应该是文字")
    s = s.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8", "replace").decode("utf-8")
    if len(s) > limit:
        raise NoteError("内容太长", 413)
    bad = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", s)
    if bad:
        raise NoteError(f"内容里有看不见的控制字符（U+{ord(bad.group()):04X}），多半是反斜杠被转义掉了，例如 \\forall 变成了换页符")
    return s


def write_json(path: Path, obj) -> None:
    ensure_dir(path.parent)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


STATE_MSG = {
    "missing": "找不到这个文件，可能被移动或改名了。请打开新位置的那个文件；以前的记录用 mdnote moved 旧路径 新路径 接过去",
    "denied": "没有权限读这个文件。请在「系统设置 › 隐私与安全性 › 文件与文件夹」里允许「MD 批注」读桌面",
    "cloud": "这个文件还没从 iCloud 下载到本机",
    "notfile": "这不是一个文件",
}


AWAY = "批注文件是一个链接，指到了别的文件夹里的「{}」，所以不往里写。请把真正的批注文件放到 MD 旁边，换掉这个链接"


def read_bytes(path: Path) -> bytes:
    s = file_state(path)
    if s != "ok":
        raise NoteError(STATE_MSG[s], 404 if s == "missing" else 409, state=s, path=str(path))
    try:
        return Path(path).read_bytes()
    except PermissionError:
        raise NoteError(STATE_MSG["denied"], 409, state="denied")
    except OSError as e:
        raise NoteError(f"读文件出错：{e.strerror or e}", 409, state="error")


# 保留旧的对调入口，故障复现仍能在真实的对调前插入一次外部保存。
_swap = getattr(platform.backend, "_swap", None)
_write_tmp = getattr(platform.backend, "_write_tmp", None)
_copy_meta = getattr(platform.backend, "_copy_meta", None)


# ---------------------------------------------------------------- 把正文切成一段一段

HEAD = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
FENCE = re.compile(r"[ \t]*(`{3,}|~{3,})(.*)$")
ID_RE = re.compile(r"([A-Z]{1,3}\d{0,2}-(?:\d{1,3}(?:e\d{1,2})?|e\d{1,2}))(?=$|[\s·:：])")      # 条目 L-02、D5-03；例题 L-02e1、D5-e1
OLD_ID = re.compile(r"[A-Z]{1,3}-\d{1,3}(?:e\d{1,2})?(?=$|[\s·:：])")
EX_RE = re.compile(r"e\d{1,2}$")
CODE_RE = re.compile(r"([A-Z]{1,3}\d{0,2})(?=[ \t]*(?:$|[·:：]))")                                     # 题型或模块：「D5 · …」「L：…」；「BFS 的写法」不算
LABEL_LINE = re.compile(r"标签[：:][ \t]*(\S*)[ \t]*$")
FOLD_RE = re.compile(r"(?:例题|例\s*\d|例[：:]|解答|我的做法|Beispiel|Lösung|Example|Solution)", re.I)
FRONT = "front"


def _front_end(lines: list[str]) -> int:
    """返回第一条结束线的下标，找不到返回 0。起止两行都算在最前面的 200 行里。"""
    if re.fullmatch(r"---[ \t]*", lines[0]):
        for i, line in enumerate(lines[1:200], 1):
            if re.fullmatch(r"(---|\.\.\.)[ \t]*", line):
                return i
    return 0


def split(text: str) -> list[dict]:
    """按标题切段。每个字符都属于某一段，拼回去和原文一字不差。"""
    parts, stack, used, seen, olds = [], [], {"": 1, FRONT: 1}, {"", FRONT}, {"", FRONT}      # 开头两段的名字先占住
    lines = text.split("\n")
    pos, fence, front = 0, None, _front_end(lines)
    cur = {"key": FRONT if front else "", "level": 0, "id": None, "title": "", "start": 0, "line": 1}

    def close(end):
        cur["raw"] = text[cur["start"]:end]
        if cur["raw"] or cur["key"]:
            parts.append(cur)

    for n, line in enumerate(lines):
        nxt = pos + len(line) + 1
        if front:
            if n == front:
                front = False
                close(min(nxt, len(text)))
                cur = {"key": "", "level": 0, "id": None, "title": "", "start": min(nxt, len(text)), "line": n + 2}
            pos = nxt
            continue
        f = FENCE.match(line)
        if fence:
            if f and f[1][0] == fence[0] and len(f[1]) >= len(fence) and not f[2].strip():
                fence = None
        elif f and not (f[1][0] == "`" and "`" in f[2]):
            fence = f[1]
        elif (h := HEAD.match(line)):
            close(pos)
            level, title = len(h[1]), " ".join((h[2] or "").split())
            while stack and stack[-1][0] >= level:
                stack.pop()
            i = ID_RE.match(title)
            parent = stack[-1][1] if stack else ""
            key = i[1] if i else (parent + "/" if parent else "") + title
            base, c = key, used.get(key, 0) + 1
            key = base if c == 1 else f"{base}~{c}"
            while key in seen:                                 # 每一段的名字都不一样
                c += 1
                key = f"{base}~{c}"
            used[base] = c
            seen.add(key)
            stack.append((level, key))
            cur = {"key": key, "level": level, "id": i[1] if i else None, "title": title, "start": pos, "line": n + 1}
            m = OLD_ID.match(title)                            # 1.1 版给它起的名字：以前写的批注还按那个找得到
            b1 = title[:m.end()] if m else (stack[-2][2] + "/" if len(stack) > 1 and stack[-2][2] else "") + title
            old, k = b1, 1
            while old in olds:
                k += 1
                old = f"{b1}~{k}"
            olds.add(old)
            stack[-1] = (level, key, old)
            if old != key:
                cur["was"] = old
            if c > 1 and i:
                cur["dup"] = True
        pos = nxt
    close(len(text))
    for p in parts:
        p["hash"] = body_hash(p["raw"])
    return parts


def index(parts: list[dict], key: str) -> int:
    for i, p in enumerate(parts):
        if p["key"] == key:
            return i
    return -1


def subtree(parts: list[dict], i: int) -> int:
    """第 i 段连同它下面的小标题，到哪一段为止（不含）。"""
    j = i + 1
    if parts[i]["level"]:
        while j < len(parts) and parts[j]["level"] > parts[i]["level"]:
            j += 1
    return j


def _formats(text: str) -> list[str]:
    """与切段共用前导块边界。也允许直接检查带 BOM 或 CRLF 的原文。"""
    if not text.startswith(("---", "\ufeff---")):
        return []
    lines = [line.removesuffix("\r") for line in text.split("\n", 200)[:200]]
    lines[0] = lines[0].removeprefix("\ufeff")
    values = []
    for line in lines[1:_front_end(lines)]:
        if FENCE.match(line):
            break
        if line.startswith("format:"):
            values.append(line[7:].strip(" \t"))
    return values


def is_sheet(text: str, *, include_notes: bool = True) -> bool:
    """默认保护包含课程笔记，旧版编号新增只认小抄。"""
    return any(value.startswith("cheatsheet") or
               (include_notes and re.fullmatch(r"course-notes?(?:-v[0-9]+)?", value))
               for value in _formats(text))


def is_item(p: dict) -> bool:
    """带标签的条目（例题不算）。"""
    return bool(p["id"]) and not EX_RE.search(p["id"])


def code_of(p: dict) -> str:
    """题型或模块的代号：「D5 · 写成 FOL」→ D5；条目和别的标题返回空。"""
    m = CODE_RE.match(p["title"]) if p["level"] and not p["id"] else None
    return m[1] if m else ""


def open_fence(raw: str) -> bool:
    """有没有没配对的 ```。"""
    fence = None
    for line in raw.split("\n"):
        f = FENCE.match(line)
        if fence:
            if f and f[1][0] == fence[0] and len(f[1]) >= len(fence) and not f[2].strip():
                fence = None
        elif f and not (f[1][0] == "`" and "`" in f[2]):
            fence = f[1]
    return bool(fence)


def label_of(raw: str) -> tuple[str | None, int]:
    """条目的标签和它所在的行号（段内，从 0 数）；没有就 (None, -1)。"""
    for n, line in enumerate(raw.split("\n")[1:], 1):
        if line.strip():
            m = LABEL_LINE.match(line.strip())
            return (m[1], n) if m else (None, -1)
    return None, -1


# ---------------------------------------------------------------- 批注的位置

def make_anchor(raw: str, start: int, end: int, view: str | None = None) -> dict:
    if not (0 <= start < end <= len(raw)):
        raise NoteError("选中的位置不对，请重新选一次")
    a = {"quote": raw[start:end], "pre": raw[max(0, start - CTX):start], "suf": raw[end:end + CTX], "start": start}
    if view and view != a["quote"]:
        a["view"] = view[:400]
    return a


# ---------------------------------------------------------------- 一个 MD 文件

def doc_id(path: Path) -> str:
    return sha(unicodedata.normalize("NFC", str(path)))[:12]


def known() -> dict:
    return read_json(data_dir() / "files.json", {})


def files_locked():
    """改 files.json（打开过哪些文件）时拿着这把锁：读出来、改、整份写回要连在一起做。
    不然两个进程同时 mdnote open，后写的那个会把先写的那一条盖掉。
    锁加在旁边的 files.lock 上：files.json 每次是整份换掉的，锁在它自己身上会跟着丢。拿着锁的时候不要再拿一次。"""
    return platform.file_lock(ensure_dir(data_dir()) / "files.lock")


def remember(d: "Doc") -> None:
    with files_locked():
        files = known()
        files = files if isinstance(files, dict) else {}
        files[d.id] = {"path": str(d.path), "opened": now(), "mode": (files.get(d.id) or {}).get("mode")}
        write_json(data_dir() / "files.json", files)


RECORDS = ("comment", "suggest", "add", "merged", "refused", "reply", "edit", "short", "del", "ask", "tag", "state", "anchor", "decide", "mode", "look", "lookoff")


def well_formed(e) -> bool:
    """一行记录的样子对不对：缺了要用的东西，或者该是文字的不是文字，就当作坏行。不认识的种类（以后的版本写的）照样放行。"""
    if not (isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("t"), str)):
        return False
    t, text = e["t"], lambda *ks: all(isinstance(e.get(k), str) for k in ks)
    if t in ("propose_add", "add_prepare", "r2_start", "r2_attempt", "r2_correct", "r2_close"):
        if not text("by", "at"):
            return False
        if t == "propose_add":
            return text("kind", "unit", "title", "text") and e["kind"] in ("item", "example") and all(
                isinstance(e[k], str) for k in ("module", "to") if k in e)
        if t == "add_prepare":
            return text("to", "unit", "before", "after", "accepted_before", "accepted_after", "title")
        if t == "r2_start":
            return True
        if not text("round_id"):
            return False
        if t == "r2_close":
            ids = e.get("included_ids")
            return isinstance(ids, list) and all(isinstance(k, str) for k in ids)
        return isinstance(e.get("fact"), dict) and (t == "r2_attempt" or text("replaces"))
    if t == "r2_title":
        ids = e.get("targets")
        return text("unit","title","round_id","at","by") and isinstance(ids,list) and all(isinstance(i,str) for i in ids)
    if t == "mode" and type(e.get("strict")) is not bool:
        return False
    if t not in RECORDS:
        return True
    a, step = e.get("anchor"), e.get("step")
    return (text("by", "at")
            and all(isinstance(e[k], str) for k in ("unit", "text", "old", "new") if k in e)
            and all(isinstance(e.get(k), (str, type(None))) for k in ("to", "re", "base", "why", "was", "kind", "module", "src"))
            and (a is None or isinstance(a, dict) and isinstance(a.get("quote"), str) and all(isinstance(a[k], str) for k in ("pre", "suf", "view") if k in a))
            and (not step or isinstance(step, list) and len(step) == 2 and all(isinstance(x, str) for x in step))
            and (t != "suggest" or text("unit") and (e.get("kind") == "delete" or text("old", "new")))
            and (t != "add" or text("kind", "unit", "title", "text")))


class Doc:
    _read_bytes = staticmethod(read_bytes)

    def __init__(self, path: str | Path):
        p = on_disk(path)
        if p.suffix.lower() not in (".md", ".markdown"):
            raise NoteError("只能打开 .md 文件")
        self.path, self.id = p, doc_id(p)
        self.log = p.with_name(p.stem + LOG_SUFFIX)
        self.home = data_dir() / "docs" / self.id
        self._merged = False

    # -- 正文
    def read(self) -> str:
        data = read_bytes(self.path)
        if len(data) > MAX_MD:
            raise NoteError("文件太大（超过 20 MB）", 413)
        try:
            t = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise NoteError("这个文件不是 UTF-8 编码，打开会乱码，所以没有打开")
        return t.replace("\r\n", "\n")

    def _encode(self, text: str, like: bytes) -> bytes:
        if b"\r\n" in like and like.count(b"\r\n") == like.count(b"\n"):
            text = text.replace("\n", "\r\n")
        data = text.encode("utf-8")
        return b"\xef\xbb\xbf" + data if like.startswith(b"\xef\xbb\xbf") else data

    def write(self, build) -> tuple[str, str]:
        """build(现在的正文) → 新正文。返回 (旧, 新)。别的程序在最后一刻写过就在它的基础上重来。"""
        with WLOCK:
            if platform.is_readonly_locked(self.path):
                raise NoteError("这个文件在访达里上了锁，没有保存。在「显示简介」里取消锁定后再试", 409, code="fixed")
            for _ in range(4):
                base = read_bytes(self.path)
                if len(base) > MAX_MD:
                    raise NoteError("文件太大，先不保存", 413)
                try:
                    old = base.decode("utf-8-sig").replace("\r\n", "\n")
                except UnicodeDecodeError:
                    raise NoteError("正文暂时不是 UTF-8 编码，请核对后重试", 409)
                new = build(old)
                if new == old:
                    return old, new
                data = self._encode(new, base)
                if len(data) > MAX_MD:
                    raise NoteError("保存后会超过 20 MB，请先缩短正文", 413)
                self.keep_version(base)
                if platform.exchange_write(self, data, base):
                    return old, new
            raise NoteError("正文一直在变化，已停止保存，请核对最新内容", 409)

    def _put(self, data: bytes) -> Path:
        """只对调已经存在的两个文件。成功后由调用方处理旧文件。"""
        tmp = _write_tmp(self.path, data)
        try:
            _copy_meta(self.path, tmp)
            if not _swap(tmp, self.path):
                raise NoteError("无法安全对调文件，已停止保存。请检查文件位置和磁盘", 409)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return tmp

    def _retain(self, tmp: Path, status: str) -> None:
        """对调下来的文件可能还有程序在写，保留文件本身。"""
        try:
            history = ensure_dir(self.home / "versions" / "originals")
            os.rename(tmp, history / (dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f-") + secrets.token_hex(6) + ".md"))
            for old_file in sorted(history.glob("*.md"),key=lambda p:p.stat().st_ctime_ns)[:-200]:
                old_file.unlink(missing_ok=True)
        except OSError as err:
            if tmp.exists():
                raise NoteError(f"{status}，原文件仍在 {tmp}。请核对后继续", 409) from err

    def _restore_exchange(self, tmp: Path, own: bytes) -> None:
        """发生冲突时先还原文件。恢复途中又有保存，不能丢弃刚被换下的版本。"""
        expected = own
        for n in range(4):
            try:
                # 先记录将要归还的实际文件，交换之后不能再假定路径仍指向它。
                before = tmp.stat()
                value = tmp.read_bytes()
                self.keep_version(value)
                if not _swap(tmp, self.path):
                    break
                displaced = tmp.read_bytes()
                if not os.path.samestat(before, self.path.stat()) or self.path.read_bytes() != value:
                    if displaced != expected:
                        self.keep_version(displaced)
                    break
            except (OSError, NoteError) as err:
                raise NoteError(f"恢复或备份未完成，请核对正文与保留的文件 {tmp}", 409) from err
            if displaced == expected:
                self._retain(tmp, "已放回原文件")
                if n:
                    raise NoteError("恢复时另有程序保存，已停止重试，请核对正文和旧版本", 409)
                return
            expected = value
        raise NoteError(f"文件仍在变化，请核对正文与保留的文件 {tmp}", 409)

    def keep_version(self, data: bytes) -> None:
        self._archive(data, self.home / "versions")

    def _archive(self, data: bytes, folder: Path) -> None:
        d = ensure_dir(folder)
        name = f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}-{secrets.token_hex(3)}.md"
        with (d / name).open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        olds = sorted(x.name for x in d.glob("*.md"))
        last = {n[:8]: n for n in olds}                       # 每天最后一版一直留着
        for n in olds[:-200]:
            if last[n[:8]] != n:
                (d / n).unlink(missing_ok=True)

    # -- 批注记录
    def log_files(self) -> list[Path]:
        stem = unicodedata.normalize("NFC", self.log.name[:-len(".jsonl")])
        try:                                                   # 只改了文件名大小写时，旧的批注文件也认
            names = [n for n in os.listdir(self.path.parent)
                     if n.endswith(".jsonl") and re.fullmatch(re.escape(stem) + r"( \d+)?\.jsonl", unicodedata.normalize("NFC", n), re.I)]
        except OSError as e:
            raise NoteError(f"读不了这个文件夹：{e.strerror}", 409, state="denied")
        return [self.path.parent / n for n in sorted(names, key=len)]

    def events(self, *, conflicts=None) -> tuple[list[dict], list[str]]:
        """所有记录，按时间排好；坏行原样留着，只报告。读失败就抛错，绝不当成「没有批注」。"""
        out, seen, bad = [], {}, []
        for p in self.log_files():
            for n, line in enumerate(read_bytes(p).split(b"\n"), 1):
                if not line.strip():
                    continue
                try:
                    e = json.loads(line.decode("utf-8"))
                    if not well_formed(e):
                        raise ValueError
                except (ValueError, RecursionError):
                    bad.append(f"{p.name} 第 {n} 行读不出来，已跳过并原样保留")
                    continue
                if e["id"] in seen:
                    if seen[e["id"]] == e:
                        continue
                    if conflicts is not None:
                        conflicts.add(e["id"])
                    bad.append(f"{p.name} 第 {n} 行的编号和另一条重复，两条都保留")
                    e = {**e, "id": f"{e['id']}~{n}"}
                seen[e["id"]] = e
                out.append(e)
        out = [e for _, e in sorted(enumerate(out), key=lambda x: (str(x[1].get("at", "")), x[0]))]
        return out, bad

    def log_away(self) -> str | None:
        """批注文件是链接、又指到 MD 所在的文件夹外面去了：返回它指着哪里。指着同一个文件夹里的不算。"""
        if not platform.is_reparse_or_link(self.log):
            return None
        to = os.path.realpath(self.log)
        return None if os.path.dirname(to) == os.path.realpath(self.path.parent) else to

    def log_here(self) -> None:
        twin = self.path.with_suffix(".markdown" if self.path.suffix.lower() == ".md" else ".md")
        if twin.exists():
            raise NoteError("这里有同名的 .md 与 .markdown，无法判断批注归属，请先区分文件名", 409)
        """往批注文件里写之前：指到别处的链接不写，免得把一行批注加到不相干的文件末尾。"""
        if (to := self.log_away()):
            raise NoteError(AWAY.format(to), 409)

    def append(self, *events: dict) -> None:
        """追加。先补上可能缺的换行，这样写到一半断掉的最后一行不会连累新的一行。"""
        if not events:
            return
        self.log_here()
        if self.log.exists() and file_state(self.log) != "ok":
            raise NoteError("批注文件现在读不了，先不写入：" + STATE_MSG[file_state(self.log)], 409)
        data = b"".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace") + b"\n" for e in events)
        platform.append_line_locked(self.log, self.home / "append.lock", data)

    def event(self, t: str, by: str, **kw) -> dict:
        e = {"id": kw.pop("id", None) or new_id(t[0]), "at": now(), "by": by, "t": t, **kw}
        self.append(e)
        return e

    # -- 第二份批注（不在 iCloud 里）
    def mirror(self, events: list[dict], write: bool = True) -> int:
        """把新记录抄到本机的第二份；返回主文件比第二份少了几条。write=False 时只比较，不抄（命令行查看时用）。"""
        p = self.home / MIRROR
        have = {}
        if p.exists():
            for line in p.read_bytes().split(b"\n"):
                try:
                    e = json.loads(line)
                    if well_formed(e):                         # 早先抄下来的坏行不算「少了」
                        have[e["id"]] = e
                except (ValueError, RecursionError):
                    pass
        ids = {e["id"] for e in events}
        new = [e for e in events if e["id"] not in have]
        if new and write:
            ensure_dir(self.home)
            with open(p, "ab+") as f:
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        f.write(b"\n")
                f.write(b"".join(json.dumps(e, ensure_ascii=False).encode("utf-8", "replace") + b"\n" for e in new))
        self._lost = [e for i, e in have.items() if i not in ids]
        return len(self._lost)

    def restore_log(self) -> int:
        with WLOCK:
            ev, _ = self.events()
            if self.mirror(ev):
                self.append(*self._lost)
            return len(self._lost)

    # -- 先同意再改
    def strict(self, events: list[dict], text: str) -> bool:
        for e in reversed(events):
            if e["t"] == "mode" and e.get("by") == "user":
                return bool(e.get("strict"))
        # 默认打开的只有两种：放在明说是笔记的文件夹里的（文件夹名前面可以有数字编号，比如「07_课程笔记」），和文件开头自己写明了的
        if any(re.fullmatch(r"(?:[0-9]+[_ -])?(?:个人学习笔记|课程笔记|学习笔记)", part)
               for part in self.path.parent.parts):
            return True
        return is_sheet(text) or self.accepted() is not None or (self.home / "had-baseline").is_file()   # 开头被删掉或文件被清空，也不会因此放行

    @property
    def acc_path(self) -> Path:
        return self.home / "accepted.md"

    def accepted(self) -> str | None:
        try:
            return self.acc_path.read_text(encoding="utf-8")  # 通用换行只在读入时归一，保留历史文件
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as e:
            raise NoteError("读不了已认可的版本，已暂停修改。请先核对本机记录", 409) from e

    def accept_text(self, text: str) -> None:
        ensure_dir(self.home)
        tmp = self.acc_path.with_name(f"accepted.{os.getpid()}.{threading.get_ident()}.tmp")      # 两个程序可能同时写
        tmp.write_bytes(text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"))
        os.replace(tmp, self.acc_path)
        flag = self.home / "had-baseline"
        if not flag.exists():
            flag.touch()


def reconcile(acc: str, disk: str) -> tuple[list[dict], list[dict], list[str]]:
    """认可的版本 和 磁盘上的版本 一段一段比。返回 (页面显示的各段, 待决定的改动, 等待认可的新段)。"""
    A, B = split(acc), split(disk)
    # 只有一行普通标题改名，正文、位置和其余原文逐字相同。子段的路径跟着
    # 变化，不能把整棵子树算作删除和新增。多处改动仍分别核对，不猜配对。
    if acc != disk and len(A) == len(B):
        diff = [i for i, (a, b) in enumerate(zip(A, B)) if a["raw"] != b["raw"]]
        if len(diff) == 1:
            i = diff[0]
            a, b = A[i], B[i]
            if (a["level"] and a["level"] == b["level"] and not a["id"] and not b["id"]
                    and a["key"] != b["key"] and index(A, b["key"]) < 0 and index(B, a["key"]) < 0
                    and a["raw"].partition("\n")[1:] == b["raw"].partition("\n")[1:]):
                for child in B[i:subtree(B,i)]:
                    child["locked"] = True
                new, version = b["raw"], b["hash"]
                B[i].update(raw=a["raw"], title=a["title"], hash=a["hash"])
                return B, [dict(key=b["key"],kind="changed",old=a["raw"],new=new,
                                v=version,renamed=True)], []
    amap, bkeys = {p["key"]: p for p in A}, {p["key"] for p in B}
    # 只改顺序也须等整份差异获认可。只比较共有段，避免插入一段就锁住所有后续内容。
    if acc != disk and "cheatsheet-v2" in _formats(acc):
        old_order = [p["key"] for p in A if p["key"] in bkeys]
        shared = [p for p in B if p["key"] in amap]
        for key, part in zip(old_order, shared):
            if key != part["key"]:
                part["locked"] = True
    show, pending, fresh, gone = [], [], [], [a for a in A if a["key"] not in bkeys]
    for p in B:
        a = amap.get(p["key"])
        if a is None:
            # 删去上级后原样留下的子段，随上级一起恢复。换成新上级则分开核对。
            parent = next((q for q in reversed(show) if 0 < q["level"] < p["level"]), None)
            old = [g for g in gone if (g["level"], g["title"], g["hash"]) ==
                   (p["level"], p["title"], p["hash"])]
            if len(old) == 1 and (parent is None or parent["key"] in amap) and any(
                    old[0]["key"].startswith(g["key"] + "/") for g in gone):
                gone.remove(old[0])
            else:
                fresh.append(p["key"])
            show.append({**p, "locked": True})
        elif a["hash"] == p["hash"]:
            show.append(dict(p))
        else:
            show.append({**p, "raw": a["raw"], "hash": a["hash"], "level": a["level"], "title": a["title"], "locked": True})
            pending.append({"key": p["key"], "kind": "changed", "old": a["raw"], "new": p["raw"], "v": p["hash"]})
    for i, a in enumerate(A):                                  # 磁盘上不见了的，放回原来的位置显示
        if not any(a is g for g in gone):
            continue
        at = 0
        for prev in reversed(A[:i]):
            j = index(show, prev["key"])
            if j >= 0:
                at = j + 1
                break
        show.insert(at, {**a, "locked": True})
        pending.append({"key": a["key"], "kind": "missing", "old": a["raw"], "new": "", "v": ""})
    return show, pending, fresh


def joined(parts: list[dict]) -> str:
    return "".join(p["raw"] for p in parts)
