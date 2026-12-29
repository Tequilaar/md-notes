"""纯文本中定位已保存的选区，不读写文件。"""
from __future__ import annotations

CTX = 32


def _common_suffix(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _common_prefix(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[n] == b[n]:
        n += 1
    return n


def find_all(s: str, q: str) -> list[int]:
    out, i = [], s.find(q)
    while i >= 0:
        out.append(i)
        i = s.find(q, i + 1)
    return out


def locate(raw: str, a: dict) -> tuple[str, int, int]:
    """返回 (状态, 起, 止)。ok 准确；changed 原文已改；deleted / unsure / lost 找不准，由用户重新选。不做模糊匹配。"""
    q, pre, suf = a["quote"], a.get("pre", ""), a.get("suf", "")
    hits = find_all(raw, q) if q else []

    def ctx(h):
        l, r = _common_suffix(raw[:h], pre), _common_prefix(raw[h + len(q):], suf)
        full = (l == len(pre)) and (r == len(suf))
        return full, l + r
    if hits:
        scored = sorted(((*ctx(h), h) for h in hits), key=lambda x: (x[0], x[1]), reverse=True)
        full, n, h = scored[0]
        second = scored[1][1] if len(scored) > 1 else -99
        fulls = [s for s in scored if s[0]]
        if len(fulls) == 1:
            return "ok", h, h + len(q)
        if len(fulls) > 1:                              # 前后文完全一样的几处：只有位置也没动才算准
            same = [s for s in fulls if s[2] == a.get("start")]
            return ("ok", same[0][2], same[0][2] + len(q)) if same else ("unsure", -1, -1)
        if n >= 8 and n - second >= 4:
            return "ok", h, h + len(q)
        # 另一处重复的选文也可能很长。原来有前后文时，不能只凭现在只剩一处就认定是它。
        if len(hits) == 1 and n >= 4:
            return "ok", h, h + len(q)
    # 原来的字不在原处了：用前后文夹出中间那一段
    for take in (CTX, 20, 12, 8):
        l, r = pre[-take:], suf[:take]
        if len(l) < min(take, 6) and len(r) < min(take, 6):
            break
        ls = find_all(raw, l) if l else [0]
        if len(ls) != 1:
            continue
        s = ls[0] + len(l)
        rs = [x for x in find_all(raw, r) if x >= s] if r else [len(raw)]
        if len(rs) >= 1 and rs[0] - s <= max(200, 4 * len(q)):
            mid = raw[s:rs[0]]
            if hits and mid.strip() and (q not in mid or len(hits) == 1):
                break
            return ("changed", s, rs[0]) if mid.strip() else ("deleted", -1, -1)
    return ("unsure" if hits else "lost"), -1, -1
