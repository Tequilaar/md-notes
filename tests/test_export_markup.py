"""导出文字、图片和样式的清理及写入前复核。"""
import base64
import re
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote_export as ex
from mdnote_core import NoteError
from tests.export_fixture import BAD_SVG, Base, Probe, SHELL, Tree, WHEN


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


if __name__ == "__main__":
    unittest.main()
