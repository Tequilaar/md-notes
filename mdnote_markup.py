"""导出内容的 HTML 与 SVG 清理和成品检查。图片、题目标记和容量由本次导出的上下文提供。"""
from __future__ import annotations

import base64
import html as htmllib
import re
import time
from html.parser import HTMLParser

from mdnote_core import NoteError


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


class MarkupCleaner(HTMLParser):
    """唯一的放行清单：进来的每个标签、每个属性都在这里决定留不留；留下的重新写一遍，文字和属性值重新转义。

    mode：html 是正文；svg 是放进正文的一张图（TikZ）；file 是正文引用的 SVG 图片文件（单独成一个文件，放进 <img>）。
    顺带做的几件事也在这里，因为它们都是「哪个标签变成什么」：标签按钮变成一小块字，TikZ 的占位换成画好的图，
    图片换成文件里的内容，按标签看时不留的表格行去掉，自己做的标记画上底色。

    正文来的每一截（一个标题、一段的内容）前后有记号（PIECE）。一截里多写的结束标签关不掉外面搭好的架子，
    没关上的标签到这一截结束就关上：和页面一样，页面上每一截是各自放进自己的格子里的。
    """

    def __init__(self, ctx, mode: str = "html", pre: str = ""):
        super().__init__(convert_charrefs=True)
        self.ctx, self.mode, self.pre = ctx, mode, pre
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
            body = MarkupCleaner(self.ctx, "svg", f"t{self.ctx.n}-").run(body)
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
