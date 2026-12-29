# 本体の記憶。列とサーボの一生分の記録から、角度の調整と点検の時期を出す
import asyncio
import json
import os

from kernel import now
from web import ApiError

FILE = "data/life.json"
SERVICE = 3000          # サーボの点検の目安（回）。安いサーボなので早めに見る
STEP = 3                # 1回に変える角度


def read(path, d):
    try:
        os.stat(path)
        with open(path) as f:
            x = json.load(f)
        if isinstance(x, dict):
            d.update(x)
    except (OSError, ValueError):
        pass
    return d


def write(path, d):
    with open(path + ".tmp", "w") as f:
        json.dump(d, f)
    os.rename(path + ".tmp", path)


class Main:
    title = "本体の記憶"
    about = "列とサーボの記録から、調整と点検の時期を教えます"
    can = ("servo",)

    def __init__(self, a):
        self.a = a
        self.s = read(FILE, {"servo": [0, 0, 0], "since": [0, 0, 0], "lane": {}, "t": 0})
        if not self.s["t"]:
            self.s["t"] = now()
        self.dirty = False

    def routes(self):
        return {"POST /api/admin/life_done": (self.serviced, 2)}

    def lane(self, i):
        # n=出した数 j=詰まり h=最近40回 a=角度ごとの[数,詰まり] d=落ちる時間[数,平均,ばらつき] odd=いつもとちがう落ち方
        return self.s["lane"].setdefault(str(i), {"n": 0, "j": 0, "h": "", "a": {}, "d": [0, 0, 0], "odd": 0})

    def moved(self, n, i, kind):
        self.s["servo"][n] += 8 if kind == "shake" else 1
        self.dirty = True

    def add(self, i, ok):
        x = self.lane(i)
        x["n"] += 1
        x["h"] = (x["h"] + ("o" if ok else "j"))[-40:]
        k = str(self.a.d["lanes"][i]["angle"])
        v = x["a"].setdefault(k, [0, 0])
        v[0] += 1
        if not ok:
            x["j"] += 1
            v[1] += 1
        if len(x["a"]) > 10:
            x["a"].pop(min((c for c in x["a"] if c != k), key=lambda c: x["a"][c][0]))
        self.dirty = True

    def sold(self, i):
        self.add(i, True)
        ms = self.a.hw.drop_ms
        if ms is None or ms < 0:
            return
        x = self.lane(i)
        n, mean, var = x["d"]
        if n >= 10 and (ms - mean) ** 2 > 16 * max(var / n, 400):       # 平均から、ばらつきの4倍以上はなれた
            x["odd"] += 1
        elif x["odd"]:
            x["odd"] -= 1
        n += 1
        d = ms - mean
        mean += d / n
        x["d"] = [n, mean, var + d * (ms - mean)]

    def missed(self, i):
        self.add(i, False)

    def jam(self, i):
        """出たあとに「出てこない」と言われた。さっきの成功を詰まりに直す"""
        x = self.lane(i)
        if x["h"][-1:] != "o":
            return self.add(i, False)
        x["h"] = x["h"][:-1] + "j"
        x["j"] += 1
        v = x["a"].setdefault(str(self.a.d["lanes"][i]["angle"]), [1, 0])
        v[1] += 1
        self.dirty = True

    def advice(self, i):
        """角度の提案。5回以上で、7回に1回より多く詰まるとき"""
        lane = self.a.d["lanes"][i]
        x = self.s["lane"].get(str(i))
        if not lane["p"] or not x:
            return None
        cur = lane["angle"]
        n, j = x["a"].get(str(cur), (0, 0))
        if n < 5 or j * 7 < n:
            return None
        home = self.a.d["servos"][i // 2]["home"]
        out = -1 if cur < home else 1
        for k in (1, 2, -1):                    # まず大きく開く。それも悪かったら、もう少し。だめなら小さく
            to = cur + out * k * STEP
            if not 45 <= to <= 135 or abs(to - home) < 15:
                continue
            m, q = x["a"].get(str(to), (0, 0))
            if m < 5 or q * n < j * m:
                return {"i": i, "now": cur, "to": to, "n": n, "j": j}
        return None

    async def serviced(self, req, uid):
        n = req.body["n"]
        if n not in (0, 1, 2):
            raise ApiError("サーボがおかしいです")
        self.s["since"][n] = self.s["servo"][n]
        write(FILE, self.s)
        return {"ok": True}

    async def run(self):
        while True:
            await asyncio.sleep(5)
            if self.dirty and not self.a.lock.locked():
                self.dirty = False
                write(FILE, self.s)

    def stop(self):
        if self.dirty:
            write(FILE, self.s)

    def info(self):
        s = self.s
        return {"servo": s["servo"], "since": s["since"], "limit": SERVICE, "t": s["t"], "lane": {k: {"n": v["n"], "j": v["j"], "h": v["h"], "ms": int(v["d"][1]) if v["d"][0] else None, "odd": v["odd"]} for k, v in s["lane"].items()},
                "tip": [t for t in (self.advice(i) for i in range(6)) if t]}

    def alerts(self):
        return ["サーボ%dが%d回動きました。羽根のゆるみと、ギアの音を点検してください" % (n + 1, self.s["servo"][n]) for n in range(3) if self.s["servo"][n] - self.s["since"][n] >= SERVICE]
