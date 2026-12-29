"""mdnote_server：MD 批注的本地网页服务（mdnote serve）。

只监听 127.0.0.1。安全做法和其他小工具一致：
- 每个请求都检查 Host，只认 127.0.0.1:<端口> 和 localhost:<端口>（防 DNS rebinding）；
- 所有 POST 都要带页面里的令牌（X-Mdnote-Token），并检查 Origin；
- 图片接口只给文件里真正引用到的图片，没有「按路径读任意文件」。
"""
from __future__ import annotations

import hmac
import html
import http.server
import json
import os
import re
import secrets
import select
import socket
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import mdnote_core as core
import mdnote_platform as platform
import mdnote_export as export
import mdnote_ops as ops
import mdnote_maintain as maintain_v2
import mdnote_collect as collect
import mdnote_tikz as tikz
from mdnote_core import Doc, NoteError

HERE = Path(__file__).resolve().parent                        # 真实路径：服务一直用它启动时的那一份，之后换了版本也不受影响
STATIC = HERE / "static"
RELEASE = HERE.name if HERE.parent.name == "releases" else ""  # 用 install.sh 装的：是哪一份（例如 1.3+abc1234）
GUIDE = "给AI的说明_MD批注.md"
PORT = core.DEFAULT_PORT
TOKEN = ""
STARTED = core.now()
CHANGES = threading.Condition()
GENERATION = 0


def wake():
    global GENERATION
    with CHANGES:
        GENERATION += 1
        CHANGES.notify_all()


def wait_for_change(d, since, seconds=20, connection=None):
    end = time.monotonic() + seconds
    while True:
        # 切换窗口和文档会中止旧请求，最迟下一次核对时释放对应线程。
        if connection is not None:
            try:
                if select.select([connection], [], [], 0)[0] and not connection.recv(1, socket.MSG_PEEK):
                    return None
            except (OSError, ValueError):
                return None
        with CHANGES:
            previous = GENERATION
        current = ops.rev(d)
        left = end - time.monotonic()
        if current != since or left <= 0:
            return current
        with CHANGES:
            CHANGES.wait_for(lambda: GENERATION != previous, timeout=min(1.25, left))


IMG_MAX = 25 * 1024 * 1024
CTYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp", ".heic": "image/heic", ".woff2": "font/woff2"}
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
CSP_IMG = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"


def token() -> str:
    """令牌跨重启不变，这样服务重启后，开着的旧页面还能继续保存。"""
    p = core.ensure_dir(core.data_dir()) / "token"
    try:
        t = p.read_text().strip()
        if len(t) >= 32:
            return t
    except OSError:
        pass
    t = secrets.token_urlsafe(32)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(t)
    return t


def guide() -> str:
    """给 AI 的说明在哪里，页面「复制给 AI」时写进去。装好的用 current 那个不随版本变的路径；家目录写成 ~。"""
    cur = HERE.parent.parent / "current"
    at = cur if RELEASE and cur.resolve() == HERE else HERE
    return platform.display_dir(str(at / GUIDE))


def log(msg: str) -> None:
    sys.stderr.write(f"[mdnote {time.strftime('%H:%M:%S')}] {msg}\n")
    sys.stderr.flush()


def pick_file() -> str | None:
    return platform.pick_md_file()


def doc(i) -> Doc:
    f = core.known().get(i if isinstance(i, str) else "")
    if not f:
        raise NoteError("还没有打开过这个文件", 404, state="unknown")
    return Doc(f["path"])


def recent() -> list[dict]:
    out = []
    for i, f in core.known().items():
        p = Path(f["path"])
        out.append({"id": i, "name": p.stem, "dir": platform.display_dir(str(p.parent)), "opened": f["opened"], "state": core.file_state(p)})
    return sorted(out, key=lambda x: x["opened"], reverse=True)


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "mdnote/" + core.VERSION
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def send(self, code: int, body: bytes, ctype: str, cache: str = "no-store", csp: str = CSP) -> None:
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", cache), ("Content-Security-Policy", csp),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cross-Origin-Resource-Policy", "same-origin")):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, code: int, obj) -> None:
        self.send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8", "replace"), "application/json; charset=utf-8")

    def refuse(self, msg: str) -> None:
        self.close_connection = True                           # 请求体没读，连接不能再用
        self.send_json(403, {"ok": False, "error": msg})

    def host_ok(self) -> bool:
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def origin_ok(self) -> bool:
        return self.headers.get("Origin") in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def body(self, limit: int) -> bytes:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > limit:
            self.close_connection = True
            raise NoteError("内容太大", 413)
        return self.rfile.read(n) if n else b""

    def run(self, f) -> None:
        try:
            f()
        except NoteError as e:
            self.send_json(e.status, {"ok": False, "error": str(e), **e.extra})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:                                 # 不让一个请求把服务弄挂
            import traceback
            log(f"{self.command} {self.path[:120]} 出错：{e!r}\n{traceback.format_exc()}")
            self.send_json(500, {"ok": False, "error": f"工具内部出错：{type(e).__name__}"})

    # -- 读
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_ok():
            return self.refuse("Host 不对")
        u = urllib.parse.urlsplit(self.path)
        path, q = urllib.parse.unquote(u.path), {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        # 跨站页面不能直接读取本机笔记。
        if path.startswith("/api/") and path != "/api/ping" and (not self.origin_ok() or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.refuse("这是从别的网站发来的，不回答")
        self.run(lambda: self.get(path, q))

    def get(self, path: str, q: dict) -> None:
        if path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", TOKEN)
            page = page.replace("{{VERSION}}", html.escape(core.VERSION, True)).replace("{{RELEASE}}", html.escape(RELEASE, True)).replace("{{GUIDE}}", html.escape(guide(), True))
            return self.send(200, page.encode(), CTYPES[".html"])
        if path.startswith("/static/"):
            t = (STATIC / path[8:]).resolve()
            if STATIC.resolve() not in t.parents or not t.is_file() or t.suffix not in CTYPES:
                raise NoteError("没有这个文件", 404)
            return self.send(200, t.read_bytes(), CTYPES[t.suffix], "max-age=86400" if t.suffix == ".woff2" else "no-cache")
        if path == "/favicon.ico":
            return self.send(204, b"", "image/x-icon")
        if path == "/api/ping":
            return self.send_json(200, {"app": "mdnote", "version": core.VERSION, "release": RELEASE, "started_at": STARTED,
                                        "data": core.sha(str(core.data_dir())), "read_only": self.server.read_only})
        if path == "/api/files":
            return self.send_json(200, {"ok": True, "files": recent()})
        if path == "/api/doc":
            d = doc(q.get("f"))
            if q.get("fetch"):                                 # 用户点了「重试」：让系统去 iCloud 取，最多等 25 秒
                try:
                    platform.hydrate_cloud(d.path)
                except subprocess.TimeoutExpired:
                    raise NoteError("还没取下来，请检查网络后再试", 408, state="cloud")
            return self.send_json(200, {"ok": True, "doc": ops.view(d)})
        if path == "/api/wait":
            now = wait_for_change(doc(q.get("f")), q.get("rev"), connection=self.connection)
            if now is None:
                self.close_connection = True
                return
            return self.send_json(200, {"ok": True, "rev": now, "version": core.VERSION, "release": RELEASE})
        if path == "/api/rev":
            # version、release：页面拿来和自己那一版比，不一样就提醒刷新。同一个版本号重装过一次，release 也会变
            return self.send_json(200, {"ok": True, "rev": ops.rev(doc(q.get("f"))), "version": core.VERSION, "release": RELEASE})
        if path == "/img":
            return self.image(doc(q.get("f")), q.get("p", ""))
        m = re.fullmatch(r"/tikz/([0-9a-f]{16}\.svg)", path)
        if m and (core.data_dir() / "tikz" / m[1]).is_file():
            return self.send(200, (core.data_dir() / "tikz" / m[1]).read_bytes(), CTYPES[".svg"], "max-age=31536000, immutable", CSP_IMG)
        raise NoteError("没有这个地址", 404)

    def image(self, d: Doc, rel: str) -> None:
        """只给正文或批注里真的写着的图片。"""
        mine = re.fullmatch(r"images/IMG-[\w-]+\.(png|jpg|gif|webp)", rel)      # 刚贴进来、还没保存的
        raw = "" if mine else d.read() + "".join(str(e.get("text", "")) + str(e.get("new", "")) for e in d.events()[0])
        if not rel or not mine and (rel not in raw and urllib.parse.quote(rel) not in raw and rel not in urllib.parse.unquote(raw)):
            raise NoteError("这张图片没有被引用", 404)
        if "\0" in rel:                                        # 系统不认这样的路径
            raise NoteError("没有这个文件", 404)
        p = Path(os.path.realpath(d.path.parent / rel.removeprefix("file://")))
        if p.suffix.lower() not in CTYPES or p.suffix.lower() in (".html", ".css", ".js", ".woff2"):
            raise NoteError("不是支持的图片格式", 415)
        self.send(200, core.read_bytes(p), CTYPES[p.suffix.lower()], "no-cache", CSP_IMG)

    # -- 写
    def do_POST(self):
        if not self.host_ok():
            return self.refuse("Host 不对")
        if not self.origin_ok():
            return self.refuse("Origin 不对")
        if not hmac.compare_digest(self.headers.get("X-Mdnote-Token", "").encode(), TOKEN.encode()):
            return self.refuse("页面太旧了，刷新后再试（没保存的字会留着）")
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/api/shutdown" and (not TOKEN or any(
                len(self.headers.get_all(k, [])) != 1 for k in ("Host", "Origin", "X-Mdnote-Token"))):
            return self.refuse("停止服务需要明确的本机来源和口令")
        if self.server.stopping:
            return self.refuse("服务正在停止")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.run(lambda: self.post(u.path, q))

    def post(self, path: str, q: dict) -> None:
        if self.server.read_only and path not in ("/api/begin", "/api/shutdown"):
            self.close_connection = True  # 请求体未读，不能复用连接
            raise NoteError("当前处于只读模式，已禁止修改", 501)
        if path == "/api/image":
            data = self.body(IMG_MAX)                          # 先把请求体读完：没读就回答，剩下的会被当成这条连接上的下一个请求
            return self.send_json(200, {"ok": True, "path": ops.save_image(doc(q.get("f")), data)})
        try:
            b = json.loads(self.body(core.MAX_MD * 2) or b"{}")
            assert isinstance(b, dict)
        except (ValueError, AssertionError):
            raise NoteError("请求格式不对")
        if self.server.read_only and path == "/api/begin":
            return self.send_json(200, {"ok": True, "id": None, "doc": ops.view(doc(b.get("f")))})
        if path == "/api/shutdown":
            with core.WLOCK:
                self.server.stopping = True
            self.close_connection = True
            try:
                self.send_json(200, {"ok": True})
            finally:
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if path == "/api/open":
            p = b.get("path") or pick_file()
            if not p:
                return self.send_json(200, {"ok": True, "id": None})
            d = Doc(p)
            d.read()
            core.remember(d)
            return self.send_json(200, {"ok": True, "id": d.id})
        if path == "/api/forget":
            ops.forget(b.get("f"))
            return self.send_json(200, {"ok": True})
        if path == "/api/tikz":
            return self.send_json(200, {"ok": True, "src": "/tikz/" + tikz.svg(b.get("code", ""), b.get("pre", ""))})
        if path == "/api/export/reveal":                       # 在访达里显示刚导出的文件：只认导出文件夹里的，只认本机
            return self.send_json(200, {"ok": True, **export.reveal(b.get("name"), self.client_address[0])})
        d = doc(b.get("f"))
        if path == "/api/poke":
            # 这是写入通知。第二份记录在明确的写请求中维护，读取始终不写。
            try:
                ops.maintain(d)
            finally:
                wake()
            return self.send_json(200, {"ok": True})
        if path == "/api/export":                              # 只读：写一个文件到数据文件夹的 exports，不动 MD 和批注
            r = export.export(d, b, None, bool(b.get("pdf")))
            return self.send_json(200, {"ok": True, **{k: r[k] for k in ("name", "bytes", "notes", "items")}, "pdf": r["pdf"] and Path(r["pdf"]).name})
        if path == "/api/drafts":
            with core.WLOCK:
                ops.save_drafts(d, b.get("set"))
            return self.send_json(200, {"ok": True})
        if path == "/api/reveal":
            if not os.environ.get("MDNOTE_OPEN_DRYRUN"):
                platform.reveal_path(d.path)
            return self.send_json(200, {"ok": True})
        act = ACTIONS.get(path)
        if not act:
            raise NoteError("没有这个地址", 404)
        try:
            with core.WLOCK:
                if path == "/api/decide" and type(b.get("ok")) is not bool:
                    raise NoteError("请重新核对建议", 409)
                if path not in ("/api/begin", "/api/restore-log"):
                    d.log_here()
                    if path in ("/api/pending", "/api/restore", "/api/mode", "/api/undo", "/api/fresh"):
                        if any(n["kind"] == "lost" for n in ops.load(d)["notes"]):
                            raise NoteError("请先补回缺失的记录", 409)
                r = act(d, b)
                ops.maintain(d)
                wake()
        except (KeyError, TypeError) as e:
            raise NoteError(f"请求缺了内容：{e}")
        self.send_json(200, {"ok": True, "id": r["id"] if isinstance(r, dict) else None, "doc": ops.view(d)})

    def do_PUT(self):
        self.close_connection = True
        self.send_json(405, {"ok": False, "error": "不支持这个方法"})
    do_DELETE = do_PATCH = do_OPTIONS = do_PUT


ACTIONS = {
    "/api/v2/collect": collect.apply,
    "/api/v2/maintain": maintain_v2.apply,
    "/api/begin": lambda d, b: ops.begin(d),
    "/api/accept-current": lambda d, b: ops.accept_current(d, b),
    "/api/recognize": lambda d, b: ops.accept_external(d, b),
    "/api/proposal": lambda d, b: ops.decide_add(d, b),
    "/api/practice/start": lambda d, b: ops.practice.record(d, "start", {}),
    "/api/practice/close": lambda d, b: ops.practice.record(d, "close", b),
    "/api/comment": lambda d, b: ops.comment(d, "user", b["unit"], b["text"], b.get("start"), b.get("end"), b.get("base"), b.get("view"), b.get("id"), bool(b.get("ask")), bool(b.get("mark")), b.get("tags")),
    "/api/reply": lambda d, b: ops.reply(d, "user", b["to"], b["text"]),
    "/api/edit": lambda d, b: ops.simple(d, "user", "edit", b["to"], text=b["text"]),
    "/api/remove": lambda d, b: ops.simple(d, "user", "del", b["to"]),
    "/api/unremove": lambda d, b: ops.unremove(d, b["to"]),
    "/api/ask": lambda d, b: ops.simple(d, "user", "ask", b["to"], ask=bool(b["ask"])),
    "/api/state": lambda d, b: ops.simple(d, "user", "state", b["to"], state=b["state"]),
    "/api/tag": lambda d, b: ops.tag(d, "user", b["to"], b["tag"], bool(b["on"])),                 # 批注上的快捷标签：添上或去掉一个
    "/api/look": lambda d, b: ops.look(d, "user", b["unit"], b.get("row"), b.get("base")),          # 记一次「查过」；row 是表格那一行的段内行号
    "/api/unlook": lambda d, b: ops.unlook(d, "user", b["id"]),                                    # 点错了，这一次不算
    "/api/reanchor": lambda d, b: ops.reanchor(d, b["to"], b["unit"], b["start"], b["end"], b["base"], b.get("view")),
    "/api/decide": lambda d, b: ops.decide(d, b["to"], b["ok"], b.get("why", ""), seen=b),
    "/api/save": lambda d, b: ops.save(d, b["unit"], b["base"], b["text"]),
    "/api/delete": lambda d, b: ops.delete(d, b["unit"], b),
    "/api/undo": lambda d, b: ops.undo(d, b.get("id") or ""),
    "/api/label": lambda d, b: ops.set_label(d, b["unit"], b["value"], b.get("row"), b.get("base")),
    "/api/add": lambda d, b: ops.add(d, "user", b["kind"], b["unit"], b["title"], b["text"], to=b.get("to") or "", operation_id=b.get("operation_id", "")),
    "/api/place": lambda d, b: ops.insert_after(d, b["unit"], b["base"], int(b["line"]), b["md"]),
    "/api/attempt": lambda d, b: ops.attempt(d, b["unit"], b["md"]),
    "/api/pending": lambda d, b: ops.pending(d, b.get("unit"), b["keep"], b.get("seen"), request=b),
    "/api/restore": lambda d, b: ops.restore_all(d, b),
    "/api/restore-log": lambda d, b: d.restore_log() and None,
    "/api/mode": lambda d, b: ops.set_mode(d, b["strict"], b.get("rev"), b),
    "/api/moved": lambda d, b: ops.relink(d, b["from"]),
    "/api/fresh": lambda d, b: ops.start_here(d, lambda doc, st: ops.proposals.verified(doc, st, b)),
}


class Server(http.server.ThreadingHTTPServer):
    stopping = False
    # 多个窗口同时请求页面模块时，给尚未被主线程接收的连接留出位置。
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, *args, **kwargs):
        self.read_only = os.environ.get("MDNOTE_READ_ONLY") == "1"
        super().__init__(*args, **kwargs)


def pid_file() -> Path:
    return core.data_dir() / "server.json"


def serve(port: int = core.DEFAULT_PORT) -> int:
    global PORT, TOKEN
    TOKEN = token()
    try:
        httpd = Server(("127.0.0.1", port), Handler)
    except OSError as e:
        sys.stderr.write(f"mdnote：127.0.0.1:{port} 起不来（{e.strerror or e}）。可能已经在运行：mdnote open\n")
        return 1
    PORT = httpd.server_address[1]
    core.write_json(pid_file(), {"pid": os.getpid(), "port": PORT, "started_at": STARTED})
    print(f"MD 批注：http://127.0.0.1:{PORT}/   （Ctrl-C 停止）", flush=True)
    stop = lambda *a: threading.Thread(target=httpd.shutdown, daemon=True).start()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
    try:
        httpd.serve_forever()
        with core.WLOCK:                                       # 正在写的那一次写完再退出
            pass
    finally:
        httpd.server_close()
        if core.read_json(pid_file(), {}).get("pid") == os.getpid():
            pid_file().unlink(missing_ok=True)
    return 0
