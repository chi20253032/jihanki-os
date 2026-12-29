# 自分で作るイベント。日にち、時刻、ことば、カウントダウン、花火
from web import ApiError


class Main:
    title = "イベントを作る"
    about = "記念日やパーティーの画面と、カウントダウンを作ります"

    def __init__(self, a):
        self.a = a

    def routes(self):
        return {"POST /api/admin/event": (self.put, 2), "POST /api/admin/event_del": (self.drop, 2)}

    async def put(self, req, uid):
        b = req.body
        n, m = str(b["n"]).strip(), str(b["m"]).strip()
        if not 1 <= len(n) <= 12 or not 1 <= len(m) <= 24:
            raise ApiError("名前は12文字、ことばは24文字までです")
        p = str(b["day"]).split("-")
        if len(str(b["day"])) != 10 or len(p) != 3 or not 2020 <= int(p[0]) <= 2090 or not 1 <= int(p[1]) <= 12 or not 1 <= int(p[2]) <= 31:
            raise ApiError("日付がおかしいです")
        at = str(b.get("at") or "00:00")
        h, q = (int(v) for v in at.split(":"))
        if len(at) != 5 or not 0 <= h < 24 or not 0 <= q < 60:
            raise ApiError("時刻がおかしいです")
        x = {"n": n, "m": m, "day": b["day"], "at": at, "every": bool(b.get("every")), "count": bool(b.get("count")), "fw": bool(b.get("fw"))}
        L = self.a.d["events"]
        for i, o in enumerate(L):
            if o["id"] == b.get("id"):
                x["id"] = o["id"]
                L[i] = x
                break
        else:
            if len(L) >= 10:
                raise ApiError("イベントは10個までです")
            x["id"] = self.a.st.new_id()
            L.append(x)
        self.a.st.save()
        return {"id": x["id"]}

    async def drop(self, req, uid):
        self.a.d["events"] = [x for x in self.a.d["events"] if x["id"] != req.body["id"]]
        self.a.st.save()
        return {"ok": True}

    def info(self):
        return self.a.d["events"]
