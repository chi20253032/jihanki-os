# 自動化。「もし○○なら、○○する」を自分で作る。自動化がしたことで、別の自動化は動かない（くるくる回り続けるのを防ぐ）
import asyncio
import time

from kernel import JST, now, today
from web import ApiError

WHEN = ("sold", "low", "empty", "jam", "friend", "bday", "time", "hot", "refilled")
DO = ("board", "say", "push", "look", "theme", "off", "on")
THEMES = ("auto", "off", "spring", "summer", "autumn", "winter", "halloween", "xmas", "yearend", "newyear")
MAX = 20


def clock(v):
    h, m = (int(x) for x in v.split(":"))
    if len(v) != 5 or not 0 <= h < 24 or not 0 <= m < 60:
        raise ApiError("時刻がおかしいです")
    return v


def lane_no(v, name="列"):
    if v is None or v == "all":
        return None
    if isinstance(v, bool) or v not in (0, 1, 2, 3, 4, 5):
        raise ApiError(name + "がおかしいです")
    return v


class Main:
    title = "自動化"
    about = "「もし〜なら、〜する」を自分で作れます"

    def __init__(self, a):
        self.a = a
        self.ran = {}           # 自動化 → 最後に動いた時刻（秒）
        self.today = ["", {}]   # 1日1回だけのもの
        self.busy = False       # 自動化の中から起きた出来事には反応しない
        self.seen = None
        self.log = []

    def routes(self):
        return {"POST /api/admin/rule": (self.put, 2), "POST /api/admin/rule_del": (self.drop, 2), "POST /api/admin/rule_try": (self.dry, 2)}

    # --- 形を確かめる
    def clean(self, b):
        n = " ".join(str(b.get("n", "")).split())
        if not 1 <= len(n) <= 20:
            raise ApiError("名前は1〜20文字で入れてください")
        w = b["when"]
        k = w["k"]
        if k not in WHEN:
            raise ApiError("きっかけがおかしいです")
        x = {"k": k}
        if k in ("sold", "low", "empty", "jam", "refilled"):
            x["i"] = lane_no(w.get("i"))
        if k == "low":
            if isinstance(w["n"], bool) or not isinstance(w["n"], int) or not 1 <= w["n"] <= 10:
                raise ApiError("残りの本数は1〜10で入れてください")
            x["n"] = w["n"]
        if k == "hot":
            if isinstance(w["n"], bool) or not isinstance(w["n"], int) or not 30 <= w["n"] <= 80:
                raise ApiError("温度は30〜80で入れてください")
            x["n"] = w["n"]
        if k == "time":
            x["at"] = clock(w["at"])
        c = b.get("only") or {}
        only = {}
        if c.get("week") is not None:
            if not isinstance(c["week"], list) or [d for d in c["week"] if d not in (0, 1, 2, 3, 4, 5, 6)]:
                raise ApiError("曜日がおかしいです")
            only["week"] = sorted(set(c["week"]))
        if c.get("from") and c.get("to"):
            only["from"], only["to"] = clock(c["from"]), clock(c["to"])
        ds = b["do"]
        if not isinstance(ds, list) or not 1 <= len(ds) <= 3:
            raise ApiError("することは1〜3個にしてください")
        do = []
        for d in ds:
            k, v = d["k"], d.get("v")
            if k not in DO:
                raise ApiError("することがおかしいです")
            if k in ("board", "say", "push"):
                v = " ".join(str(v or "").split())
                if not 1 <= len(v) <= 60:
                    raise ApiError("ことばは1〜60文字で入れてください")
            elif k == "look":
                if v is not None and not any(o["id"] == v for o in self.a.d["looks"]):
                    raise ApiError("その見た目はありません")
            elif k == "theme":
                if v not in THEMES:
                    raise ApiError("その飾りはありません")
            elif v != "all":
                v = "same" if v == "same" and x["k"] in ("sold", "low", "empty", "jam", "refilled") else lane_no(v)
                if v is None:
                    raise ApiError("列を選んでください")
            do.append({"k": k, "v": v})
        return {"n": n, "on": bool(b.get("on", True)), "when": x, "only": only, "do": do}

    async def put(self, req, uid):
        r = self.clean(req.body)
        L = self.a.d["rules"]
        for i, o in enumerate(L):
            if o["id"] == req.body.get("id"):
                r["id"] = o["id"]
                L[i] = r
                self.ran.pop(r["id"], None)
                break
        else:
            if len(L) >= MAX:
                raise ApiError("自動化は%d個までです" % MAX)
            r["id"] = self.a.st.new_id()
            L.append(r)
        self.a.st.save()
        return {"id": r["id"]}

    async def drop(self, req, uid):
        self.a.d["rules"] = [x for x in self.a.d["rules"] if x["id"] != req.body["id"]]
        self.a.st.save()
        return {"ok": True}

    async def dry(self, req, uid):
        """試し運転。何も変えずに、起きることを文で返す"""
        r = self.clean(req.body)
        i = r["when"].get("i")
        if i is None and r["when"]["k"] in ("sold", "low", "empty", "jam", "refilled"):
            i = next((n for n, x in enumerate(self.a.d["lanes"]) if x["p"]), 0)
        c = self.words(i, "だれか")
        return {"steps": [self.tell(d, i, c) for d in r["do"]], "now": self.fits(r["only"])}

    # --- 文
    def words(self, i, who=""):
        lane = self.a.d["lanes"][i] if i is not None else None
        p = self.a.d["products"].get(lane["p"]) if lane else None
        return {"商品": p["name"] if p else "", "残り": "%d" % lane["stock"] if lane else "", "列": "%d列" % (i + 1) if i is not None else "", "人": who}

    @staticmethod
    def fill(t, c):
        for k in c:
            t = t.replace("{" + k + "}", c[k])
        return " ".join(t.split())[:80]

    def lanes(self, v, i):
        return [n for n in range(6) if self.a.d["lanes"][n]["p"]] if v == "all" else [i] if v == "same" else [v]

    def tell(self, d, i, c):
        k, v = d["k"], d["v"]
        if k in ("board", "say", "push"):
            if k == "push":
                c = self.quiet_words(c)
            w = {"board": "伝言板に「%s」と書きます", "say": "管理者に「%s」と知らせます", "push": "外のスマホに「%s」と送ります"}[k] % self.fill(v, c)
            x = self.a.apps.on.get("push")
            return w + ("" if k != "push" or x and x.s["on"] else "（いまは「外へのお知らせ」がオフなので、送りません）")
        if k == "look":
            return "見た目を「%s」にします" % next((o["n"] for o in self.a.d["looks"] if o["id"] == v), "いつもの見た目")
        if k == "theme":
            return "飾りを変えます"
        return "%sを%s" % ("、".join("%d列" % (n + 1) for n in self.lanes(v, i)), "止めます" if k == "off" else "出せるようにします")

    @staticmethod
    def quiet_words(c):
        """外へ送る文では、人の名前と商品の名前をふせる"""
        c = dict(c)
        c["人"] = "だれか" if c["人"] else ""
        c["商品"] = "商品" if c["商品"] else ""
        return c

    def fits(self, o):
        t = now()
        if not o:
            return True
        if not t:
            return False
        g = time.gmtime(t + JST)
        if o.get("week") is not None and g[6] not in o["week"]:
            return False
        if o.get("from"):
            h = "%02d:%02d" % (g[3], g[4])
            a, b = o["from"], o["to"]
            return a <= h < b if a <= b else h >= a or h < b        # 夜をまたぐ時間帯も使える
        return True

    # --- 動かす
    def fire(self, k, i=None, who="", test=lambda w: True):
        if self.busy:
            return
        for r in list(self.a.d["rules"]):
            w = r["when"]
            if not r["on"] or w["k"] != k or w.get("i") is not None and w["i"] != i or not test(w) or not self.fits(r["only"]):
                continue
            t = self.a.k.uptime
            if k not in ("low", "empty", "jam", "time") and t - self.ran.get(r["id"], -99) < 20:     # 続けて何度も動かさない
                continue
            self.ran[r["id"]] = t
            self.do(r, i, who)

    def do(self, r, i, who):
        a = self.a
        self.busy = True
        c = self.words(i, who)
        try:
            for d in r["do"]:
                k, v = d["k"], d["v"]
                if k == "board":
                    a.d["board"] = (a.d["board"] + [{"id": a.st.new_id(), "t": now(), "u": "", "n": "自販機", "x": self.fill(v, c)}])[-30:]
                elif k == "say":
                    a.notices = (a.notices + [{"t": now(), "m": self.fill(v, c)}])[-10:]
                elif k == "push":
                    x = a.apps.on.get("push")
                    if x:
                        x.send("rule", self.fill(v, self.quiet_words(c)))
                elif k == "look":
                    if v is None or any(o["id"] == v for o in a.d["looks"]):
                        a.d["settings"]["look"] = v
                elif k == "theme":
                    a.d["settings"]["theme"] = v
                else:
                    for n in self.lanes(v, i):
                        a.d["lanes"][n]["on"] = k == "on"
            self.log = (self.log + [{"t": now(), "n": r["n"]}])[-10:]
            a.k.log("info", "自動化「%s」が動きました" % r["n"])
        finally:
            self.busy = False

    # --- きっかけ（保存は、出したあとにまとめて行われる）
    def event_who(self, uid, i):
        u = self.a.d["users"].get(uid) or {}
        n = self.a.d["lanes"][i]["stock"]
        self.fire("sold", i, u.get("name", ""))
        self.fire("low", i, u.get("name", ""), lambda w: w["n"] == n)
        if not n:
            self.fire("empty", i, u.get("name", ""))

    def missed(self, i):
        self.fire("jam", i)

    def friend(self, uid):
        self.fire("friend", None, self.a.d["users"][uid]["name"])
        self.a.st.save()

    def refilled(self, i):
        self.fire("refilled", i)

    async def run(self):
        while True:
            t = now()
            if t and self.a.d["rules"] and not self.a.lock.locked():
                n = (t + JST) // 60
                if self.seen is None or not 0 <= n - self.seen <= 10:
                    self.seen = n - 1 if self.seen is None else n
                before = len(self.log), self.log[-1:]
                while self.seen < n:
                    self.seen += 1
                    g = time.gmtime(self.seen * 60)
                    at = "%02d:%02d" % (g[3], g[4])
                    self.fire("time", test=lambda w: w["at"] == at)
                self.daily()
                if before != (len(self.log), self.log[-1:]):
                    self.a.st.save()
            await asyncio.sleep(self.a.opt("plan_step", 5))

    def daily(self):
        """1日に1回だけのもの。誕生日の人がいる日と、熱い日"""
        a = self.a
        if self.today[0] != today():
            self.today = [today(), {}]
        done = self.today[1]
        p = a.apps.on.get("people")
        if time.gmtime(now() + JST)[3] >= 7 and p and "bday" not in done:
            done["bday"] = 1
            for u in a.d["users"].values():
                if p.is_day(u):
                    self.fire("bday", None, u["name"])
        c = a.hw_temp()
        for r in a.d["rules"]:
            if r["when"]["k"] == "hot" and r["on"] and c is not None and c >= r["when"]["n"] and r["id"] not in done and self.fits(r["only"]):
                done[r["id"]] = 1
                self.do(r, None, "")

    def info(self):
        return {"rows": self.a.d["rules"], "log": self.log, "max": MAX}
