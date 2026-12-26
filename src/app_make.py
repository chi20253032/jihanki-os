# 本体づくりの進み具合と、困ったときの報告
import gc

from kernel import now, today
from web import ApiError


class Main:
    title = "本体づくり"
    about = "組み立てのチェックリスト、材料、寸法、配線の図"
    can = ("servo", "secret", "system")

    def __init__(self, a):
        self.a = a

    def routes(self):
        return {"POST /api/admin/make": (self.mark, 2), "GET /api/admin/report": (self.report, 2)}

    async def mark(self, req, uid):
        k = req.body["k"]
        if not isinstance(k, str) or not 0 < len(k) <= 12:
            raise ApiError("項目がおかしいです")
        m = self.a.d["made"]
        if req.body["on"]:
            if k not in m:
                if len(m) >= 120:
                    raise ApiError("項目が多すぎます")
                m.append(k)
        elif k in m:
            m.remove(k)
        self.a.st.save()
        return {"ok": True}

    def info(self):
        return self.a.d["made"]

    def hide(self, s):
        """名前、Wi-Fi名、パスワード、置き場所を伏せる。長いものから先に消す"""
        a = self.a
        sp = a.opt("spare") or {}
        words = [u["name"] for u in a.d["users"].values()]
        words += [a.opt("wifi_ssid"), a.opt("wifi_pass"), sp.get("ssid"), sp.get("pass"), a.d["settings"].get("guest_pass"), a.opt("update_key")]
        for w in sorted([w for w in words if w], key=len, reverse=True):
            s = s.replace(w, "＊＊")
        return s

    async def report(self, req, uid):
        a = self.a
        gc.collect()
        out = ["自販機OS %s（%d） 土台%s %s" % (a.ver["version"], a.ver["build"], a.base.number, "セーフモード" if a.safe else ""),
               "%s 起動から%d分 空きメモリ%dKB 温度%s" % (today() if now() else "時計なし", a.k.uptime // 60, gc.mem_free() // 1024, a.hw.temp())]
        c = a.apps.on.get("check")
        if c:
            for r in (await c.check(req, uid))["rows"]:
                out.append("%s %s: %s" % (("○", "△", "×")[r["s"]], r["n"], r["m"]))
        for i, s in enumerate(a.d["servos"]):
            out.append("サーボ%d: 真ん中%d 開く時間%d" % (i + 1, s["home"], s["hold"]))
        for i, x in enumerate(a.d["lanes"]):
            j = a.d["jams"].get(str(i)) or {}
            out.append("%d列: 角度%d 在庫%d %s 詰まり%d回 慣らし%s" % (i + 1, x["angle"], x["stock"], "動" if x["on"] else "停止", j.get("n", 0), "%d/%d" % (j["ok"], j["of"]) if j.get("of") else "なし"))
        out.append("アプリ: " + " ".join(r["id"] + ("=エラー " + r["error"] if r["error"] else "" if r["on"] else "=オフ") for r in a.apps.rows))
        for n, t in a.k.tasks.items():
            if t["restarts"]:
                out.append("やり直し %s %d回" % (n, t["restarts"]))
        for t, m in a.box:
            out.append("箱 %.1f秒 %s" % (t / 1000, m))
        for b in a.boots()[-5:]:
            out.append("起動 %s%s" % ("！" if b["bad"] else "", b["m"]))
        ev = [e for e in a.k.events if e["l"] in ("warn", "error")][-12:]
        for e in ev:
            out.append("%s %s" % (e["l"], e["m"]))
        return {"text": self.hide("\n".join(out))}
