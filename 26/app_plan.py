# 予定。日時や曜日を決めて、列、飾り、お知らせ、補充、再起動を動かす
import asyncio
import time

from kernel import JST, now, quiet, reset
from web import ApiError

THEMES = ("auto", "off", "spring", "summer", "autumn", "winter", "halloween", "xmas", "yearend", "newyear")
DO = ("off", "on", "theme", "look", "say", "reboot")


class Main:
    title = "予定"
    about = "決めた日時に、列の停止、飾り、お知らせ、再起動をします"
    can = ("system",)

    def __init__(self, a):
        self.a = a
        self.seen = None            # 最後に見た分。止まっていた間の予定は、10分以内なら追いかける

    def routes(self):
        return {"POST /api/admin/plan": (self.put, 2), "POST /api/admin/plan_del": (self.drop, 2)}

    async def put(self, req, uid):
        b = req.body
        d = self.a.d
        h, m = (int(x) for x in b["at"].split(":"))
        if len(b["at"]) != 5 or not 0 <= h < 24 or not 0 <= m < 60 or b["do"] not in DO:
            raise ApiError("時刻か内容がおかしいです")
        p = {"at": b["at"], "do": b["do"], "on": bool(b.get("on", True)), "day": None, "week": None, "v": None}
        if b.get("day"):
            y = b["day"].split("-")
            if len(b["day"]) != 10 or len(y) != 3 or not 2020 <= int(y[0]) <= 2090 or not 1 <= int(y[1]) <= 12 or not 1 <= int(y[2]) <= 31:
                raise ApiError("日付がおかしいです")
            p["day"] = b["day"]
        else:
            w = b.get("week") or [0, 1, 2, 3, 4, 5, 6]          # 0が月曜
            if not isinstance(w, list) or [x for x in w if x not in (0, 1, 2, 3, 4, 5, 6)]:
                raise ApiError("曜日がおかしいです")
            p["week"] = sorted(set(w))
        v = b.get("v")
        if p["do"] in ("on", "off"):
            if v != "all" and v not in (0, 1, 2, 3, 4, 5) or isinstance(v, bool):
                raise ApiError("列がおかしいです")
        elif p["do"] == "theme":
            if v not in THEMES:
                raise ApiError("その飾りはありません")
        elif p["do"] == "look":
            if v is not None and not any(x["id"] == v for x in d["looks"]):
                raise ApiError("その見た目はありません")
        elif p["do"] == "say":
            v = str(v or "").strip()
            if not 1 <= len(v) <= 40:
                raise ApiError("お知らせは1〜40文字で入れてください")
        else:
            v = None
        p["v"] = v
        i = b.get("id")
        for n, x in enumerate(d["plans"]):
            if x["id"] == i:
                p["id"] = i
                d["plans"][n] = p
                break
        else:
            if len(d["plans"]) >= 20:
                raise ApiError("予定は20個までです")
            p["id"] = self.a.st.new_id()
            d["plans"].append(p)
        self.a.st.save()
        return {"id": p["id"]}

    async def drop(self, req, uid):
        self.a.d["plans"] = [x for x in self.a.d["plans"] if x["id"] != req.body["id"]]
        self.a.st.save()
        return {"ok": True}

    async def run(self):
        while True:
            t = now()
            if t:
                n = (t + JST) // 60
                if self.seen is None or not 0 <= n - self.seen <= 10:   # 起動した直後や、時計が合った直後
                    self.seen = n - 1 if self.seen is None else n
                while self.seen < n and not self.a.lock.locked():
                    self.seen += 1
                    await self.minute(self.seen)
            await asyncio.sleep(self.a.opt("plan_step", 5))

    async def minute(self, n):
        d = time.gmtime(n * 60)
        at, day = "%02d:%02d" % (d[3], d[4]), "%04d-%02d-%02d" % (d[0], d[1], d[2])
        done = []
        for p in self.a.d["plans"]:
            if p["on"] and p["at"] == at and (p["day"] == day if p["day"] else d[6] in p["week"]):
                done.append(p)
        for p in done:
            if p["day"]:                # 1回だけの予定は、終わったらオフ
                p["on"] = False
        for p in sorted(done, key=lambda p: p["do"] == "reboot"):       # 再起動は最後
            await self.go(p)
        if done:
            self.a.st.save()

    async def go(self, p):
        a = self.a
        v = p["v"]
        if p["do"] in ("on", "off"):
            for i in range(6) if v == "all" else (v,):
                a.d["lanes"][i]["on"] = p["do"] == "on"
            m = ("全部の列" if v == "all" else "%d列目" % (v + 1)) + ("を出せるようにしました" if p["do"] == "on" else "を止めました")
        elif p["do"] == "theme":
            a.d["settings"]["theme"] = v
            m = "飾りを変えました"
        elif p["do"] == "look":
            if v is not None and not any(x["id"] == v for x in a.d["looks"]):
                return
            a.d["settings"]["look"] = v
            m = "見た目を変えました"
        elif p["do"] == "say":
            a.notices = (a.notices + [{"t": now(), "m": v}])[-10:]
            m = "お知らせを出しました"
        else:
            if quiet() or a.boot.is_trial or a.base.trial or a.going:
                a.k.log("info", "予定の再起動は、年越しか更新の確認中なのでやめました")
                return
            a.st.save()

            async def later():
                async with a.lock:
                    await a.leave("予定", 30)
                    reset("予定の時刻に再起動しました")
            asyncio.create_task(later())
            m = "再起動します"
        a.k.log("info", "予定: " + m)

    def info(self):
        return self.a.d["plans"]
