"""MD 批注 · 草稿、搬家识别、接回与图片。"""
from __future__ import annotations

import datetime as dt
import os
import json
import secrets
import shutil
import subprocess
import unicodedata
from pathlib import (Path)
import mdnote_core as core
from mdnote_core import (Doc, NoteError, WLOCK, split)
from mdnote_history import (
    UNDO)


def _drafts(home: Path) -> dict:
    """home 里存着的草稿，都写成 {名字: {t, v}}（早先存的是 {_t: 时间, 名字: 内容}）。"""
    old = core.read_json(home / "drafts.json", {})
    t0 = old.pop("_t", 0) if isinstance(old, dict) else 0
    return {k: x if isinstance(x, dict) and "v" in x else {"t": t0, "v": x} for k, x in old.items()} if isinstance(old, dict) else {}


def save_drafts(d: Doc, new) -> None:
    """没保存的字，一条一条存：{名字: {t: 时间, v: 内容或 null}}。只有更新的才盖掉旧的，两个窗口互不影响。"""
    f = d.home / "drafts.json"
    out = _drafts(d.home)
    for k, x in (new if isinstance(new, dict) else {}).items():
        if isinstance(x, dict) and "v" in x and x.get("t", 0) >= out.get(k, {}).get("t", 0):
            out[k] = {"t": x["t"], "v": x["v"]}
    week = (dt.datetime.now().timestamp() - 7 * 86400) * 1000
    core.write_json(f, {k: x for k, x in out.items() if x["v"] or x["t"] > week})


def rev(d: Doc) -> str:
    """便宜的版本号：只看文件的大小和时间，不读内容。"""
    out = []
    for p in [d.path, *d.log_files(), d.acc_path, d.home / MIRROR, d.home / "had-baseline",
              d.path.with_suffix(".markdown" if d.path.suffix.lower() == ".md" else ".md")]:
        try:
            s = os.stat(p)
            out.append(f"{p.name}:{s.st_dev}:{s.st_ino}:{s.st_size}:{s.st_mtime_ns}:{s.st_ctime_ns}")
        except OSError:
            out.append(f"{p.name}:-")
    return core.sha("|".join(out) + core.file_state(d.path) + ("a" if os.path.exists(d.acc_path) else "") + ("m" if os.path.exists(d.home / MIRROR) else ""))


# ---------------------------------------------------------------- 搬家、改名以后
#
# 本机的记录（认可的版本、旧版本、草稿、批注第二份、图片第二份）按「文件完整路径的哈希」存放（core.doc_id）。
# 文件或它上面任何一层文件夹搬走、改名，新路径就对应一个空的编号。1.2 版在这里会悄悄把磁盘上的内容当成认可的版本；
# 现在先认出来（unlinked），问用户，再由 moved 把旧记录原样接到新编号上。什么都不删。

MIRROR = core.MIRROR
GONE = "forgotten.jsonl"                                       # 从「最近打开」里移出去的文件：编号和路径。记录还在，搬家以后靠它认
SPARE = ("drafts.json", "images", "tmp", ".DS_Store", "moved.jsonl")      # 还没决定时也可能留下的东西：接上旧记录以后并进去，不算「已经有记录」
OLD_DRAFT = "old:"                                             # 接记录时两边在同一个地方都有没保存的字：后写的留在原处，先写的换成这个开头的名字，页面最上面列出来
_fold = lambda x: unicodedata.normalize("NFC", str(x)).casefold()


def _mirror_ids(home: Path) -> set:
    out = set()
    try:
        for line in (home / MIRROR).read_bytes().split(b"\n"):
            try:
                out.add(json.loads(line)["id"])
            except (ValueError, KeyError, TypeError):
                pass
    except OSError:
        pass
    return out


def _old_texts(home: Path) -> list[str]:
    """旧记录里留着的正文：认可的版本，和最近一份旧版本。"""
    out = []
    try:
        last = sorted(x for x in (home / "versions").glob("*.md"))[-1:]
    except OSError:
        last = []
    for f in [home / "accepted.md", *last]:
        try:
            out.append(f.read_bytes().decode("utf-8-sig").replace("\r\n", "\n"))
        except (OSError, UnicodeDecodeError):
            pass
    return out


def alike(home: Path, ids: set, text: str) -> bool | None:
    """home 这份旧记录，和现在这个文件（批注编号 ids、正文 text）是不是同一份笔记。
    True 对得上；False 对不上；None 没有可比的东西。只认完全相同的批注编号和完全相同的段，不猜。"""
    theirs = _mirror_ids(home)
    if ids & theirs:
        return True
    mine, seen = {p["hash"] for p in split(text) if p["raw"].strip()}, False
    for t in _old_texts(home):
        seen = True
        old = {p["hash"] for p in split(t) if p["raw"].strip()}
        if mine and old and len(mine & old) * 2 >= min(len(mine), len(old)):      # 至少一半的段一字不差
            return True
    return False if seen or (ids and theirs) else None


def _unlike(home: Path, text: str) -> str:
    """对不上的时候说清楚差在哪里：两边开头的标题，一共几段，几段一字不差。"""
    hashes = lambda t: {p["hash"] for p in split(t) if p["raw"].strip()}
    head = lambda t: next((p["title"] for p in split(t) if p["level"] and p["title"]), "") or "没有标题"
    mine, old = hashes(text), _old_texts(home)
    if not old:
        return "新文件旁边的批注，和旧路径留下的批注没有一条相同"
    best = max(old, key=lambda t: len(mine & hashes(t)))
    return (f"新文件开头是「{head(text)}」，有 {len(mine)} 段；旧路径留下的记录开头是「{head(best)}」，有 {len(hashes(best))} 段；"
            f"两边一字不差的只有 {len(mine & hashes(best))} 段，也没有相同的批注")


def _places() -> dict:
    """本机记过的文件：编号 → 路径。从「最近打开」里移出去的也算，它们的记录还在。"""
    out = {}
    try:
        for line in (core.data_dir() / GONE).read_bytes().split(b"\n"):
            try:
                e = json.loads(line)
                out[str(e["id"])] = str(e["path"])
            except (ValueError, KeyError, TypeError):
                pass
    except OSError:
        pass
    files = core.known()
    for i, f in (files.items() if isinstance(files, dict) else ()):
        if isinstance(f, dict) and f.get("path"):
            out[str(i)] = str(f["path"])
    return out


def forget(i: str) -> None:
    """从「最近打开」里移出。文件和它的记录都不动；路径另记一笔，以后文件搬了家还认得出是哪一份。"""
    with WLOCK, core.files_locked():
        files = core.known()
        f = files.pop(i, None) if isinstance(files, dict) and isinstance(i, str) else None
        if f is None:
            return
        if isinstance(f, dict) and f.get("path") and (core.data_dir() / "docs" / i).is_dir():
            try:
                fd = os.open(core.data_dir() / GONE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                try:
                    os.write(fd, json.dumps({"at": core.now(), "id": i, "path": f["path"]}, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
                finally:
                    os.close(fd)
            except OSError:
                pass
        core.write_json(core.data_dir() / "files.json", files)


def _same(a, b) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def orphans(d: Doc, ev: list[dict], text: str, strict: bool = False) -> list[dict]:
    """本机留着的旧记录里，哪几份的文件已经不在原处（或者只是改了大小写，其实就是这个文件）、内容又和这个文件对得上。
    一份对得上的都没有、又开着「先同意再改」时，退一步：文件名相同、内容对不上的也列出来，标上 unsure。
    那多半是搬完以后又在别处改了很多；不列的话，改过的内容会不问一声就算成认可的版本。拿不准的只提醒，不替用户接。"""
    ids, out, weak = {e["id"] for e in ev}, [], []
    for i, path in _places().items():
        home = core.data_dir() / "docs" / i
        if i == d.id or not home.is_dir() or not (core.file_state(path) == "missing" or _same(path, d.path)):
            continue
        like = alike(home, ids, text)
        if like:
            out.append({"id": i, "path": path})
        elif like is False and strict and _fold(Path(path).name) == _fold(d.path.name):
            weak.append({"id": i, "path": path, "unsure": True})
    return out or weak


def unlinked(d: Doc, ev: list[dict], text: str, strict: bool) -> list[dict] | None:
    """这个文件在本机一点记录都没有（没有认可的版本，也没有批注的第二份），可它不像新文件：
    本机留着一份对得上的旧记录；或者开着「先同意再改」，而旁边的批注文件里已经有页面写下的记录
    （用户的批注、标记、决定，或工具自己记的），说明它在页面里用过。多半是搬过家或改过名。
    只有 AI 用命令行写过的不算：那是第一次用，照常开始。
    返回可能的旧记录 [{id, path}]（可以是空的；拿不准的那种带着 unsure，见 orphans）；不是这种情况返回 None。"""
    if strict and d.accepted() is None and (
            (d.home / "had-baseline").is_file() or
            ((d.home / MIRROR).exists() and any(e.get("by") in ("user", "tool") for e in ev))):
        return []
    if d.accepted() is not None or os.path.exists(d.home / MIRROR) or not (ev or strict):
        return None
    try:
        os.listdir(core.data_dir())
    except FileNotFoundError:
        pass                                                   # 还没有记录文件夹：本机确实什么都没有
    except OSError:
        return None                                            # 读不了本机的记录（比如在沙盒里）：不知道有没有，就照旧，不乱提醒
    try:
        found = orphans(d, ev, text, strict)
    except OSError:
        found = []
    return found if found or (strict and any(e.get("by") in ("user", "tool") for e in ev)) else None


def _linked(st: dict) -> None:
    if st.get("mode_conflict"):
        raise NoteError("是否开启保护的记录冲突，已暂停修改，请先核对批注文件和副本", 409)
    if st.get("loose") is not None:
        raise NoteError("本机还没有这份文件以前的记录。先在页面最上面决定：接上原来的记录，还是就从现在这一版开始", 409, code="loose")


def _old_id(op: Path) -> str:
    """旧路径对应的编号。文件已经不在了，大小写可能打得和当时不一样，所以也到记过的路径里找。"""
    places, full = _places(), lambda i: (core.data_dir() / "docs" / i).is_dir() and any((core.data_dir() / "docs" / i).iterdir())
    hits = [core.doc_id(op)] + [i for i, path in places.items() if _fold(path) == _fold(op)]
    have = [i for i in dict.fromkeys(hits) if full(i)]
    if not have:
        gone = [path for i, path in places.items() if full(i) and core.file_state(path) == "missing"]
        raise NoteError("旧路径在本机没有记录，没有可以接的。请核对旧路径（要写到 .md 文件，一个字不差）。"
                        + ("本机记着、现在找不到的文件有：\n" + "\n".join("  " + g for g in gone[:12]) if gone else "本机也没有记着哪个文件找不到了"))
    if len(have) > 1 and have[0] != core.doc_id(op):
        raise NoteError("旧路径对得上不止一份记录（只差大小写）。请把旧路径的大小写写得和当时一模一样")
    return have[0]


def moved(old: str, new: str, aside: bool = False, changed: bool = False) -> dict:
    """文件已经搬走或改了名：把旧路径名下的记录接到新路径上。只改名、合并，什么都不删。返回做了什么。
    changed：新文件的内容和旧记录对不上也接（用户明说了是同一份，只是搬完以后改了很多）。"""
    with WLOCK:
        op = Path(os.path.realpath(os.path.expanduser(str(old))))
        if not all(Path(str(x)).suffix.lower() in (".md", ".markdown") for x in (old, new)):
            raise NoteError("两个路径都要写到 .md 文件，不是文件夹。一个文件夹里有几个 MD，就一个一个接")
        d = Doc(new)
        s = core.file_state(d.path)
        if s != "ok":
            raise NoteError({"missing": "新路径上找不到这个文件", "cloud": "新路径上的文件还没从 iCloud 下载到本机", "denied": "没有权限读新路径上的文件",
                             "notfile": "新路径不是一个文件"}[s] + "，所以没有动。要先把文件搬好、改好名，再运行这条命令")
        if core.file_state(op) != "missing" and not _same(op, d.path):      # 只改了大小写时，两个写法是同一个文件
            raise NoteError("旧路径上的文件还在，所以没有动。这条命令只用在已经搬走或改了名的文件上")
        oid = _old_id(op)
        if oid == d.id:
            raise NoteError("两个路径是同一个文件，记录本来就在，不用接")
        out = _rekey(oid, str(op), d, aside, changed)
        ev, _ = d.events()
        text = d.read()
        left = unlinked(d, ev, text, d.strict(ev, text)) if out["thin"] else None      # 刚接的那份里没有认可的版本：本机也许还留着更早的一份
        for x in left or []:
            if not x.get("unsure"):
                out["notes"].append(f"本机还留着一份对得上的旧记录，是「{x['path']}」名下的。要接上它，再运行一次：mdnote moved 那个旧路径 现在的新路径")
        return out


SANDBOX = "如果你是在沙盒里运行的，本机的记录写不了：请用户自己在终端里运行这条命令，或者在页面最上面点「接上原来的记录」"


def _rekey(oid: str, old_path: str, d: Doc, aside: bool = False, changed: bool = False) -> dict:
    """把 docs/<oid> 改名成这个文件的编号。先把会失败的都查完，再动；动的只有改名这两下，之后的都是补记。"""
    docs = core.data_dir() / "docs"
    src, dst, out = docs / oid, d.home, {"from": old_path, "to": str(d.path), "notes": []}
    text = d.read()
    ev, _ = d.events()
    ids = {e["id"] for e in ev}
    if alike(src, ids, text) is False:
        if not changed:
            raise NoteError(f"对不上：{_unlike(src, text)}。所以没有接，旧记录原样留着。多半是路径写错了。\n"
                            "确实是同一份、只是搬完以后改了很多，就加上 --changed：记录照样接上，和旧记录不一样的地方，页面会当成工具外的改动，一处一处问用户")
        out["notes"].append(f"内容对不上，照你说的接上了（{_unlike(src, text)}）。和旧记录不一样的地方，页面会当成工具外的改动，一处一处问用户")
    try:
        out["thin"] = all(x.name in SPARE for x in src.iterdir())      # 旧路径名下只有草稿、图片：没有认可的版本，也没有旧版本
    except OSError:
        out["thin"] = False
    kept = None
    try:
        if os.path.lexists(dst):
            real = sorted(x.name for x in dst.iterdir() if x.name not in SPARE and (not x.is_dir() or any(x.iterdir())))
            if real and not aside:
                raise NoteError("新位置已经有自己的记录（" + "、".join(real) + "），所以没有接。确定要用旧位置的记录，就加上 --aside："
                                "新位置现有的记录会改名留在旁边，不会删")
            kept = dst.with_name(f"{d.id}.aside-{dt.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}")
            os.rename(dst, kept)
        os.rename(src, dst)
    except OSError as e:                                       # 中途出错：把新位置原有的放回去。旧记录没有动过
        back = ""
        if kept and not os.path.lexists(dst):
            try:
                os.rename(kept, dst)
            except OSError:
                back = f"新位置原有的记录现在在 {kept}。"
        raise NoteError(f"没有接上（{e.strerror or e}）。什么都没有丢，旧路径的记录还在原处。{back}{SANDBOX}")
    UNDO.pop(oid, None)
    UNDO.pop(d.id, None)

    def merge():                                               # 没决定之前写下的草稿和图片并进来；放到一边的那份原样留着
        mine, new, both = _drafts(dst), {}, {}
        for k, x in _drafts(kept).items():
            o = mine.get(k) or {"t": 0, "v": None}
            t = max(x.get("t", 0), o.get("t", 0))
            if x["v"] and o["v"] and x["v"] != o["v"]:         # 同一个地方两边都有没保存的字，又不一样：两份都留。后写的在原处，先写的换个名字
                first, last = (o, x) if x.get("t", 0) >= o.get("t", 0) else (x, o)
                new[k] = {"t": t, "v": last["v"]}
                both[f"{OLD_DRAFT}{secrets.token_hex(3)}:{k}"] = {"t": t, "v": first["v"]}
            elif x["v"]:
                new[k] = {"t": t, "v": x["v"]}
            elif o["v"]:                                       # 新位置上「放弃」的不是旧记录里的这一份（那时它还没接过来，页面上看不到）：留着，时间往后拨，页面才会再显示它
                new[k] = {"t": t + 1, "v": o["v"]}
        save_drafts(d, {**new, **both})
        if both:
            out["notes"].append(f"有 {len(both)} 处，旧记录里和新位置上都有没保存的字，两份都留着：后写的在原处，先写的列在页面最上面，可以复制或丢掉")
        for f in sorted((kept / "images").glob("*")) if (kept / "images").is_dir() else []:
            if f.is_file() and not (dst / "images" / f.name).exists():
                shutil.copy2(f, core.ensure_dir(dst / "images") / f.name)
        if any(x.name not in SPARE for x in kept.iterdir()):
            out["notes"].append(f"新位置原有的记录留在 {kept}")

    def listed():                                              # 「最近打开」里换成新路径
        with core.files_locked():
            files = core.known()
            files = files if isinstance(files, dict) else {}
            was = files.pop(oid, None) or {}
            files[d.id] = {"path": str(d.path), "opened": core.now(), "mode": (files.get(d.id) or {}).get("mode") or was.get("mode")}
            core.write_json(core.data_dir() / "files.json", files)

    def trail():                                               # 只是留个底：从哪里接过来的
        with open(dst / "moved.jsonl", "ab") as f:
            f.write(json.dumps({"at": core.now(), "from": old_path, "to": str(d.path), "was": oid}, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
    for what, step in (("并入新位置上写的草稿和图片", merge if kept else None), ("更新「最近打开」", listed), ("记下是从哪里接过来的", trail)):
        try:
            step and step()
        except OSError as e:                                   # 记录已经接过来了；补记没做成不算失败，说一声
            out["notes"].append(f"记录已经接上了，只是「{what}」这一步没做成（{e.strerror or e}）" + (f"；原来那份在 {kept}" if kept and step is merge else ""))
    theirs, stem = _mirror_ids(dst), Path(old_path).stem
    if theirs and not ids:
        twin = d.path.with_name(stem + core.LOG_SUFFIX)
        if stem != d.path.stem and os.path.exists(twin):
            out["notes"].append(f"旁边的批注文件还叫旧名字「{twin.name}」，请把它改成「{d.log.name}」，批注才会显示")
        else:
            out["notes"].append(f"新位置旁边没有批注文件「{d.log.name}」。旧的那个请一起搬过来；找不到的话，打开页面会问要不要用本机留的那一份补回来")
    out["versions"] = len(list((dst / "versions").glob("*.md"))) if (dst / "versions").is_dir() else 0
    out["accepted"] = d.accepted() is not None
    return out


# ---------------------------------------------------------------- 图片

def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc", b"heif"):
        return ".heic"
    return None


def save_image(d: Doc, data: bytes) -> str:
    """存进 MD 旁边的 images/，返回相对路径。从不覆盖已有文件。"""
    ext = sniff(data)
    if not ext:
        raise NoteError("剪贴板里的不是图片，或者是认不出的格式（支持 PNG、JPEG、GIF、WebP、HEIC）", 415)
    folder = d.path.parent / "images"
    folder.mkdir(exist_ok=True)
    stem = f"IMG-{dt.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
    if ext == ".heic":
        tmp = core.ensure_dir(d.home / "tmp") / (stem + ".heic")
        tmp.write_bytes(data)
        out = tmp.with_suffix(".jpg")
        try:
            r = subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(tmp), "--out", str(out)], capture_output=True, timeout=40)
            if r.returncode or not out.exists():
                raise NoteError("这张 HEIC 图片转换失败。可以在 iPad 上把截图格式改成 SDR 再试", 415)
            data, ext = out.read_bytes(), ".jpg"
        finally:
            tmp.unlink(missing_ok=True)
            out.unlink(missing_ok=True)
    name = stem + ext
    with open(folder / name, "xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    copy = core.ensure_dir(d.home / "images") / name
    copy.write_bytes(data)
    return f"images/{name}"
