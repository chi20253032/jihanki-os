# アプリ：機能を1つずつ別のファイルにして動かす。1つが壊れても、ほかと販売は止まらない
# app_○○.py に class Main を書き、LIST に足す。
#   title  画面に出す名前      about  1行の説明
#   routes()  {"GET /api/admin/x": (関数, 2)}    run()  ずっと動く仕事（無ければ書かない）
#   info()    管理画面に渡す情報                 alerts()  お知らせの文の一覧
#   can  使ってよい部品（下の NEED の右側の名前）。書いていないものにさわると断られる
#   sold(i)   1本出たとき                       stop()  オフにするときの片付け（要るときだけ）
import gc
import json
import os
import sys

from web import ApiError

HUNG = "data/hung.json"          # 固まった回数。アプリの名前 → 回数
LIST = ("stock", "make", "build", "unjam", "life", "stats", "ai", "plan", "rules", "look", "people", "event", "push", "backup", "repair", "night", "power", "check", "pad", "relay", "friends")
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
    def __init__(self, a, safe=False, hung=None):
        self.a = a
        self.on = {}
        self.rows = []
        self.routes = {}
        self.err = {}               # アプリ → [続けて出たエラーの数, 作り直した時刻の一覧]
        a.k.on_fail = self.task_failed
        self.hung = self._hung(hung)
        off = a.d["settings"].get("apps_off") or []
        # 大きいpadを先に読み込み、ほかのアプリの分で空きメモリが細切れになるのを防ぐ。
        # 起動順は変えない。失敗したら通常の読み込みで再試行・記録する。
        gc.collect()
        try:
            __import__("app_pad")
        except Exception:
            pass
        for name in LIST:
            row = {"id": name, "title": name, "about": "", "on": False, "error": ""}
            self.rows.append(row)
            gc.collect()
            try:
                m = __import__("app_" + name).Main
                row["title"] = m.title
                row["about"] = m.about
                if self.hung.get(m.title, 0) >= 2 and not safe and name not in off:
                    row["error"] = "2回固まったので、休ませています。オンにすると、もう一度動かします"
                    a.k.log("error", "アプリ「%s」が2回固まったので、休ませました。ほかの機能は動いています" % m.title)
                    continue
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

    # --- 1つが止まっても、そのアプリだけ立て直す
    @staticmethod
    def _hung(title=None, drop=None):
        """固まったアプリの回数を読む。titleがあれば1つ増やし、dropがあれば忘れる"""
        d = {}
        try:
            os.stat(HUNG)
            with open(HUNG) as f:
                d = json.load(f)
        except (OSError, ValueError):
            pass
        if title or drop in d:
            if title:
                d[title] = d.get(title, 0) + 1
            d.pop(drop, None)
            try:
                with open(HUNG, "w") as f:
                    json.dump(d, f)
            except OSError:
                pass
        return d

    def forgive(self, name):
        """人がオンにし直したら、前の失敗は忘れる"""
        row = self.row(name)
        self.err.pop(name, None)
        self.hung = self._hung(None, row["title"])
        if not row["on"]:
            row["error"] = ""

    def task_failed(self, title):
        for r in self.rows:
            if r["title"] == title and r["on"]:
                self.heal(r["id"], True)
                return True
        return False

    def heal(self, name, inside=False):
        """アプリを1つだけ作り直す。1時間に3回だめなら、そのアプリだけ止める。inside=その仕事の中から呼ばれた"""
        row = self.row(name)
        e = self.err.setdefault(name, [0, []])
        t = self.a.k.uptime
        e[0] = 0
        e[1] = [x for x in e[1] if t - x < 3600] + [t]
        x = self.on.pop(name, None)
        if x:
            for k in x.routes():
                self.routes.pop(k, None)
            if inside:
                self.a.k.jobs.pop(x.title, None)        # 自分で自分を止めると、作り直しの途中で切れる
                self.a.k.tasks.pop(x.title, None)
            else:
                self.a.k.stop(x.title)
        row["on"] = False
        if len(e[1]) >= 3:
            row["error"] = "作り直しても止まるので、休ませています。オンにすると、もう一度動かします"
            self.a.k.log("error", "アプリ「%s」を休ませました。ほかの機能は動いています" % row["title"])
            return
        try:
            self._load(row)
            self._spawn(self.on[name])
            row["healed"] = row.get("healed", 0) + 1
            self.a.k.log("warn", "アプリ「%s」だけを作り直しました" % row["title"])
        except Exception as x:
            self._bad(name, x)

    def _bad(self, name, e):
        sys.print_exception(e)
        self.row(name)["error"] = "%r" % e
        self.a.k.log("error", "アプリ「%s」でエラー: %r" % (name, e))

    def _each(self, fn, *a):
        out = []
        sick = []
        for name, x in list(self.on.items()):
            f = getattr(x, fn, None)
            if f:
                try:
                    out.append((name, f(*a)))
                    if name in self.err:
                        self.err[name][0] = 0
                except Exception as e:
                    self._bad(name, e)
                    n = self.err.setdefault(name, [0, []])
                    n[0] += 1
                    if n[0] >= 3:
                        sick.append(name)
        for name in sick:
            self.heal(name)
        return out

    def info(self):
        return dict(self._each("info"))

    def alerts(self):
        return [m for _, v in self._each("alerts") for m in v]

    def event(self, name, *a):
        self._each(name, *a)
