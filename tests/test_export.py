"""导出的测试：出来的文件自己就能看，不带脚本，不引用外面的东西；坏样本也一样；没有 node 时用系统自带的 jsc。
只用临时文件夹里自编的内容。"""
import base64, concurrent.futures, datetime as dt, hashlib, itertools, http.client, json, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, unittest, zlib
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mdnote_core as core, mdnote_export as ex, mdnote_ops as ops, mdnote_server as srv, mdnote_tikz as tikz
from mdnote_core import NoteError
from tests import oldreader

WHEN = dt.datetime(2026, 1, 2, 3, 4, 5)
HAS_NODE, HAS_JSC, HAS_TEX = bool(shutil.which("node")), any(os.access(j, os.X_OK) for j in ex.JSC), bool(tikz.tool("xelatex") and tikz.tool("pdftocairo"))
PLAIN = "# 普通的笔记\n\n开头。见 [第二节](#第二节) 和 [网站](https://example.org/a)。\n\n## 第一节\n\n字 $a+b$。\n\n### 解答\n\n不是小抄，这里不收。\n\n## 第二节\n\n- 一\n- 二\n"
SHELL = {"html", "head", "meta", "title", "style", "body", "nav", "article"}      # 外壳里才有的标签


def png(w=2, h=2):
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")


BAD_SVG = """<?xml version="1.0"?>
<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="40" height="20" viewBox="0 0 40 20" onload="alert(80)">
<script>alert(81)</script><script xlink:href="https://evil.example/s.js"/>
<style>@import url(https://evil.example/i.css); rect { fill: url(https://evil.example/f.png) }</style>
<defs><clipPath id="c"><rect width="40" height="20"/></clipPath><linearGradient id="g" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#f00"/><stop offset="1" stop-color="#00f"/></linearGradient></defs>
<rect id="r" width="40" height="20" fill="url(#g)" clip-path="url(#c)" onclick="alert(82)" style="stroke:#000;background:url(https://evil.example/b.png)"/>
<image href="https://evil.example/i.png" width="10" height="10"/><image xlink:href="data:text/html;base64,PHNjcmlwdD4=" width="5" height="5"/>
<use href="#r" x="1"/><use xlink:href="https://evil.example/x.svg#a"/>
<a href="javascript:alert(83)"><text x="2" y="12" font-family="serif" font-size="8">图里的字&x;</text></a>
<foreignObject width="40" height="20"><body xmlns="http://www.w3.org/1999/xhtml"><iframe src="https://evil.example/f"></iframe><script>alert(84)</script></body></foreignObject>
<animate attributeName="href" values="javascript:alert(85)"/><set attributeName="onload" to="alert(86)"/>
<rect width="5" height="5" fill="url(https://evil.example/g.svg#p)" filter="url(https://evil.example/f.svg#f)"/>
</svg>"""


class Probe(HTMLParser):
    """另外写的一个小解析器：把文件里的标签、属性、文字都列出来，测试自己查，不靠导出代码里的检查。"""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.tags, self.attrs, self.text, self.ids = [], [], [], set()
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for k, v in attrs:
            self.attrs.append((tag, k, v or ""))
            if k == "id":
                self.ids.add(v)

    handle_startendtag = handle_starttag

    def handle_data(self, data):
        self.text.append(data)

    def of(self, name):
        return [v for _, k, v in self.attrs if k == name]


class Tree(HTMLParser):
    """严格地数一遍：每个收尾的标签都得正好对上最近打开的那一个。where[字] 是这几个字外面一层一层的标签。"""

    def __init__(self, page, *watch):
        super().__init__(convert_charrefs=True)
        self.stack, self.bad, self.where, self.watch = [], [], {}, watch
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "br", "hr", "img"):
            a = dict(attrs)
            self.stack.append(tag + ("." + a["class"].split()[0] if a.get("class") else ""))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1].split(".")[0] == tag:
            self.stack.pop()
        else:
            self.bad.append((tag, self.stack[-3:]))

    def handle_data(self, data):
        for w in self.watch:
            if w in data:
                self.where[w] = list(self.stack)


def body(page):
    return page[page.index("</style>"):]


def marked(page):
    return re.findall(r'<mark class="hl">(.*?)</mark>', body(page))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.root = Path(os.path.realpath(cls.t.name))
        cls.env = mock.patch.dict(os.environ, {"MDNOTE_DATA": str(cls.root / "data"), "MDNOTE_OPEN_DRYRUN": "1", "MDNOTE_BY": ""})
        cls.env.start()
        cls.dir = cls.root / "课程 甲"
        cls.dir.mkdir()
        for n in ("sample.md", "sample5.md", "hostile.md"):
            shutil.copy(ROOT / "tests" / n, cls.dir / n)
        (cls.dir / "plain.md").write_text(PLAIN, encoding="utf-8")
        (cls.dir / "ok.png").write_bytes(png())
        (cls.dir / "fake.png").write_text("<script>alert('fake')</script> 假图里的字", encoding="utf-8")
        (cls.dir / "bad.svg").write_text(BAD_SVG, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def doc(self, name):
        return core.Doc(self.dir / name)

    def page(self, name, **o):
        return ex.build(self.doc(name), o, WHEN)["html"]


class Samples(Base):
    def test_one_file_that_stands_alone(self):
        for name, title in (("sample.md", "Test Cheat Sheet"), ("sample5.md", "Test Sheet"), ("plain.md", "普通的笔记")):
            with self.subTest(name):
                page = self.page(name)
                p = Probe(page)
                self.assertTrue(page.startswith("<!DOCTYPE html>\n<html lang=\"zh-Hans\">"))
                self.assertEqual((p.tags.count("style"), p.tags.count("script"), p.tags.count("link"), p.tags.count("button")), (1, 0, 0, 0))
                self.assertIn(("meta", "content", ex.CSP), p.attrs)
                self.assertIn("default-src 'none'", ex.CSP)
                self.assertIn(f"<title>{name[:-3]}</title>", page)
                self.assertIn(f'<p class="stamp"><b>{name}</b> · 2026-01-02 03:04 导出 · MD 批注 {core.VERSION} · ', page)
                self.assertIn("不含批注</p>", page)
                self.assertIn(f"<span>{title}</span></h1>", page)
                self.assertEqual(ex.audit(page), [])
                # 样式和字体都在文件里；页面才用的地址、位置一个都没带出来
                self.assertIn("url(data:font/woff2;base64,", page)
                self.assertNotRegex(page, r"url\((?!data:font/woff2;base64,|#t\d+-)")
                self.assertNotRegex(page, r"/img\?|/static/|/tikz/|127\.0\.0\.1|localhost")
                self.assertFalse([a for a in p.attrs if a[1].startswith("data-") or a[1].startswith("on")], "不该有 data- 和事件属性")
                self.assertTrue(set(p.of("src")) <= {s for s in p.of("src") if s.startswith("data:image/")})
                # 目录和文内链接都指得到
                hrefs = [h for h in p.of("href")]
                self.assertTrue(hrefs and all(h[1:] in p.ids for h in hrefs if h.startswith("#")), hrefs)
                self.assertIn('<nav class="toc"><p class="toch">目录</p><a class="t0" href="#sec-', page)
                self.assertIn('class="katex"', page)
                self.assertNotIn("\x00", page)
                t = Tree(page)
                self.assertEqual((t.bad, t.stack), ([], []), "标签要一个对一个")

    def test_styles_come_in_the_same_order_as_on_the_page(self):
        """页面先装公式的样式、再装自己的（自己的把公式的字号改小了一点）。导出的文件里也得是这个先后，公式才和页面上一样大。"""
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("katex/katex.min.css"), index.index("app.css"))
        page = self.page("sample.md")
        css = page[page.index("<style>"):page.index("</style>")]
        katex, app, own = css.index(".katex{"), css.index(".katex { font-size: 1.1em;"), css.index("body.x {")
        self.assertTrue(0 < katex < app < own, (katex, app, own))

    def test_sheet_parts(self):
        page = self.page("sample.md")
        self.assertIn('<h3><span>L-01 量词的否定</span></h3><span class="chip l-0">必抄</span>', page)      # 标签是一小块字，不是按钮
        self.assertIn('<td class="lc"><span class="chip l-0 weak">必抄</span></td>', page)                # 这一行没写，跟着条目
        self.assertIn('<td class="lc"><span class="chip l-2">可删</span></td>', page)
        self.assertIn('<div class="exs"><p class="exh">例题 2 道</p><div class="exb"><section class="pt lv4"', page)
        self.assertEqual(len(re.findall(r'<details class="pt lv5 fo" id="sec-\d+"><summary class="hd"><h5><span>解答</span></h5></summary>', page)), 2)
        self.assertNotIn("<details open", page)
        self.assertNotIn("format: cheatsheet", page, "文件开头的信息不放进去")
        self.assertNotIn("标签：", body(page), "「标签：」那一行画成了一小块字")
        deep = self.page("sample5.md")
        self.assertIn('<article id="doc"><div class="deep">', deep)
        self.assertRegex(deep, r'<a href="#sec-\d+"><span>D5</span></a>')                                 # [D5](#D5) 指到题型
        self.assertRegex(deep, r'<a class="t1" href="#sec-\d+"><b>D5</b><span><span>英文句子写成 FOL</span></span></a>')
        self.assertNotRegex(deep, r'<a class="t\d" href="#sec-\d+">(<b>[^<]*</b>)?<span><span>(知识点|量词的否定)', "目录只列模块和题型")
        self.assertIn("解答收着，点标题展开", deep)

    def test_control_characters_in_headings(self):
        """从 PDF 粘来的标题里会夹着看不见的控制字符，U+0001、U+0002 正好是排版时放的记号：架子、收着的解答、标记都要照旧。"""
        p = self.dir / "ctrl.md"
        text = "# S\n\n## L · 甲\n\n### L-01 一\n标签：必抄\n\n正文\n\n#### L-01e1 例\n\n问\n\n##### 解答 A\x02B\n\n藏着的话\n\n## 第\x01二\x02节\n\n要标的字\n"
        p.write_text(text, encoding="utf-8")
        d = core.Doc(p)
        part = next(x for x in ops.load(d)["parts"] if "要标的字" in x["raw"])
        at = part["raw"].index("要标")
        ops.comment(d, "user", part["key"], "", at, at + 2, mark=True)
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        t = Tree(page, "藏着的话")
        self.assertEqual((t.bad, t.stack), ([], []))
        self.assertTrue(any(x.startswith("details") for x in t.where["藏着的话"]), t.where)
        self.assertEqual(marked(page), ["要标"])
        q = Probe(page)
        self.assertLessEqual({h[1:] for h in q.of("href")}, q.ids, "目录里的每一条都点得到")
        self.assertNotIn('">', "".join(q.text))
        p.write_text(text.replace("\x01", "").replace("\x02", ""), encoding="utf-8")
        self.assertEqual(body(ex.build(d, {}, WHEN)["html"]).replace("ctrl", ""), body(re.sub(r"</?mark[^>]*>", "", page)).replace("带着我做的标记，不含批注", "不含批注").replace("ctrl", ""))

    def test_plain_document(self):
        page = self.page("plain.md")
        self.assertRegex(page, r'<a href="#sec-\d+"><span>第二节</span></a>')
        self.assertIn('<a href="https://example.org/a" rel="noopener noreferrer"><span>网站</span></a>', page)
        self.assertNotIn("<details", body(page), "不是小抄：叫「解答」的小节不收")
        self.assertNotIn("解答收着", body(page))
        self.assertNotIn("chip", body(page))
        with self.assertRaises(NoteError):
            self.page("plain.md", only="必抄")

    def test_fonts_only_the_ones_used(self):
        fam = lambda page: set(re.findall(r"@font-face\{[^}]*?font-family:(KaTeX_\w+)", page))
        self.assertEqual(fam(self.page("sample.md")), {"KaTeX_Main", "KaTeX_Math"})
        p = self.dir / "fonts.md"
        p.write_text("# 字体\n\n$\\mathfrak{g}\\quad\\mathbb{R}\\quad\\mathcal{L}\\quad\\sum_{i=1}^{n}\\Big(x\\Big)$\n", encoding="utf-8")
        got = fam(self.page("fonts.md"))
        self.assertTrue({"KaTeX_Main", "KaTeX_Math", "KaTeX_Fraktur", "KaTeX_AMS", "KaTeX_Caligraphic", "KaTeX_Size1", "KaTeX_Size2"} <= got, got)
        self.assertNotIn("KaTeX_Typewriter", got)
        p.write_text("# 没有公式\n\n只有字。\n", encoding="utf-8")
        page = self.page("fonts.md")
        self.assertEqual(fam(page), set())
        self.assertNotIn("mathnormal", page, "没有公式：公式的样式也不带")
        self.assertLess(len(page), 120_000)

    @unittest.skipUnless(HAS_TEX, "这台机器没有 XeLaTeX 或 pdftocairo")
    def test_tikz_is_inline_svg(self):
        page = self.page("sample.md")
        m = re.search(r'<figure class="tikz"><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="[\d.]+pt" height="[\d.]+pt" viewBox="[\d. ]+">(.*?)</svg></figure>', page, re.S)
        self.assertTrue(m, "图应该直接画在文件里")
        self.assertRegex(m[1], r'<use xlink:href="#t1-[\w-]+"')
        self.assertRegex(m[1], r'id="t1-[\w-]+"')
        self.assertNotIn("正在画图", page)
        self.assertNotIn("<img", m[0])

    def test_tikz_that_fails_shows_its_code(self):
        p = self.dir / "fig.md"
        p.write_text("# 图\n\n```tikz\n\\node {甲 <b>}; \\undefinedcommandfortest\n```\n", encoding="utf-8")
        with mock.patch.object(ex, "draw", return_value=("bad", "LaTeX 报错：Undefined control sequence")):
            r = ex.build(self.doc("fig.md"), {}, WHEN)
        self.assertIn('<figure class="tikz"><p class="def">这张图没有画出来（LaTeX 报错：Undefined control sequence），下面是它的代码。</p><pre>\\node {甲 &lt;b&gt;}; \\undefinedcommandfortest\n</pre></figure>', r["html"])
        self.assertEqual(r["notes"], ["有 1 张图没有画出来，文件里放的是它的代码"])
        with mock.patch.object(tikz, "svg", side_effect=OSError(30, "Read-only file system")):      # 沙盒里缓存写不了：也只是这张图没画出来
            self.assertIn("图存不下来：Read-only file system", ex.build(self.doc("fig.md"), {}, WHEN)["html"])

    @unittest.skipUnless(HAS_TEX and os.path.exists("/usr/bin/sandbox-exec"), "没有 XeLaTeX")
    def test_a_figure_cannot_read_temporary_files(self):
        """图里的 LaTeX 读不到用户的临时文件夹和系统日志；它自己的那个临时文件夹里的照样读得到，中文也照样画。"""
        read = lambda p: "\\newread\\f\\openin\\f=%s \\ifeof\\f\\errmessage{NOFILE}\\else\\errmessage{READABLE}\\fi" % p
        with tempfile.NamedTemporaryFile("w", suffix=".txt", dir=os.path.realpath(tempfile.gettempdir())) as f:
            f.write("mdnotesecret\n")
            f.flush()
            self.assertTrue(f.name.startswith(("/private/var/folders/", "/private/tmp/")), f.name)
            with self.assertRaises(NoteError) as e:
                tikz.svg(read(f.name))
        self.assertTrue(str(e.exception).startswith("LaTeX 报错：NOFILE"), e.exception)
        with self.assertRaises(NoteError) as e:
            tikz.svg(read("p.tex"))
        self.assertTrue(str(e.exception).startswith("LaTeX 报错：READABLE"), e.exception)
        self.assertTrue((core.data_dir() / "tikz" / tikz.svg("\\node {中文 \\textsf{黑体} $\\forall x$};")).exists())

    def test_images_are_inside_the_file(self):
        p = self.dir / "img.md"
        p.write_text("# 图片\n\n![甲](ok.png) ![乙](<sub dir/o k.png>) <img src=\"ok.png\"> ![丙](data:image/png;base64,iVBORw0KGgo=) ![没有](none.png)\n", encoding="utf-8")
        (self.dir / "sub dir").mkdir(exist_ok=True)
        (self.dir / "sub dir" / "o k.png").write_bytes(png(3, 1))
        r = ex.build(self.doc("img.md"), {}, WHEN)
        srcs = Probe(r["html"]).of("src")
        b64 = lambda b: "data:image/png;base64," + base64.b64encode(b).decode()
        self.assertEqual(srcs, [b64(png()), b64(png(3, 1)), b64(png()), "data:image/png;base64,iVBORw0KGgo="])
        self.assertIn('<span class="ext">图片没有放进来：none.png（找不到）</span>', r["html"])
        self.assertEqual(r["notes"], ["有 1 张图片没有放进来，文件里写着是哪一张"])

    def test_pictures_from_outside_the_folder_are_reported(self):
        """MD 可能是别人给的：它引用了这个文件夹以外的图片，照样放进去，但是要告诉用户是哪几张。"""
        far = self.root / "outside.png"
        far.write_bytes(png(4, 1))
        (self.dir / "link.png").unlink(missing_ok=True)
        (self.dir / "link.png").symlink_to(far)
        p = self.dir / "far.md"
        p.write_text(f"# 图片\n\n![里面的](ok.png) ![上一层的](../outside.png) ![写全了的]({far}) ![替身](link.png) ![又是上一层的](../outside.png)\n", encoding="utf-8")
        r = ex.build(self.doc("far.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 5)
        self.assertEqual(r["notes"], [f"有 3 张图片是从这个 MD 所在的文件夹以外拿的，也放进文件里了：../outside.png、{far}、link.png"])
        p.write_text("# 图片\n\n![没有的](../none.png)\n", encoding="utf-8")
        self.assertNotIn("文件夹以外", " ".join(ex.build(self.doc("far.md"), {}, WHEN)["notes"]), "找不到的不算拿了")
        for i in range(7):                                     # 多了只列前五个
            shutil.copy(far, self.root / f"o{i}.png")
        p.write_text("# 图片\n\n" + " ".join(f"![{i}](../o{i}.png)" for i in range(7)) + "\n", encoding="utf-8")
        self.assertEqual(ex.build(self.doc("far.md"), {}, WHEN)["notes"], ["有 7 张图片是从这个 MD 所在的文件夹以外拿的，也放进文件里了：../o0.png、../o1.png、../o2.png、../o3.png、../o4.png 等"])

    def test_a_picture_on_the_web_says_which_one(self):
        p = self.dir / "web.md"
        p.write_text("# 图\n\n![示意图](https://example.org/p.png) ![](https://example.org/q.png?a=1&b=2) ![长](https://example.org/" + "x" * 300 + ".png)\n", encoding="utf-8")
        r = ex.build(self.doc("web.md"), {}, WHEN)
        self.assertIn('<span class="ext">网上的图片，没有加载：示意图（https://example.org/p.png）</span>', r["html"])
        self.assertIn('<span class="ext">网上的图片，没有加载：https://example.org/q.png?a=1&amp;b=2</span>', r["html"])
        self.assertIn("x" * 150 + "…）</span>", r["html"], "太长的网址只写开头")
        self.assertEqual((Probe(r["html"]).of("src"), Probe(r["html"]).of("title")), ([], []), "网址只当字写出来，不留在任何属性里")
        self.assertEqual(r["notes"], ["有 3 张图片没有放进来，文件里写着是哪一张"])
        self.assertEqual(ex.audit(r["html"]), [])

    def test_svg_pictures_keep_arrowheads_and_say_when_something_is_cut(self):
        ns = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"'
        (self.dir / "arrow.svg").write_text(f'<svg {ns}><defs><marker id="m" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6z"/></marker></defs>'
                                            '<switch><line x1="2" y1="10" x2="30" y2="10" stroke="#000" marker-end="url(#m)" style="marker-start:url(#m)"/></switch></svg>', encoding="utf-8")
        (self.dir / "blur.svg").write_text(f'<svg {ns}><defs><filter id="f"><feGaussianBlur stdDeviation="2"/></filter></defs><rect width="40" height="20" filter="url(#f)"/></svg>', encoding="utf-8")
        (self.dir / "moving.svg").write_text(f'<svg {ns}><rect width="4" height="4"><animate attributeName="x" to="30" dur="1s"/></rect></svg>', encoding="utf-8")
        (self.dir / "outer.svg").write_text(f'<svg {ns}><image href="https://example.org/a.png" width="9" height="9"/><rect width="4" height="4"/></svg>', encoding="utf-8")
        p = self.dir / "svg.md"
        p.write_text("# 图\n\n![箭头](arrow.svg) ![模糊](blur.svg) ![会动](moving.svg) ![外面的](outer.svg)\n", encoding="utf-8")
        r = ex.build(self.doc("svg.md"), {}, WHEN)
        svgs = [base64.b64decode(x.split(",")[1]).decode("utf-8") for x in Probe(r["html"]).of("src")]
        self.assertEqual(len(svgs), 4)
        for keep in ('<marker id="m" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">', 'marker-end="url(#m)"', 'style="marker-start:url(#m)"', "<line "):
            self.assertIn(keep, svgs[0])                       # 箭头留着；<switch> 里的东西也留着
        self.assertNotRegex("".join(svgs), r"filter|animate|example\.org|switch")
        self.assertEqual(r["notes"], ["有 3 张 SVG 图片里有不放行的东西（滤镜、动画、内嵌的网页、指到外面的图一类），去掉了，看起来可能和原图不一样：blur.svg、moving.svg、outer.svg"])
        self.assertEqual(ex.audit(r["html"]), [])

    def test_a_picture_over_the_limit_is_left_out(self):
        big = self.dir / "big.png"
        with open(big, "wb") as f:                             # 开头是真的 PNG，后面是空的：占的名义大小过了线，不真的占磁盘
            f.write(png())
            f.truncate(ex.IMG_MAX + 1)
        p = self.dir / "big.md"
        p.write_text("# 图\n\n![大图](big.png) ![小图](ok.png)\n", encoding="utf-8")
        try:
            r = ex.build(self.doc("big.md"), {}, WHEN)
        finally:
            big.unlink()
        self.assertIn('<span class="ext">图片没有放进来：big.png（超过 25 MB）</span>', r["html"])
        self.assertEqual(len(Probe(r["html"]).of("src")), 1)
        self.assertLess(len(r["html"]), 300_000)

    def test_a_picture_name_the_system_refuses(self):
        """名字里有 %00：只是这一张没放进来，别的照常导出。"""
        (self.dir / "nul.md").write_text('# 图\n\n![甲](a%00b.png) <img src="c%00.png"> ![小图](ok.png)\n', encoding="utf-8")
        r = ex.build(self.doc("nul.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 1)
        self.assertIn('<span class="ext">图片没有放进来：ab.png（名字里有不能用的字）</span>', r["html"])
        self.assertEqual(r["notes"], ["有 2 张图片没有放进来，文件里写着是哪一张"])

    def test_a_picture_in_a_heading(self):
        """标题里的图片目录里也有；没放进来的只报一次。"""
        (self.dir / "head.md").write_text("# 图\n\n## 一 ![小图](ok.png)\n\n字\n\n## 二 ![没有](nope.png)\n\n字\n", encoding="utf-8")
        r = ex.build(self.doc("head.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 2)
        self.assertEqual(r["notes"], ["有 1 张图片没有放进来，文件里写着是哪一张"])

    def test_total_size_has_a_limit(self):
        """同一张图片写很多次，每次都占地方：加起来太大就整个停下，不写文件。"""
        (self.dir / "many.md").write_text("# 图\n\n" + "![小图](ok.png)\n" * 50, encoding="utf-8")
        one = len(ex.image(self.dir, "ok.png")[0])
        out = self.root / "many.html"
        with mock.patch.object(ex, "TOTAL_MAX", one * 50 - 1):
            with self.assertRaises(NoteError) as e:
                ex.export(self.doc("many.md"), {}, str(out), when=WHEN)
        self.assertIn("所以没有导出", str(e.exception))
        self.assertFalse(out.exists())
        with mock.patch.object(ex, "TOTAL_MAX", one * 50):
            self.assertEqual(len(Probe(self.page("many.md")).of("src")), 50)
        (self.dir / "figs.md").write_text("# 图\n\n" + "```tikz\n\\node {a};\n```\n\n" * 3, encoding="utf-8")
        with mock.patch.object(ex, "draw", return_value=("svg", '<svg><path d="M0 0L1 1"/></svg>')), mock.patch.object(ex, "TOTAL_MAX", 300):
            with self.assertRaises(NoteError):                 # LaTeX 画的图也算
                self.page("figs.md")

    @unittest.skipUnless(os.access("/usr/bin/sips", os.X_OK), "这台机器没有 sips")
    def test_heic_becomes_jpeg(self):
        """手机拍的照片是 HEIC，别的浏览器不认：放进文件之前转成 JPEG。"""
        src, heic = self.root / "photo.png", self.dir / "photo.heic"
        src.write_bytes(png(64, 64))
        r = subprocess.run(["/usr/bin/sips", "-s", "format", "heic", str(src), "--out", str(heic)], capture_output=True, timeout=60)
        if r.returncode or not heic.exists() or ops.sniff(heic.read_bytes()) != ".heic":
            self.skipTest("这台机器的 sips 做不出 HEIC")
        p = self.dir / "heic.md"
        p.write_text("# 图\n\n![照片](photo.heic)\n", encoding="utf-8")
        r = ex.build(self.doc("heic.md"), {}, WHEN)
        srcs = Probe(r["html"]).of("src")
        self.assertEqual((len(srcs), r["notes"]), (1, []))
        self.assertTrue(srcs[0].startswith("data:image/jpeg;base64,/9j/"), srcs[0][:60])

    def test_export_says_when_the_file_was_changed_outside(self):
        """小抄在工具外面被改了、用户还没在页面上决定：页面显示的还是认可的那一版，导出的也是。这一点要说出来，不能让人以为导出的就是 MD 里现在写的。"""
        md = self.dir / "outside.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        core.remember(d)
        self.assertEqual(ex.build(d, {}, WHEN)["notes"], [])
        text = md.read_text(encoding="utf-8")
        self.assertIn("L-02 把 ¬ 往里推", text)
        md.write_text(text.replace("L-02 把 ¬ 往里推", "L-02 在外面改过的标题"), encoding="utf-8")
        changed = md.read_bytes()
        r = ex.build(core.Doc(md), {}, WHEN)
        self.assertEqual(r["notes"], ["有 1 处在工具外被直接改过、还没有在页面上决定留不留。导出的和页面上显示的一样，是你认可的那一版，不是 MD 里现在写的"])
        self.assertIn("L-02 把 ¬ 往里推", r["html"])
        self.assertNotIn("在外面改过的标题", r["html"])
        self.assertEqual(md.read_bytes(), changed, "导出不替用户决定，也不动 MD")
        self.assertEqual(len(ops.load(core.Doc(md))["pending"]), 1, "还等着用户决定")

    def test_export_with_an_addition_still_waiting(self):
        """AI 新加的条目在用户打开网页之前只是排着队。导出只读：不替用户放进正文，MD 和批注记录一个字节都不变，只说一声。"""
        md = self.dir / "queued.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        core.remember(d)
        ops.add(d, "codex", "item", "L", "排队的新条目", "还没放进正文的内容。")
        log, text = d.log.read_bytes(), md.read_bytes()
        r = ex.export(d, {"marks": True}, when=WHEN)
        self.assertEqual((d.log.read_bytes(), md.read_bytes()), (log, text))
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.startswith("queued.")), sorted(["queued.md", d.log.name]))
        self.assertNotIn("排队的新条目", Path(r["path"]).read_text(encoding="utf-8"))
        self.assertEqual(r["notes"], ["有 1 条新加的内容还在排队、没有放进正文（用户打开网页时才放），所以不在导出的文件里"])
        self.assertEqual([a["state"] for a in ops.load(d)["adds"]], ["open"], "还排着，没有被导出动过")


class Engines(Base):
    @unittest.skipUnless(HAS_NODE and HAS_JSC, "要同时有 node 和系统自带的 jsc")
    def test_node_and_jsc_give_the_same_file(self):
        self.assertEqual(ex.engine()[0], "node")
        for name, o in (("sample.md", {}), ("sample5.md", {"only": "必抄"}), ("hostile.md", {"solutions": "show"}), ("plain.md", {})):
            with self.subTest(name), mock.patch.object(ex, "draw", return_value=("bad", "测试里不画")):
                a, b = ex.build(self.doc(name), o, WHEN, "node"), ex.build(self.doc(name), o, WHEN, "jsc")
                self.assertEqual((a["engine"], b["engine"]), ("node", "jsc"))
                self.assertEqual(a["html"], b["html"])

    @unittest.skipUnless(HAS_JSC, "这台机器没有系统自带的 jsc")
    def test_without_node_on_the_path_it_uses_jsc(self):
        """原装的 Mac 没有 node：把 node 从 PATH 里拿掉，照样导得出来。"""
        env = {**os.environ, "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
        self.assertIsNone(shutil.which("node", path=env["PATH"]))
        out = self.root / "jsc.html"
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "sample.md"), "-o", str(out), "--json"], env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["engine"], "jsc")
        page = out.read_text(encoding="utf-8")
        self.assertEqual(ex.audit(page), [])
        self.assertIn('class="katex"', page)
        self.assertIn("<span>L-02 把 ¬ 往里推</span>", page)
        if HAS_NODE:                                           # 和有 node 时出来的一样（只差导出的时刻）
            when = dt.datetime.strptime(re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d) 导出", page)[1], "%Y-%m-%d %H:%M")
            self.assertEqual(page, ex.build(self.doc("sample.md"), {}, when, "node")["html"])

    @unittest.skipUnless(HAS_JSC, "这台机器没有系统自带的 jsc")
    def test_a_node_that_does_not_work_falls_back_to_jsc(self):
        """PATH 里有 node，但是它坏了、太旧、或者根本不是 node：不该因此导不出来，改用系统自带的 jsc，出来的文件一样。"""
        want = ex.build(self.doc("plain.md"), {}, WHEN, "jsc")["html"]
        for i, script in enumerate(("#!/bin/sh\necho 'node: bad option' >&2\nexit 9\n", "#!/bin/sh\necho 这不是排版的结果\n", "\x7fELF 不是能运行的程序")):
            folder = self.root / f"坏 node {i}"
            folder.mkdir()
            (folder / "node").write_bytes(script.encode("utf-8"))
            (folder / "node").chmod(0o755)
            with self.subTest(script[:20]), mock.patch.dict(os.environ, {"PATH": f"{folder}:/usr/bin:/bin"}):
                self.assertEqual(ex.engine(), ("node", str(folder / "node")))
                r = ex.build(self.doc("plain.md"), {}, WHEN)
                self.assertEqual((r["engine"], r["html"]), ("jsc", want))
                with self.assertRaises(NoteError):                 # 点名要 node 的（测试用）不换
                    ex.build(self.doc("plain.md"), {}, WHEN, "node")
                with mock.patch.object(ex, "JSC", ("/nonexistent/jsc",)), self.assertRaises(NoteError) as e:      # 没有 jsc 可换：说的是 node 的毛病
                    ex.build(self.doc("plain.md"), {}, WHEN)
                self.assertRegex(str(e.exception), "排版的程序(出错了|起不来)")

    def test_a_real_error_is_not_retried(self):
        """排版的程序跑起来了、说了哪里不对：那是这份文件的事，换一个程序也一样，不重来。"""
        calls = []

        def run(kind, exe, job):
            calls.append(kind)
            raise NoteError("排版出错：测试", 500)
        with mock.patch.object(ex, "_run", side_effect=run), self.assertRaises(NoteError):
            ex.build(self.doc("plain.md"), {}, WHEN)
        self.assertEqual(len(calls), 1)

    def test_no_engine_says_so(self):
        with mock.patch.object(ex.shutil, "which", return_value=None), mock.patch.object(ex, "JSC", ("/nonexistent/jsc",)):
            with self.assertRaises(NoteError) as e:
                ex.engine()
        self.assertIn("jsc", str(e.exception))


class Filter(Base):
    """--only：和页面上按标签看是同一条规则（规则本身在 render.js，tests/render.test.js 里测；页面和导出对不对得上，e2e 第 13 组测）。"""

    def heads(self, page):
        return re.findall(r"<h[1-6]><span>([^<]*)</span>", body(page))

    def test_flat_sheet(self):
        must = self.page("sample.md", only="必抄")
        self.assertEqual(self.heads(must), ["Test Cheat Sheet", "L · Logic", "L-01 量词的否定", "P · Probability", "P-01 贝叶斯"])
        self.assertIn("<span>否定 ∀</span>", must)                 # 这一行没写标签，跟着条目的「必抄」
        self.assertIn("<span>否定 ∃</span>", must)
        self.assertNotIn("否定蕴含", must)                          # 这一行写了「可删」
        self.assertNotIn("例题", body(must))
        self.assertIn("只有标签是「必抄」的条目：2 条（全文 4 条）", must)
        drop = self.page("sample.md", only="可删")
        self.assertEqual(self.heads(drop), ["Test Cheat Sheet", "L · Logic", "L-01 量词的否定", "L-03 画图的例子"])
        self.assertIn("否定蕴含", drop)
        self.assertNotIn("否定 ∀", drop)
        maybe = self.page("sample.md", only="待定")
        self.assertEqual(self.heads(maybe), ["Test Cheat Sheet", "L · Logic", "L-02 把 ¬ 往里推", "L-02e1 不是所有学生都交了作业", "解答", "L-02e2 没有一个机器人完成了全部任务", "解答"])
        self.assertNotRegex(must + drop + maybe, r'<a class="t\d" href="#sec-\d+">(?:(?!</a>).)*Probability(?:(?!</a>).)*</a>.*只有标签是「(可删|待定)」')
        for page in (must, drop, maybe):
            p = Probe(page)
            self.assertTrue(all(h[1:] in p.ids for h in p.of("href") if h.startswith("#")))

    def test_deep_sheet(self):
        must = self.page("sample5.md", only="必抄")
        self.assertEqual(self.heads(must), ["Test Sheet", "D · 逻辑", "D5 · 英文句子写成 FOL", "知识点", "D5-01 量词的否定"])
        self.assertIn("否定 ∀", must)
        self.assertNotIn("否定 ∃", must)
        self.assertRegex(must, r'开头的说明。先看 </span><a href="#sec-\d+"><span>D5</span></a>')
        maybe = self.heads(self.page("sample5.md", only="待定"))
        self.assertIn("A1-01 五种类型", maybe)
        self.assertNotIn("题目", maybe)                              # 题型下面的题目，按标签看时不显示
        self.assertNotIn("D4 · 小论域展开", maybe)                   # 这个题型下面只有题目
        r = ex.build(self.doc("sample5.md"), {"only": "可删"}, WHEN)
        self.assertEqual(r["items"], [1, 5])
        gone = self.dir / "none.md"
        gone.write_text("---\nformat: cheatsheet\n---\n\n# T\n\n## L · 甲\n\n### L-01 一条\n标签：待定\n\n字。\n", encoding="utf-8")
        r = ex.build(self.doc("none.md"), {"only": "必抄"}, WHEN)
        self.assertEqual((r["items"], r["notes"]), ([0, 1], ["没有标签是「必抄」的条目，导出的文件里只有标题"]))
        self.assertNotIn("L-01", body(r["html"]))
        self.assertIn('<a>', self.page("sample5.md", only="待定").replace('<a href', '<a_href'), "指到被筛掉的那一段的链接：只留下字")


class Options(Base):
    def test_solutions_and_examples(self):
        show, hide, none = self.page("sample.md", solutions="show"), self.page("sample.md", solutions="hide"), self.page("sample.md", examples=False)
        self.assertNotIn("<details", body(show))
        self.assertEqual(len(re.findall(r'<section class="pt lv5" id="sec-\d+"><div class="hd"><h5><span>解答</span></h5></div>', show)), 2)
        self.assertIn("解答展开着", show)
        self.assertNotIn("<span>解答</span>", hide)
        self.assertIn("L-02e1", hide)
        self.assertIn("不含解答", hide)
        self.assertNotIn("L-02e1", none)
        self.assertNotIn("例题", body(none).replace("不含例题", ""))
        self.assertIn(" · 不含例题 · ", none)
        deep = self.page("sample5.md", examples=False)
        self.assertNotIn("D5-e1", deep)
        self.assertNotIn("<span>题目</span>", deep, "下面的题目都不要了，「题目」这个标题也不留")
        self.assertIn("D5-02 写成 FOL", deep)

    def test_columns(self):
        one, two = self.page("sample.md"), self.page("sample.md", columns=2)
        self.assertIn('<body class="x">', one)
        self.assertIn('<body class="x c2">', two)
        self.assertIn(" · 打印时分 2 栏 · ", two)
        self.assertNotIn("打印时分", body(one))
        self.assertRegex(two, r"@media print \{[^@]*\.x\.c2 #doc > div \{ column-count: 2;")
        self.assertEqual(self.page("sample.md", columns="3").count('<body class="x c3">'), 1)
        self.assertEqual(self.page("sample.md", columns=4).count('<body class="x c4">'), 1)

    def test_wide_blocks_span_the_columns(self):
        """分栏打印：一栏里放不下的表格和单独成行的公式，标上 wide（样式让它横跨所有的栏）；放得下的不标。一栏多宽、样式里分几栏，是同一处的数字算出来的。"""
        shutil.copy(ROOT / "tests" / "wide.md", self.dir / "wide.md")
        count = lambda page: (len(re.findall(r'<div class="mb wide">', page)), len(re.findall(r'<div class="mb">', page)), len(re.findall(r'<div class="tw wide">', page)), len(re.findall(r'<div class="tw">', page)))
        got = {n: count(self.page("wide.md", columns=n, solutions="show")) for n in (1, 2, 3, 4)}
        self.assertEqual(got[1], (0, 5, 0, 3), "不分栏：一个都不标")
        self.assertEqual(got[2], (2, 3, 2, 1), "两栏：一整块的长公式两处、八列的表格两张")
        self.assertEqual(got[3], (3, 2, 2, 1), "三栏：多一条两栏放得下、三栏放不下的公式")
        self.assertEqual(got[4], (3, 2, 2, 1))
        page = self.page("wide.md", columns=3, solutions="show")
        self.assertRegex(page, r'<div class="mb wide"><div class="tex disp"><span class="katex-display">')      # 标在外面那一层上，里面照旧
        self.assertNotRegex(page, r'<div class="mb wide">(?:(?!</div></div>).)*a\^2', "短公式不标")
        self.assertIn(".x:is(.c2,.c3,.c4) .wide { column-span: all; }", page)
        self.assertIn(".katex-display > .katex { white-space: normal; }", page, "折得开的长公式：在等号、加号后面折行")
        css = ex.print_css()
        self.assertTrue(css.startswith("@page { margin: 14mm 13mm; }\n@media print {"), css[:60])
        for n, (gap, zoom) in ex.COLS.items():
            self.assertIn(f".x.c{n} #doc > div {{ column-count: {n}; column-gap: {gap}mm; zoom: {zoom}; }}", css)
            self.assertAlmostEqual(ex.column_px(n) * zoom * n + gap * (n - 1) * 96 / 25.4, (210 - 26) * 96 / 25.4, places=6)      # n 栏加栏距，正好是 A4 去掉页边
        self.assertEqual(sorted(ex.COLS), [2, 3, 4])
        self.assertIn("\n@page { margin: 14mm 13mm; }\n", (ROOT / "static" / "app.css").read_text(encoding="utf-8"), "页面自己打印时的页边和这里是同一个数")
        nest = "$$\\left[\\,x_1+x_2+x_3+x_4+x_5+x_6+x_7+x_8+x_9+x_{10}\\,\\right]$$"      # 同一条公式：在最外面两栏放得下，缩进三层以后放不下
        (self.dir / "nest.md").write_text(f"# 嵌套\n\n- 一\n\n  - 二\n\n    - 三\n\n      {nest}\n\n外面：\n\n{nest}\n", encoding="utf-8")
        self.assertEqual(re.findall(r'<div class="(mb(?: wide)?)">', self.page("nest.md", columns=2)), ["mb wide", "mb"])
        self.assertNotRegex((ROOT / "static" / "export.css").read_text(encoding="utf-8"), r"column-count\s*:|@page\s*\{", "这些数字只写在 mdnote_export.py 里")

    @unittest.skipUnless(HAS_NODE and HAS_JSC, "要同时有 node 和系统自带的 jsc")
    def test_wide_blocks_are_the_same_with_node_and_jsc(self):
        shutil.copy(ROOT / "tests" / "wide.md", self.dir / "wide.md")
        for n in (2, 4):
            a, b = ex.build(self.doc("wide.md"), {"columns": n}, WHEN, "node"), ex.build(self.doc("wide.md"), {"columns": n}, WHEN, "jsc")
            self.assertEqual(a["html"], b["html"])

    def test_bad_options(self):
        for o in ({"only": "重要"}, {"solutions": "open"}, {"columns": -1}, {"columns": 5}, {"columns": "两"}, {"columns": 0}, {"columns": "0"}, {"columns": 2.5}, {"columns": "2.5"}, {"columns": [2]}):
            with self.subTest(o), self.assertRaises(NoteError):
                ex.options(o)
        self.assertEqual(ex.options({}), {"only": "", "solutions": "fold", "examples": True, "columns": 1, "marks": False})
        self.assertEqual(ex.options({"only": None, "examples": None, "columns": None, "marks": 1})["examples"], True)
        self.assertEqual([ex.options({"columns": c})["columns"] for c in ("", "4", 4.0, 1, "2")], [1, 4, 4, 1, 2])


class Marks(Base):
    def test_marks_land_on_the_right_characters(self):
        p = self.dir / "marks.md"
        shutil.copy(ROOT / "tests" / "sample.md", p)
        d = core.Doc(p)
        raw = next(x for x in ops.load(d)["parts"] if x["key"] == "L-02")["raw"]

        def mark(unit, a, z=None, r=raw):
            s = r.index(a)
            ops.comment(d, "user", unit, "", s, r.index(z, s) + len(z) if z else s + len(a), mark=True)
        mark("L-02", "每个量词都要变")
        mark("L-02", "是不是", "，不能")                             # 跨过一段粗体
        mark("L-02", "\\forall")                                    # 公式里的一个符号
        mark("L-02", "$x_1^2$")                                     # 整条公式
        mark("L-02", "A\\land\\neg B")                              # 单独成行的公式的后半截
        mark("L-02", "L-02 把")                                     # 标题里的字
        plain = ex.build(d, {}, WHEN)["html"]
        self.assertEqual((marked(plain), body(plain).count("hl")), ([], 0))
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        got = marked(page)
        self.assertEqual(got[0], "L-02 把")
        self.assertEqual("".join(got[1:5]), "每个量词都要变是不是贴着谓词，不能")
        self.assertEqual("".join(got[5:]), "A∧¬B∀")
        self.assertEqual(page.count('<span class="tex hl">'), 1)
        self.assertRegex(page, r'<span class="tex hl"><span class="katex">(?:(?!class="tex).)*mathnormal">x</span>')
        self.assertIn("带着我做的标记，不含批注</p>", page)
        self.assertEqual(ex.audit(page), [])
        self.assertNotIn("L-02 把", "".join(marked(ex.build(d, {"marks": True, "only": "必抄"}, WHEN)["html"])), "筛掉的条目里的标记不画")

    def test_positions_after_an_emoji(self):
        """批注记的是第几个字，浏览器数的是 UTF-16：表情后面的位置要换算。"""
        p = self.dir / "emoji.md"
        p.write_text("# 表情\n\n😀😀 前面 中间 后面 $a+b$ 和图 ![甲](ok.png) 完\n", encoding="utf-8")
        d = core.Doc(p)
        raw = ops.load(d)["parts"][0]["raw"]
        for q in ("中间", "b", "![甲](ok.png)", "😀 前"):
            ops.comment(d, "user", "表情", "", raw.index(q), raw.index(q) + len(q), mark=True)
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        self.assertEqual(marked(page), ["😀 前", "中间", "b"])
        self.assertRegex(page, r'<img src="data:image/png;base64,[^"]+" alt="甲" class="hl">')


class Hostile(Base):
    """MD 是别人给的、不能信的：导出的文件里不能有能运行的东西，也不能去外面取东西。"""

    def check(self, page):
        p = Probe(page)
        self.assertEqual(ex.audit(page), [])
        self.assertLessEqual(set(p.tags), set(ex.HTML_OK) | set(ex.SVG_OK) | SHELL, "只该有清单上的标签")
        self.assertNotIn("<script", page.lower())
        for tag, k, v in p.attrs:
            self.assertFalse(k.startswith("on"), (tag, k))
            if tag == "meta" or k == "d":
                continue
            self.assertNotRegex(v, r"(?i)evil\.example|javascript:|vbscript:|expression|@import|position:\s*fixed|data:text", (tag, k, v[:80]))
            if k == "style":
                self.assertNotIn("url(", v.replace("url(#", ""))
        for h in p.of("href") + p.of("xlink:href"):
            self.assertRegex(h, r"^(#[\w-]+|" + re.escape("https://example.org/") + r"[^\s\"<>]*|" + re.escape("mailto:a@example.org") + ")$")
        for s in p.of("src"):
            self.assertRegex(s, r"^data:image/(png|svg\+xml);base64,[A-Za-z0-9+/=]+$")
        css = page[page.index("<style>"):page.index("</style>")]
        self.assertNotRegex(css, r"url\((?!data:font/woff2;base64,)|@import|evil")
        return p

    def test_hostile_sample(self):
        r = ex.build(self.doc("hostile.md"), {"solutions": "show"}, WHEN)
        page, p = r["html"], self.check(r["html"])
        text = "".join(p.text)
        for s in ("window.pwned = 1", "<script>alert('h1')</script>", '<iframe src="https://evil.example/frame">', "[脚本](javascript:alert(20))", "<script>alert(71)</script> 代码块里的要原样显示成字", "盖住整页的一层", "自己写的折叠"):
            self.assertIn(s, text, "写了的字要看得见，只是不能起作用")
        self.assertEqual(p.tags.count("img"), 3)                    # ok.png 两次、bad.svg 一次；别的都没有放进来
        self.assertNotIn("假图里的字", page)
        self.assertNotRegex(text, r"root:|localhost\b")             # /etc/passwd、/etc/hosts 的内容没有进来
        for why in ("图片没有放进来：/etc/passwd（不是支持的图片格式）", "图片没有放进来：fake.png（内容不是能认出来的图片）", "图片没有放进来：/dev/zero（不是支持的图片格式）", "图片没有放进来：none.png（找不到）", "网上的图片，没有加载"):
            self.assertIn(why, text)
        self.assertIn('<span style="color:red"><span>带颜色的字</span></span>', page)      # 颜色留着，别的样式不留
        self.assertIn('<div class="html"><div>盖住整页的一层</div>', page)
        self.assertIn('<a href="https://example.org/a?b=1&amp;c=2" rel="noopener noreferrer">', page)
        self.assertIn("<a><span>指不到的</span></a>", page)
        self.assertIn('<details open><summary><span>自己写的折叠</span></summary>', page)
        self.assertTrue(r["notes"])
        # 正文引用的 SVG 图片：过了清单才放进来
        svg = base64.b64decode(next(s for s in p.of("src") if "svg" in s).split(",")[1]).decode("utf-8")
        q = Probe(svg)
        self.assertLessEqual(set(q.tags), {"svg", "defs", "clippath", "lineargradient", "stop", "rect", "image", "use", "text"})
        self.assertFalse([a for a in q.attrs if a[1].startswith("on") or re.search(r"evil|javascript|data:text", a[2])], svg)
        self.assertNotRegex(svg, r"alert|<style|<script|foreignObject|<a\b|animate")
        for keep in ('viewBox="0 0 40 20"', "<clipPath id=\"c\">", '<linearGradient id="g" gradientUnits="userSpaceOnUse">', 'fill="url(#g)" clip-path="url(#c)" style="stroke:#000"', '<use href="#r" x="1">', "图里的字"):
            self.assertIn(keep, svg)
        import xml.dom.minidom
        xml.dom.minidom.parseString(svg)                            # 单独成一个文件的 SVG 得是合法的 XML，浏览器才画

    def test_tags_that_do_not_match_stay_inside_their_own_item(self):
        """正文里多出来的收尾标签、没有关的标签：只管得到它自己那一条里面，关不掉外面的框，也吞不掉后面的条目。"""
        page = self.page("hostile.md", solutions="show")
        t = Tree(page, "之后的字", "折叠里面的字", "没有关的一层", "这一条不该掉进")
        self.assertEqual((t.bad, t.stack), ([], []), "整个文件的标签一个对一个")
        item = ["html", "body.x", "div.wrap", "article", "div", "section.pt", "div.in", "div.kids", "section.pt", "div.in", "div.kids", "section.pt", "div.in", "div.bd"]
        self.assertEqual(t.where["之后的字"], item + ["p", "span"])                       # 多出来的 </div></details> 没有关掉任何东西
        self.assertEqual(t.where["折叠里面的字"], item + ["div.html", "details"])
        self.assertEqual(t.where["没有关的一层"], item + ["div.html", "div", "b"])
        self.assertEqual(t.where["这一条不该掉进"], item + ["p", "span"])                 # 后面的条目在它自己的位置上，不在前面没关的那一层里
        self.assertIn("<span>多出来的收尾 </span>&lt;/section&gt;&lt;/article&gt;<span> 之后的字。</span>", page, "不认识的收尾标签显示成字")
        self.assertEqual(page.count("</article>"), 1)
        c = lambda x: ex.Clean().run(x)
        for src, out in (
                ("<section>\x01一</div></section><p>二\x02</section>", "<section>一<p>二</p></section>"),      # 一截里的收尾关不到这一截外面
                ("<section>\x01<details><div><b>没关\x02<p>后</p></section>", "<section><details><div><b>没关</b></div></details><p>后</p></section>"),      # 没关的：这一截完了就替它关上
                ("\x01<div>\x02\x01</div>甲\x02", "<div></div>甲"),                                               # 前一截开的，后一截关不了
                ("\x01<script>没关的脚本\x02<i>丁</i>\x01<style>没关的样式\x02戊", "<i>丁</i>戊"),
                ("\x01&lt;b&gt; 字 &amp\x02;x", "&lt;b&gt; 字 &amp;;x"),
        ):
            with self.subTest(src):
                self.assertEqual(c(src), out)
        # 一截停在半个标签、半个注释上：后面的不受影响。那半个东西，新的 Python 丢掉，3.9 当成字写出来（转义过的），两样都行
        self.assertRegex(c("\x01<p>a<b\x02<i>乙</i>"), r"^<p>a(&lt;b)?</p><i>乙</i>$")
        self.assertRegex(c("\x01<!-- 没写完的注释\x02<i>丙</i>"), r"^(&lt;!-- 没写完的注释)?<i>丙</i>$")
        self.assertEqual(ex.Clean(mode="svg").run("<svg><g>\x01</g></svg>"), '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><g></g></svg>', "图里没有这种记号，有也当没有")

    def test_hostile_svg_from_tikz(self):
        """就算画图那一步出来的是一张坏 SVG，画进文件之前也过清单；每张图的名字加上自己的前缀，互不串。"""
        p = self.dir / "two.md"
        p.write_text("# 两张图\n\n```tikz\n\\node {a};\n```\n\n```tikz\n\\node {b};\n```\n", encoding="utf-8")
        with mock.patch.object(ex, "draw", return_value=("svg", BAD_SVG)):
            page = ex.build(self.doc("two.md"), {}, WHEN)["html"]
        self.check(page)
        figs = re.findall(r'<figure class="tikz">(<svg .*?</svg>)</figure>', page, re.S)
        self.assertEqual(len(figs), 2)
        for i, f in enumerate(figs, 1):
            self.assertIn(f'<rect id="t{i}-r" width="40" height="20" fill="url(#t{i}-g)" clip-path="url(#t{i}-c)" style="stroke:#000"></rect>', f)
            self.assertIn(f'<use href="#t{i}-r" x="1"></use>', f)
            self.assertNotRegex(f, r"alert|<style|foreignObject|evil")
        with mock.patch.object(ex, "draw", return_value=("svg", "<p>不是图</p><script>alert(1)</script>")):
            page = ex.build(self.doc("two.md"), {}, WHEN)["html"]
        self.assertIn("这张图没有画出来（画出来的内容认不出来）", page)
        self.check(page)

    def test_filtered_rows_are_gone(self):
        page = self.page("hostile.md", only="必抄")
        self.check(page)
        self.assertIn("留下的一行", page)
        self.assertNotIn("不留的一行", page)
        self.assertNotIn("L-02 图片", page)

    def test_clean_piece_by_piece(self):
        c = lambda s, **k: ex.Clean(**k).run(s)
        for src, out in (
                ('<a href="JaVaScRiPt:alert(1)">x</a>', "<a>x</a>"),
                ('<a href="https://example.org/a b">x</a>', "<a>x</a>"),
                ('<a href="//example.org/x">x</a><a href="http:example.org">y</a>', "<a>x</a><a>y</a>"),
                ('<a href="#sec-3" onclick="x()" target="_blank">x</a>', '<a href="#sec-3">x</a>'),
                ('<a href="#top">x</a>', "<a>x</a>"),
                ('<img src="data:image/png;base64,AAAA" onerror="x()" alt="a&quot;b">', '<img src="data:image/png;base64,AAAA" alt="a&quot;b">'),
                ('<img src="data:text/html;base64,AAAA">', '<span class="ext">有一张图片的写法不认识，没有放进来</span>'),
                ('<img src="https://evil.example/a.png">', '<span class="ext">有一张图片的写法不认识，没有放进来</span>'),
                ('<div style="color:red;position:fixed;background:url(x);top:0;width:expression(1)">a</div>', '<div style="color:red;top:0">a</div>'),
                ('<span style="color:red;color:r\\65 d;height:calc(1em + 2px)">a</span>', '<span style="color:red;height:calc(1em + 2px)">a</span>'),
                ("<blink>闪</blink><marquee><b>字</b></marquee>", "闪<b>字</b>"),
                ("<p>一<div>二", "<p>一<div>二</div></p>"),
                ("一</div></article></body><p>二</p>", "一<p>二</p>"),
                ("<script>alert(1)</script>后<style>p{}</style>面<iframe src=x>里</iframe>", "后面"),
                ("<form><input value=1><button>交</button><textarea>字</textarea></form>完", "完"),
                ("&lt;script&gt;x&lt;/script&gt; &amp; \"引号\"", "&lt;script&gt;x&lt;/script&gt; &amp; &quot;引号&quot;"),
                ('<button class="chip no l-0 weak" data-row="3" aria-label="标签">必抄</button><button onclick="x()">别的</button>', '<span class="chip l-0 weak">必抄</span>'),
                ('<details class="pre"><summary>TikZ 前言</summary><pre>x</pre></details>后', "后"),
                ('<section class="pt lv2" id="sec-4" data-k="a/b"><h2 id="x">t</h2></section>', '<section class="pt lv2" id="sec-4"><h2>t</h2></section>'),
                ('<ol start="3" onclick="x"><li>a</ol><ol start="x"></ol>', '<ol start="3"><li>a</li></ol><ol></ol>'),
                ("a\x00b\x07c", "abc"),
                ('<svg onload="x()" viewbox="0 0 1 1"><script>x</script><path d="M0 0L1 1" onclick="x"/><foreignObject><p>h</p></foreignObject><a href="javascript:x"><circle r="1"/></a></svg>',
                 '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 1 1"><path d="M0 0L1 1"></path><circle r="1"></circle></svg>'),
        ):
            with self.subTest(src):
                self.assertEqual(c(src), out)
        self.assertEqual(c('<p>外</p><svg><g id="a" clip-path="url(#b)"><use xlink:href="#a"/><use href="https://evil.example/#a"/></g></svg><p>后</p>', mode="svg", pre="z-"),
                         '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><g id="z-a" clip-path="url(#z-b)"><use xlink:href="#z-a"></use><use></use></g></svg>')
        self.assertEqual(c("<svg><style>rect{fill:red}</style><rect/></svg>", mode="file"), '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><style>rect{fill:red}</style><rect></rect></svg>')
        self.assertNotIn("<style", c("<svg><style>rect{fill:url(https://evil.example/a)}</style><rect/></svg>", mode="file"))
        self.assertNotIn("<style", c("<svg><style>rect{fill:red}</style><rect/></svg>", mode="svg"), "画进正文的图不带自己的样式，免得改到整页")
        self.assertEqual(ex.style_ok("fill:url(#a);stroke:url( https://evil.example/x );opacity:.5", True, "p-"), "fill:url(#p-a);opacity:.5")
        self.assertEqual(ex.style_ok("fill:url(#a)"), "")
        self.assertIsNone(ex.svg_value("url(https://evil.example/x)", ""))
        self.assertIsNone(ex.svg_value('a"b', ""))
        self.assertEqual(ex.svg_value("matrix(1 0 0 1 2 3) translate(1,2)", ""), "matrix(1 0 0 1 2 3) translate(1,2)")
        self.assertFalse(ex.css_ok("@import 'a.css';"))
        self.assertFalse(ex.css_ok("a{b:url(c.png)}"))
        self.assertTrue(ex.css_ok("a{fill:url(#g);stroke:#000}"))
        self.assertTrue(ex.css_ok("/* it's */ text{font-family:\"Songti SC\",'Arial'} a::before{content:'x: y'}"))
        for x in ('image-set("https://evil.example/a.png" 1x)', "-webkit-image-set('a.png' 1x)", 'image("a.png")', "src('a.png')", 'cross-fade("a.png", "b.png")', 'new-one("https://evil.example/a")', "new-one('//evil.example/a')", 'new-one("data:text/html,x")'):
            self.assertFalse(ex.css_ok("a{background:" + x + "}"), x)

    def test_svg_style_that_names_an_address_without_url(self):
        (self.dir / "set.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><style>svg{background-image:image-set("https://evil.example/x.png" 1x)}</style><rect width="4" height="4"/></svg>', encoding="utf-8")
        (self.dir / "set.md").write_text("# 图\n\n![甲](set.svg)\n", encoding="utf-8")
        r = ex.build(self.doc("set.md"), {}, WHEN)
        svg = base64.b64decode(Probe(r["html"]).of("src")[0].split(",")[1]).decode("utf-8")
        self.assertIn("<rect", svg)
        self.assertNotIn("evil", svg)
        self.assertIn("set.svg", r["notes"][0])

    def test_svg_style_the_last_check_refuses(self):
        """写文件之前的检查不认的样式，只去掉这一块样式，不能让整个导出停下。"""
        for i, css in enumerate(('.a{font-family:"Arial"\n//c\n}', ".a{font-family:'Arial'\x01//c\n}", "@im\x01port 'a.css';", ".a{behavior:x}", ".a{-moz-binding:x}")):
            with self.subTest(css):
                self.assertFalse(ex.css_ok(css))
                (self.dir / f"last{i}.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><style>' + css + '</style><rect width="4" height="4"/></svg>', encoding="utf-8")
                (self.dir / "last.md").write_text(f"# 图\n\n![甲](last{i}.svg)\n", encoding="utf-8")
                r = ex.build(self.doc("last.md"), {}, WHEN)
                svg = base64.b64decode(Probe(r["html"]).of("src")[0].split(",")[1]).decode("utf-8")
                self.assertIn("<rect", svg)
                self.assertNotIn("<style", svg)
                self.assertIn(f"last{i}.svg", r["notes"][0])

    def test_svg_with_one_very_long_value(self):
        """一个属性值就有 1 MB：中途看不了时间，所以检查它本身要快。"""
        t0 = time.monotonic()
        for x in ("a" * 1_000_000, "M0" + " " * 1_000_000 + "0", "a " * 500_000 + "(", "scale(1) " * 110_000):
            ex.svg_value(x, "")
        (self.dir / "long.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><path d="' + "a" * 1_000_000 + '"/></svg>', encoding="utf-8")
        (self.dir / "long.md").write_text("# 图\n\n![甲](long.svg)\n", encoding="utf-8")
        ex.build(self.doc("long.md"), {}, WHEN)
        self.assertLess(time.monotonic() - t0, 20)
        for x in ("M0 0L1 1", "rotate(3) translate (1,2)", "RGB(1,2,3)", "url(#g)", ""):
            self.assertEqual(ex.svg_value(x, ""), x)
        for x in ("evil(1)", "scale(1) evil \n(2)", "(1)", "x" * 60 + "scale(1)", "a-scale(1)", "url(a.png)"):
            self.assertIsNone(ex.svg_value(x, ""), x)

    def test_svg_that_never_finishes_is_given_up(self):
        """坏的 SVG 能让解析器算上几个小时：到时间就停，只是这一张没放进来。一次导出里所有 SVG 合起来算。"""
        (self.dir / "deep.svg").write_text("<svg>" + "<g>" * 60000 + "</x>" * 60000, encoding="utf-8")
        (self.dir / "open.svg").write_text("<svg>" + "<a " * 100000, encoding="utf-8")      # Python 3.9 的解析器在这一种上特别慢
        (self.dir / "fine.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect width="4" height="4"/></svg>', encoding="utf-8")
        (self.dir / "slow.md").write_text("# 图\n\n![好](fine.svg) ![甲](deep.svg) ![乙](open.svg)\n", encoding="utf-8")
        with mock.patch.object(ex, "SVG_SECONDS", 1):
            t0 = time.monotonic()
            r = ex.build(self.doc("slow.md"), {}, WHEN)
        self.assertLess(time.monotonic() - t0, 60)
        self.assertIn("图片没有放进来：deep.svg（检查这张 SVG 花的时间太长，已停下）", r["html"])
        self.assertIn("图片没有放进来：open.svg（", r["html"])
        self.assertEqual(len(Probe(r["html"]).of("src")), 1)

    def test_svg_time_counts_however_the_name_is_written(self):
        """同一张坏 SVG 换几种写法引用（后面带 /.）：还是合起来算时间，不能一种写法算一次。"""
        (self.dir / "deep.svg").write_text("<svg>" + "<g>" * 60000 + "</x>" * 60000, encoding="utf-8")
        names = ["deep.svg/.", "./deep.svg/.", ".//deep.svg/.", "./././deep.svg/.", "deep.svg/./."]
        (self.dir / "many.md").write_text("# 图\n\n" + " ".join(f"![甲]({n})" for n in names) + "\n", encoding="utf-8")
        with mock.patch.object(ex, "SVG_SECONDS", 2):
            t0 = time.monotonic()
            r = ex.build(self.doc("many.md"), {}, WHEN)
        self.assertLess(time.monotonic() - t0, 2 * len(names) * 0.8)      # 每种写法各算一次的话，至少要 2 秒乘以五
        self.assertEqual(len(Probe(r["html"]).of("src")), 0)

    def test_svg_the_parser_itself_chokes_on(self):
        (self.dir / "odd.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><![foo[x]]><rect width="4" height="4"/></svg>', encoding="utf-8")
        (self.dir / "odd.md").write_text("# 图\n\n![甲](odd.svg)\n", encoding="utf-8")
        self.check(ex.build(self.doc("odd.md"), {}, WHEN)["html"])      # 放没放进来看 Python 的版本，但不能整个导出失败

    def test_audit_is_not_blind(self):
        """写文件之前的那一遍检查：故意放进去的问题，每一种都要查得出来。"""
        good = self.page("plain.md")
        self.assertEqual(ex.audit(good), [])
        for bad in ("<script>1</script>", '<p onclick="x()">a</p>', '<img src="https://evil.example/a.png">', '<img src="/img?f=1&p=a.png">', '<a href="javascript:alert(1)">a</a>',
                    '<a href="file:///etc/passwd">a</a>', '<p style="background:url(https://evil.example/a)">a</p>', '<link rel="stylesheet" href="https://evil.example/a.css">',
                    '<iframe src="about:blank"></iframe>', '<base href="https://evil.example/">', '<form action="https://evil.example/"><input></form>', '<meta http-equiv="refresh" content="0;url=https://evil.example/">',
                    '<svg><use xlink:href="https://evil.example/a.svg#b"></use></svg>', '<svg><image href="https://evil.example/a.png"></image></svg>', '<object data="a.swf"></object>',
                    '<img src="data:image/svg+xml;base64,' + base64.b64encode(b'<svg onload="x()"></svg>').decode() + '">', "<style>p{}</style>", '<video src="a.mp4"></video>',
                    '<p style="background:image-set(&quot;https://evil.example/a.png&quot; 1x)">a</p>', '<p style="background:-webkit-image-set(\'a.png\' 1x)">a</p>',
                    '<img src="data:image/svg+xml;base64,' + base64.b64encode(b'<svg><style>a{b:image-set(&quot;https://evil.example/a.png&quot; 1x)}</style></svg>').decode() + '">',
                    '<img src="data:image/svg+xml;base64,' + base64.b64encode(b'<svg><style>a{b:new-one(&quot;//evil.example/a.png&quot;)}</style></svg>').decode() + '">'):
            with self.subTest(bad):
                self.assertTrue(ex.audit(good.replace("</article>", bad + "</article>")), bad)
        self.assertTrue(ex.audit(good.replace("</style>", "@import url(https://evil.example/a.css);</style>")))
        self.assertTrue(ex.audit(good.replace("</style>", "p{background:url(https://evil.example/a.png)}</style>")))
        with mock.patch.object(ex, "styles", return_value="p{background:url(https://evil.example/a.png)}"):      # 查出问题就不写文件
            with self.assertRaises(NoteError):
                ex.export(self.doc("plain.md"), {}, str(self.root / "never.html"), when=WHEN)
        self.assertFalse((self.root / "never.html").exists())


class Files(Base):
    def snap(self, folder):
        return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}

    def test_default_goes_to_the_exports_folder(self):
        before = self.snap(self.dir)
        r = ex.export(self.doc("sample.md"), {}, when=WHEN)
        p = Path(r["path"])
        self.assertEqual((p.parent, p.name), (core.data_dir() / "exports", "sample-20260102-030405.html"))
        self.assertEqual((r["name"], r["bytes"], r["pdf"]), (p.name, p.stat().st_size, None))
        self.assertEqual(oct(p.stat().st_mode)[-3:], "600")
        self.assertEqual(ex.export(self.doc("sample.md"), {}, when=WHEN)["name"], "sample-20260102-030405-2.html")      # 同一秒再导一次：不盖掉前一个
        self.assertEqual(self.snap(self.dir), before, "MD 旁边什么都不该多、什么都不该变")
        self.assertFalse([n for n in os.listdir(core.data_dir() / "exports") if n.endswith(".tmp")])

    def test_output_path(self):
        d, out = self.doc("sample.md"), self.root / "out"
        out.mkdir()
        self.assertEqual(Path(ex.export(d, {}, str(out / "a.html"), when=WHEN)["path"]), out / "a.html")
        self.assertEqual(oct((out / "a.html").stat().st_mode)[-3:], "644")
        first = (out / "a.html").read_bytes()
        ex.export(d, {"columns": 2}, str(out / "a.html"), when=WHEN)                                           # 自己点名的地方：可以再写一次
        self.assertNotEqual((out / "a.html").read_bytes(), first)
        self.assertEqual(Path(ex.export(d, {}, str(out), when=WHEN)["path"]), out / "sample-20260102-030405.html")      # 给的是文件夹
        md = (self.dir / "sample.md").read_bytes()
        for bad in (str(self.dir / "sample.md"), str(out / "a.txt"), str(out / "a"), str(d.log), str(out / "没有这个文件夹" / "a.html")):
            with self.subTest(bad), self.assertRaises(NoteError):
                ex.export(d, {}, bad, when=WHEN)
        self.assertEqual((self.dir / "sample.md").read_bytes(), md)
        self.assertEqual(sorted(os.listdir(out)), ["a.html", "sample-20260102-030405.html"])

    def test_a_link_at_the_output_name_is_refused(self):
        """-o 点的名字是一个指向别处的链接（替身）：写进去改的是它指的那个文件，比如用户的 MD。不写，原样留着。"""
        d, out = self.doc("plain.md"), self.root / "links"
        out.mkdir()
        md = self.dir / "sample.md"
        own = Path(ex.export(d, {}, str(out / "own.html"), when=WHEN)["path"])
        (out / "to-md.html").symlink_to(md)
        (out / "to-own.html").symlink_to(own)                  # 就算指的是这个工具自己导出的文件也不写：用户点的不是那个名字
        (out / "to-nothing.html").symlink_to(out / "没有这个.html")
        before, names = self.snap(self.dir), sorted(os.listdir(out))
        own_bytes = own.read_bytes()
        with mock.patch.object(ex, "build", side_effect=AssertionError("不该走到排版这一步")):
            for name in ("to-md.html", "to-own.html", "to-nothing.html"):
                for pdf in (False, True):
                    with self.subTest(name, pdf=pdf), self.assertRaises(NoteError) as e:
                        ex.export(d, {}, str(out / name), pdf=pdf, when=WHEN)
                    self.assertRegex(str(e.exception), "这个位置是一个指向别处的链接（替身）.*所以没有导出.*换一个文件名")
        self.assertEqual((self.snap(self.dir), sorted(os.listdir(out)), own.read_bytes()), (before, names, own_bytes))
        self.assertEqual(md.read_bytes(), (ROOT / "tests" / "sample.md").read_bytes(), "MD 还是 MD")
        self.assertFalse((out / "没有这个.html").exists())
        (self.root / "links-alias").symlink_to(out, target_is_directory=True)      # 文件夹是替身没关系：写的还是用户点名的那个文件名
        self.assertEqual(Path(ex.export(d, {}, str(self.root / "links-alias" / "b.html"), when=WHEN)["path"]), out / "b.html")
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "to-md.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("替身", r.stderr)
        self.assertEqual(self.snap(self.dir), before)

    def test_named_output_only_replaces_our_own_export(self):
        """-o 点的名字上已经有文件：是这个工具以前导出的就换掉，并且说一声；别的文件一律不动。"""
        d, out = self.doc("plain.md"), self.root / "named"
        out.mkdir()
        mine = {"index.html": "<!DOCTYPE html>\n<title>我自己的网页</title>\n", "empty.html": "", "notes.htm": "随手记的\n",
                "fake.html": "x" * 5000 + '<meta name="generator" content="MD 批注 1.3">'}      # 那一行得在文件开头才算
        for n, t in mine.items():
            (out / n).write_text(t, encoding="utf-8")
        with mock.patch.object(ex, "build", side_effect=AssertionError("不该走到排版这一步")):
            for n in mine:
                with self.subTest(n), self.assertRaises(NoteError) as e:
                    ex.export(d, {}, str(out / n), when=WHEN)
                self.assertRegex(str(e.exception), "这个位置已经有一个文件，不是这个工具导出的，所以没有动它.*换一个文件名，或者先把它挪开")
        self.assertEqual({n: (out / n).read_text(encoding="utf-8") for n in mine}, mine)
        self.assertEqual(sorted(os.listdir(out)), sorted(mine), "没有留下临时文件")
        a = ex.export(d, {}, str(out / "a.html"), when=WHEN)
        self.assertEqual(a["notes"], [], "新的名字：不用说什么")
        first = (out / "a.html").read_bytes()
        b = ex.export(d, {"columns": 2}, str(out / "a.html"), when=WHEN)
        self.assertEqual(b["notes"], ["这个位置上原来那一份导出被换掉了"])
        self.assertNotEqual((out / "a.html").read_bytes(), first)
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "a.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("注意：这个位置上原来那一份导出被换掉了", r.stdout)
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "index.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("不是这个工具导出的", r.stderr)
        self.assertEqual(sorted(os.listdir(out)), sorted([*mine, "a.html"]))

    def test_a_file_that_appears_while_laying_out_is_not_replaced(self):
        """查的时候那个名字还空着，排版的这一会儿别人在那里放了一个文件：也不盖。"""
        d, out, real = self.doc("plain.md"), self.root / "race", ex.build
        out.mkdir()

        def slow(*a, **k):
            r = real(*a, **k)
            (out / "new.html").write_text("别人刚放的", encoding="utf-8")
            return r
        with mock.patch.object(ex, "build", side_effect=slow), self.assertRaises(NoteError) as e:
            ex.export(d, {}, str(out / "new.html"), when=WHEN)
        self.assertEqual(e.exception.status, 409)
        self.assertIn("刚刚多出来一个同名的文件", str(e.exception))
        self.assertEqual((out / "new.html").read_text(encoding="utf-8"), "别人刚放的")
        self.assertEqual(os.listdir(out), ["new.html"])

    def test_exports_in_the_same_second_each_get_their_own_file(self):
        """同一秒里同时导出几份（页面上点一次、AI 那边又导一次）：各得各的文件，谁也不盖谁，报的名字就是自己那一份。"""
        when, labels, real = dt.datetime(2026, 1, 2, 3, 4, 6), ["必抄", "待定", "可删", "必抄", "待定", "可删"], ex.build
        gate = threading.Barrier(len(labels))

        def together(*a, **k):                                 # 都排好版了再一起去写：正好撞在一起
            r = real(*a, **k)
            gate.wait(timeout=120)
            return r
        with mock.patch.object(ex, "draw", return_value=("bad", "测试里不画")), mock.patch.object(ex, "build", side_effect=together):
            with concurrent.futures.ThreadPoolExecutor(len(labels)) as pool:
                got = list(pool.map(lambda l: ex.export(self.doc("sample.md"), {"only": l}, when=when), labels))
        names = sorted(g["name"] for g in got)
        self.assertEqual(names, sorted(["sample-20260102-030406.html"] + [f"sample-20260102-030406-{n}.html" for n in range(2, 7)]))
        for l, g in zip(labels, got):
            self.assertIn(f"只有标签是「{l}」的条目", Path(g["path"]).read_text(encoding="utf-8"), "报的名字里放的就是自己导出的那一份")
            self.assertEqual(g["bytes"], Path(g["path"]).stat().st_size)
        self.assertFalse([n for n in os.listdir(core.data_dir() / "exports") if n.endswith(".tmp")])
        folder, data = self.root / "many", [bytes([65 + i]) * 100 for i in range(24)]      # 只是起名这一步：二十四个一起来
        folder.mkdir()
        gate2 = threading.Barrier(len(data))

        def one(b):
            gate2.wait(timeout=60)
            return ex._write_new(folder, "s", ".html", b, 0o600)
        with concurrent.futures.ThreadPoolExecutor(len(data)) as pool:
            paths = list(pool.map(one, data))
        self.assertEqual(sorted(p.name for p in paths), sorted(["s.html"] + [f"s-{n}.html" for n in range(2, 25)]))
        self.assertEqual([p.read_bytes() for p in paths], data)
        self.assertEqual(len(os.listdir(folder)), 24)

    def test_pdf_beside_a_named_output_never_replaces_someone_elses_pdf(self):
        """-o 讲义.html --pdf：旁边已经有一个 讲义.pdf、不是这个工具做的，不动它。只换上一次和这份 HTML 一起做出来、内容没变过的那一份。"""
        d, out = self.doc("plain.md"), self.root / "pdfs"
        out.mkdir()
        (out / "lecture.pdf").write_bytes(b"%PDF-1.4 mine")
        made = (b"%%PDF-1.4 made %d" % i for i in itertools.count(1))
        ls = lambda: sorted(os.listdir(out))
        meta = lambda: re.search(r'<meta name="mdnote-pdf" content="([^"]*)">', (out / "lecture.html").read_text(encoding="utf-8"))[1]
        with mock.patch.object(ex, "to_pdf", side_effect=lambda page: next(made)):
            a = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
            self.assertEqual((Path(a["pdf"]).name, a["notes"]), ("lecture-2.pdf", ["同名的 PDF 已经有了，不是这个工具上一次一起导出的那一份，所以没有动它；这一次的 PDF 叫 lecture-2.pdf"]))
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 made 1"))
            self.assertEqual(meta(), hashlib.sha256(b"%PDF-1.4 made 1").hexdigest()[:32] + " lecture-2.pdf")
            self.assertEqual(ex.audit((out / "lecture.html").read_text(encoding="utf-8")), [])
            b = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)      # 再导一次：换的是上次那一对
            self.assertEqual((Path(b["pdf"]).name, b["notes"]), ("lecture-2.pdf", ["这个位置上原来那一份导出和当时一起做的 PDF被换掉了"]))
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 made 2"))
            self.assertEqual(ls(), ["lecture-2.pdf", "lecture.html", "lecture.pdf"])
            (out / "lecture-2.pdf").write_bytes(b"%PDF-1.4 my own slides")              # 用户后来把自己的 PDF 放在了这个名字上
            c = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
            self.assertEqual(Path(c["pdf"]).name, "lecture-3.pdf")
            self.assertIn("所以没有动它；这一次的 PDF 叫 lecture-3.pdf", c["notes"][0])
            self.assertEqual(c["notes"][1], "这个位置上原来那一份导出被换掉了")
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 my own slides"))
            theirs = b"%PDF-1.4 theirs"                                                 # 文件里记的名字被改成了别的文件（连指纹都对得上）：名字不是「同名、同名加号」的不认
            for bad, target in (("../lecture.pdf", self.root / "lecture.pdf"), ("other.pdf", out / "other.pdf"), ("sub/lecture.pdf", out / "sub" / "lecture.pdf"), ("lecture.pdf.pdf", out / "lecture.pdf.pdf")):
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(theirs)
                page = (out / "lecture.html").read_text(encoding="utf-8")
                (out / "lecture.html").write_text(page.replace(meta(), hashlib.sha256(theirs).hexdigest()[:32] + " " + bad), encoding="utf-8")
                with self.subTest(bad):
                    self.assertEqual(meta().split(" ", 1)[1], bad)
                    r = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
                    self.assertRegex(Path(r["pdf"]).name, r"^lecture-\d+\.pdf$")
                    self.assertEqual((target.read_bytes(), (out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (theirs, b"%PDF-1.4 mine", b"%PDF-1.4 my own slides"))
            (out / "solo.html").unlink(missing_ok=True)                                 # 记着的那一份是个替身：不顺着它写出去
            r = ex.export(d, {}, str(out / "solo.html"), pdf=True, when=WHEN)
            self.assertEqual((Path(r["pdf"]).name, r["notes"]), ("solo.pdf", []))
            kept = (out / "solo.pdf").read_bytes()
            (out / "elsewhere.pdf").write_bytes(kept)
            (out / "solo.pdf").unlink()
            (out / "solo.pdf").symlink_to(out / "elsewhere.pdf")
            r = ex.export(d, {}, str(out / "solo.html"), pdf=True, when=WHEN)
            self.assertEqual(Path(r["pdf"]).name, "solo-2.pdf")
            self.assertEqual((out / "elsewhere.pdf").read_bytes(), kept)
            self.assertTrue((out / "solo.pdf").is_symlink())
        self.assertFalse([n for n in ls() if n.endswith(".tmp")])
        # 名字由工具起的（没有 -o、或者 -o 给的是文件夹）：HTML 和 PDF 同名，从不盖已有的
        (out / "plain-20260102-030405.pdf").write_bytes(b"%PDF-1.4 mine too")
        with mock.patch.object(ex, "to_pdf", return_value=b"%PDF-1.4 made"):
            r = ex.export(d, {}, str(out), pdf=True, when=WHEN)
        self.assertEqual((Path(r["path"]).name, Path(r["pdf"]).name), ("plain-20260102-030405.html", "plain-20260102-030405-2.pdf"))
        self.assertEqual((out / "plain-20260102-030405.pdf").read_bytes(), b"%PDF-1.4 mine too")
        self.assertNotIn("mdnote-pdf", Path(r["path"]).read_text(encoding="utf-8"))

    def test_pdf_without_chrome_is_a_plain_message(self):
        with mock.patch.dict(os.environ, {"MDNOTE_CHROME": str(self.root / "没有 Chrome")}):
            r = ex.export(self.doc("sample.md"), {}, str(self.root / "p.html"), pdf=True, when=WHEN)
        self.assertIsNone(r["pdf"])
        self.assertEqual(len(r["notes"]), 1)
        self.assertRegex(r["notes"][0], r"没找到 Google Chrome，PDF 没有做。可以用浏览器打开导出的 HTML 再打印，或者在「MD 批注」的窗口里用「导出 PDF…」")
        self.assertTrue((self.root / "p.html").exists())
        self.assertFalse((self.root / "p.pdf").exists())

    def test_reveal_only_inside_the_exports_folder(self):
        r = ex.export(self.doc("plain.md"), {}, when=WHEN)
        folder = core.data_dir() / "exports"
        with mock.patch.object(ex.subprocess, "Popen") as popen:
            self.assertEqual(ex.reveal(r["name"]), {"path": str(Path(os.path.realpath(folder)) / r["name"]), "dry": True})      # 测试里不真的打开访达
            (folder / "link.html").symlink_to(self.dir / "sample.md")
            (folder / "sub").mkdir()
            (folder / "sub" / "a.html").write_text("x")
            (folder / "note.txt").write_text("x")
            for bad in ("../token", "/etc/passwd", "sub/a.html", "note.txt", "link.html", "没有.html", ".hidden.html", "", None, 3, ["a.html"], r["path"], "..", "sub",
                        "a\x00.html", r["name"] + "\x00.html", "a\nb.html", "\ud800.html", "a\x7f.pdf"):      # 带控制字符的名字：说「不行」，不是出错
                with self.subTest(bad), self.assertRaises(NoteError):
                    ex.reveal(bad)
            popen.assert_not_called()
            with mock.patch.dict(os.environ, {"MDNOTE_OPEN_DRYRUN": ""}):      # 不是测试时才叫访达；这里把它换掉了，看它要叫的是什么
                self.assertFalse(ex.reveal(r["name"])["dry"])
            popen.assert_called_once_with(["open", "-R", str(Path(os.path.realpath(folder)) / r["name"])])


class Cli(Base):
    def run_(self, *args, **env):
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), *args], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout, r.stderr

    def test_export_command(self):
        md, out = self.dir / "sample.md", self.root / "cli"
        out.mkdir()
        before = md.read_bytes()
        rc, o, e = self.run_("export", str(md))
        self.assertEqual(rc, 0, e)
        m = re.fullmatch(r"已导出：(.+/data/exports/sample-\d{8}-\d{6}\.html)（\d+ KB）\n", o)
        self.assertTrue(m, o)
        self.assertEqual(ex.audit(Path(m[1]).read_text(encoding="utf-8")), [])
        rc, o, e = self.run_("export", str(md), "--only", "必抄", "--solutions", "hide", "--no-examples", "--columns", "2", "--marks", "-o", str(out / "a.html"), "--json")
        self.assertEqual(rc, 0, e)
        j = json.loads(o)
        self.assertEqual((j["path"], j["items"], j["pdf"], j["notes"]), (str(out / "a.html"), [2, 4], None, []))
        page = (out / "a.html").read_text(encoding="utf-8")
        self.assertIn('<body class="x c2">', page)
        self.assertIn("只有标签是「必抄」的条目：2 条（全文 4 条） · 不含例题 · 不含解答 · 打印时分 2 栏 · 带着我做的标记，不含批注</p>", page)
        rc, o, e = self.run_("export", str(md), "--examples", "--solutions", "show", "-o", str(out / "b.html"))
        self.assertEqual(rc, 0, e)
        self.assertIn("例题 2 道", (out / "b.html").read_text(encoding="utf-8"))
        rc, o, e = self.run_("export", str(md), "-o", str(out / "c.html"), "--pdf", MDNOTE_CHROME="/nonexistent/chrome")
        self.assertEqual(rc, 0, e)
        self.assertIn("注意：这台 Mac 上没找到 Google Chrome", o)
        self.assertEqual(md.read_bytes(), before)
        self.assertFalse(core.Doc(md).log.exists(), "导出不往批注记录里写")

    def test_errors_and_help(self):
        md = self.dir / "sample.md"
        for args, code, words in ((("--only", "重要"), 2, "invalid choice"), (("--columns", "7"), 1, "栏数应该是 1 到 4"), (("--columns", "0"), 1, "栏数应该是 1 到 4"), (("-o", str(self.dir / "x.md")), 1, "输出的文件名要以 .html 结尾"),
                                  (("--solutions", "open"), 2, "invalid choice")):
            rc, o, e = self.run_("export", str(md), *args)
            self.assertEqual(rc, code, e)
            self.assertIn(words, e)
        rc, o, e = self.run_("export", str(self.dir / "plain.md"), "--only", "必抄")
        self.assertEqual((rc, e), (1, "mdnote：这个文件不是带标签的小抄，没法按标签导出\n"))
        rc, o, e = self.run_("export", str(self.dir / "没有.md"))
        self.assertEqual(rc, 1)
        self.assertFalse((self.dir / "x.md").exists())
        rc, o, e = self.run_("export", "--help")
        self.assertEqual(rc, 0)
        flat = re.sub(r"\s+", "", o)                               # 帮助里的长句子会折行，比的时候不看空白
        for w in ("批注不在里面", "--only", "--solutions", "--no-examples", "--columns", "--marks", "--pdf", "-o", "不改 MD", "不放在 MD 旁边",
                  "是这个工具以前导出的就换掉并且说一声，别的文件不动、这一次不导出", "PDF（A4）", "就不动它，另起一个名字", "一栏里放不下的表格和公式会横跨所有的栏"):
            self.assertIn(w.replace(" ", ""), flat)

    def test_old_version_still_reads_everything(self):
        """导出不加新的记录：导出前后，批注记录一个字节都不变，1.2 版照样读得了这个文件夹。"""
        code = oldreader.old_code()
        if not code:
            self.skipTest("没有 git 或没有 v1.2 这个标签")
        md = self.dir / "old.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        core.remember(d)
        ops.comment(d, "user", "L-02", "为什么？", 10, 14, ask=True)
        ops.comment(d, "user", "L-02", "", 10, 14, mark=True)
        log, text = d.log.read_bytes(), md.read_bytes()
        rc, o, e = self.run_("export", str(md), "--marks", "--only", "待定")
        self.assertEqual(rc, 0, e)
        self.assertEqual((d.log.read_bytes(), md.read_bytes()), (log, text))
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.startswith("old.")), sorted(["old.md", d.log.name]))
        for args, words in ((("check", str(md)), ""), (("todo", str(md)), "为什么？"), (("show", str(md), "L-02"), "### L-02")):
            rc, out = oldreader.run(code, core.data_dir(), *args)
            self.assertEqual(rc, 0, out)
            self.assertIn(words, out)


class Server(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        threading.Thread(target=srv.serve, args=(port,), daemon=True).start()
        for _ in range(100):
            time.sleep(.05)
            if (core.data_dir() / "server.json").exists():
                break
        cls.d = core.Doc(cls.dir / "sample.md")
        core.remember(cls.d)

    def req(self, method, path, body=None, host=None, headers=None, token=True):
        c = http.client.HTTPConnection("127.0.0.1", srv.PORT, timeout=120)
        h = {"Host": host or f"127.0.0.1:{srv.PORT}", **(headers or {})}
        if method == "POST" and token:
            h["X-Mdnote-Token"] = srv.TOKEN
        c.request(method, path, json.dumps(body).encode() if body is not None else None, h)
        r = c.getresponse()
        b = r.read()
        c.close()
        return r.status, json.loads(b) if b[:1] == b"{" else b

    def test_export_and_reveal(self):
        md = (self.dir / "sample.md").read_bytes()
        s, j = self.req("POST", "/api/export", {"f": self.d.id, "only": "必抄", "solutions": "show", "examples": False, "columns": 2, "marks": True})
        self.assertEqual((s, j["ok"], j["items"], j["pdf"]), (200, True, [2, 4], None))
        self.assertRegex(j["name"], r"^sample-\d{8}-\d{6}(-\d+)?\.html$")
        self.assertNotIn("path", j, "页面只拿到文件名")
        page = (core.data_dir() / "exports" / j["name"]).read_text(encoding="utf-8")
        self.assertEqual(ex.audit(page), [])
        self.assertIn('<body class="x c2">', page)
        self.assertEqual((self.dir / "sample.md").read_bytes(), md)
        # 在访达里显示：只认本机、带令牌、导出文件夹里的文件；测试里不真的打开
        s, r = self.req("POST", "/api/export/reveal", {"name": j["name"]})
        self.assertEqual((s, r["dry"], Path(r["path"]).name), (200, True, j["name"]))
        self.assertEqual(Path(r["path"]).parent, Path(os.path.realpath(core.data_dir() / "exports")))
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, token=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, host="evil.example")[0], 403)
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.req("POST", "/api/export", {"f": self.d.id}, token=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/export", {"f": self.d.id}, headers={"Origin": "http://evil.example"})[0], 403)
        (core.data_dir() / "exports" / "link.html").symlink_to(self.dir / "sample.md")
        for bad, code in (("../token", 403), ("/etc/passwd", 403), (str(self.dir / "sample.md"), 403), ("link.html", 404), ("没有.html", 404), ("token", 403), ("", 403), (None, 403), ({"a": 1}, 403), ("a\x00.html", 403), (j["name"] + "\x00", 403), ("\ud800.html", 403)):
            s, r = self.req("POST", "/api/export/reveal", {"name": bad})
            self.assertEqual((s, r["ok"]), (code, False), bad)
        with self.assertRaises(NoteError) as e:                  # 就算服务哪天不只听本机，这个动作也只认本机
            ex.reveal(j["name"], "192.0.2.7")
        self.assertEqual(e.exception.status, 403)
        self.assertEqual(self.req("GET", "/api/export/reveal?name=" + j["name"])[0], 404)
        self.assertEqual(self.req("GET", "/exports/" + j["name"])[0], 404, "导出的文件不经服务往外给")

    def test_bad_requests(self):
        self.assertEqual(self.req("POST", "/api/export", {"f": "nope"})[0], 404)
        for c in (9, 0, 2.5, "两"):
            s, r = self.req("POST", "/api/export", {"f": self.d.id, "columns": c})
            self.assertEqual((s, r["error"]), (400, "栏数应该是 1 到 4"), c)
        s, r = self.req("POST", "/api/export", {"f": self.d.id, "only": "重要"})
        self.assertEqual(s, 400)
        with mock.patch.dict(os.environ, {"MDNOTE_CHROME": "/nonexistent/chrome"}):
            s, r = self.req("POST", "/api/export", {"f": self.d.id, "pdf": True})
        self.assertEqual((s, r["pdf"]), (200, None))
        self.assertIn("没找到 Google Chrome", r["notes"][0])


if __name__ == "__main__":
    unittest.main()
