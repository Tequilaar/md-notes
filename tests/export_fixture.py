"""导出用例共享的临时资料、固定时间和页面检查工具。"""
import datetime as dt
import os
import re
import shutil
import struct
import tempfile
import unittest
import zlib
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import mdnote_core as core
import mdnote_export as ex
import mdnote_tikz as tikz

ROOT = Path(__file__).resolve().parents[1]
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
