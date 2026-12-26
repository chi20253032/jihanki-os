# 夜の自動更新。3時から5時台、だれも使っていないときだけ
import asyncio
import json
import os
import time

import updater
from kernel import JST, now, quiet, today

FILE = "data/night.json"


class Req:
    body = {}


class Main:
    title = "夜の自動更新"
    about = "3時から5時台に、使っていなければ新しい版にします"
    can = ("update", "system", "secret")

    def __init__(self, a):
        self.a = a
        self.now = a.opt("night_test")
        self.s = {"day": "", "last": 0, "bad": []}
        try:
            os.stat(FILE)
            with open(FILE) as f:
                self.s.update(json.load(f))
        except (OSError, ValueError):
            pass
        if self.s["last"] > a.ver["build"] and not a.boot.is_trial and self.s["last"] not in self.s["bad"]:
            self.s["bad"] = (self.s["bad"] + [self.s["last"]])[-5:]     # 入れたのに前の版へ戻った。もう自動では入れない
            self.save()

    def routes(self):
        return {}

    def save(self):
        with open(FILE + ".tmp", "w") as f:
            json.dump(self.s, f)
        os.rename(FILE + ".tmp", FILE)

    def free(self):
        a = self.a
        return not quiet() and not (a.lock.locked() or a.going or a.refill or a.boot.is_trial or a.base.trial or a.d["pending"]) and (self.now or a.idle_s >= 600 and a.k.uptime > 900)

    async def run(self):
        while True:
            await asyncio.sleep(1 if self.now else 300)
            h = time.gmtime(now() + JST)[3] if now() else -1
            if (self.now or 3 <= h < 6) and self.s["day"] != today() and self.free():
                await self.go()

    async def go(self):
        a = self.a
        url = a.opt("update_url")
        if not url:
            return
        self.s["day"] = today()
        self.save()
        try:
            m = await updater.latest(url)
            newer = updater.check(m, a.opt("update_key"), a.ver["build"])
        except (updater.UpdateError, OSError, asyncio.TimeoutError, EOFError) as e:
            a.k.log("info", "夜の更新: 今日は確認できませんでした（%r）" % e)
            return
        if newer and m["build"] in self.s["bad"] or not (newer or a.base.newer(m)):
            return
        if newer:
            self.s["last"] = m["build"]
            self.save()
        if self.free():
            a.k.log("info", "夜の自動更新を始めます（%s）" % m["version"])
            a.used()                # おやすみ中なら、普段の速さに戻してから
            await a.update_apply(Req(), None)
            await asyncio.sleep(1)
            while a.upd["state"] in ("work", "reboot"):
                await asyncio.sleep(2)
            self.s["last"] = 0      # ここに来たら、入れる前にやめている（入れた場合は再起動している）
            self.save()

    def info(self):
        return {"day": self.s["day"], "bad": self.s["bad"]}
