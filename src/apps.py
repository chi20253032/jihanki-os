# アプリ：機能を1つずつ別のファイルにして動かす。1つが壊れても、ほかと販売は止まらない
# app_○○.py に class Main を書き、LIST に足す。
#   title  画面に出す名前      about  1行の説明
#   routes()  {"GET /api/admin/x": (関数, 2)}    run()  ずっと動く仕事（無ければ書かない）
#   info()    管理画面に渡す情報                 alerts()  お知らせの文の一覧
#   can  使ってよい部品（下の NEED の右側の名前）。書いていないものにさわると断られる
#   sold(i)   1本出たとき                       stop()  オフにするときの片付け（要るときだけ）
import gc
import sys

from web import ApiError

LIST = ("stock", "make", "build", "unjam", "life", "stats", "ai", "plan", "look", "people", "event", "backup", "repair", "night", "power", "check", "friends")
NEED = {"hw": "servo", "wlan": "wifi", "cfg": "secret", "boot": "system", "base": "system", "guard": "system", "web": "system",
        "sudo": "system", "routes": "system", "leave": "system", "update_apply": "update", "put_back": "restore", "snapshot": "restore", "guest": "wifi"}
NAMES = {"servo": "サーボ", "wifi": "Wi-Fi", "secret": "パスワードと鍵", "system": "起動と守り", "update": "更新", "restore": "控えと復元"}
SECRET = ("wifi_ssid", "wifi_pass", "spare", "update_key", "setup_code")


class Gate:
    """アプリに渡す窓口。許可していない部品には、まちがってもさわれない"""

    def __init__(self, a, name, can):
        for k, v in (("_a", a), ("_n", name), ("_c", can)):
            object.__setattr__(self, k, v)

    def _ok(self, k):
        n = NEED.get(k)
        if n and n not in self._c:
            self._a.k.log("warn", "アプリ「%s」が、許可のない「%s」を使おうとしたので断りました" % (self._n, NAMES[n]))
            raise ApiError("アプリに許可がありません", 403)

    def __getattr__(self, k):
        self._ok(k)
        return getattr(self._a, k)

    def __setattr__(self, k, v):
        self._ok(k)
        setattr(self._a, k, v)

    def opt(self, k, default=None):
        """設定ファイルの値。パスワードと鍵は渡さない"""
        if k in SECRET:
            self._ok("cfg")
        return self._a.cfg.get(k, default)


class Apps:
    def __init__(self, a, safe=False):
        self.a = a
        self.on = {}
        self.rows = []
        self.routes = {}
        off = a.d["settings"].get("apps_off") or []
        for name in LIST:
            row = {"id": name, "title": name, "about": "", "on": False, "error": ""}
            self.rows.append(row)
            gc.collect()
            try:
                m = __import__("app_" + name).Main
                row["title"] = m.title
                row["about"] = m.about
                if not safe and name not in off:
                    self._load(row)
            except Exception as e:
                self._bad(name, e)

    def row(self, name):
        for r in self.rows:
            if r["id"] == name:
                return r
        return None

    def _load(self, row):
        name = row["id"]
        m = __import__("app_" + name).Main
        can = getattr(m, "can", ())
        row["can"] = [NAMES[c] for c in can]
        x = m(Gate(self.a, name, can))
        self.routes.update(x.routes())
        self.on[name] = x
        row["on"] = True
        row["error"] = ""

    def start(self):
        for x in self.on.values():
            self._spawn(x)

    def _spawn(self, x):
        if hasattr(x, "run"):
            self.a.k.spawn(x.title, x.run)

    def set(self, name, on):
        """動いたままオンとオフを切り替える"""
        row = self.row(name)
        if on == row["on"]:
            return
        if on:
            self._load(row)
            self._spawn(self.on[name])
            return
        x = self.on.pop(name)
        for k in x.routes():
            self.routes.pop(k, None)
        self.a.k.stop(x.title)
        if hasattr(x, "stop"):
            x.stop()
        row["on"] = False

    def _bad(self, name, e):
        sys.print_exception(e)
        self.row(name)["error"] = "%r" % e
        self.a.k.log("error", "アプリ「%s」でエラー: %r" % (name, e))

    def _each(self, fn, *a):
        out = []
        for name, x in self.on.items():
            f = getattr(x, fn, None)
            if f:
                try:
                    out.append((name, f(*a)))
                except Exception as e:
                    self._bad(name, e)
        return out

    def info(self):
        return dict(self._each("info"))

    def alerts(self):
        return [m for _, v in self._each("alerts") for m in v]

    def event(self, name, *a):
        self._each(name, *a)
