# 記録のまとめ。日別、時間帯別、商品別、1年分。グラフとAIが使う
import asyncio
import json
import os
import time

from app_life import read, write
from kernel import JST, now

FILE = "data/stats.json"
KEEP = 120              # 日ごとの細かい記録を残す日数


def when(t):
    return time.gmtime(t + JST)


class Main:
    title = "記録のまとめ"
    about = "日別、時間帯別、商品別のグラフと、1年のまとめ"

    def __init__(self, a):
        self.a = a
        # days=日→{商品:本数} hour=商品→4時間ごとの6つ year=年→{商品名:本数} from=いつから
        self.s = read(FILE, {"days": {}, "hour": {}, "year": {}, "from": "", "seed": 0})
        self.dirty = False

    def routes(self):
        return {"GET /api/admin/stats": (self.stats, 2), "GET /api/year": (self.year, 0)}

    def add(self, t, pid, name):
        d = when(t)
        day = "%04d-%02d-%02d" % (d[0], d[1], d[2])
        x = self.s["days"].setdefault(day, {})
        x[pid] = x.get(pid, 0) + 1
        while len(self.s["days"]) > KEEP:
            self.s["days"].pop(min(self.s["days"]))
        h = self.s["hour"].setdefault(pid, [0] * 6)
        h[d[3] // 4] += 1
        if len(self.s["hour"]) > 40:
            self.s["hour"].pop(min((k for k in self.s["hour"] if k != pid), key=lambda k: sum(self.s["hour"][k])))
        y = self.s["year"].setdefault(str(d[0]), {})
        y[name] = y.get(name, 0) + 1
        if len(y) > 40:
            y.pop(min((k for k in y if k != name), key=lambda k: y[k]))
        if not self.s["from"] or day < self.s["from"]:
            self.s["from"] = day
        self.dirty = True

    def sold(self, i):
        p = self.a.d["lanes"][i]["p"]
        if now() and p in self.a.d["products"]:
            self.add(now(), p, self.a.d["products"][p]["name"])

    async def seed(self):
        """はじめての起動。前の版が残した記録から作る"""
        ids = {p["name"]: k for k, p in self.a.d["products"].items()}
        for path in ("data/sales.jsonl.old", "data/sales.jsonl"):
            try:
                os.stat(path)
                with open(path) as f:
                    for n, line in enumerate(f):
                        if n % 5 == 0:
                            await asyncio.sleep_ms(0)
                        try:
                            r = json.loads(line)
                            if r["r"] == "ok" and r["t"]:
                                self.add(r["t"], ids.get(r["n"], "?"), r["n"])
                        except (ValueError, KeyError):
                            pass
            except OSError:
                pass
        self.s["seed"] = 1
        self.dirty = True

    async def run(self):
        if not self.s["seed"]:
            await self.seed()
        while True:
            if self.dirty and not self.a.lock.locked():
                self.dirty = False
                write(FILE, self.s)
            await asyncio.sleep(5)

    def stop(self):
        if self.dirty:
            write(FILE, self.s)

    async def stats(self, req, uid):
        return {"days": self.s["days"], "hour": self.s["hour"], "from": self.s["from"], "names": {k: p["name"] for k, p in self.a.d["products"].items()}}

    async def year(self, req, uid):
        """今年のまとめ。年が明けた1月は、前の年の分も返す"""
        out = []
        for y in sorted(self.s["year"])[-2:]:
            v = self.s["year"][y]
            out.append({"y": int(y), "n": sum(v.values()), "top": sorted(([n, k] for k, n in v.items()), reverse=True)[:3]})
        return {"rows": out, "from": self.s["from"]}
