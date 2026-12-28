"""让测试能用 1.2 版的代码去读一个文件夹：新版本写下的东西，旧版本还读得了吗。

1.2 的代码从 git 里取（git show v1.2:文件名）放进临时文件夹，在另一个进程里运行，和现在的代码互不影响。
没有 git、不是 git 仓库、或者没有 v1.2 这个标签（比如下载的是压缩包）时，old_code() 返回 None，用它的测试自己跳过。

用法：
    from tests import oldreader
    code = oldreader.old_code()                    # 1.2 的代码所在的文件夹，或者 None
    rc, out = oldreader.run(code, data, "todo", "/某处/笔记.md")
    v = oldreader.view(code, data, "/某处/笔记.md")   # 1.2 的页面拿到的那份数据
也可以直接运行：python3 tests/oldreader.py <记录文件夹> todo <文件.md>
"""
import atexit, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "v1.2"
_code = {}


def old_code(tag: str = TAG):
    """每个提交独立取出全部 Python 模块。禁止意外导入工作区版本。"""
    git = shutil.which("git")
    if not git:
        return None

    def read(*args):
        return subprocess.run([git, "-C", str(ROOT), *args], capture_output=True, check=True, timeout=30).stdout
    try:
        commit = read("rev-parse", "--verify", tag + "^{commit}").decode().strip()
    except (subprocess.SubprocessError, OSError):
        return None
    key = tag, commit
    if key not in _code:
        tmp = Path(tempfile.mkdtemp(prefix="mdnote-old-"))
        atexit.register(shutil.rmtree, tmp, True)
        for f in read("ls-tree", "-r", "--name-only", commit).decode().splitlines():
            if f.startswith("mdnote") and f.endswith(".py") and "/" not in f:
                (tmp / f).write_bytes(read("show", commit + ":" + f))
        probe = ("import sys,pathlib; sys.path.insert(0,sys.argv[1]); import mdnote_core as c,mdnote_server; "
                 "assert pathlib.Path(c.__file__).resolve().parent==pathlib.Path(sys.argv[1]).resolve(); print(c.VERSION)")
        got = subprocess.check_output([sys.executable, "-IB", "-c", probe, str(tmp)], cwd=tmp, timeout=20).decode().strip()
        if got != tag.removeprefix("v"):
            raise RuntimeError(f"预期 {tag}，实际加载了 {got}")
        _code[key] = tmp
    return _code[key]


def run(code: Path, data, *args, inp: str = "", **env):
    """用旧代码运行一条 mdnote 命令，记录文件夹是 data。返回 (退出码, 输出)。"""
    e = {**os.environ, "MDNOTE_DATA": str(data), "MDNOTE_OPEN_DRYRUN": "1", "MDNOTE_BY": "", "PYTHONDONTWRITEBYTECODE": "1", **env}
    r = subprocess.run([sys.executable, str(Path(code) / "mdnote.py"), *args], input=inp, capture_output=True, text=True, env=e, timeout=60)
    return r.returncode, r.stdout + r.stderr


def view(code: Path, data, file) -> dict:
    """1.2 的页面会拿到的那份数据（旧代码的 ops.view）。旧代码读不了就抛错，带着它说的话。"""
    import json
    prog = ("import json, sys; sys.path.insert(0, sys.argv[1]); import mdnote_core as core, mdnote_ops as ops; "
            "print(json.dumps(ops.view(core.Doc(sys.argv[2]))))")
    e = {**os.environ, "MDNOTE_DATA": str(data), "MDNOTE_OPEN_DRYRUN": "1", "MDNOTE_BY": "", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-c", prog, str(code), str(file)], capture_output=True, text=True, env=e, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stdout + r.stderr)
    return json.loads(r.stdout)


if __name__ == "__main__":
    c = old_code()
    if not c or len(sys.argv) < 3:
        sys.exit(f"用法：python3 tests/oldreader.py <记录文件夹> <mdnote 的命令…>（需要 git 和 {TAG} 这个标签）")
    rc, out = run(c, sys.argv[1], *sys.argv[2:])
    print(out, end="")
    sys.exit(rc)
