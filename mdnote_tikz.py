"""把 MD 里的 ```tikz 代码块变成网页能显示的 SVG。用本机的 XeLaTeX，不联网；结果按内容缓存。"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import mdnote_core as core
from mdnote_core import NoteError

PREAMBLE = r"""\documentclass{article}
\usepackage{amsmath,amssymb}
\usepackage[svgnames]{xcolor}
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning,calc,shapes.geometric,shapes.misc,automata,trees,decorations.pathreplacing,decorations.markings,fit,backgrounds,matrix,patterns,quotes}
\usepackage{xeCJK}
\setCJKmainfont{Songti SC}[AutoFakeBold=2]
\setCJKsansfont{Heiti SC}
\setCJKmonofont{Heiti SC}
"""
TAIL = r"""
\usepackage[active,tightpage]{preview}
\setlength\PreviewBorder{3pt}
\begin{document}
\begin{preview}
%s
\end{preview}
\end{document}
"""
# openin_any 拦不住 XeTeX 用绝对路径读文件，所以交给系统的沙盒：读不到用户的文件，也不能写到别处、不能联网
SANDBOX = """(version 1)
(allow default)
(deny network*)
(deny file-read-data (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/etc")
  (subpath "/private/var/folders") (subpath "/private/var/tmp") (subpath "/private/var/log") (subpath "/private/var/root"))
(allow file-read-data (subpath "{t}") (subpath "{home}/Library/Fonts") (subpath "{home}/Library/texlive") (subpath "{home}/Library/texmf"))
(deny file-write*)
(allow file-write* (subpath "{t}") (subpath "{home}/Library/texlive") (subpath "/dev"))
"""
PATHS = "/Library/TeX/texbin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
SLOTS = threading.Semaphore(2)


def tool(name: str) -> str | None:
    return shutil.which(name, path=PATHS)


def svg(code: str, extra: str = "") -> str:
    """返回缓存里的文件名（<hash>.svg）。出错时抛 NoteError，附上 LaTeX 说的那一行。"""
    code, extra = core.clean_text(code, 60_000).strip(), core.clean_text(extra, 60_000)
    if not re.search(r"\\begin\{(tikzpicture|forest|tikzcd)\}|\\tikz\b", code):
        code = "\\begin{tikzpicture}\n" + code + "\n\\end{tikzpicture}"
    src = PREAMBLE + extra + TAIL % code
    out = core.ensure_dir(core.data_dir() / "tikz") / (core.sha("v1" + src) + ".svg")
    if out.exists():
        return out.name
    xe, cairo = tool("xelatex"), tool("pdftocairo")
    if not xe or not cairo:
        raise NoteError("这台 Mac 上没找到 " + ("XeLaTeX" if not xe else "pdftocairo") + "，画不了图", 501)
    with SLOTS, tempfile.TemporaryDirectory(prefix="mdnote-tikz-") as t:
        Path(t, "p.tex").write_text(src, encoding="utf-8")
        env = {**os.environ, "PATH": PATHS, "openin_any": "p", "openout_any": "p", "TEXMFOUTPUT": t}
        box = SANDBOX.format(t=os.path.realpath(t), home=Path.home())
        jail = ["/usr/bin/sandbox-exec", "-p", box] if os.path.exists("/usr/bin/sandbox-exec") else []
        try:                                                   # 不许 LaTeX 运行别的命令，也不许它读写这个临时文件夹以外的文件
            r = subprocess.run([*jail, xe, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error", "p.tex"],
                               cwd=t, env=env, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise NoteError("画图超过一分钟，已停下", 408)
        log = r.stdout.decode("utf-8", "replace")
        if r.returncode or not Path(t, "p.pdf").exists():
            m = re.search(r"^(?:\./)?p\.tex:(\d+): (.*(?:\n(?!l\.).*){0,2}\nl\..*)", log, re.M) or re.search(r"^! (.*)()", log, re.M)
            raise NoteError("LaTeX 报错：" + (" ".join(m.group(m.lastindex or 0).split())[:300] if m else "原因不明"), 422)
        s = Path(t, "p.svg")
        r = subprocess.run([cairo, "-svg", "p.pdf", str(s)], cwd=t, env=env, capture_output=True, timeout=30)
        if r.returncode or not s.exists():
            raise NoteError("图画好了，但转成网页格式失败", 500)
        tmp = out.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_bytes(s.read_bytes())
        os.replace(tmp, out)
    return out.name
