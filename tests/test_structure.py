"""持续检查文件上限、模块边界和 1.3 的用例身份。"""
import ast
import hashlib
import re
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests import test_contract as contract

ROOT = contract.ROOT
STAGE = (5, 3)
# M5 完成。保留到期检查的回归样本，不给产品和用例保留例外。
UNTIL = {}
CODE = (".py", ".cs", ".swift", ".sh", ".js", ".css", ".mjs", ".html",
        ".c", ".h", ".cpp", ".ts", ".jsx", ".tsx", ".zsh", ".bash")


def limits(counts, stage=STAGE, allowed=UNTIL):
    warnings, errors = [], []
    for path, n in counts.items():
        product = not path.startswith("tests/")
        if product and n > 500:
            warnings.append(f"{path} {n}")
        ceiling = 800 if product else 1000
        if path in allowed:
            cap, deadline = allowed[path]
            if stage >= deadline or n <= ceiling:
                errors.append(f"{path} 例外已到期或应当移除")
            ceiling = cap
        if n > ceiling:
            errors.append(f"{path} {n} 行，最多 {ceiling} 行")
    return warnings, errors + sorted(set(allowed) - set(counts))


def methods(path, text):
    return {f"{path}.{cls.name}.{f.name}" for cls in ast.parse(text).body if isinstance(cls, ast.ClassDef)
            for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name.startswith("test_")}


# 只允许明确登记过的整组搬移，仍逐一检查原类名与方法名。
MOVED = {
    ("tests/test_core.py", "Adds"): "tests/test_approvals.py",
    **{("tests/test_core.py", cls): "tests/test_document_edits.py"
       for cls in ("Between", "Approval", "Review", "UndoPlace")},
    ("tests/test_export.py", "Hostile"): "tests/test_export_markup.py",
    **{("tests/test_export.py", cls): "tests/test_export_files.py"
       for cls in ("Files", "Cli", "Server")},
}


def current_name(key):
    path, cls, method = key.rsplit(".", 2)
    return ".".join((MOVED.get((path, cls), path), cls, method))


def groups(text):
    rows = (s for s in text.splitlines() if s.startswith(("const GROUP =", "Object.assign(GROUP,")))
    items = re.findall(r"(\w+): (\d+)", "\n".join(rows))
    if len(dict(items)) != len(items):
        raise ValueError("场景重复登记")
    return dict(items)


class Limits(unittest.TestCase):
    def test_sizes(self):
        counts = {n: len(contract.read(n).splitlines()) for n in contract.tracked() if n.endswith(CODE)}
        warn, errors = limits(counts)
        print("产品文件超过 500 行，检查职责分工", "，".join(sorted(warn)), file=sys.stderr)
        self.assertEqual(errors, [])

    def test_boundaries(self):
        for name, start, end in [("a.js", 500, 800), ("tests/b.swift", 1000, 1000)]:
            for n in [start, start+1, end, end+1]:
                warn, errors = limits({name:len(("x\n"*(n-1)+"x").splitlines())}, allowed={})
                self.assertEqual(bool(warn), start == 500 and n > start)
                self.assertEqual(bool(errors), n > end)
        a = {"old.py":(810,(4,2))}
        self.assertEqual(limits({"old.py":810}, (4,1), a)[1], [])
        for n in [800,811]:
            self.assertTrue(limits({"old.py":n}, (4,1), a)[1])
        self.assertTrue(limits({"old.py":810}, (4,2), a)[1])
        self.assertEqual(len(limits({"new.py":810}, (4,1), a)[1]), 2)

    def test_forbidden_direction(self):
        read = contract.read
        def reverse(name):
            return read(name) + ("\nimport mdnote_ops\n" if name == "mdnote_core.py" else "")
        with patch.object(contract, "read", reverse), self.assertRaises(AssertionError):
            contract.Imports().test_direction()

    def test_script_graph(self):
        vendor = ROOT / "static/codemirror"
        self.assertEqual({p.name for p in vendor.iterdir()}, {
            "cm.min.js", "entry.txt", "LICENSE", "VERSION.md", "package.json", "package-lock.json"})
        self.assertIn(hashlib.sha256((vendor / "cm.min.js").read_bytes()).hexdigest(),
                      contract.read("static/codemirror/VERSION.md"))
        self.assertIn("import('./codemirror/cm.min.js')", contract.read("static/ui-live.js"))
        graph = {name:set() for name in contract.scripts()}
        for name in graph:
            refs = re.findall(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"]([^'"]+)['"]""", contract.read(name))
            for ref in refs:
                if name == "static/ui-live.js" and ref == "./codemirror/cm.min.js":
                    continue
                self.assertRegex(ref, r"^\./ui-[a-z]+\.js$")
                other = "static/"+ref[2:]
                self.assertIn(other, graph)
                self.assertNotIn(name, {"static/render.js","static/export.js","static/ui-base.js"})
                graph[name].add(other)
        seen = set()
        todo = ["static/app.js", "static/render.js", "static/export.js"]
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(graph[name])
        self.assertEqual(seen, set(graph))


class Coverage(unittest.TestCase):
    def test_baseline(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL, text=True)
        if not shutil.which("git"):
            self.skipTest("没有 git，无法核对原用例")
        try:
            files = git("ls-tree", "-r", "--name-only", "v1.3", "tests").splitlines()
        except subprocess.CalledProcessError:
            self.skipTest("缺 v1.3，未核对原用例")
        baseline, current = set(), set()
        for name in files:
            if name.startswith("tests/test_") and name.endswith(".py"):
                baseline.update(methods(name, git("show", "v1.3:"+name)))
        for p in (ROOT/"tests").glob("test_*.py"):
            current.update(methods("tests/"+p.name, p.read_text(encoding="utf-8")))
        expected = {current_name(key) for key in baseline}
        self.assertEqual(len(expected),len(baseline))
        self.assertGreater(len(expected),100)
        self.assertEqual(expected-current, set())
        old = groups(git("show", "v1.3:tests/e2e.mjs"))
        now = groups(contract.read("tests/scenarios.mjs"))
        self.assertGreater(len(old),50)
        self.assertEqual(old.items()-now.items(),set())
        self.assertEqual(set(now.values()),set(map(str,range(1,17))))
        print(f"核对 1.3 原用例编号 {len(expected)} 个、浏览器场景 {len(old)} 个", file=sys.stderr)

    def test_browser_modules(self):
        """按名字核对拆分后的全部场景。缺文件、重名和只登记未实现都会失败。"""
        runner = contract.read("tests/e2e.mjs")
        modules = re.findall(r"from '\./(e2e-[a-z]+\.mjs)'", runner)
        self.assertCountEqual(modules, [p.name for p in (ROOT / "tests").glob("e2e-*.mjs")])
        cases = []
        for module in modules:
            cases.extend(re.findall(r"^\s*await step\('([a-z0-9]+)',",
                                    contract.read("tests/" + module), re.MULTILINE))
        self.assertCountEqual(cases, groups(contract.read("tests/scenarios.mjs")).keys())

    def test_browser_registration_errors(self):
        script = """
import {register} from './tests/scenarios.mjs';
import assert from 'node:assert/strict';
for (const [only, names, count] of [['1',[],5],['100',[],1],['1',['missing'],6],
             ['1',['render','render','formula','card','hover','folds'],1]]) {
  let errors=0;
  const {step,verify} = register(only,null,null,null,()=>errors++);
  for(const name of names) await step(name,async()=>{});
  verify(true);
  assert.ok(errors>=count);
}
"""
        subprocess.run(["node","--input-type=module","-e",script],cwd=ROOT,stdout=subprocess.PIPE,check=True)
