# 毎日の控え。7日分をPicoの中に残す
import asyncio
import json
import os

from kernel import now, today
from web import ApiError

DIR = "data/bk"
KEEP = 7


class Main:
    title = "自動の控え"
    about = "毎日、データの控えを取って7日分残します"
    can = ("restore",)

    def __init__(self, a):
        self.a = a
        self.last = ""
        try:
            os.mkdir(DIR)
        except OSError:
            pass

    def routes(self):
        return {"GET /api/admin/backups": (self.rows, 2), "POST /api/admin/backup_use": (self.use, 2), "POST /api/admin/backup_now": (self.make_now, 2)}

    def days(self):
        return sorted(n[:-5] for n in os.listdir(DIR) if n.endswith(".json"))

    def make(self):
        name = today() if now() else "0000-00-00"
        path = DIR + "/" + name + ".json"
        with open(path + ".tmp", "w") as f:
            json.dump(self.a.snapshot(), f)
        os.rename(path + ".tmp", path)
        self.macros(DIR + "/" + name + ".mac")
        self.last = name
        for d in [d for d in self.days() if d[0] != "9"][:-KEEP]:      # 「戻す直前」は数に入れない
            os.remove(DIR + "/" + d + ".json")
            try:
                os.remove(DIR + "/" + d + ".mac")
            except OSError:
                pass

    def macros(self, path, back=False):
        """コントローラーのマクロは、大きいので別のファイルに分ける"""
        x = self.a.apps.on.get("pad")
        if not x:
            return
        if back:
            try:
                os.stat(path)
            except OSError:
                return
            x.undump(path)
        else:
            x.dump(path + ".tmp")
            os.rename(path + ".tmp", path)

    async def run(self):
        await asyncio.sleep(self.a.opt("backup_wait", 90))
        while True:
            if now() and today() not in self.days() and not self.a.lock.locked():
                self.make()
            await asyncio.sleep(600)

    async def rows(self, req, uid):
        return {"rows": [{"day": d, "size": os.stat(DIR + "/" + d + ".json")[6]} for d in reversed(self.days())]}

    async def make_now(self, req, uid):
        self.a.idle()
        self.make()
        return {"ok": True}

    async def use(self, req, uid):
        d = str(req.body["day"])
        if d not in self.days():
            raise ApiError("その日の控えはありません", 404)
        self.a.idle()
        with open(DIR + "/" + d + ".json") as f:
            try:
                b = json.load(f)
            except ValueError:
                raise ApiError("その控えは壊れています。別の日を選んでください")
        path = DIR + "/" + d + ".mac"
        if d[0] == "9":                 # 「戻す直前」は、このあと書きかえるので、先によけておく
            try:
                os.rename(path, DIR + "/use.mac")
            except OSError:
                pass
            path = DIR + "/use.mac"
        self.make_before()
        self.a.put_back(b)
        b = None
        self.macros(path, True)
        return {"ok": True}

    def make_before(self):
        """戻す直前の状態も残す。まちがえて戻しても、やり直せる"""
        with open(DIR + "/before.tmp", "w") as f:
            json.dump(self.a.snapshot(), f)
        os.rename(DIR + "/before.tmp", DIR + "/9999-before.json")
        self.macros(DIR + "/9999-before.mac")

    def info(self):
        d = [x for x in self.days() if x[0] == "2"]
        return {"n": len(d), "last": d[-1] if d else ""}
