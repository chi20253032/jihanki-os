# 保存：全部を1つのファイルに入れ、書き終えてから入れ替える（停電しても前か後のどちらかが残る）
# 注意：前の版に戻ることがあるので、項目は「足す」だけにして、消したり意味を変えたりしない。
import json
import os

FILE = "data/state.json"
JOURNAL = "data/journal.log"        # 保存のたびに、在庫と「出している途中」だけを1行足す。控えから戻すとき、最後の1本まで追いつく

DEFAULT = {
    "schema": 1,
    "settings": {"name": "おうち自販機", "reg_open": True, "sensor": False, "welcome": 0,
                 "guest_on": False, "guest_pass": "", "guest_points": 300, "guest_limit": 2, "guest_total": 10, "guest_net": True, "guest_pause": False, "free": True,
                 "apps_off": [], "power_min": 60, "theme": "auto", "shake": 10, "event": True, "look": None},
    "products": {
        "1": {"name": "ONICHA コーン茶", "price": 150, "size": "L", "temp": "cold", "liquid": "#d79a2b", "label": "#f2c230", "cap": "#3a2a1c"},
        "2": {"name": "お～いお茶", "price": 150, "size": "L", "temp": "cold", "liquid": "#a9b83e", "label": "#1f7a45", "cap": "#f4f6f2"},
        "3": {"name": "むぎ茶", "price": 130, "size": "L", "temp": "cold", "liquid": "#9a4f1c", "label": "#c8372d", "cap": "#f4f6f2"},
        "4": {"name": "Qoo りんご", "price": 130, "size": "L", "temp": "cold", "liquid": "#f0dc8c", "label": "#d9343f", "cap": "#2f6fd0"},
    },
    "lanes": [
        {"p": "1", "stock": 0, "on": True, "angle": 52},
        {"p": "2", "stock": 0, "on": True, "angle": 128},
        {"p": "3", "stock": 0, "on": True, "angle": 52},
        {"p": "4", "stock": 0, "on": True, "angle": 128},
        {"p": None, "stock": 0, "on": True, "angle": 52},
        {"p": None, "stock": 0, "on": True, "angle": 128},
    ],
    "servos": [{"home": 90, "hold": 600, "size": "L"} for _ in range(3)],
    "users": {},
    "sessions": {},         # 1.1までが使う。前の版に戻っても壊れないよう空のまま残す
    "sess": {},
    "next_id": 100,
    "days": {},
    "lane_days": {},        # 列ごとの、日ごとの本数（売り切れ予想に使う）
    "jams": {},             # 列ごとの、詰まった回数と慣らしテストの結果
    "made": [],             # 本体づくりで、終わったもの
    "plans": [],            # 予定
    "looks": [],            # 作った見た目
    "events": [],           # 作ったイベント
    "board": [],            # 伝言板
    "rules": [],            # 自動化
    "asks": [],             # 入れてほしい商品のリクエスト
    "seed": 0,              # あとから足した商品を、もう入れたか
    "guest": {"day": "", "total": 0, "dev": {}},
    "pending": None,
    "seq": 0,               # 保存した回数。控え帳のどこまで入っているか
}


def arms(d):
    """棒がシーソーや壁に当たらない角度にそろえる（前の版の初期値 10/170 は新しい初期値へ）"""
    for x in d["lanes"]:
        a = x["angle"]
        x["angle"] = {10: 52, 170: 128}.get(a, max(45, min(135, a)))


def seed(d):
    """4.0で商品を2つ足す。1回だけなので、消したらもう出てこない"""
    if d["seed"]:
        return
    d["seed"] = 1
    for i, name, liquid, label, cap in ((4, "ボス カフェオレ", "#b98a5e", "#e9d9bd", "#1d3f86"), (5, "LEMONMADE", "#f4e58a", "#ffd91f", "#f4f6f2")):
        if name in [p["name"] for p in d["products"].values()]:
            continue
        k = str(d["next_id"])
        d["next_id"] += 1
        d["products"][k] = {"name": name, "price": 150, "size": "L", "temp": "cold", "liquid": liquid, "label": label, "cap": cap}
        if d["lanes"][i]["p"] is None and d["servos"][2]["size"] == "L":
            d["lanes"][i]["p"] = k


def sound(d):
    """形が正しいか。壊れた控えを、まちがって使わない"""
    try:
        return len(d["lanes"]) == 6 and len(d["servos"]) == 3 and all(isinstance(d[k], dict) for k in ("settings", "products", "users")) and all("stock" in x and "p" in x for x in d["lanes"])
    except (KeyError, TypeError):
        return False


class Store:
    def __init__(self):
        self.recovered = False
        self.d = self._read(FILE)
        for p in (FILE + ".tmp", FILE + ".bak", FILE + ".old"):     # 入れ替える途中で電源が切れたら、.tmp がいちばん新しい
            if self.d is None:
                self.d = self._read(p)
                self.recovered = self.d is not None
        if self.d is None:
            self.d = self._daily()
            self.recovered = self.d is not None
        if self.d is None:
            self.d = json.loads(json.dumps(DEFAULT))
        for k in DEFAULT:                       # 新しい版で増えた項目を足す
            if k not in self.d:
                self.d[k] = json.loads(json.dumps(DEFAULT[k]))
        for k in DEFAULT["settings"]:
            self.d["settings"].setdefault(k, DEFAULT["settings"][k])
        self.d["settings"]["guest_net"] = True          # ネットはいつもオン。止めるのは1人ずつか、一時停止で
        self.d["settings"]["free"] = True                # ずっと無料。値段と残高は、前の版のために残してあるだけ
        for k, v in self.d["sessions"].items():         # 古い形のログイン情報を引っ越す
            self.d["sess"][k] = v if isinstance(v, dict) else {"u": v, "t": 0, "ip": "", "d": "前からの端末"}
        self.d["sessions"] = {}
        arms(self.d)
        seed(self.d)
        self.saves = 0
        self.caught = self._catch_up() if self.recovered else 0
        if self.recovered:
            os.rename(self._tmp(), FILE)        # 控えは残したまま直す

    @staticmethod
    def _last():
        """控え帳の、最後まで書けている行"""
        x = None
        try:
            os.stat(JOURNAL)
            with open(JOURNAL) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                        if len(r) == 4 and len(r[1]) == 6 and all(len(v) == 3 for v in r[1]):
                            x = r
                    except (ValueError, TypeError):
                        pass
        except (OSError, UnicodeError):
            pass
        return x

    def _catch_up(self):
        """控えが古いとき、在庫などを控え帳の最後の行に合わせる。何回分か進めたかを返す"""
        r = self._last()
        if not r or r[0] <= self.d["seq"]:
            return 0
        n = r[0] - self.d["seq"]
        for lane, v in zip(self.d["lanes"], r[1]):
            if lane["p"] == v[0]:
                lane["stock"], lane["on"] = v[1], v[2]
        self.d["pending"] = r[2]
        self.d["seq"] = r[0]
        return n

    def _note(self):
        d = self.d
        try:
            if os.stat(JOURNAL)[6] > 6000:
                os.remove(JOURNAL)
        except OSError:
            pass
        with open(JOURNAL, "a") as f:
            f.write(json.dumps([d["seq"], [[x["p"], x["stock"], x["on"]] for x in d["lanes"]], d["pending"], 0]) + "\n")

    @staticmethod
    def _read(path):
        try:
            os.stat(path)
            with open(path) as f:
                d = json.load(f)
            return d if sound(d) else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def _daily():
        """最後の手段。毎日の控えの、いちばん新しいもの"""
        try:
            for n in sorted(os.listdir("data/bk"), reverse=True):
                if n[0] == "2" and n.endswith(".json"):
                    with open("data/bk/" + n) as f:
                        d = json.load(f).get("data")
                    if sound(d):
                        return d
        except (OSError, ValueError, AttributeError):
            pass
        return None

    def _tmp(self):
        with open(FILE + ".tmp", "w") as f:
            json.dump(self.d, f)
        return FILE + ".tmp"

    def save(self):
        self.d["seq"] += 1
        tmp = self._tmp()
        try:
            self._note()
        except OSError:
            pass
        try:
            os.rename(FILE, FILE + ".bak")      # 1つ前の状態を控えにする
        except OSError:
            pass
        os.rename(tmp, FILE)
        self.saves += 1
        if self.saves % 25 == 1:                # ときどき、もう1つ別の控えも作る
            try:
                with open(tmp, "w") as f:
                    json.dump(self.d, f)
                os.rename(tmp, FILE + ".old")
            except OSError:
                pass

    def new_id(self):
        n = self.d["next_id"]
        self.d["next_id"] = n + 1
        return str(n)


def load_config():
    with open("data/config.json") as f:
        return json.load(f)
