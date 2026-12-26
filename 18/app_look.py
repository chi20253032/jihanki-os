# 見た目。色、背景、ボタン、音、動きの組み合わせを保存する。商品のラベルに描いた絵も持つ
import json
import os

from web import ApiError

DIR = "data/art"
CHOICE = {"bg": ("sky", "sunset", "sea", "grid", "calm"), "btn": ("pill", "round", "square"), "snd": ("soft", "game", "wood", "off"), "fx": ("roll", "rocket", "spin")}
OK = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.#"


def color(v):
    if not isinstance(v, str) or len(v) != 7 or v[0] != "#":
        raise ApiError("色の形がおかしいです")
    int(v[1:], 16)
    return v


class Main:
    title = "見た目"
    about = "色、背景、音、動きを作って切り替えます。商品のラベルに絵も描けます"

    def __init__(self, a):
        self.a = a
        try:
            os.mkdir(DIR)
        except OSError:
            pass

    def routes(self):
        return {"POST /api/admin/look": (self.put, 2), "POST /api/admin/look_use": (self.use, 2), "POST /api/admin/look_del": (self.drop, 2),
                "GET /api/art": (self.art, 0), "POST /api/admin/art": (self.draw, 2)}

    async def put(self, req, uid):
        b = req.body
        L = self.a.d["looks"]
        n = str(b["n"]).strip()
        if not 1 <= len(n) <= 12:
            raise ApiError("名前は1〜12文字で入れてください")
        x = {"n": n, "a": color(b["a"]) if b.get("a") else None, "b": color(b["b"]) if b.get("b") else None}
        for k, v in CHOICE.items():
            if b[k] not in v:
                raise ApiError("選択がおかしいです")
            x[k] = b[k]
        for i, o in enumerate(L):
            if o["id"] == b.get("id"):
                x["id"] = o["id"]
                L[i] = x
                break
        else:
            if len(L) >= 10:
                raise ApiError("見た目は10個までです")
            x["id"] = self.a.st.new_id()
            L.append(x)
        self.a.st.save()
        return {"id": x["id"]}

    def set(self, i):
        if i is not None and not any(x["id"] == i for x in self.a.d["looks"]):
            raise ApiError("その見た目はありません", 404)
        self.a.d["settings"]["look"] = i

    async def use(self, req, uid):
        self.set(req.body["id"])
        self.a.st.save()
        return {"ok": True}

    async def drop(self, req, uid):
        i = req.body["id"]
        self.a.d["looks"] = [x for x in self.a.d["looks"] if x["id"] != i]
        if self.a.d["settings"]["look"] == i:
            self.a.d["settings"]["look"] = None
        self.a.st.save()
        return {"ok": True}

    def now(self):
        for x in self.a.d["looks"]:
            if x["id"] == self.a.d["settings"]["look"]:
                return x
        return None

    # --- ラベルの絵。線の集まりとして持つので、大きく表示してもきれい
    def path(self, pid):
        if pid not in self.a.d["products"]:
            raise ApiError("その商品はありません", 404)
        return "%s/%s.txt" % (DIR, pid)

    async def art(self, req, uid):
        try:
            p = self.path(req.query.get("id", ""))
            os.stat(p)
            with open(p) as f:
                return {"art": f.read()}
        except OSError:
            return {"art": ""}

    async def draw(self, req, uid):
        pid, s = str(req.body["id"]), req.body["art"]
        p = self.path(pid)
        if not isinstance(s, str) or len(s) > 3600 or [c for c in s if c not in OK]:
            raise ApiError("絵が細かすぎます。線を減らしてください")
        x = self.a.d["products"][pid]
        if s:
            with open(p + ".tmp", "w") as f:
                f.write(s)
            os.rename(p + ".tmp", p)
            x["art"] = x.get("art", 0) % 9999 + 1
        else:
            try:
                os.remove(p)
            except OSError:
                pass
            x.pop("art", None)
        self.a.st.save()
        return {"ok": True}

    def save_all(self):
        """控えに入れる絵"""
        out = {}
        n = 0
        for f in os.listdir(DIR):
            if f.endswith(".txt") and f[:-4] in self.a.d["products"]:
                with open(DIR + "/" + f) as h:
                    s = h.read()
                n += len(s)
                if n > 20_000:
                    break
                out[f[:-4]] = s
        return out

    def put_all(self, d):
        for pid, s in d.items():
            if pid in self.a.d["products"] and isinstance(s, str) and len(s) <= 3600 and not [c for c in s if c not in OK]:
                with open("%s/%s.txt" % (DIR, pid), "w") as f:
                    f.write(s)

    def info(self):
        return self.a.d["looks"]
