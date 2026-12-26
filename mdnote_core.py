"""mdnote_core：MD 批注的底层，不联网，也不依赖网页服务。

一个 MD 文件旁边最多多出一个同名的「X.批注.jsonl」和一个 images/ 文件夹：
- MD 正文只由网页服务写（用户在页面里编辑、接受建议、合并 AI 新加的条目）。
- 批注、回复、AI 的建议都是往 .批注.jsonl 末尾追加一行，从不改旧行。
- 开着「先同意再改」时，另存一份用户认可的正文；别的程序直接改了 MD，页面仍显示认可的那一版并询问。
"""
from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import threading
import unicodedata
from pathlib import Path

VERSION = "1.3"          # 唯一的版本号：mdnote --version、/api/ping、页面「更多」、CHANGELOG 最上面一条都跟它走
DEFAULT_PORT = 8802
SF_DATALESS = 0x40000000
LABELS = ("必抄", "待定", "可删")
AGENTS = ("claude", "codex", "gemini")
LOG_SUFFIX = ".批注.jsonl"
MIRROR = "comments.mirror.jsonl"          # 批注的第二份，在本机的数据文件夹里
MAX_MD = 20 * 1024 * 1024
CTX = 32
WLOCK = threading.RLock()          # 同一个服务里，所有「读 → 改 → 写」都在这把锁里


class NoteError(Exception):
    def __init__(self, msg: str, status: int = 400, **extra):
        super().__init__(msg)
        self.status, self.extra = status, extra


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
    return Path(p or Path.home() / ".local/share/md-notes")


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
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def file_state(path: Path | str) -> str:
    """只用 stat，不触发 iCloud 下载。返回 ok / missing / denied / cloud / notfile。"""
    try:
        st = os.stat(path)
    except PermissionError:
        return "denied"
    except OSError:
        return "missing"
    if st.st_flags & SF_DATALESS:
        return "cloud"
    return "ok" if os.path.isfile(path) else "notfile"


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


# 换文件：先写同一文件夹里的临时文件，再和原文件原子对调。对调后手里拿到的就是原来那份，
# 如果有别的程序恰好在最后一刻写过，也能发现，不会悄悄盖掉。
_libc = ctypes.CDLL(None, use_errno=True)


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


def _write_tmp(path: Path, data: bytes) -> Path:
    tmp = path.with_name(f".{path.name[:80]}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return tmp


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


def split(text: str) -> list[dict]:
    """按标题切段。每个字符都属于某一段，拼回去和原文一字不差。"""
    parts, stack, used, seen, olds = [], [], {"": 1, FRONT: 1}, {"", FRONT}, {"", FRONT}      # 开头两段的名字先占住
    lines = text.split("\n")
    pos, fence, front = 0, None, bool(re.match(r"---[ \t]*$", lines[0])) and any(
        re.match(r"(---|\.\.\.)[ \t]*$", l) for l in lines[1:200])
    cur = {"key": FRONT if front else "", "level": 0, "id": None, "title": "", "start": 0, "line": 1}

    def close(end):
        cur["raw"] = text[cur["start"]:end]
        if cur["raw"] or cur["key"]:
            parts.append(cur)

    for n, line in enumerate(lines):
        nxt = pos + len(line) + 1
        if front:
            if n and re.match(r"(---|\.\.\.)[ \t]*$", line):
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


def is_sheet(text: str) -> bool:
    """开头的文件信息里写着 format: cheatsheet…"""
    return bool(re.match(r"---[ \t]*\n(?:(?!---).*\n)*?format:[ \t]*cheatsheet", text[:2000]))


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

def _common_suffix(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _common_prefix(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[n] == b[n]:
        n += 1
    return n


def make_anchor(raw: str, start: int, end: int, view: str | None = None) -> dict:
    if not (0 <= start < end <= len(raw)):
        raise NoteError("选中的位置不对，请重新选一次")
    a = {"quote": raw[start:end], "pre": raw[max(0, start - CTX):start], "suf": raw[end:end + CTX], "start": start}
    if view and view != a["quote"]:
        a["view"] = view[:400]
    return a


def find_all(s: str, q: str) -> list[int]:
    out, i = [], s.find(q)
    while i >= 0:
        out.append(i)
        i = s.find(q, i + 1)
    return out


def locate(raw: str, a: dict) -> tuple[str, int, int]:
    """返回 (状态, 起, 止)。ok 准确；changed 原文已改；deleted / unsure / lost 找不准，由用户重新选。不做模糊匹配。"""
    q, pre, suf = a["quote"], a.get("pre", ""), a.get("suf", "")
    hits = find_all(raw, q) if q else []

    def ctx(h):
        l, r = _common_suffix(raw[:h], pre), _common_prefix(raw[h + len(q):], suf)
        full = (l == len(pre)) and (r == len(suf))
        return full, l + r
    if hits:
        scored = sorted(((*ctx(h), h) for h in hits), key=lambda x: (x[0], x[1]), reverse=True)
        full, n, h = scored[0]
        second = scored[1][1] if len(scored) > 1 else -99
        fulls = [s for s in scored if s[0]]
        if len(fulls) == 1:
            return "ok", h, h + len(q)
        if len(fulls) > 1:                              # 前后文完全一样的几处：只有位置也没动才算准
            same = [s for s in fulls if s[2] == a.get("start")]
            return ("ok", same[0][2], same[0][2] + len(q)) if same else ("unsure", -1, -1)
        if n >= 8 and n - second >= 4:
            return "ok", h, h + len(q)
        if len(hits) == 1 and (len(q) >= 8 or n >= 4):
            return "ok", h, h + len(q)
    # 原来的字不在原处了：用前后文夹出中间那一段
    for take in (CTX, 20, 12, 8):
        l, r = pre[-take:], suf[:take]
        if len(l) < min(take, 6) and len(r) < min(take, 6):
            break
        ls = find_all(raw, l) if l else [0]
        if len(ls) != 1:
            continue
        s = ls[0] + len(l)
        rs = [x for x in find_all(raw, r) if x >= s] if r else [len(raw)]
        if len(rs) >= 1 and rs[0] - s <= max(200, 4 * len(q)):
            mid = raw[s:rs[0]]
            if hits and mid.strip() and q not in mid:
                break
            return ("changed", s, rs[0]) if mid.strip() else ("deleted", -1, -1)
    return ("unsure" if hits else "lost"), -1, -1


# ---------------------------------------------------------------- 一个 MD 文件

def doc_id(path: Path) -> str:
    return sha(unicodedata.normalize("NFC", str(path)))[:12]


def known() -> dict:
    return read_json(data_dir() / "files.json", {})


@contextlib.contextmanager
def files_locked():
    """改 files.json（打开过哪些文件）时拿着这把锁：读出来、改、整份写回要连在一起做。
    不然两个进程同时 mdnote open，后写的那个会把先写的那一条盖掉。
    锁加在旁边的 files.lock 上：files.json 每次是整份换掉的，锁在它自己身上会跟着丢。拿着锁的时候不要再拿一次。"""
    fd = os.open(ensure_dir(data_dir()) / "files.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def remember(d: "Doc") -> None:
    with files_locked():
        files = known()
        files = files if isinstance(files, dict) else {}
        files[d.id] = {"path": str(d.path), "opened": now(), "mode": (files.get(d.id) or {}).get("mode")}
        write_json(data_dir() / "files.json", files)


def on_disk(p: Path) -> Path:
    """磁盘上真正的写法。大小写打得不一样，也得是同一个文件、同一份批注。"""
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


RECORDS = ("comment", "suggest", "add", "merged", "refused", "reply", "edit", "short", "del", "ask", "tag", "state", "anchor", "decide", "mode", "look", "lookoff")


def well_formed(e) -> bool:
    """一行记录的样子对不对：缺了要用的东西，或者该是文字的不是文字，就当作坏行。不认识的种类（以后的版本写的）照样放行。"""
    if not (isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("t"), str)):
        return False
    t, text = e["t"], lambda *ks: all(isinstance(e.get(k), str) for k in ks)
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
    def __init__(self, path: str | Path):
        p = on_disk(Path(os.path.realpath(os.path.expanduser(str(path)))))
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
            if os.stat(self.path).st_flags & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE):
                raise NoteError("这个文件在访达里上了锁，没有保存。在「显示简介」里取消锁定后再试", 409, code="fixed")
            base = expect = read_bytes(self.path)             # base：在哪一版上改；expect：现在文件里应该是什么
            for _ in range(4):
                old = base.decode("utf-8-sig").replace("\r\n", "\n")
                try:
                    new = build(old)
                except NoteError:
                    if expect != base:                         # 重来时对不上：把别人的那一版放回去
                        self._put(base)
                    raise
                if new == old and expect == base:
                    return old, new
                self.keep_version(base)
                data = self._encode(new, base)
                got = self._put(data)
                if got is None or got == expect:
                    return old, new
                self.keep_version(got)
                base, expect = got, data
            raise NoteError("别的程序一直在改这个文件，这次没有存上", 409)

    def _put(self, data: bytes) -> bytes | None:
        """换上新内容，返回被换下来的内容；系统不支持对调时返回 None。"""
        tmp = _write_tmp(self.path, data)
        try:
            _copy_meta(self.path, tmp)
            if _swap(tmp, self.path):
                return tmp.read_bytes()
            os.replace(tmp, self.path)
            return None
        finally:
            tmp.unlink(missing_ok=True)

    def keep_version(self, data: bytes) -> None:
        d = ensure_dir(self.home / "versions")
        name = f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}.md"
        (d / name).write_bytes(data)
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

    def events(self) -> tuple[list[dict], list[str]]:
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
                    bad.append(f"{p.name} 第 {n} 行的编号和另一条重复，两条都保留")
                    e = {**e, "id": f"{e['id']}~{n}"}
                seen[e["id"]] = e
                out.append(e)
        out = [e for _, e in sorted(enumerate(out), key=lambda x: (str(x[1].get("at", "")), x[0]))]
        return out, bad

    def log_away(self) -> str | None:
        """批注文件是链接、又指到 MD 所在的文件夹外面去了：返回它指着哪里。指着同一个文件夹里的不算。"""
        if not self.log.is_symlink():
            return None
        to = os.path.realpath(self.log)
        return None if os.path.dirname(to) == os.path.realpath(self.path.parent) else to

    def log_here(self) -> None:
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
        fd = os.open(self.log, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            size = os.fstat(fd).st_size
            if size and os.pread(fd, 1, size - 1) != b"\n":
                data = b"\n" + data
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)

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
            with open(p, "ab") as f:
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
        def marked(t):
            return is_sheet(t) or bool(re.match(
                r"---[ \t]*\n(?:(?!---).*\n)*?format:[ \t]*course-notes?(?:-v[0-9]+)?[ \t]*\n", t[:2000]))
        return any(marked(t) for t in (text, self.accepted() or ""))   # 开头被删掉或文件被清空，也不会因此放行

    @property
    def acc_path(self) -> Path:
        return self.home / "accepted.md"

    def accepted(self) -> str | None:
        try:
            return self.acc_path.read_bytes().decode("utf-8")
        except OSError:
            return None

    def accept_text(self, text: str) -> None:
        ensure_dir(self.home)
        tmp = self.acc_path.with_name(f"accepted.{os.getpid()}.{threading.get_ident()}.tmp")      # 两个程序可能同时写
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.acc_path)


def reconcile(acc: str, disk: str) -> tuple[list[dict], list[dict], list[str]]:
    """认可的版本 和 磁盘上的版本 一段一段比。返回 (页面显示的各段, 待决定的改动, 直接收下的新段)。"""
    A, B = split(acc), split(disk)
    amap, bkeys = {p["key"]: p for p in A}, {p["key"] for p in B}
    show, pending, fresh, gone = [], [], [], [a for a in A if a["key"] not in bkeys]
    for p in B:
        a = amap.get(p["key"])
        if a is None:
            twin = next((g for g in gone if (g["level"], g["title"], g["hash"]) == (p["level"], p["title"], p["hash"])), None)
            if twin:                                           # 只是上级标题变了，自己一字没动：不算不见了
                gone.remove(twin)
            else:
                fresh.append(p["key"])
            show.append(dict(p))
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
