"""mdnote_export：把一份 MD 导出成一个自己就能看的 .html（mdnote export，页面「更多 › 导出…」）。

只读：不改 MD，不往批注记录里写。出来的文件不带脚本，也不引用外面的任何东西，样式、字体、图片、图都在文件里面。

- 排版用的是页面那一份 render.js，在 node 里跑；没有 node 就用 macOS 自带的 jsc（static/export.js）。
  哪一段是什么、按标签看时留下什么、目录列什么，都在 render.js 里，和页面是同一份。
- MD 当作别人给的、不能信的东西。排出来的 HTML、公式、TikZ 画出来的 SVG、正文引用的 SVG 图片，
  都逐个标签过 Clean 这一张放行清单：清单上没有的标签和属性不写进文件，文字和属性值一律重新转义。
  放行清单只有这一处，要放行新东西就改这里。
- 写文件之前 audit 再独立查一遍（脚本、事件属性、外面的地址）；查出问题就不写。
"""
from __future__ import annotations

import base64
import concurrent.futures
import datetime as dt
import hashlib
import html as htmllib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path

import mdnote_core as core
import mdnote_ops as ops
import mdnote_tikz as tikz
from mdnote_core import LABELS, Doc, NoteError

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


# ---------------------------------------------------------------- 放行清单（只有这一处）

VOID = frozenset(("br", "hr", "img"))
HTML_OK = frozenset(("section details summary div span p h1 h2 h3 h4 h5 h6 a br hr ul ol li blockquote pre code table thead tbody tr td th "
                     "figure img b i u s em strong small del ins mark sub sup kbd center").split())
SVG_OK = {n.lower(): n for n in ("svg g defs symbol use path rect circle ellipse line polyline polygon clipPath mask linearGradient "
                                 "radialGradient stop pattern marker image text tspan").split()}
SVG_ATTRS = {n.lower(): n for n in (
    "id class style d x y x1 y1 x2 y2 cx cy r rx ry dx dy width height viewBox preserveAspectRatio transform points offset "
    "fill fill-rule fill-opacity stroke stroke-width stroke-linecap stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset "
    "stroke-opacity opacity clip-path clip-rule mask stop-color stop-opacity gradientUnits gradientTransform spreadMethod fx fy "
    "patternUnits patternTransform patternContentUnits clipPathUnits maskUnits maskContentUnits overflow version color "
    "font-family font-size font-weight font-style text-anchor dominant-baseline letter-spacing vector-effect shape-rendering "
    "image-rendering marker-start marker-mid marker-end markerWidth markerHeight markerUnits refX refY orient href xlink:href").split()}
# 连里面的内容一起不要。别的不认识的标签只去掉标签本身，里面的字留着
DROP = frozenset(("script style iframe frame frameset object embed applet template noscript noembed noframes xmp plaintext textarea select "
                  "option optgroup form input button link meta base head title audio video source track canvas map area math foreignobject "
                  "animate animatetransform animatemotion animatecolor set mpath discard handler listener metadata desc filter").split())
# SVG 图片里去掉了这些，图看起来就可能和原来不一样：要告诉用户
LOOKS = frozenset("filter foreignobject animate animatetransform animatemotion animatecolor set textpath font iframe video".split())
STYLE_OK = frozenset(("height width min-width vertical-align top bottom left margin margin-top margin-left margin-right padding-left position "
                      "color background background-color text-align text-shadow border-width border-style border-color border-top-width "
                      "border-right-width border-bottom-width border-right-style "
                      "fill fill-opacity fill-rule stroke stroke-width stroke-linecap stroke-linejoin stroke-miterlimit stroke-dasharray "
                      "stroke-dashoffset stroke-opacity opacity clip-rule stop-color stop-opacity font-family font-size font-weight "
                      "font-style text-anchor marker-start marker-mid marker-end").split())
FUNCS = frozenset(("rgb", "rgba", "hsl", "hsla", "calc", "min", "max"))
SVG_FUNCS = FUNCS | {"matrix", "translate", "scale", "rotate", "skewx", "skewy"}
CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
TOKEN = re.compile(r"[A-Za-z][\w-]{0,40}")
IDENT = re.compile(r"[\w.:-]{1,80}")
DIGITS = re.compile(r"\d{1,9}")
LOCAL = re.compile(r"url\(\s*#([\w.:-]{1,80})\s*\)")              # url(#名字)：只在 SVG 里，指向同一张图里的东西
LINK = re.compile(r"(?:https?://|mailto:)[^\s\x00-\x20\x7f<>\"'`\\]{1,2000}", re.I)      # 正文里看得见的链接：只认网址和邮箱
DATA_IMG = re.compile(r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/]+={0,2}")
PIECE = re.compile("([\x01\x02])")                                # export.js 在正文来的每一截前后放的记号
esc = lambda s: htmllib.escape(CTRL.sub("", s), True)


def style_ok(v: str, svg: bool = False, pre: str = "") -> str:
    """style 属性：只留清单上的几种，值里不许有地址、转义和不认识的函数。"""
    out = []
    for decl in v.split(";"):
        k, sep, x = decl.partition(":")
        k, x = k.strip().lower(), x.strip()
        if not sep or k not in STYLE_OK or not x or len(x) > 300 or not re.fullmatch(r"[\w\s.,%#()+\-/*]*", x) or (k == "position" and x != "relative"):
            continue
        rest = LOCAL.sub("", x) if svg else x
        if any(f.lower() not in FUNCS for f in re.findall(r"([A-Za-z-]*)\s*\(", rest)) or re.search(r"\burl\b", rest, re.I):
            continue
        out.append(k + ":" + (LOCAL.sub(lambda m: f"url(#{pre}{m[1]})", x) if svg else x))
    return ";".join(out)


def svg_value(v: str, pre: str) -> str | None:
    """SVG 里画图用的属性值（坐标、颜色、变换）。"""
    if len(v) > 4_000_000 or re.search(r"[<>\"'`\\\x00-\x08\x0b\x0c\x0e-\x1f]", v):
        return None
    for x in LOCAL.sub("", v).split("(")[:-1]:                 # 每个左括号前面的名字。值可能有几 MB：只看最后几个字，不从头一遍遍找
        if re.search(r"[A-Za-z-]*\Z", x.rstrip()[-40:])[0].lower() not in SVG_FUNCS:
            return None
    return LOCAL.sub(lambda m: f"url(#{pre}{m[1]})", v)


def css_ok(css: str) -> bool:
    """SVG 图片文件里自带的 <style>：不引用任何地址才留。有的函数（image-set 一类）里直接写一串带引号的地址，不用 url( 也算。
    写文件之前的那一遍检查也先在这里过一次：它不认的，只去掉这一块样式，不能让整个导出停下。"""
    last = _Audit()
    return (len(css) < 200_000 and not re.search(r"@import|@font-face|@namespace|expression\s*\(|javascript:|\\|<|url\(\s*(?!#)|(?:image-set|image|cross-fade|src)\s*\(", css, re.I)
            and not any(re.search(r"//|^.\s*[a-z][a-z0-9+.-]+:\S", s, re.I) for s in re.findall(r"\"[^\"\n]*|'[^'\n]*", css))
            and not (last.css(esc(css), "") or last.bad))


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


class Clean(HTMLParser):
    """唯一的放行清单：进来的每个标签、每个属性都在这里决定留不留；留下的重新写一遍，文字和属性值重新转义。

    mode：html 是正文；svg 是放进正文的一张图（TikZ）；file 是正文引用的 SVG 图片文件（单独成一个文件，放进 <img>）。
    顺带做的几件事也在这里，因为它们都是「哪个标签变成什么」：标签按钮变成一小块字，TikZ 的占位换成画好的图，
    图片换成文件里的内容，按标签看时不留的表格行去掉，自己做的标记画上底色。

    正文来的每一截（一个标题、一段的内容）前后有记号（PIECE）。一截里多写的结束标签关不掉外面搭好的架子，
    没关上的标签到这一截结束就关上：和页面一样，页面上每一截是各自放进自己的格子里的。
    """

    def __init__(self, ctx: Ctx | None = None, mode: str = "html", pre: str = ""):
        super().__init__(convert_charrefs=True)
        self.ctx, self.mode, self.pre = ctx or Ctx(), mode, pre
        self.out, self.stack, self.units = [], [], []
        self.drop = self.svg = self.leaf = self.floor = 0
        self.win = self.cap = None
        self.until = None                                      # 到这个时刻还没检查完就停下（只有别人给的 SVG 图片文件用）
        self.cut = set()                                       # 去掉了哪些会让图变样的东西（LOOKS）

    def run(self, text: str) -> str:
        for x in PIECE.split(text) if self.mode == "html" else [text]:
            if x == "\x01":                                    # 正文来的一截开始：从这里往外的标签，这一截关不掉
                self._flush()
                self.floor = len(self.stack)
            elif x == "\x02":                                  # 一截结束：它自己没关上的都关上
                self._flush()
                self._close(self.floor)
                self.floor = 0
            else:
                self.feed(x)
        self._flush()
        self._close(0)
        return "".join(self.out)

    def _late(self) -> None:
        """每读到一个标签、一截字都看一眼时间。坏的 SVG 能让解析器每走一步都把后面全部再读一遍，几百 KB 就要跑几个小时。"""
        if self.until is not None and time.monotonic() > self.until:
            raise NoteError("检查这张 SVG 花的时间太长，已停下")

    def _flush(self) -> None:
        self.close()                                           # 读到一半的（没写完的标签、注释）到此为止，不带到下一截
        self.reset()

    def _close(self, depth: int) -> None:
        while len(self.stack) > depth:
            self._pop()

    # -- 进出
    def _push(self, tag: str, close: str = "", **kw) -> None:
        self.stack.append({"in": tag, "close": close, **kw})
        self.drop += bool(kw.get("drop"))
        self.svg += bool(kw.get("svg"))
        self.leaf += bool(kw.get("leaf"))

    def _pop(self) -> None:
        e = self.stack.pop()
        if e.get("cap"):
            css, self.cap = "".join(self.cap).replace("<![CDATA[", "").replace("]]>", ""), None
            if css_ok(css):
                self.out.append("<style>" + esc(css) + "</style>")
            elif css.strip():
                self.cut.add("style")
        self.out.append(e["close"])
        self.drop -= bool(e.get("drop"))
        self.svg -= bool(e.get("svg"))
        self.leaf -= bool(e.get("leaf"))
        if e.get("unit"):
            self.units.pop()
        if e.get("win"):
            self.win = None

    def _tag(self, name: str, attrs: dict, tag: str, closed: bool, **kw) -> None:
        self.out.append("<" + name + "".join(f" {k}" if v is None else f' {k}="{esc(v)}"' for k, v in attrs.items()) + ">")
        if name in VOID:
            return
        if closed:
            self.out.append(f"</{name}>")
        else:
            self._push(tag, f"</{name}>", **kw)

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def handle_endtag(self, tag):
        self._late()
        for i in range(len(self.stack) - 1, self.floor - 1, -1):
            if self.stack[i]["in"] == tag:
                return self._close(i)

    def handle_data(self, data):
        self._late()
        if self.cap is not None:
            self.cap.append(data)
        elif self.drop or (self.mode != "html" and not self.svg):
            pass
        elif self.win:
            self._marked(CTRL.sub("", data))
        else:
            self.out.append(esc(data))

    def _marked(self, data: str) -> None:
        """这一截字里，落在标记范围里的画上底色。位置按浏览器的数法（UTF-16）；公式里的零宽字符不算数。"""
        w, seg, on = self.win, [], False

        def flush():
            if seg:
                t = esc("".join(seg))
                self.out.append(f'<mark class="hl">{t}</mark>' if on else t)
                seg.clear()
        for ch in data:
            zw = w["zw"] and ch == "\u200b"
            now = on if zw else any(a <= w["pos"] < b for a, b in w["wins"])
            if now != on:
                flush()
                on = now
            seg.append(ch)
            if not zw:
                w["pos"] += 2 if ord(ch) > 0xFFFF else 1
        flush()

    # -- 每个标签
    def _start(self, tag: str, attrs: list, closed: bool) -> None:
        self._late()
        a = {}
        for k, v in attrs:
            a.setdefault(k, v or "")
        void = closed or tag in VOID
        if self.drop:
            if not void:
                self._push(tag)
        elif self.svg or tag == "svg":
            self._svg(tag, a, closed)
        elif self.mode != "html":                              # 图的文件里，<svg> 外面的东西都不要
            if not void:
                self._push(tag)
        else:
            self._html(tag, a, void)

    def _html(self, tag: str, a: dict, void: bool) -> None:
        cls = [c for c in a.get("class", "").split() if TOKEN.fullmatch(c)]
        hl, win = self._mark(tag, a, cls)
        if hl:
            cls.append("hl")
        if tag == "button" and "chip" in cls:                  # 标签：页面上是按钮，这里是一小块字
            return self._tag("span", {"class": " ".join(c for c in cls if c != "no")}, tag, void)
        if tag == "figure" and "tikz" in cls and "data-code" in a:
            return self._figure(a["data-code"], hl, void)
        if tag == "img":
            return self._img(a, hl)
        if tag == "span" and "ext" in cls and "title" in a:        # 网上的图片：页面上不加载，这里也不放，只写清楚是哪一张
            src, alt = a["title"] if len(a["title"]) <= 200 else a["title"][:200] + "…", a.get("data-alt", "").strip()
            self.ctx.lost_imgs += 1
            self.out.append(f'<span class="{" ".join(cls)}">网上的图片，没有加载：{esc(f"{alt}（{src}）" if alt else src)}</span>')
            if not void:
                self._push(tag, drop=True)
            return
        if (tag in DROP or tag == "details" and "pre" in cls        # details.pre：「tikz preamble」代码块，页面上平时也不显示
                or tag == "tr" and "data-lab" in a and self.ctx.rows is not None and a["data-lab"] not in self.ctx.rows):      # 按标签看时不留的行
            if not void:
                self._push(tag, drop=True)
            return
        if tag not in HTML_OK:                                 # 不认识的标签：去掉标签，里面的字留着
            if not void:
                self._push(tag)
            return
        keep = {}
        if cls:
            keep["class"] = " ".join(cls)
        st = style_ok(a.get("style", ""))
        if st:
            keep["style"] = st
        if re.fullmatch(r"sec-\d+", a.get("id", "")):
            keep["id"] = a["id"]
        if tag == "a":
            h = a.get("href", "")
            if re.fullmatch(r"#sec-\d+", h):
                keep["href"] = h
            elif LINK.fullmatch(h):
                keep["href"], keep["rel"] = h, "noopener noreferrer"
        if tag == "ol" and DIGITS.fullmatch(a.get("start", "")):
            keep["start"] = a["start"]
        if tag == "details" and "open" in a:
            keep["open"] = None
        if a.get("aria-hidden") == "true":
            keep["aria-hidden"] = "true"
        unit = tag in ("section", "details") and "data-k" in a
        if unit and not void:
            self.units.append(a["data-k"])
        if win is not None and not void:
            self.win = {"pos": 0, "wins": win, "zw": "tex" in cls}
        self._tag(tag, keep, tag, void, unit=unit, leaf="data-s" in a, win=win is not None)

    def _mark(self, tag: str, a: dict, cls: list) -> tuple[bool, list | None]:
        """这个标签上有没有自己做的标记。返回（整个画上底色，只画其中几截）。和页面的 ranges() 是同一个办法。"""
        if not (self.units and DIGITS.fullmatch(a.get("data-s", "")) and DIGITS.fullmatch(a.get("data-e", ""))):
            return False, None
        s0, e0, unit = int(a["data-s"]), int(a["data-e"]), self.units[-1]
        hits = [(s, e) for s, e in self.ctx.marks.get(unit, ()) if e0 > s and s0 < e]
        atom = tag in ("img", "figure") or bool({"html", "ext", "bad"} & set(cls))
        if not hits or (self.leaf and not atom):               # 套在另一个带位置的标签里面的：外面那个说了算
            return False, None
        if atom or "data-a" in a:
            return True, None
        if "tex" not in cls:
            return False, [(max(0, s - s0), e - s0) for s, e in hits]
        g, syms, n = self.ctx.syms.get(unit, {}).get(str(s0)), [], 0      # 公式：能分清符号就只画选中的那几个
        for s, e, k in (g or {}).get("list", ()):
            syms.append((g["c"] + s, g["c"] + e, n, n + k))
            n += k
        wins = []
        for s, e in hits:
            part = syms and (s > min(m[0] for m in syms) or e < max(m[1] for m in syms))
            y = [m for m in syms if m[0] < e and m[1] > s] if part else []
            if not y:
                return True, None
            wins.append((y[0][2], y[-1][3]))
        return False, wins

    def _figure(self, code: str, hl: bool, void: bool) -> None:
        kind, body = self.ctx.figure(code)
        self.out.append('<figure class="tikz hl">' if hl else '<figure class="tikz">')
        if kind == "svg":
            self.ctx.n += 1
            body = Clean(self.ctx, "svg", f"t{self.ctx.n}-").run(body)
            kind = "svg" if body.startswith("<svg") else "bad"
            body = body if kind == "svg" else "画出来的内容认不出来"
        if kind == "svg":
            self.ctx.room(len(body))
            self.out.append(body)
        else:
            self.ctx.lost_figs += 1
            self.out.append(f'<p class="def">这张图没有画出来（{esc(body)}），下面是它的代码。</p><pre>{esc(code)}</pre>')
        if void:
            self.out.append("</figure>")
        else:
            self._push("figure", "</figure>", drop=True)     # 里面那句「正在画图…」不要

    def _img(self, a: dict, hl: bool) -> None:
        if "data-p" in a:
            uri, why = self.ctx.image(a["data-p"])
        else:
            uri = a.get("src", "") if DATA_IMG.fullmatch(a.get("src", "")) else None
            why = "有一张图片的写法不认识，没有放进来"
        if uri:
            self.ctx.room(len(uri))
            self.out.append(f'<img src="{esc(uri)}" alt="{esc(a.get("alt", ""))}"' + (' class="hl">' if hl else ">"))
        else:
            self.ctx.lost_imgs += 1
            self.out.append(f'<span class="ext">{esc(why)}</span>')

    def _svg(self, tag: str, a: dict, closed: bool) -> None:
        name, root = SVG_OK.get(tag), tag == "svg" and not self.svg
        if tag == "style" and self.mode == "file" and not closed:
            self.cap = []
            return self._push(tag, cap=True)
        if tag in DROP or name is None:
            self.cut |= {tag} & LOOKS
            if not closed:
                self._push(tag, drop=tag in DROP)
            return
        if root and self.mode == "html":                       # 公式里的小图：各用各的名字
            self.ctx.n += 1
            self.pre = f"k{self.ctx.n}-"
        keep = {"xmlns": "http://www.w3.org/2000/svg", "xmlns:xlink": "http://www.w3.org/1999/xlink"} if root else {}
        for k, v in a.items():
            n = SVG_ATTRS.get(k)
            if not n:
                continue
            if k == "id":
                v = self.pre + v if IDENT.fullmatch(v) else None
            elif k in ("href", "xlink:href"):                  # 只能指向同一张图里的东西；<image> 只能是放在文件里面的位图
                v = "#" + self.pre + v[1:] if v[:1] == "#" and IDENT.fullmatch(v[1:]) else v if tag == "image" and DATA_IMG.fullmatch(v) else None
                self.cut |= {tag} if v is None else set()         # 指到外面去的图、别的文件里的图形：没有了
            elif k == "class":
                v = " ".join(c for c in v.split() if TOKEN.fullmatch(c)) or None
            elif k == "style":
                v = style_ok(v, True, self.pre) or None
            else:
                v = svg_value(v, self.pre)
            if v is not None:
                keep[n] = v
        self._tag(name, keep, tag, closed, svg=tag == "svg")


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


# ---------------------------------------------------------------- 写之前再查一遍

BAD_TAGS = frozenset(("script iframe frame frameset object embed applet link base form input button textarea select audio video source track "
                      "portal template noscript canvas math foreignobject animate animatetransform animatemotion set handler listener").split())
URL_ATTRS = frozenset(("src", "srcset", "action", "formaction", "poster", "data", "background", "ping", "manifest", "codebase", "longdesc",
                       "usemap", "profile", "archive", "classid", "lowsrc", "dynsrc"))
META_OK = ({"charset"}, {"name", "content"}, {"http-equiv", "content"})


class _Audit(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.bad, self.style, self.styles, self.svgs = [], False, 0, []

    def css(self, s: str, where: str) -> None:
        for m in re.finditer(r"url\(\s*([^)]{0,30})", s, re.I):
            if not m[1].startswith(("data:font/woff2;base64,", "#")):
                self.bad.append(f"{where} 里有外面的地址 {m[0][:40]}")
        t = htmllib.unescape(s)                                # SVG 文件里的 <style>，引号写成 &quot; 也还是引号
        if re.search(r"image-set\(|cross-fade\(|(?<![\w-])(?:image|src)\(|[\"']\s*(?:[a-z][a-z0-9+.-]*:)?//", t, re.I):
            self.bad.append(f"{where} 里有不用 url 写的地址")
        if re.search(r"@import|expression\s*\(|javascript:|(?<![\w-])behavior\s*:|-moz-binding", s, re.I):
            self.bad.append(f"{where} 里有不该有的写法")

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in BAD_TAGS:
            self.bad.append(f"有 <{tag}>")
        if tag == "style":
            self.style, self.styles = True, self.styles + 1
        if tag == "meta" and (set(a) not in META_OK or a.get("http-equiv", "content-security-policy").lower() != "content-security-policy"):
            self.bad.append("有不认识的 <meta>")
        for k, v in a.items():
            if k.startswith("on"):
                self.bad.append(f"<{tag}> 上有事件属性 {k}")
            elif k in ("href", "xlink:href"):
                if not (v.startswith("#") or tag == "a" and LINK.fullmatch(v) or tag == "image" and DATA_IMG.fullmatch(v)):
                    self.bad.append(f"<{tag}> 指向了不该指的地方：{v[:60]}")
            elif k in URL_ATTRS:
                if not (tag == "img" and k == "src" and re.match(r"data:image/(png|jpeg|gif|webp|svg\+xml);base64,", v)):
                    self.bad.append(f"<{tag}> 的 {k} 不是放在文件里面的图片：{v[:60]}")
                elif v.startswith("data:image/svg+xml;base64,"):
                    self.svgs.append(v[26:])
            elif k == "style":
                self.css(v, f"<{tag}> 的 style")

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        if tag == "style":
            self.style = False

    def handle_data(self, data):
        if self.style:
            self.css(data, "<style>")


def audit(page: str) -> list[str]:
    """整个文件再查一遍：能运行的、能去外面取东西的，一样都不许有。返回问题的清单，空的就是没问题。"""
    a = _Audit()
    a.feed(page)
    a.close()
    if a.styles != 1:
        a.bad.append("样式应该只有一块")
    for x in a.svgs:                                           # 放进来的 SVG 图片，里面也查
        b = _Audit()
        try:
            b.feed(base64.b64decode(x, validate=True).decode("utf-8", "replace"))
            b.close()
        except ValueError:
            b.bad.append("的内容读不出来")
        a.bad += ["SVG 图片里" + y for y in b.bad]
    return a.bad


# ---------------------------------------------------------------- 拼成一个文件

CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'"
SOL_WORDS = {"fold": "解答收着，点标题展开", "show": "解答展开着", "hide": "不含解答"}


def build(d: Doc, o: dict, when: dt.datetime | None = None, use: str = "") -> dict:
    """排好、查过的整个 HTML（还没写到磁盘上）。"""
    o, when = options(o), when or dt.datetime.now()
    st = ops.load(d)
    parts, sheet = st["parts"], ops.sheet(st["parts"])
    if o["only"] and not sheet:
        raise NoteError("这个文件不是带标签的小抄，没法按标签导出")
    marks = [{"unit": c["pos"]["unit"], "s": c["pos"]["s"], "e": c["pos"]["e"]} for c in st["comments"]
             if c.get("mark") and c["pos"].get("unit") and "s" in c["pos"]] if o["marks"] else []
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
    if waiting:                                                # 导出只读 MD：还在排队的不在 MD 里，这里也不替用户放进去
        notes.append(f"有 {waiting} 条新加的内容还在排队、没有放进正文（用户打开网页时才放），所以不在导出的文件里")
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


def exports_dir() -> Path:
    return core.ensure_dir(core.data_dir() / "exports")


GEN = '<meta name="generator" content="MD 批注 '                 # 每个导出的文件开头都有这一行：凭它认「这是这个工具导出的」
PAIR = '<meta name="mdnote-pdf" content="'                       # 和它一起做出来的那份 PDF：内容的指纹、空格、文件名（只有用 -o 点了名的才记）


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


def _write(p: Path, data: bytes, mode: int) -> None:
    """换掉 p（用户点了名、又确认过可以换的那一个）。"""
    tmp = _stage(p.parent, data, mode)
    try:
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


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


def _place(d: Doc, out: str | None, when: dt.datetime) -> tuple[Path, str, str, bool, str]:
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
    ours, pdf = _ours(p)
    if not ours:
        raise NoteError(f"这个位置已经有一个文件，不是这个工具导出的，所以没有动它：{p}。换一个文件名，或者先把它挪开")
    return folder, stem, p.name, True, pdf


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
        if made:                                               # 点了名的：先放 PDF，再把它叫什么记进 HTML。下次导到同一个名字，只换记着的这一份
            want = folder / (Path(name).stem + ".pdf")
            if old_pdf:                                        # _place 看过了：这一份就是上次一起做的，内容没被换过
                q = folder / old_pdf
                _write(q, made, mode)
                both = True
            else:                                              # 那个名字上的 PDF 不是上次一起做的：不动它，另起一个名字
                q = _write_new(folder, want.stem, ".pdf", made, mode)
                notes += [f"同名的 PDF 已经有了，不是这个工具上一次一起导出的那一份，所以没有动它；这一次的 PDF 叫 {q.name}"] if q != want else []
            page = page.replace("\n<title>", f'\n{PAIR}{_print(made)} {esc(q.name)}">\n<title>', 1)
            if audit(page):                                    # 加了这一行，写之前再查一遍
                raise NoteError("导出的内容没有通过检查，所以没有写文件", 500)
        p, data = folder / name, page.encode("utf-8", "replace")
        if old:                                                # 原来那一份是这个工具导出的（_place 看过了）：换掉
            _write(p, data, mode)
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
