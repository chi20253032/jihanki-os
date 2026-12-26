# みんなで使う。伝言板、リクエストの「ほしい」、誕生日
from kernel import now, today
from web import ApiError

KEEP = 30


def month_day(v):
    """月と日だけ。年は持たない"""
    if v is None or v == "":
        return None
    p = str(v).split("-")
    if len(str(v)) != 5 or len(p) != 2 or not 1 <= int(p[0]) <= 12 or not 1 <= int(p[1]) <= (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[int(p[0]) - 1]:
        raise ApiError("誕生日は、月と日で入れてください")
    return str(v)


class Main:
    title = "みんなの広場"
    about = "伝言板、リクエストの「ほしい」、誕生日のお祝い"

    def __init__(self, a):
        self.a = a

    def routes(self):
        return {"GET /api/people": (self.look, 1), "POST /api/board": (self.write, 1), "POST /api/board_del": (self.erase, 1),
                "POST /api/like": (self.like, 1), "POST /api/birthday": (self.birthday, 1)}

    async def look(self, req, uid):
        a = self.a
        u = a.d["users"][uid]
        asks = [{"id": x["id"], "x": x["x"], "st": x["st"], "n": len(x.get("v", [])) + 1, "me": x["u"] == uid or uid in x.get("v", []), "own": x["u"] == uid} for x in a.d["asks"] if not x["st"]]
        return {"board": [{"id": x["id"], "t": x["t"], "n": x["n"], "x": x["x"], "own": x["u"] == uid or u["admin"]} for x in reversed(a.d["board"])],
                "asks": sorted(asks, key=lambda x: -x["n"]), "bd": u.get("bd")}

    async def write(self, req, uid):
        t = " ".join(str(req.body["text"]).split())
        if not 1 <= len(t) <= 60:
            raise ApiError("伝言は1〜60文字で書いてください")
        b = self.a.d["board"]
        if now() and sum(1 for x in b if x["u"] == uid and now() - x["t"] < 3600) >= 5:
            raise ApiError("伝言は1時間に5つまでです", 409)
        b.append({"id": self.a.st.new_id(), "t": now(), "u": uid, "n": self.a.d["users"][uid]["name"], "x": t})
        self.a.d["board"] = b[-KEEP:]
        self.a.st.save()
        return {"ok": True}

    async def erase(self, req, uid):
        for x in self.a.d["board"]:
            if x["id"] == req.body["id"]:
                if x["u"] != uid and not self.a.d["users"][uid]["admin"]:
                    raise ApiError("自分の伝言だけ消せます", 403)
                self.a.d["board"].remove(x)
                self.a.st.save()
                return {"ok": True}
        raise ApiError("その伝言はもうありません", 404)

    async def like(self, req, uid):
        for x in self.a.d["asks"]:
            if x["id"] == req.body["id"] and not x["st"]:
                if x["u"] == uid:
                    raise ApiError("自分のリクエストには押せません")
                v = x.setdefault("v", [])
                if uid in v:
                    v.remove(uid)
                elif len(v) < 40:
                    v.append(uid)
                self.a.st.save()
                return {"n": len(v) + 1, "me": uid in v}
        raise ApiError("そのリクエストはもうありません", 404)

    async def birthday(self, req, uid):
        u = self.a.d["users"][uid]
        if u.get("guest"):
            raise ApiError("家族アカウントだけの機能です")
        d = month_day(req.body["d"])
        if d:
            u["bd"] = d
        else:
            u.pop("bd", None)
        self.a.st.save()
        return {"bd": d}

    def is_day(self, u):
        t = today()
        return bool(u.get("bd")) and t[0] == "2" and (t[5:] == u["bd"] or u["bd"] == "02-29" and t[5:] == "02-28" and int(t[:4]) % 4 != 0)

    def last(self):
        """画面に出す、いちばん新しい伝言。1日で消える"""
        b = self.a.d["board"]
        return {"id": b[-1]["id"], "n": b[-1]["n"], "x": b[-1]["x"]} if b and now() and now() - b[-1]["t"] < 86_400 else None

    def info(self):
        return {"n": len(self.a.d["board"])}
