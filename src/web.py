# Webサーバー
import asyncio
import binascii
import gc
import hashlib
import json
import os

try:
    import jsend                # 土台5から。ファイルを読んで送るところをC言語で回す
except ImportError:
    jsend = None


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.msg = msg
        self.status = status


HOST = "jihanki.lan"        # みんなが使うURLはこれ1つ
REASON = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
          409: "Conflict", 426: "Upgrade Required", 428: "Precondition Required", 429: "Too Many Requests", 500: "Error", 503: "Busy"}


class Send:
    """返事の代わりにファイルをそのまま送る。APIの関数がこれを返す"""

    def __init__(self, path, kind, tag):
        self.path = path
        self.kind = kind
        self.tag = tag


def ready(s):
    """その通信に、また書けるようになるまで待つ"""
    yield asyncio.core._io_queue.queue_write(s)


async def pump(f, w):
    """ファイルの中身を全部送る。土台5ではC言語、それより前や自己確認ではPython"""
    if jsend and hasattr(w, "s"):
        await w.drain()             # 先に見出しを送る
        p = jsend.Pump(f, w.s)
        while True:
            n = p.go()
            if n < 0:
                return
            if n:
                await asyncio.sleep_ms(0)       # 順番をゆずる
            else:
                await asyncio.wait_for(ready(w.s), 20)
    buf = bytearray(1460)
    mv = memoryview(buf)
    while True:
        n = f.readinto(buf)
        if not n:
            return
        w.write(mv[:n])
        await w.drain()


class Request:
    def __init__(self, method, target):
        self.method = method
        self.path, _, q = target.partition("?")
        self.query = {}
        for part in q.split("&"):
            k, _, v = part.partition("=")
            if k:
                self.query[k] = v
        self.headers = {}
        self.body = {}
        self.cookie = None          # 返事につけるCookie
        self.ip = ""
        self.guest = False          # 友達Wi-Fiから来た

    def session(self):
        for part in self.headers.get("cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sid":
                return v
        return ""


APPLE = b"<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>"
PROBES = {          # スマホが「もうログインしたか」を確かめに来る場所と、完了の返事
    "/generate_204": (204, b""), "/gen_204": (204, b""),
    "/hotspot-detect.html": (200, APPLE), "/library/test/success.html": (200, APPLE),
    "/connecttest.txt": (200, b"Microsoft Connect Test"), "/ncsi.txt": (200, b"Microsoft NCSI"),
    "/success.txt": (200, b"success\n"),
    "/canonical.html": (200, b'<meta http-equiv="refresh" content="0;url=https://support.mozilla.org/kb/captive-portal"/>'),
}


class Probe:
    def __init__(self, target):
        self.data = b"GET " + target.encode() + b" HTTP/1.1\r\nHost: self\r\n\r\n"
        self.out = bytearray()
        self.size = 0
        self.keep = 16_000 if target.startswith("/api/") else 1000      # 画面は大きいので、ため込まずに大きさだけ数える

    async def read(self, n):
        d, self.data = self.data[:n], self.data[n:]
        return d

    def write(self, b):
        self.size += len(b)
        n = self.keep - len(self.out)
        if n > 0:
            self.out.extend(b[:n])

    async def drain(self):
        pass

    def get_extra_info(self, k):
        return ("self", 0)


class Sock:
    """つなぎっぱなしの通信（WebSocket）。1回ごとにつなぎ直さないので、遅れが小さい"""

    def __init__(self, r, w, raw):
        self.r = r
        self.w = w
        self.buf = bytes(raw)

    async def _need(self, n, wait):
        while len(self.buf) < n:
            c = await asyncio.wait_for(self.r.read(512), wait)
            if not c:
                raise EOFError
            self.buf += c

    async def recv(self, wait):
        """1通ぶんの中身。切れたら EOFError"""
        while True:
            await self._need(2, wait)
            op = self.buf[0] & 15
            n = self.buf[1] & 127
            if n == 126 and self.buf[1] & 128:      # 126〜1000バイト
                await self._need(4, 5)
                n = self.buf[2] << 8 | self.buf[3]
                self.buf = bytes((self.buf[0], 128)) + self.buf[4:]
            if n > 1000 or not self.buf[1] & 128:
                raise ValueError("通信の形がおかしいです")
            await self._need(6 + n, 5)
            m = self.buf[2:6]
            d = bytearray(self.buf[6:6 + n])
            self.buf = self.buf[6 + n:]
            for i in range(n):
                d[i] ^= m[i & 3]
            if op == 8:
                raise EOFError
            if op == 9:
                self.send(d, 10)
            if op in (1, 2):
                return d

    def send(self, d, op=1):
        n = len(d)
        self.w.write((bytes((128 | op, n)) if n < 126 else bytes((128 | op, 126, n >> 8, n & 255))) + d)


class Server:
    def __init__(self, dispatch, root, log, page="index", catch=False):
        self.dispatch = dispatch
        self.root = root
        self.log = log
        self.file = page
        self.catch = catch          # どのURLでも同じ画面を返す（設定モード用）
        self.count = 0
        self.guard = None
        self.on_page = None         # 画面を開いた人がいたら呼ぶ
        self.token = "1"            # 画面の版。古い画面からの操作を断る
        self.joined = lambda ip: False      # その友達は、もう「はじめる」を済ませたか
        self.big = None             # 大きい内容（復元）を受け取ってよいか決める関数
        self.test = False           # テスト用：ヘッダーで友達Wi-Fiのふりをする

    async def probe(self, target):
        """通信を使わずに、本物と同じ道すじで返事を作ってみる（Picoには自分あての通信機能がない）"""
        p = Probe(target)
        await self._serve(p, p)
        head, _, body = bytes(p.out).partition(b"\r\n\r\n")
        return int(head.split(b" ")[1]), body, p.size - len(head) - 4

    async def start(self, port):
        return await asyncio.start_server(self._client, "0.0.0.0", port, 8)

    async def _client(self, r, w):
        self.count += 1
        try:
            if self.count > 10:
                await self._json(w, 503, {"error": "混み合っています。少し待ってください"})
            else:
                await self._serve(r, w)
        except (OSError, asyncio.TimeoutError, EOFError, ValueError) as e:
            print("通信:", repr(e))
        except Exception as e:
            self.log("error", "Web: %r" % e)
        finally:
            self.count -= 1
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass

    @staticmethod
    async def _head(r):
        """見出しを読む。長すぎるものは最後まで読まずに断る"""
        buf = b""
        while True:
            i = buf.find(b"\r\n\r\n")
            if i >= 0:
                return buf[:i], buf[i + 4:]
            if len(buf) > 6144:
                raise ValueError("見出しが長すぎます")
            c = await r.read(1024)
            if not c:
                raise EOFError
            buf += c

    async def _serve(self, r, w):
        head, raw = await asyncio.wait_for(self._head(r), 8)
        lines = head.decode().split("\r\n")
        line = lines[0].split()
        if len(line) < 2:
            return
        req = Request(line[0], line[1])
        for h in lines[1:]:
            k, _, v = h.partition(":")
            req.headers[k.strip().lower()] = v.strip()
        addr = w.get_extra_info("peername")
        req.ip = addr[0] if isinstance(addr, tuple) else ""
        if self.test:
            req.ip = req.headers.get("x-test-ip", "")
        if self.guard and not self.guard.hit(req.ip):
            return await self._json(w, 429, {"error": "アクセスが多すぎるか、まちがいが続いたので、しばらく止めています"})
        req.guest = req.ip.startswith("192.168.4.") and not self.catch
        if req.guest and not req.path.startswith("/api/") and (req.path not in ("/", "/login") or req.headers.get("host", "").lower() not in ("192.168.4.1", HOST)):
            done = self.joined(req.ip)
            if done and req.path in PROBES:
                code, body = PROBES[req.path]
                w.write(b"HTTP/1.1 %d OK\r\nContent-Type: text/%s\r\nCache-Control: no-store\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (code, b"html" if body[:1] == b"<" else b"plain", len(body)) + body)
                return await w.drain()
            w.write(b"HTTP/1.1 302 Found\r\nLocation: http://" + (HOST.encode() + b"/" if done else b"192.168.4.1/login") + b"\r\nCache-Control: no-store\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return await w.drain()
        if req.headers.get("upgrade", "").lower() == "websocket":
            return await self._sock(req, r, w, raw)
        size = int(req.headers.get("content-length", "0"))
        if size < 0 or size > 4096 and not (size <= 60_000 and self.big and self.big(req)):
            return await self._json(w, 400, {"error": "送った内容が大きすぎます"})
        if len(raw) < size:
            gc.collect()
            buf = bytearray(size)               # 大きい控えでも、つなぎ合わせの写しを作らない
            buf[:len(raw)] = raw
            at = len(raw)
            while at < size:
                c = await asyncio.wait_for(r.read(min(1024, size - at)), 20)
                if not c:
                    raise EOFError
                buf[at:at + len(c)] = c
                at += len(c)
            raw = buf
        else:
            raw = raw[:size]
        if not req.path.startswith("/api/"):
            return await self._page(req, w)
        try:
            if req.method == "POST":
                tok = req.headers.get("x-jihanki")      # 別サイトからの勝手な操作を防ぐ
                if not tok:
                    raise ApiError("この画面からは操作できません", 403)
                if tok != self.token:
                    raise ApiError("画面が古くなっています。読み直してください", 426)
                req.body = json.loads(raw) if raw else {}
                raw = buf = None            # 写真のような大きい中身を、二重に持たない
                if not isinstance(req.body, dict):
                    raise ApiError("入力がおかしいです")
            out, status = await self.dispatch(req), 200
        except ApiError as e:
            out, status = {"error": e.msg}, e.status
        except MemoryError:
            raw = buf = None
            req.body = None
            gc.collect()
            self.log("warn", "メモリが足りず、受け取れませんでした: " + req.path)
            out, status = {"error": "いま混み合っています。少し待って、もう一度試してください"}, 503
        except (ValueError, KeyError, TypeError, IndexError) as e:
            self.log("info", "入力エラー %s: %r" % (req.path, e))
            out, status = {"error": "入力がおかしいです"}, 400
        if isinstance(out, Send):
            return await self._send(req, w, out)
        await self._json(w, status, out, req.cookie, req.path == "/api/hello")

    async def _sock(self, req, r, w, raw):
        """つなぎっぱなしにする前に、同じ画面から来たか、だれが来たかを、ふつうの操作と同じように確かめる"""
        o = req.headers.get("origin", "")
        if req.method != "GET" or o.split("://")[-1] != req.headers.get("host", "?") or req.query.get("t") != self.token:
            return await self._json(w, 403, {"error": "この画面からは操作できません"})
        req.method = "WS"
        req.body = {}
        try:
            talk = await self.dispatch(req)
        except ApiError as e:
            return await self._json(w, e.status, {"error": e.msg})
        k = hashlib.sha1((req.headers.get("sec-websocket-key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        try:
            w.s.setsockopt(6, 1, 1)     # 小さい返事も、ためずにすぐ送る
        except (OSError, AttributeError, ValueError):
            pass
        w.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + binascii.b2a_base64(k).strip() + b"\r\n\r\n")
        await w.drain()
        await talk(Sock(r, w, raw))

    async def _send(self, req, w, x):
        tag = '"%s"' % x.tag
        if tag in req.headers.get("if-none-match", ""):
            w.write(("HTTP/1.1 304 Not Modified\r\nETag: %s\r\nConnection: close\r\n\r\n" % tag).encode())
            return await w.drain()
        w.write(("HTTP/1.1 200 OK\r\nContent-Type: %s\r\nCache-Control: private, no-cache\r\nETag: %s\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % (x.kind, tag, os.stat(x.path)[6])).encode())
        with open(x.path, "rb") as f:
            await pump(f, w)

    async def _json(self, w, status, obj, cookie=None, open_to_all=False):
        gc.collect()
        try:
            data = json.dumps(obj).encode()
        except MemoryError:         # 大きすぎて、ひと続きの場所が取れない。ファイルに書いてから、少しずつ送る
            return await self._spill(w, status, obj)
        head = "HTTP/1.1 %d %s\r\nContent-Type: application/json; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: %d\r\n" % (status, REASON.get(status, "OK"), len(data))
        if open_to_all:             # 別の名前で開いた画面が、同じ自販機かを確かめるため
            head += "Access-Control-Allow-Origin: *\r\n"
        if cookie:
            head += "Set-Cookie: " + cookie + "\r\n"
        w.write((head + "\r\n").encode())
        w.write(data)
        await w.drain()

    async def _spill(self, w, status, obj):
        gc.collect()
        p = "data/spill%d.json" % (id(w) & 0xffff)
        try:
            with open(p, "w") as f:
                json.dump(obj, f)
            w.write(("HTTP/1.1 %d %s\r\nContent-Type: application/json; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % (status, REASON.get(status, "OK"), os.stat(p)[6])).encode())
            with open(p, "rb") as f:
                await pump(f, w)
        finally:
            os.remove(p)

    async def _page(self, req, w):
        if req.method != "GET" or not (self.catch or req.path in ("/", "/index.html") or req.guest and req.path == "/login"):
            w.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return await w.drain()
        if self.on_page:
            self.on_page()
        name = "login" if req.path == "/login" and not self.catch else self.file
        tag = "" if self.catch else '"%s-%s"' % (self.token, name)
        if tag and tag in req.headers.get("if-none-match", ""):     # スマホが同じ版をもう持っている
            w.write(("HTTP/1.1 304 Not Modified\r\nETag: %s\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n" % tag).encode())
            return await w.drain()
        path = self.root + "/www/" + name + ".html.gz"
        w.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Encoding: gzip\r\nCache-Control: no-cache\r\n%sX-Frame-Options: DENY\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % ("ETag: " + tag + "\r\n" if tag else "", os.stat(path)[6])).encode())
        with open(path, "rb") as f:
            await pump(f, w)
