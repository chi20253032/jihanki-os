# 外へのお知らせ。無料の通知サービス ntfy を使い、家の外のスマホにも届ける。最初はオフ
# 送るのは「2列目が売り切れました」のような出来事だけ。人の名前と、もらった商品は送らない
import asyncio

import crypt
import updater
from app_life import read, write
from kernel import today
from web import ApiError

FILE = "data/push.json"
KINDS = {"empty": "売り切れ", "jam": "詰まり", "update": "更新の失敗", "stop": "止まって再起動", "rule": "自動化から"}
DAY = 60                # 1日に送る数の上限（サービスの上限は250通）


class Main:
    title = "外へのお知らせ"
    about = "売り切れや詰まりを、外にいるスマホにも知らせます（最初はオフ）"
    can = ("secret",)

    def __init__(self, a):
        self.a = a
        self.s = read(FILE, {"on": False, "topic": "", "kinds": ["empty", "jam", "update", "stop", "rule"], "day": "", "n": 0})
        self.q = []
        self.note = ""
        self.last = {}          # 同じ知らせを、続けて送らない
        self.upd = ""

    def routes(self):
        return {"POST /api/admin/push": (self.put, 2), "POST /api/admin/push_test": (self.test, 2)}

    async def put(self, req, uid):
        b = req.body
        if "kinds" in b:
            if not isinstance(b["kinds"], list) or [k for k in b["kinds"] if k not in KINDS]:
                raise ApiError("種類がおかしいです")
            self.s["kinds"] = b["kinds"]
        if b.get("new") or b.get("on") and not self.s["topic"]:
            self.s["topic"] = "jihanki-" + crypt.token(24)          # だれにも当てられない、自分だけの宛先
        if "on" in b:
            self.s["on"] = bool(b["on"])
        write(FILE, self.s)
        return self.info()

    async def test(self, req, uid):
        if not self.s["on"]:
            raise ApiError("先にオンにしてください", 409)
        try:
            await self.post("お知らせのテストです。届いていれば成功です")
        except (OSError, asyncio.TimeoutError, EOFError, updater.UpdateError) as e:
            raise ApiError("送れませんでした（%s）" % (str(e) or "通信エラー"))
        return {"ok": True}

    async def post(self, m):
        await updater.post(self.a.opt("push_url", "https://ntfy.sh/"), {"topic": self.s["topic"], "title": "おうち自販機", "message": m})

    def send(self, kind, m):
        """送る列に入れる。オフなら何もしない"""
        s = self.s
        if not s["on"] or kind not in s["kinds"]:
            return False
        t = self.a.k.uptime
        if m in self.last and t - self.last[m] < 600 or len(self.q) >= 10:
            return False
        if len(self.last) > 30:
            self.last.clear()
        self.last[m] = t
        self.q.append(m)
        return True

    # --- 出来事
    def sold(self, i):
        lane = self.a.d["lanes"][i]
        if not lane["stock"]:
            self.send("empty", "%d列目が売り切れました" % (i + 1))

    def missed(self, i):
        self.send("jam", "%d列目で商品が出ませんでした。列を止めてあります" % (i + 1))

    async def run(self):
        a = self.a
        b = a.boots()
        if b and b[-1]["bad"]:
            self.send("stop", "止まったので、自動で再起動しました。いまは動いています")
        while True:
            u = a.upd["state"]
            if u != self.upd:
                self.upd = u
                if u.startswith("失敗"):
                    self.send("update", "更新に失敗しました。前の版のまま動いています")
            if self.q and a.wlan_ok() and not a.lock.locked() and u != "work":
                await self.one()
            await asyncio.sleep(3)

    async def one(self):
        s = self.s
        if s["day"] != today():
            s["day"], s["n"] = today(), 0
        m = self.q[0]
        if s["n"] < DAY:
            for n in range(3):
                try:
                    await self.post(m)
                    self.note = ""
                    s["n"] += 1
                    write(FILE, s)
                    break
                except (OSError, asyncio.TimeoutError, EOFError, MemoryError, updater.UpdateError) as e:
                    self.note = "送れませんでした（%s）" % (str(e) or "通信エラー")
                    await asyncio.sleep(self.a.opt("push_wait", 20) * (n + 1))
        else:
            self.note = "今日の上限（%d通）に届いたので、明日また送ります" % DAY
        self.q.pop(0)

    def info(self):
        s = self.s
        return {"on": s["on"], "topic": s["topic"], "kinds": s["kinds"], "all": KINDS, "n": s["n"] if s["day"] == today() else 0, "max": DAY, "note": self.note, "wait": len(self.q)}
