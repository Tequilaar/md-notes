"""mdnote_export：把一份 MD 导出成一个自己就能看的 .html（mdnote export，页面「更多 › 导出…」）。

只读：不改 MD，不往批注记录里写。出来的文件不带脚本，也不引用外面的任何东西，样式、字体、图片、图都在文件里面。

- 排版用的是页面那一份 render.js，在 node 里跑；没有 node 就用 macOS 自带的 jsc（static/export.js）。
  哪一段是什么、按标签看时留下什么、目录列什么，都在 render.js 里，和页面是同一份。
- MD 当作别人给的、不能信的东西。排出来的 HTML、公式、TikZ 画出来的 SVG、正文引用的 SVG 图片，
  都逐个标签过 Clean 这一张放行清单：清单上没有的标签和属性不写进文件，文字和属性值一律重新转义。
  清单和成品检查在 mdnote_markup，文件命名和替换在 mdnote_output。
- 写文件之前 audit 再独立查一遍（脚本、事件属性、外面的地址）；查出问题就不写。
"""
from __future__ import annotations

import base64
import concurrent.futures
import datetime as dt
import html as htmllib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import mdnote_core as core
import mdnote_ops as ops
import mdnote_output as output
import mdnote_tikz as tikz
from mdnote_core import LABELS, Doc, NoteError
from mdnote_markup import CTRL, MarkupCleaner, audit, esc
from mdnote_output import PAIR, _place, _print, _stage, _write_new, exports_dir

# 保留旧的导出检查入口。每条规则仍只在所属模块定义一次。
from mdnote_markup import HTML_OK, SVG_OK, css_ok, style_ok, svg_value
from mdnote_output import GEN

STATIC = Path(__file__).resolve().parent / "static"
JSC = ("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc",
       "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc",
       "/System/Library/Frameworks/JavaScriptCore.framework/Helpers/jsc")
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
IMG_MAX = 25 * 1024 * 1024
TOTAL_MAX = 200 * 1024 * 1024                                   # 一次导出里，图片和图一共能占多大：同一张用了几次就算几次
SVG_SECONDS = 60                                               # 一次导出里，检查 SVG 图片一共能花多久
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif", ".svg")
SOLUTIONS = ("fold", "show", "hide")
PAGE = (210, 14, 13)                                           # 打印：纸宽（按 A4 算，更宽的纸只会更松）、上下页边、左右页边，毫米
COLS = {2: (8, .82), 3: (6, .7), 4: (5, .6)}                   # 打印时分几栏：（栏距 mm，整体缩小到多少）


def column_px(n: int) -> float:
    """分 n 栏打印时，一栏里放得下多宽的东西（px，按缩小以前的大小算）。排版时拿它量哪些表格和公式一栏放不下。"""
    gap, zoom = COLS[n]
    return (PAGE[0] - 2 * PAGE[2] - gap * (n - 1)) / n / zoom * 96 / 25.4


def print_css() -> str:
    """页边和分栏的样式。数字只写在上面一处：样式和「一栏多宽」都从那里来，不会对不上。"""
    return (f"@page {{ margin: {PAGE[1]}mm {PAGE[2]}mm; }}\n@media print {{\n"
            + "".join(f"  .x.c{n} #doc > div {{ column-count: {n}; column-gap: {g}mm; zoom: {z}; }}\n" for n, (g, z) in COLS.items()) + "}")


def options(o: dict) -> dict:
    """命令行和页面给的选项：查一遍，补上默认值。"""
    only, sol, c = o.get("only") or "", o.get("solutions") or "fold", o.get("columns")
    if only not in LABELS + ("",):
        raise NoteError("标签只能是：" + "、".join(LABELS))
    if sol not in SOLUTIONS:
        raise NoteError("解答只能选 fold（收着）、show（展开）、hide（不要）")
    try:
        cols = 1 if c is None or c == "" else int(c)                # 没说就是一栏；说了 0、2.5 这样的不算数
        cols = cols if c is None or isinstance(c, str) or cols == c else 0
    except (TypeError, ValueError):
        cols = 0
    if cols != 1 and cols not in COLS:
        raise NoteError("栏数应该是 1 到 4")
    return {"only": only, "solutions": sol, "examples": o.get("examples") is not False, "columns": cols, "marks": bool(o.get("marks"))}


# ---------------------------------------------------------------- 排版：node 或 jsc

def engine(use: str = "") -> tuple[str, str]:
    """用哪个程序跑 render.js：PATH 里有 node 就用它，没有就用系统自带的 jsc。use 指定其中一个（测试用）。"""
    node = shutil.which("node") if use != "jsc" else None
    if node:
        return "node", node
    if use != "node":
        for j in JSC:
            if os.access(j, os.X_OK):
                return "jsc", j
    raise NoteError("这台 Mac 上没有 node，也没找到系统自带的 jsc，排不了版，所以没法导出", 501)


class EngineDown(NoteError):
    """排版的程序自己没跑起来（和要导出的文件没有关系）。"""


def render(job: dict, use: str = "") -> dict:
    """排版。PATH 里的 node 自己跑不起来（坏了、太旧）时，改用系统自带的 jsc 再来一次：两边出来的文件一样。"""
    kind, exe = engine(use)
    try:
        return _run(kind, exe, job)
    except EngineDown as e:
        if kind != "node" or use:
            raise
        try:
            alt = engine("jsc")
        except NoteError:
            raise e
        return _run(*alt, job)


def _run(kind: str, exe: str, job: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="mdnote-export-") as t:
        f = Path(t, "job.json")
        f.write_text(json.dumps(job), encoding="ascii")
        try:                                                   # 在 static 里运行、路径写相对的：安装的位置带中文也不怕
            r = subprocess.run([exe, "export.js", *(() if kind == "node" else ("--",)), ".", str(f)], cwd=str(STATIC),
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            raise NoteError("排版超过五分钟，已停下", 408)
        except OSError as e:
            raise EngineDown(f"排版的程序起不来（{e.strerror or e}）", 500)
    try:
        out = json.loads(r.stdout.decode("utf-8", "replace"))
        assert isinstance(out, dict)
    except (ValueError, AssertionError):
        raise EngineDown("排版的程序出错了：" + ((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-300:] or f"退出码 {r.returncode}"), 500)
    if out.get("error"):
        raise NoteError("排版出错：" + str(out["error"]).split("\n")[0][:300], 500)
    return out


class Ctx:
    """一次导出里，清单以外要用到的东西：标记在哪里、图片和图从哪里来。"""

    def __init__(self, folder: Path | None = None, r: dict | None = None):
        r = r or {}
        self.dir, self.marks, self.syms = folder, r.get("marks") or {}, r.get("syms") or {}
        self.rows = None if r.get("rows") is None else set(r["rows"])
        self.pre, self.figs, self.imgs, self.n = r.get("pre") or "", {}, {}, 0
        self.lost_figs, self.lost_imgs = 0, 0
        self.size, self.left = 0, SVG_SECONDS                  # 图片和图已经放进去多少；检查 SVG 图片还剩多少秒
        self.outside, self.cut = [], []                        # 从文件夹以外拿的图片；被去掉了东西的 SVG 图片

    def figure(self, code: str) -> tuple[str, str]:
        if code not in self.figs:
            self.figs[code] = draw(code, self.pre)
        return self.figs[code]

    def room(self, n: int) -> None:
        """又要放进去 n 个字。太大就整个停下：文件是在服务里拼出来的，不能把内存吃光。"""
        self.size += n
        if self.size > TOTAL_MAX:
            raise NoteError(f"图片加起来超过 {TOTAL_MAX // 1024 // 1024} MB，所以没有导出。同一张图片用了几次就算几次，请减少或者换小一点的", 413)

    def image(self, rel: str) -> tuple[str | None, str]:
        if rel not in self.imgs:
            t0 = time.monotonic()
            try:
                uri, far, cut = image(self.dir, rel, self.left)
                self.imgs[rel] = (uri, "")
                self.outside += [rel] if far else []
                self.cut += [rel] if cut else []
            except (NoteError, OSError) as e:
                self.imgs[rel] = (None, f"图片没有放进来：{rel}（{e if isinstance(e, NoteError) else e.strerror or e}）")
            except ValueError:                                 # 名字里有 %00 一类：系统不认这样的路径
                self.imgs[rel] = (None, f"图片没有放进来：{rel}（名字里有不能用的字）")
            if is_svg(self.dir, rel):                          # 按最后指的那个文件算，不按名字怎么写（deep.svg/. 也是它）
                self.left -= time.monotonic() - t0
        return self.imgs[rel]


class Clean(MarkupCleaner):
    """保留原来的调用方式。单独清理一段文字或一份图时也有独立的上下文。"""

    def __init__(self, ctx: Ctx | None = None, mode: str = "html", pre: str = ""):
        super().__init__(ctx or Ctx(), mode, pre)


# ---------------------------------------------------------------- 图片、图

def draw(code: str, pre: str) -> tuple[str, str]:
    """一张 TikZ 图：（svg，内容）或者（bad，原因）。"""
    try:
        return "svg", (core.data_dir() / "tikz" / tikz.svg(code, pre)).read_text(encoding="utf-8")
    except NoteError as e:
        return "bad", str(e)
    except OSError as e:
        return "bad", f"图存不下来：{e.strerror or e}"


def resolved(folder: Path, rel: str) -> Path:
    """正文里写的图片名字，最后指的是哪个文件。"""
    return Path(os.path.realpath(folder / (rel[7:] if rel.startswith("file://") else rel)))


def is_svg(folder: Path, rel: str) -> bool:
    try:
        return resolved(folder, rel).suffix.lower() == ".svg"
    except ValueError:                                         # 名字里有 %00 一类
        return False


def image(folder: Path, rel: str, seconds: float = SVG_SECONDS) -> tuple[str, bool, bool]:
    """正文里引用的一张图片 →（data: 地址，是不是从 MD 所在的文件夹以外拿的，是不是去掉了会让它变样的东西）。
    只认真正的图片：按内容认，不按文件名。"""
    p = resolved(folder, rel)
    far = Path(os.path.realpath(folder)) not in p.parents
    if p.suffix.lower() not in IMG_EXT:
        raise NoteError("不是支持的图片格式")
    state = core.file_state(p)
    if state != "ok":
        raise NoteError({"missing": "找不到", "denied": "没有权限读", "cloud": "还没从 iCloud 下载到本机"}.get(state, "不是一个文件"))
    if p.stat().st_size > IMG_MAX:
        raise NoteError("超过 25 MB")
    data = p.read_bytes()
    ext = ops.sniff(data)
    if ext == ".heic":                                         # 别的浏览器不认 HEIC，转成 JPEG
        with tempfile.TemporaryDirectory(prefix="mdnote-export-") as t:
            r = subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(p), "--out", t + "/a.jpg"], capture_output=True, timeout=60)
            if r.returncode or not Path(t, "a.jpg").exists():
                raise NoteError("HEIC 转换失败")
            data, ext = Path(t, "a.jpg").read_bytes(), ".jpg"
    if ext:
        return f"data:{MIME[ext]};base64," + base64.b64encode(data).decode(), far, False
    if p.suffix.lower() == ".svg":                             # SVG 能带脚本、能引用外面的东西：过一遍清单再放进去
        c = Clean(mode="file")
        c.until = time.monotonic() + seconds
        try:
            svg = c.run(data.decode("utf-8", "replace"))
        except (AssertionError, NotImplementedError):          # 有的写法（<![ 后面跟着不认识的字）Python 的解析器自己会报错
            raise NoteError("内容不是能认出来的图片")
        if svg.startswith("<svg"):
            return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8", "replace")).decode(), far, bool(c.cut)
    raise NoteError("内容不是能认出来的图片")


# ---------------------------------------------------------------- 样式和字体

def _font(name: str) -> str:
    return "url(data:font/woff2;base64," + base64.b64encode((STATIC / "katex" / "fonts" / name).read_bytes()).decode() + ') format("woff2")'


def styles(used: set, math: bool) -> str:
    """页面的样式、公式的样式和字体、导出自己的样式，全都放进文件。公式字体只放用得到的那几种。"""
    read = lambda n: re.sub(r"/\*.*?\*/", "", (STATIC / n).read_text(encoding="utf-8"), flags=re.S)      # 注释不带进去
    out = []                                                   # 先后和页面一样：先公式的样式，再页面的（页面改了公式的字号），最后是导出自己的
    if math:
        k = read("katex/katex.min.css")
        rules, fams = re.sub(r"@font-face\{[^}]*\}", "", k), set()
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", rules):        # 一种字体用不用得到：看用它的那几条规则，规则里的 class 文件里是不是都有
            if any(set(re.findall(r"\.([\w-]+)", sel)) <= used for sel in m[1].split(",")):
                fams.update(re.findall(r"KaTeX_\w+", m[2]))

        def face(m):
            fam, f = re.search(r"font-family:(KaTeX_\w+)", m[0]), re.search(r"url\(fonts/([\w-]+\.woff2)\)", m[0])
            if not fam or not f or fam[1] not in fams:
                return ""
            return re.sub(r"src:[^;}]*", lambda _: "src:" + _font(f[1]), m[0])
        out.append(re.sub(r"@font-face\{[^}]*\}", face, k))
    out.append(re.sub(r"url\(katex/fonts/([\w-]+\.woff2)\)\s*format\(\"woff2\"\)", lambda m: _font(m[1]), read("app.css")))
    out += [read("export.css"), print_css()]
    return re.sub(r"\n\s*\n+", "\n", "\n".join(out))


# ---------------------------------------------------------------- 拼成一个文件

CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'"
SOL_WORDS = {"fold": "解答收着，点标题展开", "show": "解答展开着", "hide": "不含解答"}


def build(d: Doc, o: dict, when: dt.datetime | None = None, use: str = "") -> dict:
    """排好、查过的整个 HTML（还没写到磁盘上）。"""
    o, when = options(o), when or dt.datetime.now()
    st = ops.load(d)
    parts = [p for p in st["parts"] if p["key"] not in st["fresh"]]
    sheet = ops.sheet(parts)
    if o["only"] and not sheet:
        raise NoteError("这个文件不是带标签的小抄，没法按标签导出")
    marks = [{"unit": c["pos"]["unit"], "s": c["pos"]["s"], "e": c["pos"]["e"]} for c in st["comments"]
             if c.get("mark") and c["pos"].get("unit") is not None and "s" in c["pos"]] if o["marks"] else []
    r = render({"parts": [{k: p.get(k) for k in ("key", "id", "level", "title", "raw")} | {"label": core.label_of(p["raw"])[0]} for p in parts],
                "sheet": sheet, "name": d.path.stem, "only": o["only"], "solutions": o["solutions"], "examples": o["examples"], "marks": marks,
                "fit": column_px(o["columns"]) if o["columns"] > 1 else 0}, use)
    ctx = Ctx(d.path.parent, r)
    codes = list(dict.fromkeys(htmllib.unescape(m) for m in re.findall(r'<figure class="tikz"[^>]* data-code="([^"]*)"', r["body"])))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:      # 图先画好（画过的有缓存），两张两张地画
        ctx.figs = dict(zip(codes, pool.map(lambda c: draw(c, ctx.pre), codes)))
    body, side = Clean(ctx).run(r["body"]), Ctx(d.path.parent)
    side.imgs, side.size = ctx.imgs, ctx.size                  # 目录里也会有图片（标题里写着的）：用正文已经读好的，大小接着算
    toc = Clean(side).run(r["toc"])
    used = set(re.findall(r"[\w-]+", " ".join(re.findall(r' class="([^"]*)"', body + toc))))
    kept, total = r["items"]
    words = [f"<b>{esc(d.path.name)}</b>", f"{when:%Y-%m-%d %H:%M} 导出", "MD 批注 " + core.VERSION]
    if o["only"]:
        words.append(f"只有标签是「{o['only']}」的条目：{kept} 条（全文 {total} 条）")
    if sheet:
        words += ([] if o["examples"] else ["不含例题"]) + [SOL_WORDS[o["solutions"]]]
    if o["columns"] > 1:
        words.append(f"打印时分 {o['columns']} 栏")
    words.append("带着我做的标记，不含批注" if o["marks"] else "不含批注")
    page = "\n".join([
        "<!DOCTYPE html>", '<html lang="zh-Hans">', "<head>", '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        '<meta name="referrer" content="no-referrer">',
        f'<meta name="generator" content="MD 批注 {esc(core.VERSION)}">',
        f"<title>{esc(d.path.stem)}</title>",
        "<style>", styles(used, "katex" in used).replace("</", "<\\/"), "</style>", "</head>",
        f'<body class="x{" c%d" % o["columns"] if o["columns"] > 1 else ""}">', '<div class="wrap">',
        f'<p class="stamp">{" · ".join(words)}</p>',
        f'<nav class="toc"><p class="toch">目录</p>{toc}</nav>' if toc else "",
        f'<article id="doc">{body}</article>', "</div>", "</body>", "</html>", ""])
    bad = audit(page)
    if bad:
        raise NoteError("导出的内容没有通过检查，所以没有写文件：" + "；".join(bad[:3]), 500)
    notes = []
    if o["only"] and not kept:
        notes.append(f"没有标签是「{o['only']}」的条目，导出的文件里只有标题")
    if st.get("pending"):                                      # 导出的是页面上显示的；和 MD 里现在写的不一样时要说
        notes.append(f"有 {len(st['pending'])} 处在工具外被直接改过、还没有在页面上决定留不留。导出的和页面上显示的一样，是你认可的那一版，不是 MD 里现在写的")
    waiting = sum(1 for a in st.get("adds") or [] if a.get("state") == "open")
    if st["fresh"]:
        notes.append(f"有 {len(st['fresh'])} 处外部新增尚未认可，未放入导出文件")
    if waiting:                                                # 导出只读 MD：还在排队的不在 MD 里，这里也不替用户放进去
        notes.append(f"有 {waiting} 条新加的内容还在排队、没有放进正文（用户批准后才放），所以不在导出的文件里")
    if ctx.lost_figs:
        notes.append(f"有 {ctx.lost_figs} 张图没有画出来，文件里放的是它的代码")
    if ctx.lost_imgs:
        notes.append(f"有 {ctx.lost_imgs} 张图片没有放进来，文件里写着是哪一张")
    some = lambda names: "、".join(names[:5]) + (" 等" if len(names) > 5 else "")
    if ctx.outside:                                            # MD 可能是别人给的：从别处拿了图片要说一声，文件发出去之前用户可以看一眼
        notes.append(f"有 {len(ctx.outside)} 张图片是从这个 MD 所在的文件夹以外拿的，也放进文件里了：{some(ctx.outside)}")
    if ctx.cut:
        notes.append(f"有 {len(ctx.cut)} 张 SVG 图片里有不放行的东西（滤镜、动画、内嵌的网页、指到外面的图一类），去掉了，看起来可能和原图不一样：{some(ctx.cut)}")
    return {"html": page, "engine": r["engine"], "notes": notes, "items": [kept, total], "options": o}


def chrome() -> str | None:
    for c in ([os.environ["MDNOTE_CHROME"]] if os.environ.get("MDNOTE_CHROME") is not None else CHROME):      # MDNOTE_CHROME：测试用
        c = os.path.expanduser(c)
        if c and os.access(c, os.X_OK):
            return c
    return None


def to_pdf(page: str) -> bytes:
    """用本机的 Google Chrome 在后台把 HTML 印成 PDF（不开窗口，不联网），纸张是 A4。没有 Chrome 就说怎么自己印。"""
    c = chrome()
    if not c:
        raise NoteError("这台 Mac 上没找到 Google Chrome，PDF 没有做。可以用浏览器打开导出的 HTML 再打印，或者在「MD 批注」的窗口里用「导出 PDF…」", 501)
    with tempfile.TemporaryDirectory(prefix="mdnote-pdf-") as t:
        src, tmp = Path(t, "a.html"), Path(t, "a.pdf")
        # 纸张只在这份临时的拷贝里定：后台印没有打印对话框可选，不定的话 Chrome 用的是美国信纸。导出的 HTML 自己不定纸张，谁印谁选
        src.write_text(page.replace("</style>", "@page { size: A4; }\n</style>", 1), encoding="utf-8", errors="replace")
        try:
            r = subprocess.run([c, "--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                                "--disable-background-networking", "--disable-component-update", "--user-data-dir=" + t + "/profile",
                                "--no-pdf-header-footer", "--print-to-pdf=" + str(tmp), src.as_uri()],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise NoteError("做 PDF 超过三分钟，已停下。可以用浏览器打开导出的 HTML 再打印", 408)
        if not tmp.exists() or tmp.stat().st_size < 200:
            raise NoteError("Google Chrome 没有做出 PDF（" + (r.stderr.decode("utf-8", "replace").strip().split("\n")[-1][:160] or f"退出码 {r.returncode}")
                            + "）。可以用浏览器打开导出的 HTML 再打印", 500)
        return tmp.read_bytes()


def export(d: Doc, o: dict, out: str | None = None, pdf: bool = False, when: dt.datetime | None = None, use: str = "") -> dict:
    """导出一份：写一个 .html（要的话再加一个同名的 .pdf），返回写到了哪里。只读 MD 和批注记录，不写它们。
    不盖别人的文件：名字由工具起的，从不盖已有的；用户用 -o 点了名的，只换这个工具自己以前导出的那一份（和当时一起做的 PDF）。"""
    when = when or dt.datetime.now()
    folder, stem, name, old, old_pdf = _place(d, out, when)    # 先看写得了写不了，再去排版
    b = build(d, o, when, use)
    page, notes, made, q, both = b["html"], list(b["notes"]), None, None, False
    if pdf:
        try:
            src, note = page, ""
            if chrome() and b["options"]["solutions"] == "fold" and '<details class="pt' in page:      # PDF 里点不开：解答改成展开的再印
                src, note = build(d, {**b["options"], "solutions": "show"}, when, use)["html"], "PDF 里收着的解答点不开，所以 PDF 里的解答是展开的"
            made = to_pdf(src)
            notes += [note] if note else []
        except NoteError as e:
            notes.append(str(e))
    mode = 0o600 if folder == exports_dir() else 0o644
    if name:
        if old:
            output.check(old)
        if made:                                               # 点了名的：先放 PDF，再把它叫什么记进 HTML。下次导到同一个名字，只换记着的这一份
            want = folder / (Path(name).stem + ".pdf")
            if old_pdf:                                        # _place 看过了：这一份就是上次一起做的，内容没被换过
                q = folder / old_pdf
                output.replace(_stage(folder, made, mode), q, old[q])
                both = True
            else:                                              # 那个名字上的 PDF 不是上次一起做的：不动它，另起一个名字
                q = _write_new(folder, want.stem, ".pdf", made, mode)
                notes += [f"同名的 PDF 已经有了，不是这个工具上一次一起导出的那一份，所以没有动它；这一次的 PDF 叫 {q.name}"] if q != want else []
            page = page.replace("\n<title>", f'\n{PAIR}{_print(made)} {esc(q.name)}">\n<title>', 1)
            if audit(page):                                    # 加了这一行，写之前再查一遍
                raise NoteError("导出的内容没有通过检查，所以没有写文件", 500)
        p, data = folder / name, page.encode("utf-8", "replace")
        if old:                                                # 原来那一份是这个工具导出的（_place 看过了）：换掉
            output.replace(_stage(folder, data, mode), p, old[p])
            notes.append("这个位置上原来那一份导出" + ("和当时一起做的 PDF" if both else "") + "被换掉了")
        else:
            _write_new(folder, p.stem, p.suffix, data, mode, numbered=False)
    else:
        data = page.encode("utf-8", "replace")
        p = _write_new(folder, stem, ".html", data, mode)
        q = _write_new(folder, p.stem, ".pdf", made, mode) if made else None
    return {"path": str(p), "name": p.name, "bytes": len(data), "engine": b["engine"], "notes": notes, "items": b["items"], "pdf": str(q) if q else None}


def reveal(name, peer: str = "127.0.0.1") -> dict:
    """在访达里指给用户看。只认导出文件夹里的文件：给的是文件名，不是路径。peer：谁发来的请求，只认本机。"""
    if peer not in ("127.0.0.1", "::1"):
        raise NoteError("只能在本机上用", 403)
    folder = Path(os.path.realpath(exports_dir()))
    if (not isinstance(name, str) or not name or CTRL.search(name) or name != os.path.basename(name) or name.startswith(".")
            or Path(name).suffix.lower() not in (".html", ".pdf")):
        raise NoteError("只能显示导出文件夹里的文件", 403)
    p = Path(os.path.realpath(folder / name))
    if p.parent != folder or not p.is_file():
        raise NoteError("导出文件夹里没有这个文件", 404)
    dry = bool(os.environ.get("MDNOTE_OPEN_DRYRUN"))          # 测试时不真的打开访达
    if not dry:
        subprocess.Popen(["open", "-R", str(p)])
    return {"path": str(p), "dry": dry}
