# アプリ：機能を1つずつ別のファイルにして動かす。1つが壊れても、ほかと販売は止まらない
# app_○○.py に class Main を書き、LIST に足す。
#   title  画面に出す名前      about  1行の説明
#   routes()  {"GET /api/admin/x": (関数, 2)}    run()  ずっと動く仕事（無ければ書かない）
#   info()    管理画面に渡す情報                 alerts()  お知らせの文の一覧
#   sold(i)   1本出たとき                       stop()  オフにするときの片付け（要るときだけ）
import gc
import sys

LIST = ("stock", "make", "build", "unjam", "backup", "night", "power", "check", "friends")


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
        x = __import__("app_" + name).Main(self.a)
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
