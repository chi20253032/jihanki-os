# コントローラー。画面、AI、マクロ、中継所からの入力を1か所で受け、安全チェックを通してから、C言語の芯へ渡す
# 決まり: Switchとつながっていれば、いつでも操作できる。止めるのは緊急停止だけで、解けるのはアプリでパスワードを入れた人だけ
# 芯（C言語）の「許可」は、つながっている間ずっと出しておく。通信が切れたら、ボタンははなすが、操作はやめない
import asyncio
import binascii
import gc
import json
import os
import sys
import time

from pad_keys import BTN, SYSTEM, TOTAL
from app_life import read, write
from kernel import JST, now
from web import ApiError

try:
    import jpad
except ImportError:
    jpad = None             # 土台5より前。画面には「土台を更新」と出す

OLD = "data/pad.json"       # 7.1まで。前の版に戻ったときのために、消さずに残す
FILE = "data/pad2.json"     # 設定と、マクロの名前や時間だけ。中身は1個ずつ DIR に置き、使うときだけ読む
DIR = "data/pad"
KEY = "data/padkey.json"    # Switchとの鍵。控えにも画面にも出さない
WHY = ("", "スマホの通信が切れたので、ボタンをはなしました", "OSが忙しくなりすぎたので、止めました", "Switchとの接続が切れたので、止めました", "マクロが終わりました", "緊急停止しました", "来るはずの振動が来なかったので、止めました", "止める合図の振動が来たので、止めました")
FROM = {"app": "アプリ", "ai": "自販機のAI", "relay": "Claude", "plan": "予約"}
MACROS = 60
LINE = 30           # 続けて動かせる数
LOOK = {"t": "jihanki", "c": ["#1a245c", "#ffffff", "#ff5f9e", "#ffd02f"], "size": 100, "pos": {}, "sw": True}
PARTS = ("zl", "zr", "mid", "ls", "abxy", "dpad", "rs")
HOLD = 2500         # スマホから何も来なくなっても、この時間（ミリ秒）は押したままにする。短い途切れでは、はなさない
TRY = 120           # Switchとの接続が切れたとき、つなぎ直しを続ける秒数


def clock(v):
    h, m = (int(x) for x in str(v).split(":"))
    if len(str(v)) != 5 or not 0 <= h < 24 or not 0 <= m < 60:
        raise ApiError("時刻がおかしいです")
    return v


def num(v, a, b, what):
    if isinstance(v, bool) or not isinstance(v, int) or not a <= v <= b:
        raise ApiError("%sは%d〜%dにしてください" % (what, a, b))
    return v


def lang(fn):
    """マクロを読む部品は、使うときだけ読みこみ、終わったら片付ける。ふだんのメモリを空けておくため"""
    m = __import__("pad_lang")
    try:
        return fn(m)
    except m.Bad as e:
        raise ApiError(str(e))
    finally:
        sys.modules.pop("pad_lang", None)


def color(v):
    v = str(v).lower()
    if len(v) != 7 or v[0] != "#" or [c for c in v[1:] if c not in "0123456789abcdef"]:
        raise ApiError("色がおかしいです")
    return v


def base_of():
    return {"stop": False, "macros": [], "sens": [100, 100], "turbo": [], "half": 50, "home": False, "how": "bt", "again": False, "look": dict(LOOK)}


class Main:
    title = "コントローラー"
    about = "Switchを操作します。緊急停止と、いまの様子もここで見られます"
    can = ("system",)

    def __init__(self, a):
        self.a = a
        self.load()
        self.hist = []
        self.now = None         # 動かしているマクロ [名前, 回数, 時間, だれ, 始めた時刻, 手順ごとの行番号]
        self.queue = []         # このあと続けて動かすマクロの番号
        self.who = "app"
        self.note = ""
        self.last = (0, 0)
        self.wired = None
        self.saved = None
        self.live = {}
        self.seen = None
        self.keep_on = False    # つないでおきたいか。「切る」を押すまでは、切れてもつなぎ直す
        self.cut = False        # 「切る」を押した。もう一度つなぐまでは、自分からはつながない
        self.lost = 0
        self.t_call = 0
        self.was_on = False     # 緊急停止したとき、つながっていた
        self.socks = 0
        self.owner = None       # いま画面から押している通信
        self.want = None        # 切れたとき、もう一度やり直すマクロ（「やり直す」をオンにしたときだけ）
        if jpad:
            jpad.begin()
            self.paint()
            if self.s["stop"]:
                jpad.stop()     # 緊急停止は、再起動しても続く

    # ===== 記録
    def log(self, who, what):
        self.hist = (self.hist + [{"t": now(), "w": FROM[who], "m": what[:60]}])[-50:]

    # ===== 保存。マクロの中身は1個ずつのファイル。全部をまとめてメモリに置かない
    def load(self):
        for d in ("data", DIR):
            try:
                os.mkdir(d)
            except OSError:
                pass
        try:
            os.stat(FILE)
            self.s = read(FILE, base_of())
        except OSError:                 # 7.1までの形から移す。元のファイルはそのまま残す
            o = read(OLD, {})
            self.s = base_of()
            for k in ("stop", "sens", "turbo", "half", "home", "how"):
                if k in o:
                    self.s[k] = o[k]
            self.s["again"] = bool(o.get("auto", {}).get("again"))
            for m in o.get("macros", ()):
                self.put_text(m["id"], m["x"])
                self.s["macros"].append({k: m[k] for k in ("id", "n", "ms", "by", "loops", "at")})
            o = None
            gc.collect()
            self.save()
        have = [m["id"] + ".txt" for m in self.s["macros"]]
        for f in os.listdir(DIR):       # 書きかけや、消し残しを片付ける
            if f not in have:
                os.remove(DIR + "/" + f)

    def save(self):
        write(FILE, self.s)

    def put_text(self, k, x):
        p = DIR + "/" + k
        with open(p + ".tmp", "w") as f:
            f.write(x)
        os.rename(p + ".tmp", p + ".txt")

    def text(self, m):
        try:
            with open(DIR + "/" + m["id"] + ".txt") as f:
                return f.read()
        except OSError:
            raise ApiError("マクロ「%s」の中身が読めません" % m["n"], 404)

    def drop(self, L):
        for m in L:
            self.s["macros"].remove(m)
            try:
                os.remove(DIR + "/" + m["id"] + ".txt")
            except OSError:
                pass
        self.save()

    def paint(self):
        """Switchの画面に出る色。次につないだときに変わる"""
        if hasattr(jpad, "color"):
            k = self.s["look"]
            jpad.color(binascii.unhexlify("".join(c[1:] for c in (k["c"] if k["sw"] else LOOK["c"]))))

    # ===== 安全チェック。どこから来ても、必ずここを通る
    def gate(self, who):
        if not jpad:
            raise ApiError("新しい土台に更新すると使えます", 409)
        st = jpad.state()
        if st[0] == 2:
            raise ApiError("緊急停止中です。アプリで解除してください", 409)
        if not self.open(st):
            raise ApiError("Switchとつながっていません。Switchの電源を入れて、「最後につないだSwitchにつなぐ」を押してください" if self.paired() else "まだSwitchとつないでいません", 409)

    def open(self, st):
        """つながっていれば、いつでも操作できるようにしておく"""
        if st[0] == 2 or st[2] != 3 and not (self.wired and self.wired.up):
            return False
        if st[0] == 0:
            jpad.allow(True)
            self.tune()
        return True

    def paired(self):
        return jpad.key() is not None or bool(read(KEY, {"k": ""})["k"])

    def call(self):
        """前のSwitchを呼ぶ。続けて呼びすぎない"""
        t = time.ticks_ms()
        if jpad.state()[2] in (0, 1) and jpad.key() and (not self.t_call or time.ticks_diff(t, self.t_call) > 4000):
            self.t_call = t
            jpad.link(2)

    async def ready(self):
        """操作の前に呼ぶ。切れていたら、前のSwitchにつないでから続ける"""
        if not jpad or self.s["stop"] or self.wired or self.cut or jpad.state()[2] == 3 or not self.paired():
            return
        await self.radio()
        self.keep_on = True
        self.lost = 0
        for _ in range(70):
            self.call()
            await asyncio.sleep_ms(100)
            if jpad.state()[2] == 3:
                return await asyncio.sleep_ms(300)      # Switchが受け取れるようになるまで、少し待つ

    def emergency(self, who="app"):
        if jpad:
            self.where()
            if not self.s["stop"]:
                self.was_on = jpad.state()[2] == 3 or self.keep_on
            jpad.stop()
        self.now = self.want = None
        self.queue = []
        self.s["stop"] = True
        self.a.sudo.clear()     # 解除のときは、必ずパスワードを入れ直す
        self.save()
        self.log(who, "緊急停止")
        self.a.k.log("warn", "コントローラーを緊急停止しました（%s）" % FROM[who])

    def where(self, s=None):
        """マクロが途中で止まった場所を、画面に残す"""
        s = s or jpad.state()
        if not self.now or s[1] == 4:
            return
        n, loops, ln = self.now[0], self.now[1], self.now[5]
        i = min(s[9], len(ln) // 2 - 1) * 2
        self.note = "「%s」%sの%d行目で止まりました" % (n, "%d回目" % (loops - s[10] + 1) if loops > 1 and 0 < s[10] <= loops else "", ln[i] | ln[i + 1] << 8)
        if self.queue:
            self.note += "。このあとの%d個は動かしていません" % len(self.queue)

    def halt(self):
        self.where()
        jpad.halt()
        self.now = self.want = None
        self.queue = []
        self.tune()

    def play(self, name, prog, loops, who):
        body, t, ln = prog
        self.gate(who)
        if t * loops > TOTAL:
            raise ApiError("全部で2時間までにしてください")
        if not jpad.play(body, loops):
            raise ApiError("始められませんでした", 409)
        self.now = [name, loops, t * loops, who, time.ticks_ms(), ln]
        self.note = ""
        self.log(who, name + (" %d回" % loops if loops > 1 else ""))

    def build(self, text):
        return lang(lambda m: m.build(str(text), self.s["home"], hasattr(jpad, "felt")))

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
        self.play("%s" % keys, self.build(t), n, who)

    def macro_put(self, b, who):
        n = " ".join(str(b.get("n", "")).split())
        if not 1 <= len(n) <= 20:
            raise ApiError("名前は1〜20文字で入れてください")
        text = str(b.get("x", "")).strip()
        t = self.build(text)[1]
        L = self.s["macros"]
        x = next((m for m in L if m["id"] == b.get("id") or (who != "app" and m["n"] == n)), None)
        if x is None:
            if len(L) >= MACROS:
                raise ApiError("マクロは%d個までです" % MACROS)
            x = {"id": "p%d" % (max([int(m["id"][1:]) for m in L] or [0]) + 1), "at": None}
            L.append(x)
        self.put_text(x["id"], text)
        x.update({"n": n, "ms": t, "by": FROM[who], "loops": num(b.get("loops", x.get("loops", 1)), 1, 1000, "回数")})
        if who == "app" and "at" in b:         # 時刻の予約は、アプリからだけ
            x["at"] = clock(b["at"]) if b["at"] else None
        self.save()
        self.log(who, "マクロ「%s」を保存" % n)
        return x

    # ===== 画面からの操作
    def routes(self):
        return {"GET /api/pad": (self.get, 2), "POST /api/admin/pad": (self.do, 2), "WS /api/pad/ws": (self.sock, 2)}

    def live_in(self, b):
        """画面のボタンとスティック。いま押している全部が、毎回届く。空なら、全部はなす"""
        keys = b.get("b", ())
        s = [num(v, -100, 100, "スティック") for v in b.get("s", (0, 0, 0, 0))]
        if len(s) != 4:
            raise ApiError("スティックがおかしいです")
        if not keys and not any(s):
            if not jpad.state()[8]:         # マクロは止めない
                jpad.halt()
                self.tune()
            return
        x = 0
        for v in keys:
            x |= 1 << BTN[v]
        if x & SYSTEM and not self.s["home"]:
            raise ApiError("HOMEと撮影ボタンは、設定で許すと使えます", 409)
        if self.keep_on and not self.wired and not self.s["stop"] and jpad.state()[2] != 3:
            self.call()
        self.gate("app")
        for i in range(4):
            s[i] = max(-100, min(100, s[i] * self.s["sens"][i // 2] // 100))
        if not jpad.live(x, s[0], s[1], s[2], s[3], HOLD):
            raise ApiError("マクロが動いています", 409)

    async def sock(self, req, uid):
        if not jpad:
            raise ApiError("新しい土台に更新すると使えます", 409)
        if self.socks >= 3:
            raise ApiError("コントローラーの画面を開きすぎています", 503)
        return self.talk

    async def talk(self, w):
        """画面とつなぎっぱなしで話す。1通は {"n": 番号, "b": [ボタン], "s": [スティック]}。返事は番号と、だめだった理由"""
        self.socks += 1
        old = None
        at = 0
        try:
            while True:
                m = json.loads(await w.recv(25))
                n = m["n"]
                e = ""
                if "b" in m:
                    k = m["b"]
                    t = time.ticks_ms()
                    if k != old:                    # まとめて届いても、押してはなすまでがSwitchに伝わるようにする。スティックは待たせない
                        d = time.ticks_diff(t, at)
                        if old and 0 <= d < 32:
                            await asyncio.sleep_ms(32 - d)
                        old = k
                        at = time.ticks_ms()
                    try:
                        self.live_in(m)
                        self.owner = w if m["b"] or any(m["s"]) else None
                    except ApiError as x:
                        e = x.msg
                w.send(json.dumps({"n": n, "e": e}).encode())
                await w.w.drain()
        except (KeyError, TypeError, AttributeError):
            raise ValueError("コントローラーの通信の形がおかしいです")
        finally:
            self.socks -= 1
            if self.owner is w:             # 押したまま切れた。すぐつなぎ直してくるので、HOLDの間は待つ
                self.owner = None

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
        if k in ("release", "link", "wired", "set", "macro", "macro_del") and not self.a.has_sudo(req):
            raise ApiError("sudo", 428)
        if k == "release":              # 解けるのは、ここだけ。止まっていたマクロは、勝手には続けない
            if not self.s["stop"]:
                return self.view()
            jpad.reset()
            self.s["stop"] = False
            self.save()
            self.log("app", "緊急停止を解除")
            if self.was_on and not self.cut and not self.wired and self.paired():     # 止まっている間に切れていても、またつなぐ。マクロは続けない
                self.keep_on = True             # あとは見張り（run）が呼ぶ
                self.lost = self.t_call = 0
            self.was_on = False
        elif k == "halt":
            self.halt()
        elif k == "text":
            return {"x": self.text(self.find(b["id"]))}
        elif k in ("felt", "raw"):
            return self.waves(k, b.get("from", 0))
        elif k == "live":               # 専用の通信が使えないときの、予備の道
            self.live_in(b)
            return {"ok": True}
        elif k == "press":
            await self.ready()
            self.press(b, "app")
        elif k == "macro":
            self.macro_put(b, "app")
        elif k == "macro_del":
            self.drop([self.find(v) for v in (b["ids"] if "ids" in b else [b["id"]])])
        elif k == "try":
            body, t, _ = self.build(b["x"])
            return lang(lambda m: {"steps": m.tell(body), "ms": t, "n": m.count(body)})
        elif k == "run":
            await self.ready()
            self.run_many(b["ids"], "app") if "ids" in b else self.run_macro(b["id"], b.get("loops"), "app")
        elif k == "link":
            await self.radio()
            on = b.get("on", True)
            self.saved = None
            self.keep_on = False
            self.cut = not on
            if not jpad.link(1 if on else 0):
                raise ApiError("無線の準備ができませんでした。もう一度押してください", 409)
        elif k == "again":
            if not self.paired():
                raise ApiError("前につないだSwitchがありません", 409)
            await self.radio()
            self.cut = False
            self.keep_on = True
            self.lost = self.t_call = 0
            self.call()
        elif k == "wired":
            await self.wire(bool(b["on"]))
        elif k == "set":
            if "sens" in b:
                self.s["sens"] = [num(v, 20, 200, "感度") for v in b["sens"]][:2]
                if len(self.s["sens"]) != 2:
                    raise ApiError("感度がおかしいです")
            if "turbo" in b:
                self.s["turbo"] = [v for v in b["turbo"] if v in BTN and not 1 << BTN[v] & SYSTEM]
            if "half" in b:
                self.s["half"] = num(b["half"], 20, 1000, "連射の間")
            if "home" in b:
                self.s["home"] = bool(b["home"])
            if "again" in b:
                self.s["again"] = bool(b["again"])
            if "look" in b:
                x = b["look"]
                pos = {k: [num(v, -40, 40, "ずらす量") for v in x["pos"][k]][:2] for k in PARTS if len(x.get("pos", {}).get(k, ())) == 2}
                c = [color(v) for v in x["c"]]
                if len(c) != 4:
                    raise ApiError("色がおかしいです")
                self.s["look"] = {"t": str(x["t"])[:12], "c": c, "size": num(x["size"], 80, 130, "大きさ"), "pos": pos, "sw": bool(x["sw"])}
                self.paint()
            self.save()
            self.tune()
        else:
            raise ApiError("その操作はありません", 404)
        return self.view()

    def run_macro(self, k, loops, who):
        m = self.find(k)
        self.play(m["n"], self.build(self.text(m)), num(loops or m["loops"], 1, 1000, "回数"), who)
        self.queue = []
        self.want = (m["id"], loops or m["loops"], who) if self.s["again"] else None

    def run_many(self, L, who):
        """いくつかのマクロを、順番に続けて動かす。どれかが途中で止まったら、そこでやめる"""
        if not isinstance(L, list) or not 1 <= len(L) <= LINE:
            raise ApiError("続けて動かせるのは1〜%d個です" % LINE)
        L = [self.find(v)["id"] for v in L]
        self.run_macro(L[0], None, who)
        self.want = None
        self.queue = L[1:]
        self.who = who

    def follow(self):
        q, w = self.queue, self.who
        try:
            self.run_macro(q[0], None, w)
            self.want = None
            self.queue = q[1:]
        except ApiError as e:
            self.queue = []
            self.note = "続きを動かせませんでした。" + str(e)
            self.log(w, self.note)

    def waves(self, k, n):
        """Switchから来た振動。felt は [番号, 何ミリ秒前, 長さ(ミリ秒), 強さ(0〜100), 高い音, 低い音]。raw は届いた形のままで、10バイトずつ [時刻の下16ビット, 左右4バイトずつ]"""
        if not hasattr(jpad, k):
            raise ApiError("新しい土台に更新すると使えます", 409)
        n = num(n, 0, 1 << 30, "番号")
        if k == "felt":
            return {"n": jpad.state()[13], "rows": jpad.felt(n)}
        n, t, d = jpad.raw(n)
        return {"n": n, "t": t, "d": binascii.b2a_base64(d).decode().strip()}

    def tune(self):
        v = 0
        for k in self.s["turbo"]:
            v |= 1 << BTN[k]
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
                if s[1] in (1, 2, 3) and s[1] != self.last[1] and not (s[1] == 3 and self.cut):
                    self.log("app", WHY[s[1]])
                self.last = (s[0], s[1])
            if s[2] == 3:
                if self.lost:
                    self.log("app", "Switchとつながり直しました")
                self.lost = 0
                self.keep_on = True
            elif self.keep_on and not self.wired and not self.s["stop"]:      # 緊急停止の間は呼ばない。つなぎたいことは覚えておく
                self.lost += 1
                if self.lost > TRY:
                    self.keep_on = False
                    self.lost = 0
                    self.log("app", "Switchが見つからないので、呼ぶのをやめました")
                else:
                    self.call()
            if self.now and not s[8]:
                n, who = self.now[0], self.now[3]
                self.where(s)
                self.now = None
                self.tune()
                if s[1] == 4:
                    self.log(who, "%s が終わりました" % n)
                    self.want = None
                    if self.queue:
                        self.follow()
                else:
                    if s[1] in (6, 7):
                        self.log(who, WHY[s[1]])
                        self.want = None
                    self.queue = []
            if s[8] or s[2]:
                self.a.used()           # 操作中は、おやすみに入らない
            k = jpad.key()
            if s[2] == 3 and k and k != self.saved:
                self.saved = k
                x = binascii.hexlify(k).decode()
                if read(KEY, {"k": ""})["k"] != x:
                    write(KEY, {"k": x})
            self.open(jpad.state())
            self.timer()
            await asyncio.sleep(1)

    def timer(self):
        """時刻の予約と、やり直し。予約は、時刻を入れたマクロだけ。やり直しは、設定でオンにしたときだけ"""
        t = now()
        if not t or self.now or self.s["stop"]:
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
                self.halt()
            self.log(who, "マクロをやめました")
        elif k == "press":
            self.press(b, who)
        elif k == "play":
            self.play("その場の操作", self.build(b.get("text")), num(b.get("times", 1), 1, 1000, "回数"), who)
        elif k == "try":
            body, t, _ = self.build(b.get("text"))
            return {"steps": lang(lambda m: m.tell(body, 30)), "seconds": t / 1000}
        elif k == "save":
            x = self.macro_put({"n": b.get("name"), "x": b.get("text"), "loops": b.get("times", 1)}, who)
            return {"saved": x["n"], "seconds": x["ms"] / 1000}
        elif k == "run":
            self.run_many(b["names"], who) if b.get("names") else self.run_macro(b.get("name"), b.get("times"), who)
        elif k == "macros":
            return {"macros": [{"name": m["n"], "seconds": m["ms"] / 1000, "by": m["by"]} for m in self.s["macros"]]}
        elif k == "read":
            return {"name": b.get("name"), "text": self.text(self.find(b.get("name")))}
        elif k == "delete":
            L = [self.find(v) for v in b["names"]]
            self.drop(L)
            self.log(who, "マクロを%d個消しました" % len(L))
            return {"deleted": [m["n"] for m in L], "left": len(self.s["macros"])}
        elif k in ("felt", "raw"):
            return self.waves(k, b.get("from", 0))
        else:
            raise ApiError("その操作はありません", 404)
        v = self.view()
        return {"mode": v["mode"], "link": v["link"], "running": v["run"], "next": v["next"], "note": v["note"] or v["why"], "version": self.a.ver["version"], "history": ["%s: %s" % (h["w"], h["m"]) for h in self.hist[-8:]]}

    def keep(self):
        """スマホに取る控えに入れる分。Switchとの鍵は入れない。戻せる大きさに収まる分だけ"""
        out = []
        n = 30_000
        for m in self.s["macros"]:
            n -= os.stat(DIR + "/" + m["id"] + ".txt")[6]
            if n < 0:
                break
            out.append(dict(m, x=self.text(m)))
        return out

    def dump(self, path):
        """毎日の控え。1行に1個ずつ書くので、たくさんあってもメモリを使わない"""
        with open(path, "w") as f:
            for m in self.s["macros"]:
                json.dump(dict(m, x=self.text(m)), f)
                f.write("\n")

    def undump(self, path):
        with open(path) as f:
            self.put_all(f)

    def put_all(self, L):
        self.drop(list(self.s["macros"]))
        for m in L:
            if len(self.s["macros"]) >= MACROS:
                break
            try:
                if isinstance(m, str):
                    m = json.loads(m)
                n, x, k = str(m["n"])[:20], str(m["x"]), int(m["loops"])
                o = {"id": "p%d" % (len(self.s["macros"]) + 1), "n": n, "ms": lang(lambda q: q.build(x, True, hasattr(jpad, "felt")))[1], "by": str(m["by"])[:10], "loops": max(1, min(1000, k)), "at": clock(m["at"]) if m["at"] else None}
                self.put_text(o["id"], x)
                self.s["macros"].append(o)
            except (KeyError, TypeError, ValueError, ApiError):
                pass
        self.save()

    def brief(self):
        """どの画面にも出す分"""
        s = jpad.state() if jpad else (0, 0, 0)
        if jpad and s[0] == 0 and self.open(s):
            s = jpad.state()
        return {"m": 2 if self.s["stop"] else s[0], "l": 3 if self.wired and self.wired.up else s[2], "r": self.now[0] if self.now else None}

    def view(self):
        s = self.s
        o = {"base": bool(jpad), "stop": s["stop"], "macros": s["macros"], "sens": s["sens"], "turbo": s["turbo"], "half": s["half"], "home": s["home"], "again": s["again"], "look": s["look"], "max": MACROS, "feel": hasattr(jpad, "felt"), "hist": self.hist[-30:], "note": self.note,
             "next": [m["n"] for v in self.queue for m in s["macros"] if m["id"] == v]}
        if not jpad:
            o.update({"mode": "緊急停止" if s["stop"] else "つないでいません", "m": 2 if s["stop"] else 0, "link": "使えません", "l": 0, "why": "", "run": None, "b": [], "s": (0, 0, 0, 0), "wired": False, "paired": False, "sent": 0, "player": 0})
            return o
        self.open(jpad.state())
        x = jpad.state()
        run = None
        if self.now and x[8]:
            run = {"n": self.now[0], "left": x[10], "loops": self.now[1], "sec": max(0, (self.now[2] - time.ticks_diff(time.ticks_ms(), self.now[4])) // 1000)}
        w = self.wired
        o.update({"m": x[0], "mode": ("つないでいません", "操作できます", "緊急停止")[x[0]], "l": 3 if w and w.up else x[2], "link": ("有線でつながっています" if w.up else "ケーブルを待っています") if w else ("つないでいません", "Switchを待っています", "つないでいます", "つながっています")[x[2]],
                  "why": WHY[x[1]], "run": run, "b": [k for k, n in BTN.items() if x[6] >> n & 1], "s": x[7], "wired": bool(w), "paired": self.paired(), "sent": w.n if w else x[4], "player": x[5]})
        return o

    def stop(self):
        """アプリをオフにするとき"""
        if jpad:
            jpad.allow(False)

    def info(self):
        return self.brief()
