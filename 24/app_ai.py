# 自販機AI。在庫の予測、詰まりの予兆、原因さがし、おすすめ。言葉を読むのは画面側（ui/ai.js）
import time

from app_life import read, write
from app_stock import serial
from kernel import JST, now, today
from web import ApiError

FILE = "data/ai.json"
WEEK = "月火水木金土日"


def forecast(days, pids, stock, base, wday, hour):
    """売り切れまであと何日か。古い日ほど軽くし、曜日のくせも見る。(日数, 1日の本数, 使った本数)"""
    if not days:
        return None
    start = serial(min(days))
    span = base - start + 1
    if span < 3 or stock < 1:
        return None
    n = w = 0.0
    cnt = 0
    dow = [[0.0, 0.0] for _ in range(7)]
    for d in range(start, base):                # 今日はまだ途中なので、最後まで終わった日だけで学ぶ
        k = 0.95 ** (base - d)
        w += k
        dow[(wday - (base - d)) % 7][1] += k
    for day, x in days.items():
        d = serial(day)
        c = sum(x.get(p, 0) for p in pids)
        if not c or d >= base:
            continue
        k = 0.95 ** (base - d)
        n += k * c
        cnt += c
        dow[(wday - (base - d)) % 7][0] += k * c
    if not cnt:
        return None
    rate = n / w
    left = stock
    for a in range(60):
        g, h = dow[(wday + a) % 7]
        r = (g + 3 * rate) / (h + 3)            # 記録が少ない曜日は、全体の平均に近づける
        if a == 0:
            r *= (24 - hour) / 24
        left -= r
        if left <= 0:
            return a, rate, cnt
    return None


class Main:
    title = "自販機AI"
    about = "話しかけて操作、在庫の予測、詰まりの予兆、原因さがし、おすすめ"
    can = ("wifi",)

    def __init__(self, a):
        self.a = a
        self.s = read(FILE, {"ex": []})

    def routes(self):
        return {"GET /api/ai": (self.hello, 1), "GET /api/admin/ai": (self.think, 2), "POST /api/admin/ai_learn": (self.learn, 2)}

    async def hello(self, req, uid):
        return {"ex": self.s["ex"], "say": self.s.get("say", []), "pick": self.pick(uid)}

    async def learn(self, req, uid):
        """「こう言ったら、これ」を覚える。同じ言葉は上書き"""
        t, k = str(req.body["text"]).strip()[:40], req.body.get("k")
        if not t or k is not None and (not isinstance(k, str) or not 0 < len(k) <= 12):
            raise ApiError("覚えられない形です")
        if "say" in req.body:           # 「こう言ったら、こういう意味」。kではなく、別の言い方を覚える
            v = " ".join(str(req.body["say"] or "").split())[:60]
            say = [x for x in self.s.get("say", []) if x[0] != t]
            self.s["say"] = (say + [[t, v]] if v else say)[-40:]
            write(FILE, self.s)
            return {"say": self.s["say"]}
        ex = [x for x in self.s["ex"] if x[0] != t]
        if k:
            ex.append([t, k])
        self.s["ex"] = ex[-60:]
        write(FILE, self.s)
        return {"ex": self.s["ex"]}

    def data(self):
        x = self.a.apps.on.get("stats")
        return x.s if x else {"days": {}, "hour": {}}

    def pick(self, uid):
        """今のおすすめ。その人の好み、いまの時間帯の人気、全体の人気から点数を付ける"""
        a = self.a
        u = a.d["users"].get(uid) or {}
        mine = u.get("cnt") or {}
        s = self.data()
        slot = time.gmtime(now() + JST)[3] // 4 if now() else None
        out = {}
        for i, lane in enumerate(a.d["lanes"]):
            p = a.d["products"].get(lane["p"])
            if not p or not a.sellable(i) or u.get("guest") and not lane.get("guest", True):
                continue
            h = s["hour"].get(lane["p"]) or [0] * 6
            m = mine.get(p["name"], 0) / (sum(mine.values()) + 3)
            t = h[slot] / (sum(h) + 4) if slot is not None else 0
            g = sum(h) / (sum(sum(v) for v in s["hour"].values()) + 6)
            fav = u.get("fav") == lane["p"]
            v = 3 * m + 1.5 * t + g + (0.6 if fav else 0)
            why = "お気に入りです" if fav else "よくもらっています" if m > 0.25 else "この時間によく出ています" if t > 0.3 else "人気があります" if g > 0.2 else "まだあまり出ていません。試してみませんか"
            if lane["p"] not in out or out[lane["p"]]["v"] < v:
                out[lane["p"]] = {"i": i, "v": v, "why": why}
        return sorted(({"i": x["i"], "why": x["why"], "v": round(x["v"], 3)} for x in out.values()), key=lambda x: -x["v"])

    def stock(self):
        """商品ごとに、なくなりそうな日"""
        a = self.a
        if not now():
            return []
        d = time.gmtime(now() + JST)
        base = serial(today())
        by = {}
        for lane in a.d["lanes"]:
            if lane["p"] in a.d["products"] and lane["on"]:
                by[lane["p"]] = by.get(lane["p"], 0) + lane["stock"]
        out = []
        for p, n in by.items():
            f = forecast(self.data()["days"], (p,), n, base, d[6], d[3])
            if f:
                g = time.gmtime((base + f[0]) * 86400)
                out.append({"p": p, "n": a.d["products"][p]["name"], "stock": n, "in": f[0], "day": "%d/%d（%s）" % (g[1], g[2], WEEK[(d[6] + f[0]) % 7]), "rate": round(f[1], 2), "sure": f[2] >= 10})
        return sorted(out, key=lambda x: x["in"])

    def signs(self):
        """いつもとちがう列。詰まりの割合を、少ない記録では控えめに見積もる"""
        x = self.a.apps.on.get("life")
        out = []
        for k, v in sorted((x.s["lane"] if x else {}).items()):
            i = int(k)
            h = v["h"]
            r = h[-10:].count("j")
            if len(h) >= 5 and (h.count("j") + 1) / (len(h) + 20) > 0.12:
                out.append({"i": i, "p": min(95, int(100 * (h.count("j") + 1) / (len(h) + 4))), "m": "%d列目は、最近%d回のうち%d回詰まりました" % (i + 1, len(h), h.count("j"))})
            elif r >= 2 and h[:-10].count("j") == 0:
                out.append({"i": i, "p": 40, "m": "%d列目が、最近つまり始めました（10回中%d回）" % (i + 1, r)})
            elif v["odd"] >= 2:
                out.append({"i": i, "p": 30, "m": "%d列目の落ち方が、いつもとちがいます。坂やシーソーがずれていないか見てください" % (i + 1)})
        return out

    def causes(self):
        """不調の原因の候補を、点数の高い順に"""
        a = self.a
        out = []

        def add(p, t, fix):
            out.append({"p": p, "t": t, "f": fix})
        boots = a.boots()
        bad = [b for b in boots if b["bad"]]
        volt = [b for b in boots if "電圧" in b["m"]]
        if volt:
            add(min(95, 60 + 15 * len(volt)), "電気が足りず、電圧が下がっています", "5V 2A以上の充電器に替え、短くて太めのUSBケーブルにします。サーボを同時に動かさないことも大切です")
        serial_on = [b for b in boots[-6:] if b["m"].startswith("電源が入り") and b["t"]]
        if len(serial_on) >= 3 and serial_on[-1]["t"] - serial_on[-3]["t"] < 3600:
            add(55, "1時間に何度も電源が切れています", "USBの差し込みと、充電器のランプを見てください。節電タップやモバイルバッテリーは、勝手に切れることがあります")
        if len(bad) >= 2:
            m = bad[-1]["m"]
            if "サーボ" in m:
                add(75, "サーボを動かしているときに止まりました", "サーボの赤と茶の線の接触と、充電器の大きさ（5V 2A以上）を見てください")
            elif "友達" in m or "土台のエラー" in m:
                add(60, "友達Wi-Fiを使っているときに止まりました", "しばらく友達Wi-Fiをオフにして、止まらなくなるか見てください。報告をコピーして送ってください")
            else:
                add(50, "OSが%d回、固まりました" % len(bad), "「使い方」の「困ったときの報告」をコピーして送ってください。直前のできごとが入っています")
        try:
            r = a.wlan.status("rssi")
        except Exception:
            r = None
        if r is not None and r < -75:
            add(70 if r < -82 else 50, "Wi-Fiの電波が弱いです（%d）" % r, "Picoを箱の外側や上のほうに移すか、ルーターに近づけてください")
        if a.low_mem:
            add(60, "メモリが足りません", "「本体」から再起動すると直ります")
        for x in self.signs():
            add(x["p"], x["m"], "「本体の記憶」の提案を試すか、「組み立て」の詰まりにくくするコツを見てください")
        for i, lane in enumerate(a.d["lanes"]):
            if lane["p"] and not lane["on"]:
                add(80, "%d列目が止まっています" % (i + 1), "中を見てから、「補充と在庫」で「出す」をオンにします")
        if a.d["settings"]["sensor"] and a.hw_blocked():
            add(85, "落下センサーがふさがっています", "取り出し口の物を取り、センサーの向きと線を見てください")
        if not now():
            add(45, "時計が合っていません", "インターネットにつながると自動で合います。ルーターを見てください")
        if a.d["pending"]:
            add(90, "1本が出たか、確認待ちです", "管理画面の上の質問に答えると、また出せます")
        if a.refill is not None:
            add(90, "補充中なので、商品が出ません", "「補充と在庫」で「補充を終わる」を押します")
        return sorted(out, key=lambda x: -x["p"])[:6]

    async def think(self, req, uid):
        return {"stock": self.stock(), "signs": self.signs(), "causes": self.causes()}

    def alerts(self):
        out = ["「%s」は、%sごろなくなりそうです" % (x["n"], x["day"]) for x in self.stock() if x["in"] <= 2 and x["sure"]]
        return out + [x["m"] for x in self.signs() if x["p"] >= 40]
