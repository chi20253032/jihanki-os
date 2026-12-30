# 健康診断。調べて、直し方まで出す
import asyncio
import gc
import os

import updater
from kernel import now, today


class Main:
    title = "健康診断"
    about = "調子を調べて、直し方を出します"
    can = ("servo", "wifi", "system")

    def __init__(self, a):
        self.a = a
        self.lan = None

    def routes(self):
        return {"GET /api/admin/check": (self.check, 2),
                "GET /api/admin/lan": (self.status, 2),
                "POST /api/admin/lan": (self.measure, 2)}

    def stop(self):
        if self.lan:
            self.lan.stop()

    async def status(self, req, uid):
        return {"running": bool(self.lan and self.lan.task),
                "message": self.lan.message if self.lan else "測定前です"}

    async def measure(self, req, uid):
        if req.body.get("start") is True:
            if not self.lan:
                import lan_test
                self.lan = lan_test.Test()
            self.lan.start(req.ip, self.a.wlan)
        else:
            self.stop()
        return await self.status(req, uid)

    async def check(self, req, uid):
        a = self.a
        out = []

        def add(name, level, msg, fix=""):
            out.append({"n": name, "s": level, "m": msg, "f": fix})
        try:
            r = a.wlan.status("rssi")
        except Exception:
            r = None
        if r is None:
            add("電波", 1, "強さが分かりません")
        elif r > -67:
            add("電波", 0, "強いです（%d）" % r)
        else:
            add("電波", 1 if r > -78 else 2, "弱めです（%d）" % r, "Picoを金属や箱の奥から離すか、ルーターに近づけてください")
        url = a.opt("update_url")
        if url:
            try:
                await updater.latest(url)
                add("インターネット", 0, "更新サーバーにつながります")
            except (updater.UpdateError, OSError, asyncio.TimeoutError, EOFError) as e:
                add("インターネット", 2, "更新サーバーにつながりません（%r）" % e, "ルーターを見てください。スマホもつながらなければ、ルーターを入れ直します")
        else:
            add("インターネット", 1, "更新元が決まっていません", "「更新」でGitHubの場所を入れてください")
        add("時計", 0 if now() else 1, "合っています" if now() else "まだ合っていません", "" if now() else "ネットにつながると、数分で合います")
        gc.collect()
        m = gc.mem_free() // 1024
        add("メモリ", 0 if m > 90 else 1 if m > 50 else 2, "空き%dKB" % m, "" if m > 90 else "「本体」から再起動すると増えます")
        v = os.statvfs(".")
        k = v[0] * v[3] // 1024
        add("保存する場所", 0 if k > 300 else 1 if k > 150 else 2, "空き%dKB" % k, "" if k > 300 else "控えの数が多いときは、設定で自動の控えをオフにしてください")
        bad = [b for b in a.boots() if b["bad"]]
        add("再起動", 0 if not bad else 1 if len(bad) < 3 else 2, "最近の異常な再起動は%d回です" % len(bad), "" if not bad else "最後の理由: " + bad[-1]["m"])
        w = [n for n, t in a.k.tasks.items() if t["restarts"] > 2]
        add("動いている仕事", 2 if w else 0, "「%s」が何度もやり直しています" % w[0] if w else "全部動いています", "再起動しても続くなら、この画面を写真に撮って教えてください" if w else "")
        e = [r["title"] for r in a.apps.rows if r["error"]]
        add("アプリ", 1 if e else 0, "「%s」が動いていません" % e[0] if e else "エラーはありません")
        sv = [i + 1 for i, s in enumerate(a.d["servos"]) if not 70 <= s["home"] <= 110]
        add("サーボの設定", 1 if sv else 0, "サーボ%dの真ん中が、かたよっています" % sv[0] if sv else "角度は使える範囲です。動きは「サーボ調整」で見てください", "羽根を付け直して、真ん中を90に近づけてください" if sv else "")
        ln = [i + 1 for i, x in enumerate(a.d["lanes"]) if x["p"] and (not x["on"] or x["stock"] < 1)]
        add("商品", 1 if ln else 0, "%s列が売り切れか停止中です" % "、".join(str(x) for x in ln) if ln else "出せる状態です", "「補充と在庫」で補充してください" if ln else "")
        if a.d["settings"]["sensor"]:
            k = a.hw.blocked()
            add("落下センサー", 2 if k else 0, "ふさがったままです" if k else "何も通っていません（正常）", "取り出し口に残った物を取り、センサーの線と向きを見てください" if k else "")
        b = a.apps.on.get("backup")
        if b:
            d = b.info()["last"]
            add("控え", 0 if d == today() else 1, "最後の控えは%sです" % (d or "まだありません") if d != today() else "今日の分があります", "" if d == today() else "時計が合うと、自動で作られます")
        else:
            add("控え", 1, "自動の控えはオフです", "設定でオンにできます")
        if a.d["settings"]["guest_on"]:
            add("友達Wi-Fi", 0 if a.guest.up and not a.guest.error else 2, a.guest.error or ("出ています" if a.guest.up else "まだ出ていません"))
        return {"rows": out}
