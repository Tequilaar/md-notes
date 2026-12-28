"""安装前在候选目录核对页面的本地依赖。只用标准库。"""
import importlib
from pathlib import Path
import re
import sys


def verify(root):
    root = root.resolve()
    static = root / "static"
    for name in ("mdnote.py", "mdnote_ops.py", "mdnote_core.py", "mdnote_server.py", "mdnote_export.py"):
        if not (root / name).is_file():
            raise ValueError(f"缺少模块 {name}")
    if (root/"mdnote_proposals.py").exists() and not (root/"verify_rollback.py").is_file():
        raise ValueError("缺少回退检查")
    todo = [static / name for name in ("index.html", "app.js", "app.css", "render.js", "export.js", "export.css",
                                      "markdown-it/markdown-it.umd.min.js", "katex/katex.min.js", "katex/katex.min.css")]
    visited = set()
    while todo:
        path = todo.pop().resolve()
        if path in visited:
            continue
        if static not in path.parents or not path.is_file():
            raise ValueError(f"缺少资源 {path.name}")
        visited.add(path)
        if path.suffix not in {".js", ".css", ".html"} or path.name.endswith(".min.js"):
            continue
        source = path.read_text(encoding="utf-8")
        if path.suffix == ".html":
            deps = re.findall(r"""(?:src|href)\s*=\s*["'](/static/[^"']+)["']""", source)
        elif path.suffix == ".css":
            deps = re.findall(r"""url\(\s*['"]?([^'")\s]+)""", source)
        else:
            deps = re.findall(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"]((?:\./|\.\./|/static/)[^'"]+)['"]""", source)
        for ref in deps:
            if ref.startswith(("data:", "#")):
                continue
            ref = ref.split("?")[0].split("#")[0]
            if path.name == "katex.min.css" and ref.endswith((".woff", ".ttf")):
                continue  # 随附的是 woff2，另外两种是旧浏览器备用格式
            todo.append(root / ref.lstrip("/") if ref.startswith("/") else path.parent / ref)
    sys.path.insert(0, str(root))
    try:
        for path in root.glob("mdnote*.py"):
            mod = importlib.import_module(path.stem)
            if Path(mod.__file__).resolve() != path.resolve():
                raise ValueError(f"加载了别处的 {path.name}")
    finally:
        sys.path.pop(0)


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
