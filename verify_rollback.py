"""回退前用目标版本解释旧队列。绝不调用旧版的 load 或 view。"""
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mdnote_core as core
import mdnote_ops as ops

LEGACY = """
import sys, json, pathlib
root = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
import mdnote_core as core, mdnote_ops as ops
if any(pathlib.Path(m.__file__).resolve().parent != root for m in (core, ops)):
    raise RuntimeError("旧代码位置不对")
doc = core.Doc(sys.argv[2])
events, errors = doc.events()
items = ops.threads(events,core.split(doc.read()))["adds"]
print(json.dumps(dict(bad=bool(errors),open=any(a["state"]=="open" for a in items))))
"""


def preflight(target):
    registry = core.data_dir() / "files.json"
    try:
        cases = json.loads(registry.read_bytes())
    except FileNotFoundError:
        return
    if not isinstance(cases, dict):
        raise ValueError("无法核对已登记的文件")
    checks = []
    for key, entry in cases.items():
        path = Path(entry["path"])
        try:
            doc = core.Doc(path)
            doc.log_here()
            stamp = ops.rev(doc)
            st = ops.load(doc)
        except (OSError, core.NoteError) as err:
            help_text = "请找回文件，或确认不再使用后从最近列表移出。" if not path.exists() else ""
            raise ValueError(f"无法核对「{path.name}」。{help_text}{err}") from err
        if (key != doc.id or st["loose"] is not None or st["notes"] or st["conflicts"]
                or st["fresh"] or st["pending"] or st["danger"] or doc.log_away()
                or any(a.get("duplicate") for a in st["adds"])
                or (st["strict"] and (doc.accepted() is None or
                    doc.accepted().rstrip("\n") != st["text"].rstrip("\n")))):
            raise ValueError(f"「{doc.path.name}」有未核对的记录或正文，请先在当前版本打开并处理")
        result = json.loads(subprocess.check_output(
            [sys.executable, "-IB", "-c", LEGACY, str(target), str(doc.path)], timeout=30))
        if result["bad"] or result["open"]:
            raise ValueError(f"「{doc.path.name}」在旧版中可能自动写入或读不全，请在当前版本打开并核对新增")
        checks.append((doc,stamp))
    if cases != json.loads(registry.read_bytes()) or any(ops.rev(d) != stamp for d,stamp in checks):
        raise ValueError("核对期间文件有变化，请再试一次")


if __name__ == "__main__":
    try:
        preflight(Path(sys.argv[1]))
    except (OSError, ValueError, core.NoteError, KeyError, TypeError, subprocess.SubprocessError) as err:
        sys.exit(f"回退检查未通过。{err}")
