# 自動修復。OSのファイルが壊れていないか毎日調べ、壊れたものだけ直す
import asyncio
import json
import os

import updater
from kernel import now, today
from web import ApiError


class Main:
    title = "自動修復"
    about = "OSのファイルを毎日調べ、壊れたものだけ直します"
    can = ("system", "secret")

    def __init__(self, a):
        self.a = a
        self.s = {"day": "", "ok": 0, "fixed": [], "bad": [], "note": "まだ調べていません"}
        self.job = False

    def routes(self):
        return {"POST /api/admin/repair": (self.now, 2)}

    async def files(self):
        """このOSの正しい一覧。署名を確かめてから使う"""
        a = self.a
        path = a.slot + "/files.json"
        for net in (False, True):
            try:
                if net:                         # 前の版の更新では一覧が残らないので、1回だけ取りに行く
                    m = await updater.latest(a.opt("update_url") or "")
                    if m["build"] != a.ver["build"]:
                        return None
                else:
                    os.stat(path)
                    with open(path) as f:
                        m = json.load(f)
                updater.check(m, a.opt("update_key"), m["build"])
                if m["build"] != a.ver["build"]:
                    continue
                if net:
                    with open(path, "w") as f:
                        json.dump({k: m[k] for k in ("version", "build", "notes", "files", "sign")}, f)
                return m
            except (OSError, ValueError, KeyError, IndexError, asyncio.TimeoutError, EOFError, updater.UpdateError):
                pass
        return None

    async def check(self):
        a = self.a
        if self.job:
            return
        self.job = True
        try:
            m = await self.files()
            if not m:
                self.s["note"] = "正しい一覧がまだありません。次の更新のあとから調べられます"
                return
            ok, fixed, bad = 0, [], []
            for f in m["files"]:
                await asyncio.sleep_ms(20)
                path = a.slot + "/" + f["path"]
                try:
                    good = updater.file_sha(path) == f["sha256"]
                except OSError:
                    good = False
                if good:
                    ok += 1
                elif await self.fix(m, f, path):
                    fixed.append(f["path"])
                else:
                    bad.append(f["path"])
            self.s.update({"day": today(), "ok": ok + len(fixed), "fixed": fixed, "bad": bad, "note": ""})
            if fixed:
                a.k.log("warn", "壊れていたファイルを直しました: " + "、".join(fixed))
                a.notices = (a.notices + [{"t": now(), "m": "OSの壊れたファイルを%d個、自動で直しました。再起動すると使われます" % len(fixed)}])[-10:]
        finally:
            self.job = False

    async def fix(self, m, f, path):
        """もう一方の版に同じ中身があれば写し、なければ取り直す。確かめてから入れ替える"""
        a = self.a
        tmp = path + ".fix"
        try:
            other = a.boot.other(a.boot.slot)
            if not updater.reuse("slot_" + other, f, tmp):
                url = a.opt("update_url")
                if not url:
                    return False

                async def go():
                    with open(tmp, "wb") as out:
                        await updater.fetch("%s%d/%s" % (url, m["build"], f["path"]), out.write, f["size"])
                await updater.retry(go)
            if updater.file_sha(tmp) == f["sha256"]:
                os.rename(tmp, path)
                return True
        except (OSError, asyncio.TimeoutError, EOFError, updater.UpdateError) as e:
            a.k.log("info", "修復: %r" % e)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False

    async def now(self, req, uid):
        if self.job:
            raise ApiError("いま調べています", 409)
        await self.check()
        return dict(self.s)

    async def run(self):
        await asyncio.sleep(self.a.opt("repair_wait", 240))
        while True:
            if self.s["day"] != today() and not self.a.lock.locked() and not self.a.boot.is_trial and self.a.wlan_ok():
                await self.check()
            await asyncio.sleep(1800)

    def info(self):
        return self.s

    def alerts(self):
        return ["OSのファイルが%d個壊れています。「更新」から入れ直してください" % len(self.s["bad"])] if self.s["bad"] else []
