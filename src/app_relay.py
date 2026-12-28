# Claudeとつなぐ。中継所（無料のCloudflare）へPicoの方からつなぎ、届いた操作をコントローラーのアプリへ渡す
# 決まり: 署名が合い、番号が前より新しく、30秒以内のものだけ動かす。中継所が止まっても、販売には関係しない
import asyncio
import binascii
import gc
import json
import os

import crypt
import updater
from app_life import read, write
from kernel import now
from web import ApiError

FILE = "data/relay.json"            # 合言葉が入る。控えには入れない
OLD = 30
PING = 30


def frame(op, b):
    """WebSocketの1通。送る側は、必ずまぜる決まり"""
    n = len(b)
    m = os.urandom(4)
    h = bytes((128 | op, 128 | n)) if n < 126 else bytes((128 | op, 254, n >> 8, n & 255))
    out = bytearray(b)
    for i in range(n):
        out[i] ^= m[i & 3]
    return h + m + bytes(out)


class Bare:
    """画面を通さない更新の頼み"""
    body = {}


class Main:
    title = "Claudeとつなぐ"
    about = "Claudeに頼んで、Switchを操作できるようにします（最初はオフ）"
    can = ("secret", "update")

    def __init__(self, a):
        self.a = a
        self.s = read(FILE, {"on": False, "url": "", "key": "", "upd": True})     # upd=Claudeが更新を始めてよい
        self.up = False
        self.note = ""
        self.n = 0
        self.w = None           # 話している仕事
        self.cutting = False
        self.renew = ""         # Claudeに頼まれた更新のようす

    def routes(self):
        return {"POST /api/admin/relay": (self.put, 2), "POST /api/admin/relay_key": (self.show, 2)}

    async def put(self, req, uid):
        b = req.body
        s = self.s
        if "url" in b:
            u = str(b["url"]).strip()
            if "://" not in u:
                u = "https://" + u
            p = u.split("/")
            if p[0] != "https:" and not (p[0] == "http:" and self.a.opt("relay_plain")) or len(p) < 3 or "." not in p[2] or len(p[2]) > 120 or [c for c in p[2] if c not in updater.OK_CHARS + ":"]:
                raise ApiError("中継所のURLがおかしいです。https:// から始まるURLを入れてください")
            s["url"] = p[0] + "//" + p[2]
        if b.get("new") or not s["key"]:
            s["key"] = crypt.token(24)
        if "upd" in b:
            s["upd"] = bool(b["upd"])
            write(FILE, s)
            return self.info()
        if "on" in b:
            s["on"] = bool(b["on"])
        if s["on"] and not s["url"]:
            s["on"] = False
            raise ApiError("先に、中継所のURLを入れてください")
        write(FILE, s)
        self.note = ""
        self.cut()
        return self.info()

    async def show(self, req, uid):
        """Claudeに入れるURL。知っている人は操作できるので、パスワードを入れた管理者にだけ見せる"""
        if not self.s["url"] or not self.s["key"]:
            raise ApiError("先に、中継所のURLを入れてください", 409)
        return {"url": self.s["url"] + "/mcp/" + self.s["key"]}

    def pad(self):
        x = self.a.apps.on.get("pad") if self.a.apps else None
        if not x:
            raise ApiError("「コントローラー」のアプリがオフです", 409)
        return x

    # ===== つながり
    def cut(self):
        """いまのつながりを切る。待っている仕事ごとやめさせると、すぐに切れる"""
        self.up = False
        if self.w:
            self.w, t = None, self.w
            self.cutting = True
            t.cancel()

    async def run(self):
        n = 0
        while True:
            a = self.a
            if not self.s["on"] or not a.wlan_ok() or a.upd["state"] in ("work", "reboot") or self.renew == "確かめています":
                await asyncio.sleep(2)
                n = 0
                continue
            t = a.k.uptime
            self.cutting = False
            self.w = asyncio.create_task(self.talk())
            try:
                await self.w
            except asyncio.CancelledError:
                if not self.cutting:        # アプリごと止められた
                    raise
            except (OSError, asyncio.TimeoutError, EOFError, ValueError, MemoryError) as e:
                self.note = "つながりませんでした（%s）" % (str(e) or "返事がありません")
            self.w = None
            n = 0 if self.cutting or a.k.uptime - t > 60 else min(n + 1, 6)
            gc.collect()
            for _ in range(self.a.opt("relay_wait", 5) * (0 if self.cutting else 1 << n)):       # 5秒から、長くても約5分
                if not self.s["on"]:
                    break
                await asyncio.sleep(1)

    async def talk(self):
        scheme, _, host = self.s["url"].partition("://")
        host, _, port = host.partition(":")
        tls = scheme == "https"
        gc.collect()
        port = int(port) if port else 443 if tls else 80
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port, True, host) if tls else asyncio.open_connection(host, port), 25)
        beat = None
        try:
            nonce = crypt.token(16)
            key = self.s["key"]
            w.write(("GET /pico/%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\nX-Nonce: %s\r\nUser-Agent: jihanki-os\r\n\r\n"
                     % (crypt.sha(key), host, binascii.b2a_base64(os.urandom(16)).decode().strip(), nonce)).encode())
            await asyncio.wait_for(w.drain(), 15)
            line = await asyncio.wait_for(r.readline(), 15)
            if b" 101" not in line:
                raise OSError("中継所の返事: %s" % (line.split() + [b"", b""])[1].decode())
            while await asyncio.wait_for(r.readline(), 10) not in (b"\r\n", b""):
                pass
            self.up = True
            self.note = ""
            beat = asyncio.create_task(self.beat(w))
            await self.listen(r, w, key, nonce)
        finally:
            self.up = False
            if beat:
                beat.cancel()
                try:
                    w.write(frame(8, b"\x03\xe8"))     # 「切ります」と伝える
                except OSError:
                    pass
            w.close()

    async def beat(self, w):
        try:
            while True:
                await asyncio.sleep(self.a.opt("relay_ping", PING))
                w.write(frame(1, b"ping"))
                await w.drain()
        except OSError:
            pass

    async def listen(self, r, w, key, nonce):
        last = 0
        quiet = self.a.opt("relay_ping", PING) * 5 // 2
        while True:
            h = await asyncio.wait_for(r.readexactly(2), quiet)
            n = h[1] & 127
            if n > 126 or h[1] & 128:
                raise OSError("中継所の話し方がおかしいです")
            if n == 126:
                h2 = await asyncio.wait_for(r.readexactly(2), 10)
                n = h2[0] << 8 | h2[1]
            if n > 26_000:
                raise OSError("届いた命令が大きすぎます")
            b = await asyncio.wait_for(r.readexactly(n), 15) if n else b""
            op = h[0] & 15
            if op == 8:
                return
            if op == 9:
                w.write(frame(10, b))
                await w.drain()
            if op != 1 or b == b"pong":
                continue
            i = b.find(b" ")
            j = b.find(b" ", i + 1)
            if i != 64 or j < 0:
                continue
            num = b[i + 1:j]
            if not num.isdigit() or int(num) <= last or not crypt.same(crypt.hmac(key.encode(), nonce.encode() + b"\n" + num + b"\n" + b[j + 1:]), b[:64].decode()):
                self.a.k.log("warn", "中継所から、署名の合わない命令が来たので捨てました")
                continue
            last = int(num)
            out = json.dumps(await self.answer(last, b[j + 1:])).encode()
            w.write(frame(1, out))
            await w.drain()

    async def answer(self, n, b):
        try:
            b = json.loads(b)
            t = now()
            if t and abs(t - b["t"]) > OLD and b["do"] not in ("stop", "halt"):       # 止める命令だけは、遅れて届いても効かせる
                raise ApiError("命令が届くのが遅すぎたので、動かしませんでした")
            self.n += 1
            if b["do"] == "update":
                return {"n": n, "r": self.update()}
            p = self.pad()
            if b["do"] in ("press", "play", "run"):
                await p.ready()
            o = p.order(b, "relay")
            if b["do"] == "state":
                o["update"] = self.renew or "まだ頼まれていません"
            return {"n": n, "r": o}
        except ApiError as e:
            return {"n": n, "e": str(e)}
        except (KeyError, TypeError, ValueError, AttributeError):
            return {"n": n, "e": "命令の形がおかしいです"}

    def update(self):
        """更新を始める。入るのは、鍵の署名が合う新しい版だけ。HTTPSを2本つなぐとメモリが足りないので、確かめる間はここの通信を切る"""
        a = self.a
        if not self.s["upd"]:
            raise ApiError("「Claudeからの更新」がオフです。アプリの「Claudeとつなぐ」でオンにできます", 409)
        p = a.apps.on.get("pad")
        if p and p.now:
            raise ApiError("マクロが動いています。終わるか、止めてから更新してください", 409)
        a.idle()
        if a.refill or a.going or a.upd["state"] in ("work", "reboot"):
            raise ApiError("補充中か、更新の途中です。終わってからもう一度頼んでください", 409)
        if a.boot.is_trial or a.base.trial:
            raise ApiError("新しい版の動作確認中です。5分ほど待ってください", 409)
        base = a.update_base()

        async def go():
            await asyncio.sleep(2)          # 返事を送り終わってから
            self.renew = "確かめています"
            self.cut()
            await asyncio.sleep(1)
            gc.collect()
            try:
                x = (await a.look_new(base))["found"]
                if not x:
                    self.renew = "もう最新です（%s）" % a.ver["version"]
                elif p and p.now:
                    self.renew = "マクロが始まったので、更新をやめました"
                else:
                    a.k.log("info", "Claudeに頼まれて、%sに更新します" % x["version"])
                    await a.update_apply(Bare(), None)
                    self.renew = "%sに更新しています" % x["version"]
            except ApiError as e:
                self.renew = "更新できませんでした。" + str(e)
            except Exception as e:
                self.renew = "更新できませんでした（%r）" % e
        asyncio.create_task(go())
        return {"started": True, "now": a.ver["version"], "tell": "これから新しい版があるか確かめ、あれば入れて再起動する。数分つながらなくなる。5分ほど待ってから state を見て、version と update で結果を確かめる"}

    def stop(self):
        self.cut()

    def info(self):
        return {"on": self.s["on"], "url": self.s["url"], "up": self.up, "note": self.note, "n": self.n, "upd": self.s["upd"]}
