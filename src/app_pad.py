# コントローラー。画面、AI、マクロ、中継所からの入力を1か所で受け、安全チェックを通してから、C言語の芯へ渡す
# 決まり: 状態は「待機」「操作許可」「緊急停止」。緊急停止を解けるのは、アプリでパスワードを入れた人だけ
import asyncio
import binascii
import os
import time

import pad_lang
from app_life import read, write
from kernel import JST, now, today
from web import ApiError

try:
    import jpad
except ImportError:
    jpad = None             # 土台5より前。画面には「土台を更新」と出す

FILE = "data/pad.json"
KEY = "data/padkey.json"    # Switchとの鍵。控えにも画面にも出さない
WHY = ("", "通信が途絶えたので、全部はなしました", "OSが忙しくなりすぎたので、止めました", "Switchとの接続が切れたので、止めました", "マクロが終わりました", "緊急停止しました")
FROM = {"app": "アプリ", "ai": "自販機のAI", "relay": "Claude", "plan": "予約"}
MACROS = 30


def clock(v):
    h, m = (int(x) for x in str(v).split(":"))
    if len(str(v)) != 5 or not 0 <= h < 24 or not 0 <= m < 60:
        raise ApiError("時刻がおかしいです")
    return v


def num(v, a, b, what):
    if isinstance(v, bool) or not isinstance(v, int) or not a <= v <= b:
        raise ApiError("%sは%d〜%dにしてください" % (what, a, b))
    return v


class Main:
    title = "コントローラー"
    about = "Switchを操作します。緊急停止と、いまの様子もここで見られます"
    can = ("system",)

    def __init__(self, a):
        self.a = a
        self.s = read(FILE, {"stop": False, "macros": [], "sens": [100, 100], "turbo": [], "half": 50, "home": False, "how": "bt",
                             "auto": {"on": False, "from": "00:00", "to": "23:59", "max": 60, "again": False}, "used": ["", 0]})
        self.hist = []
        self.now = None         # 動かしているマクロ [名前, 回数, 時間, だれ, 始めた時刻]
        self.note = ""
        self.last = (0, 0)
        self.wired = None
        self.saved = None
        self.live = {}
        self.seen = None
        self.want = None        # 切れたとき、もう一度やり直すマクロ（「やり直す」をオンにしたときだけ）
        if jpad:
            jpad.begin()
            if self.s["stop"]:
                jpad.stop()     # 緊急停止は、再起動しても続く

    # ===== 記録
    def log(self, who, what):
        self.hist = (self.hist + [{"t": now(), "w": FROM[who], "m": what[:60]}])[-50:]

    def save(self):
        write(FILE, self.s)

    # ===== 安全チェック。どこから来ても、必ずここを通る
    def gate(self, who):
        if not jpad:
            raise ApiError("新しい土台に更新すると使えます", 409)
        st = jpad.state()
        if st[0] == 2:
            raise ApiError("緊急停止中です。アプリで解除してください", 409)
        if st[2] != 3 and not (self.wired and self.wired.up):
            raise ApiError("Switchとつながっていません", 409)
        if st[0] == 1:
            return
        if who != "app" and self.auto_ok():
            jpad.allow(True)
            self.log(who, "おまかせモードで操作を始めました")
            return
        raise ApiError("「操作許可」を押してください", 409)

    def auto_ok(self):
        o = self.s["auto"]
        if not o["on"]:
            return False
        if self.s["used"][0] == today() and self.s["used"][1] >= o["max"] * 60:
            return False
        t = now()
        if not t:
            return False
        g = time.gmtime(t + JST)
        h = "%02d:%02d" % (g[3], g[4])
        return o["from"] <= h <= o["to"] if o["from"] <= o["to"] else h >= o["from"] or h <= o["to"]

    def emergency(self, who="app"):
        if jpad:
            jpad.stop()
        self.now = self.want = None
        self.s["stop"] = True
        self.a.sudo.clear()     # 解除のときは、必ずパスワードを入れ直す
        self.save()
        self.log(who, "緊急停止")
        self.a.k.log("warn", "コントローラーを緊急停止しました（%s）" % FROM[who])

    def play(self, name, body, t, loops, who):
        self.gate(who)
        if t * loops > pad_lang.TOTAL:
            raise ApiError("全部で2時間までにしてください")
        if not jpad.play(body, loops):
            raise ApiError("始められませんでした", 409)
        self.now = [name, loops, t * loops, who, time.ticks_ms()]
        self.log(who, name + (" %d回" % loops if loops > 1 else ""))

    def build(self, text):
        try:
            return pad_lang.build(str(text), self.s["home"])
        except pad_lang.Bad as e:
            raise ApiError(str(e))

    def find(self, k):
        k = str(k or "")
        for m in self.s["macros"]:
            if m["id"] == k or m["n"] == k:
                return m
        raise ApiError("そのマクロはありません", 404)

    def press(self, b, who):
        """単発。{"keys": "L+A", "sec": 0.1, "times": 3, "gap": 0.1} """
        n = num(b.get("times", 1), 1, 1000, "回数")
        keys = str(b.get("keys") or "").replace(" ", "")
        if not keys or "\n" in keys or ";" in keys:
            raise ApiError("ボタンを選んでください")
        t = "%s %s\n" % (keys, b.get("sec", .1))
        if n > 1:
            t += "wait %s" % max(.02, float(b.get("gap", .1)))
        body, ms = self.build(t)
        self.play("%s" % keys, body, ms, n, who)

    def macro_put(self, b, who):
        n = " ".join(str(b.get("n", "")).split())
        if not 1 <= len(n) <= 20:
            raise ApiError("名前は1〜20文字で入れてください")
        text = str(b.get("x", "")).strip()
        body, t = self.build(text)
        L = self.s["macros"]
        x = next((m for m in L if m["id"] == b.get("id") or (who != "app" and m["n"] == n)), None)
        if x is None:
            if len(L) >= MACROS:
                raise ApiError("マクロは%d個までです" % MACROS)
            x = {"id": "p%d" % (max([int(m["id"][1:]) for m in L] or [0]) + 1), "at": None}
            L.append(x)
        x.update({"n": n, "x": text, "ms": t, "by": FROM[who], "loops": num(b.get("loops", x.get("loops", 1)), 1, 1000, "回数")})
        if who == "app" and "at" in b:         # 時刻の予約は、アプリからだけ
            x["at"] = clock(b["at"]) if b["at"] else None
        self.save()
        self.log(who, "マクロ「%s」を保存" % n)
        return x

    # ===== 画面からの操作
    def routes(self):
        return {"GET /api/pad": (self.get, 2), "POST /api/admin/pad": (self.do, 2)}

    async def get(self, req, uid):
        return self.view()

    async def do(self, req, uid):
        b = req.body
        k = b["do"]
        if k == "stop":
            self.emergency()
            return self.view()
        if not jpad:
            raise ApiError("新しい土台に更新すると使えます", 409)
        if k in ("release", "allow", "link", "again", "wired", "set", "auto", "macro", "macro_del") and not self.a.has_sudo(req):
            raise ApiError("sudo", 428)
        if k == "release":              # 解けるのは、ここだけ。戻る先は「待機」で、許可はもう一度押す
            if not self.s["stop"]:
                return self.view()
            jpad.reset()
            self.s["stop"] = False
            self.save()
            self.log("app", "緊急停止を解除")
        elif k == "allow":
            if not jpad.allow(True):
                raise ApiError("緊急停止中です。先に解除してください", 409)
            self.tune()
            self.log("app", "操作許可")
        elif k == "idle":
            if jpad.state()[0] == 1:
                jpad.allow(False)
            self.now = self.want = None
            self.log("app", "待機にしました")
        elif k == "halt":
            jpad.halt()
            self.now = self.want = None
            self.tune()
        elif k == "live":               # 押している間だけ、0.2秒ごとに送られてくる
            self.gate("app")
            x = 0
            for v in b.get("b", []):
                x |= 1 << pad_lang.BTN[v]
            if x & pad_lang.SYSTEM and not self.s["home"]:
                raise ApiError("HOMEと撮影ボタンは、設定で許すと使えます", 409)
            s = [num(v, -100, 100, "スティック") for v in b.get("s", (0, 0, 0, 0))]
            if len(s) != 4:
                raise ApiError("スティックがおかしいです")
            for i in range(4):
                s[i] = max(-100, min(100, s[i] * self.s["sens"][i // 2] // 100))
            if not jpad.live(x, s[0], s[1], s[2], s[3], 500):
                raise ApiError("マクロが動いています", 409)
            return {"ok": True}
        elif k == "press":
            self.press(b, "app")
        elif k == "macro":
            self.macro_put(b, "app")
        elif k == "macro_del":
            x = self.find(b["id"])
            self.s["macros"].remove(x)
            self.save()
        elif k == "try":
            body, t = self.build(b["x"])
            return {"steps": pad_lang.tell(body), "ms": t, "n": len(body) // 9}
        elif k == "run":
            self.run_macro(b["id"], b.get("loops"), "app")
        elif k == "link":
            await self.radio()
            self.saved = None
            if not jpad.link(1 if b.get("on", True) else 0):
                raise ApiError("無線の準備ができませんでした。もう一度押してください", 409)
        elif k == "again":
            await self.radio()
            if not jpad.link(2):
                raise ApiError("前につないだSwitchがありません", 409)
        elif k == "wired":
            await self.wire(bool(b["on"]))
        elif k == "set":
            if "sens" in b:
                self.s["sens"] = [num(v, 20, 200, "感度") for v in b["sens"]][:2]
                if len(self.s["sens"]) != 2:
                    raise ApiError("感度がおかしいです")
            if "turbo" in b:
                self.s["turbo"] = [v for v in b["turbo"] if v in pad_lang.BTN and not 1 << pad_lang.BTN[v] & pad_lang.SYSTEM]
            if "half" in b:
                self.s["half"] = num(b["half"], 20, 1000, "連射の間")
            if "home" in b:
                self.s["home"] = bool(b["home"])
            self.save()
            self.tune()
        elif k == "auto":
            self.s["auto"] = {"on": bool(b.get("on")), "from": clock(b["from"]), "to": clock(b["to"]), "max": num(b["max"], 1, 1440, "1日の合計（分）"), "again": bool(b.get("again"))}
            self.save()
        else:
            raise ApiError("その操作はありません", 404)
        return self.view()

    def run_macro(self, k, loops, who):
        m = self.find(k)
        body, t = self.build(m["x"])
        self.play(m["n"], body, t, num(loops or m["loops"], 1, 1000, "回数"), who)
        self.want = (m["id"], loops or m["loops"], who) if self.s["auto"]["again"] else None

    def tune(self):
        v = 0
        for k in self.s["turbo"]:
            v |= 1 << pad_lang.BTN[k]
        jpad.turbo(v, self.s["half"])

    # ===== つなぐ
    async def radio(self):
        if self.wired:
            raise ApiError("先に有線をオフにしてください", 409)
        if self.a.lock.locked():
            raise ApiError("商品を出し終わってから、もう一度押してください", 409)
        x = read(KEY, {"k": ""})["k"]
        jpad.bt(binascii.unhexlify(x) if x else None)
        for _ in range(60):
            if jpad.state()[3]:
                return
            await asyncio.sleep_ms(100)
        raise ApiError("無線の準備ができませんでした。もう一度押してください", 409)

    async def wire(self, on):
        if on and not self.wired:
            if jpad.state()[2]:
                jpad.link(0)
            import usb_pad
            self.wired = usb_pad.Wired(jpad)
            self.wired.start()
        elif not on and self.wired:
            jpad.allow(False)
            self.wired.stop()
            self.wired = None

    # ===== 見張り
    async def run(self):
        if not jpad:
            return
        while True:
            jpad.feed()
            s = jpad.state()
            if s[1] != self.last[1] or s[0] != self.last[0]:
                if s[1] in (1, 2, 3) and s[1] != self.last[1]:
                    self.log("app", WHY[s[1]])
                    if self.now:
                        self.note = "「%s」の途中で止まりました" % self.now[0]
                self.last = (s[0], s[1])
            if self.now and not s[8]:
                n, _, _, who, _ = self.now
                if s[1] == 4:
                    self.log(who, "%s が終わりました" % n)
                    self.want = None
                self.now = None
                self.tune()
            if s[8] or s[2]:
                self.a.used()           # 操作中は、おやすみに入らない
            if self.s["auto"]["on"] and s[8]:
                u = self.s["used"]
                if u[0] != today():
                    self.s["used"] = u = [today(), 0]
                u[1] += 1
                if u[1] % 60 == 0:
                    self.save()
                if u[1] >= self.s["auto"]["max"] * 60 and self.now and self.now[3] != "app":
                    jpad.allow(False)
                    self.now = self.want = None
                    self.log("plan", "今日の合計の時間になったので、止めました")
            k = jpad.key()
            if s[2] == 3 and k and k != self.saved:
                self.saved = k
                x = binascii.hexlify(k).decode()
                if read(KEY, {"k": ""})["k"] != x:
                    write(KEY, {"k": x})
            self.timer()
            await asyncio.sleep(1)

    def timer(self):
        """時刻の予約と、やり直し。どちらも、おまかせモードとその設定がオンのときだけ"""
        t = now()
        if not t or not self.auto_ok() or self.now or self.s["stop"]:
            self.seen = (t + JST) // 60 if t else None
            return
        n = (t + JST) // 60
        if self.seen is not None and n != self.seen:
            g = time.gmtime(n * 60)
            at = "%02d:%02d" % (g[3], g[4])
            for m in self.s["macros"]:
                if m["at"] == at:
                    self.attempt(m["id"], None, "plan")
                    break
        self.seen = n
        if self.want and not self.now and jpad.state()[2] == 3:
            w, self.want = self.want, None
            self.attempt(*w)

    def attempt(self, *w):
        try:
            self.run_macro(*w)
        except ApiError as e:
            self.log("plan", str(e))

    # ===== AIと中継所。緊急停止はできるが、解除と設定はできない
    def order(self, b, who):
        k = b.get("do")
        if k == "state":
            pass
        elif k == "stop":
            self.emergency(who)
        elif k == "halt":
            if jpad:
                jpad.halt()
            self.now = self.want = None
            self.log(who, "マクロをやめました")
        elif k == "press":
            self.press(b, who)
        elif k == "play":
            body, t = self.build(b.get("text"))
            self.play("その場の操作", body, t, num(b.get("times", 1), 1, 1000, "回数"), who)
        elif k == "try":
            body, t = self.build(b.get("text"))
            return {"steps": pad_lang.tell(body, 30), "seconds": t / 1000}
        elif k == "save":
            x = self.macro_put({"n": b.get("name"), "x": b.get("text"), "loops": b.get("times", 1)}, who)
            return {"saved": x["n"], "seconds": x["ms"] / 1000}
        elif k == "run":
            self.run_macro(b.get("name"), b.get("times"), who)
        elif k == "macros":
            return {"macros": [{"name": m["n"], "seconds": m["ms"] / 1000, "text": m["x"]} for m in self.s["macros"]]}
        else:
            raise ApiError("その操作はありません", 404)
        v = self.view()
        return {"mode": v["mode"], "link": v["link"], "running": v["run"], "note": v["why"], "history": ["%s: %s" % (h["w"], h["m"]) for h in self.hist[-8:]]}

    def keep(self):
        """控えに入れる分。Switchとの鍵は入れない"""
        return self.s["macros"]

    def put_all(self, L):
        out = []
        for m in L[:MACROS] if isinstance(L, list) else []:
            try:
                n, x, k = str(m["n"])[:20], str(m["x"]), int(m["loops"])
                out.append({"id": "p%d" % (len(out) + 1), "n": n, "x": x, "ms": pad_lang.build(x, True)[1], "by": str(m["by"])[:10], "loops": max(1, min(1000, k)), "at": clock(m["at"]) if m["at"] else None})
            except (KeyError, TypeError, ValueError, ApiError):
                pass
        self.s["macros"] = out
        self.save()

    def brief(self):
        """どの画面にも出す分"""
        s = jpad.state() if jpad else (0, 0, 0)
        return {"m": 2 if self.s["stop"] else s[0], "l": 3 if self.wired and self.wired.up else s[2], "r": self.now[0] if self.now else None}

    def view(self):
        s = self.s
        o = {"base": bool(jpad), "stop": s["stop"], "macros": s["macros"], "sens": s["sens"], "turbo": s["turbo"], "half": s["half"], "home": s["home"], "auto": s["auto"],
             "used": s["used"][1] // 60 if s["used"][0] == today() else 0, "hist": self.hist[-30:], "note": self.note}
        if not jpad:
            o.update({"mode": "緊急停止" if s["stop"] else "待機", "m": 2 if s["stop"] else 0, "link": "使えません", "l": 0, "why": "", "run": None, "b": [], "s": (0, 0, 0, 0), "wired": False, "paired": False, "sent": 0, "player": 0})
            return o
        x = jpad.state()
        run = None
        if self.now and x[8]:
            run = {"n": self.now[0], "left": x[10], "loops": self.now[1], "sec": max(0, (self.now[2] - time.ticks_diff(time.ticks_ms(), self.now[4])) // 1000)}
        w = self.wired
        o.update({"m": x[0], "mode": ("待機", "操作許可", "緊急停止")[x[0]], "l": 3 if w and w.up else x[2], "link": ("有線でつながっています" if w.up else "ケーブルを待っています") if w else ("つないでいません", "Switchを待っています", "つないでいます", "つながっています")[x[2]],
                  "why": WHY[x[1]], "run": run, "b": [k for k, n in pad_lang.BTN.items() if x[6] >> n & 1], "s": x[7], "wired": bool(w), "paired": jpad.key() is not None or bool(read(KEY, {"k": ""})["k"]), "sent": w.n if w else x[4], "player": x[5]})
        return o

    def stop(self):
        """アプリをオフにするとき"""
        if jpad:
            jpad.allow(False)

    def info(self):
        return self.brief()
