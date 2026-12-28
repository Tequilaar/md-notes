"""只在测试里模拟用户读完当前新增差异后逐条点批准。"""
import mdnote_ops as ops


def approve_all(d):
    for _ in range(len(ops.view(d)["proposals"])):
        entry = ops.view(d)["proposals"][0]
        ops.decide_add(d, {"to": entry["id"], "ok": True, **entry["preview"]})
