# 自販機OS 本体：API、商品を出す処理、管理
import gc
gc.collect()                    # 自分を読み込んだときのごみを先に片付け、メモリが細切れになるのを防ぐ
gc.threshold(24_000)
import asyncio
import json
import os
import time
import machine
import network

import crypt
import portal
import kernel
import setup_ap
from clock import Clock
from apps import Apps
import updater
import base
from base import Base
from drivers import Hardware
from guard import Guard
from kernel import BOOTS, Kernel, append, black_box, last_boot, names, note, now, quiet, reset, take, today
from store import Store, arms, load_config
from web import HOST, ApiError, Server

SALES = "data/sales.jsonl"


def text(v, limit, what):
    v = str(v).strip()
    if not 1 <= len(v) <= limit:
        raise ApiError("%sは1〜%d文字で入れてください" % (what, limit))
    return v


def device(ua):
    """端末のだいたいの種類"""
    ua = ua.lower()
    for k, name in (("iphone", "iPhone"), ("ipad", "iPad"), ("android", "Android"), ("windows", "Windows"), ("mac os", "Mac"), ("cros", "Chromebook"), ("linux", "Linux")):
        if k in ua:
            return name
    return "不明な端末"


def number(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ApiError("%sは%d〜%dで入れてください" % (what, lo, hi))
    return v


def color(v):
    if not isinstance(v, str) or len(v) != 7 or v[0] != "#":
        raise ApiError("色の形がおかしいです")
    int(v[1:], 16)
    return v


class App:
    def __init__(self, boot, slot):
        self.boot = boot
        self.k = Kernel()
        self.cfg = load_config()
        if self.cfg.get("test"):
            kernel.SHIFT = self.cfg.get("shift", 0)
        self.time = Clock()
        self.lan = None                 # 家のルーターが jihanki.lan を教えているか
        self.began = None               # 最後に動かした列と時刻
        self.hand = {}                  # 別のURLへ移るときの、1回だけの引き継ぎ券
        self.slot = slot
        self.box_at, self.box = black_box() or (0, [])      # 前の起動で、していた仕事と最後のできごと
        self.st = Store()
        self.d = self.st.d
        self.hw = Hardware()
        self.lock = asyncio.Lock()      # サーボ・在庫・更新は一度に1つだけ
        self.results = {}               # 注文番号 → 結果（通信が切れても二重に買わないため）
        self.fails = {}
        self.jobs = 0
        self.busy = ""
        self.going = None               # もうすぐ再起動するとき {"why": 理由, "s": 戻るまでの目安(秒)}
        self.seen = {}                  # 友達の住所 → 最後に来た時刻
        self.refill = None              # 補充中
        self.idle_s = 0                 # だれも使っていない秒数
        self.nap = False                # おやすみ中
        self.wake = lambda: None
        self.safe = False               # セーフモード（販売だけで動く）
        self.apps = None
        self.boot_id = "%x" % int.from_bytes(os.urandom(4), "little")
        self.port = self.cfg.get("port", 80)
        self.wlan = network.WLAN(network.STA_IF)
        self.upd = {"state": "", "progress": 0, "found": None}
        self.checking = {"on": False, "err": "", "n": 0}      # 裏でしている、更新の確認
        try:
            with open(slot + "/version.json") as f:
                self.ver = json.load(f)
        except (OSError, ValueError):
            self.ver = {"version": "開発版", "build": 0}
        self.web = Server(self.dispatch, slot, self.k.log)
        self.web.test = bool(self.cfg.get("test"))
        self.guest = portal.Guest(self.d["settings"], self.wlan, self.k.log, self.cfg.get("guest_dns", 53))
        self.base = Base(self.k.log)
        self.tls = not self.base.trial or updater.can_tls()     # 大きな続きのメモリが要るので、起動してすぐ、細切れになる前に確かめる
        self.guard = Guard(self.k.log)
        self.web.guard = self.guard
        self.token = "%s-%s" % (self.ver["version"], self.ver["build"])
        self.web.token = self.token
        self.web.on_page = self.used
        self.web.joined = lambda ip: bool(self.at(ip))
        self.web.big = self.big_ok
        self.sudo = {}                  # 管理者パスワードを確認済みの端末 → 期限
        self.notices = []
        self.wifi_state = ""
        self.low_mem = 0
        self.routes = {
            "GET /api/devices": (self.devices, 1),
            "POST /api/device_out": (self.device_out, 1),
            "POST /api/admin/sudo": (self.sudo_on, 2),
            "POST /api/admin/unblock": (self.unblock, 2),
            "POST /api/admin/notices": (self.notices_clear, 2),
            "GET /api/admin/backup": (self.backup, 2),
            "POST /api/admin/restore": (self.restore, 2),
            "POST /api/admin/wifi_spare": (self.wifi_spare, 2),
            "POST /api/guest": (self.guest_join, 0),
            "POST /api/admin/guest": (self.guest_admin, 2),
            "POST /api/admin/ask": (self.ask_reply, 2),
            "GET /api/my": (self.my, 1),
            "POST /api/my": (self.my_set, 1),
            "POST /api/ask": (self.ask, 1),
            "POST /api/family": (self.family, 1),
            "GET /api/state": (self.state, 0),
            "GET /api/time": (self.time_now, 0),
            "GET /api/hello": (self.hello, 0),
            "POST /api/ready": (self.ready, 1),
            "POST /api/handoff": (self.handoff, 1),
            "POST /api/handoff_use": (self.handoff_use, 0),
            "POST /api/admin/fell": (self.fell, 2),
            "POST /api/admin/rollback": (self.rollback, 2),
            "POST /api/register": (self.register, 0),
            "POST /api/login": (self.login, 0),
            "POST /api/logout": (self.logout, 0),
            "POST /api/buy": (self.buy, 1),
            "GET /api/result": (self.result, 1),
            "GET /api/history": (self.history, 1),
            "POST /api/password": (self.change_pw, 1),
            "GET /api/admin": (self.admin, 2),
            "GET /api/admin/sales": (self.sales, 2),
            "POST /api/admin/product": (self.product, 2),
            "POST /api/admin/product_delete": (self.product_delete, 2),
            "POST /api/admin/lane": (self.lane, 2),
            "POST /api/admin/servo": (self.servo, 2),
            "POST /api/admin/test": (self.test, 2),
            "POST /api/admin/user": (self.user, 2),
            "POST /api/admin/settings": (self.settings, 2),
            "POST /api/admin/pending": (self.pending, 2),
            "POST /api/admin/update_check": (self.update_check, 2),
            "POST /api/admin/update_apply": (self.update_apply, 2),
            "POST /api/admin/update_source": (self.update_source, 2),
            "POST /api/admin/wifi": (self.wifi_again, 2),
            "POST /api/admin/reboot": (self.reboot, 2),
        }

    def used(self):
        """だれかが使った。おやすみ中なら、先に起きる"""
        self.idle_s = 0
        if self.nap:
            self.wake()

    # ===== 認証 =====
    def who(self, req):
        sid = req.session()
        if not sid:
            return None
        k = crypt.sha(sid)[:32]
        s = self.d["sess"].get(k)
        if not s:
            return None
        if s["t"] and now() and now() - s["t"] > 7_776_000:      # 90日で切れる
            self.d["sess"].pop(k)
            return None
        if s["ip"] != req.ip:
            s["ip"] = req.ip
        return s["u"] if s["u"] in self.d["users"] else None

    def big_ok(self, req):
        uid = self.who(req)
        return req.path in ("/api/admin/restore", "/api/admin/photo") and uid and not req.guest and self.d["users"][uid]["admin"]

    def has_sudo(self, req):
        t = self.sudo.get(crypt.sha(req.session())[:32])
        return t is not None and time.ticks_diff(t, time.ticks_ms()) > 0

    async def sudo_on(self, req, uid):
        key = "sudo" + uid
        self.throttle(key)
        self.failed(key)
        u = self.d["users"][uid]
        if not crypt.same(await crypt.password(str(req.body["pw"])[:64], u["salt"]), u["hash"]):
            self.guard.fail(req.ip)
            raise ApiError("パスワードがちがいます", 403)
        self.fails.pop(key, None)
        if len(self.sudo) > 20:
            self.sudo.clear()
        self.sudo[crypt.sha(req.session())[:32]] = time.ticks_add(time.ticks_ms(), 900_000)     # 15分
        return {"ok": True}

    # ===== 端末と守り =====
    async def devices(self, req, uid):
        me = crypt.sha(req.session())[:32]
        return {"rows": [{"id": k[:10], "d": s["d"], "ip": s["ip"], "t": s["t"], "me": k == me} for k, s in self.d["sess"].items() if s["u"] == uid]}

    async def device_out(self, req, uid):
        i = str(req.body["id"])
        ss = self.d["sess"]
        for k in [k for k in ss if ss[k]["u"] == uid and (k[:10] == i or i == "others" and k != crypt.sha(req.session())[:32])]:
            ss.pop(k)
            self.sudo.pop(k, None)
        self.st.save()
        return {"ok": True}

    async def unblock(self, req, uid):
        self.guard.free(str(req.body["ip"]))
        return {"ok": True}

    async def notices_clear(self, req, uid):
        self.notices.clear()
        return {"ok": True}

    async def backup(self, req, uid):
        if not self.has_sudo(req):
            raise ApiError("sudo", 428)
        return self.snapshot(True)

    def snapshot(self, web=False):
        d = dict(self.d)
        d["sess"] = {}
        d["pending"] = None
        art = self.apps.on.get("look")
        if web:                 # 毎日の控えでは、マクロは別のファイルに書く
            d["macros"] = self.part("pad", "keep")
            left = len(self.apps.on["pad"].s["macros"]) - len(d["macros"]) if d["macros"] is not None else 0
        else:
            left = 0
        return {"jihanki_backup": 1, "art": art.save_all() if art else {}, "version": self.ver["version"], "t": now(), "macros_left": left, "data": d}

    async def restore(self, req, uid):
        self.idle()
        self.put_back(req.body)
        return {"ok": True}

    def put_back(self, b):
        d = b.get("data")
        try:
            ok = b["jihanki_backup"] == 1 and d["schema"] == 1 and len(d["lanes"]) == 6 and len(d["servos"]) == 3
            for u in d["users"].values():
                ok = ok and isinstance(u["name"], str) and isinstance(u["balance"], int) and isinstance(u["hash"], str)
            for p in d["products"].values():
                ok = ok and isinstance(p["price"], int) and isinstance(p["name"], str) and color(p["liquid"]) and color(p["label"]) and color(p["cap"]) and p["size"] in ("L", "S") and p["temp"] in ("cold", "hot", "room")
            for x in d["lanes"]:
                ok = ok and (x["p"] is None or x["p"] in d["products"]) and 0 <= x["stock"] <= 30 and 5 <= x["angle"] <= 175
            for x in d["servos"]:
                ok = ok and 5 <= x["home"] <= 175 and 100 <= x["hold"] <= 3000 and x["size"] in ("L", "S")
            ok = ok and any(u["admin"] for u in d["users"].values())
        except (KeyError, TypeError, ValueError, AttributeError):
            ok = False
        if not ok:
            raise ApiError("控えのファイルではないか、壊れています")
        for k in ("products", "lanes", "servos", "users", "next_id", "days"):
            self.d[k] = d[k]
        for k in ("lane_days", "seed", "asks", "jams", "made", "plans", "looks", "events", "board", "rules"):
            if k in d:
                self.d[k] = d[k]
        arms(self.d)
        for k in self.d["settings"]:
            if k in d["settings"]:
                self.d["settings"][k] = d["settings"][k]
        self.d["settings"]["free"] = self.d["settings"]["guest_net"] = True
        x = self.apps.on.get("pad")
        if x and isinstance(d.get("macros"), list) and d["macros"]:
            x.put_all(d["macros"])
        art = self.apps.on.get("look")
        if art and isinstance(b.get("art"), dict):
            art.put_all(b["art"])
        if art:
            art.tidy()
        self.d["sess"].clear()
        self.d["pending"] = None
        self.sudo.clear()
        self.st.save()
        self.k.log("warn", "控えから復元しました")

    async def wifi_spare(self, req, uid):
        ssid = str(req.body["ssid"]).strip()
        pw = str(req.body["pass"])
        if len(ssid.encode()) > 32 or pw and not 8 <= len(pw) <= 64:
            raise ApiError("Wi-Fi名は32文字まで、パスワードは8文字以上です")
        self.cfg["spare"] = {"ssid": ssid, "pass": pw} if ssid else None
        setup_ap.save_config(self.cfg)
        return {"ok": True}

    def boots(self):
        rows = []
        try:
            os.stat(BOOTS)
            with open(BOOTS) as f:
                for line in f:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        pass
                    if len(rows) > 12:
                        rows.pop(0)
        except OSError:
            pass
        return rows

    def alerts(self):
        out = []
        if self.low_mem > 2:
            out.append("メモリが少なくなっています。空いているときに再起動します")
        for n, t in self.k.tasks.items():
            if t["restarts"] > 3:
                out.append("「%s」が何度もやり直しています" % n)
        v = os.statvfs(".")
        if v[0] * v[3] < 150_000:
            out.append("保存できる容量が少なくなっています")
        if not now():
            out.append("時計が合っていません。日ごとの集計ができません")
        for i, lane in enumerate(self.d["lanes"]):
            if lane["p"] and not lane["on"]:
                out.append("%d列目が止まっています" % (i + 1))
        if self.safe:
            out.insert(0, "続けて止まったので、セーフモードで動いています。出すことだけできます。「本体」から再起動すると、普段の動きに戻ります")
        return out + self.apps.alerts()

    async def dispatch(self, req):
        if req.method == "POST" or req.path not in ("/api/state", "/api/time", "/api/hello"):
            self.used()
        if req.method == "POST":
            note("操作 " + req.path)
        key = req.method + " " + req.path
        route = self.routes.get(key) or self.apps and self.apps.routes.get(key)
        if not route:
            raise ApiError("見つかりません", 404)
        fn, level = route
        uid = self.who(req)
        if req.guest:
            if len(self.seen) > 40:
                self.seen.clear()
            self.seen[req.ip] = self.k.uptime
            if any(u.get("blocked") and u.get("ip") == req.ip for u in self.d["users"].values()) or uid and self.d["users"][uid].get("blocked"):
                raise ApiError("この自販機は使えません。家の人に聞いてください", 403)
        if level and not uid:
            raise ApiError("ログインしてください", 401)
        if level == 2 and not self.d["users"][uid]["admin"]:
            raise ApiError("管理者だけが使えます", 403)
        if req.guest and level == 2:
            raise ApiError("友達Wi-Fiからは管理画面を開けません", 403)
        if level == 2 and req.method == "POST" and req.path not in ("/api/admin/sudo", "/api/admin/test", "/api/admin/fell", "/api/admin/make", "/api/admin/update_check", "/api/admin/notices", "/api/admin/pad") and not self.has_sudo(req):
            raise ApiError("sudo", 428)         # 画面がパスワードを聞いて、もう一度送る
        return await fn(req, uid)

    def me(self, uid):
        u = self.d["users"].get(uid)
        if not u:
            return None
        out = {"id": uid, "name": u["name"], "balance": u["balance"], "admin": u["admin"], "guest": bool(u.get("guest"))}
        if u.get("guest"):
            out["left"] = self.guest_left(uid, u.get("ip", ""))
            out["invite"] = bool(u.get("invite"))
        elif u.get("lim") is not None:
            out["left"] = self.home_left(u)
        for k in ("face", "color", "fav", "sound"):
            out[k] = u.get(k)
        x = self.apps.on.get("people") if self.apps else None
        out["bday"] = bool(x and x.is_day(u))
        out["wait"] = u.get("wait", [])
        out["news"] = [self.d["products"][p]["name"] for p in out["wait"] if p in self.d["products"] and any(x["p"] == p and self.sellable(i) for i, x in enumerate(self.d["lanes"]))]
        return out

    def home_left(self, u):
        """家族の、今日あと何本か"""
        d = u.get("dn") or {}
        return max(0, u["lim"] - (d.get("n", 0) if d.get("d") == today() else 0))

    def at(self, ip):
        """その住所でつないでいる、ログイン済みの人"""
        for i, u in self.d["users"].items():
            if ip and u.get("ip") == ip and not u.get("out") and not u.get("blocked"):
                return i
        return None

    def net(self, uid):
        """その人のネットを、今の決まりに合わせて出す・止める"""
        u = self.d["users"][uid]
        if u.get("ip"):
            self.guest.allow(u["ip"], not (u.get("net_off") or u.get("blocked") or u.get("out") or self.d["settings"]["guest_pause"]))

    # ===== 自分のこと =====
    async def my(self, req, uid):
        u = self.d["users"][uid]
        m = u.get("mon") or {}
        c = u.get("cnt") or {}
        return {"month": m.get("n", 0) if m.get("m") == today()[:7] else 0, "top": sorted(([n, k] for k, n in c.items()), reverse=True)[:3],
                "asks": [x for x in self.d["asks"] if x["u"] == uid]}

    async def my_set(self, req, uid):
        u = self.d["users"][uid]
        b = req.body
        if "face" in b:
            u["face"] = text(b["face"], 4, "アイコン")
        if "color" in b:
            u["color"] = color(b["color"])
        if "sound" in b:
            u["sound"] = bool(b["sound"])
        if "fav" in b:
            if b["fav"] is not None and b["fav"] not in self.d["products"]:
                raise ApiError("その商品はありません", 404)
            u["fav"] = b["fav"]
        if "wait" in b:
            w = [p for p in u.get("wait", []) if p != b["wait"] and p in self.d["products"]]
            u["wait"] = (w + [b["wait"]])[-6:] if b.get("on") and b["wait"] in self.d["products"] else w
        self.st.save()
        return {"me": self.me(uid)}

    async def ask(self, req, uid):
        t = text(req.body["text"], 30, "商品の名前")
        a = self.d["asks"]
        if sum(1 for x in a if x["u"] == uid and not x["st"]) >= 3:
            raise ApiError("返事を待っているリクエストが3つあります", 409)
        while len(a) >= 30:
            old = [x for x in a if x["st"]] or a
            a.remove(old[0])
        a.append({"id": self.st.new_id(), "t": now(), "u": uid, "n": self.d["users"][uid]["name"], "x": t, "st": ""})
        self.st.save()
        return {"ok": True}

    async def ask_reply(self, req, uid):
        for x in self.d["asks"]:
            if x["id"] == req.body["id"]:
                if req.body["st"] not in ("yes", "no", "del"):
                    raise ApiError("返事の形がおかしいです")
                if req.body["st"] == "del":
                    self.d["asks"].remove(x)
                else:
                    x["st"] = req.body["st"]
                self.st.save()
                return {"ok": True}
        raise ApiError("そのリクエストはもうありません", 404)

    async def family(self, req, uid):
        """管理者がOKした友達が、自分でパスワードを決めて家族アカウントになる"""
        u = self.d["users"][uid]
        if not u.get("guest") or not u.get("invite"):
            raise ApiError("管理者のOKが必要です", 403)
        ip = u.get("ip", "")
        await self.set_pw(uid, str(req.body["pw"]))
        if uid not in self.d["users"]:
            raise ApiError("アカウントがなくなりました", 409)
        for k in ("guest", "invite", "used", "extra"):
            u.pop(k, None)
        u["ip"] = ip
        self.open_session(req, uid)
        self.k.log("info", "家族になりました: " + u["name"])
        return {"me": self.me(uid)}

    # ===== 友達 =====
    def guest_day(self):
        """日付が変わったら本数を0に戻し、前の日の友達アカウントを消す"""
        g = self.d["guest"]
        t = today()
        if g["day"] != t and t != "日付なし":
            if g["day"]:
                g["total"] = 0
                g["dev"] = {}
                for uid in [i for i, u in self.d["users"].items() if u.get("guest")]:
                    self.drop_sessions(uid)
                    self.d["users"].pop(uid)
                self.guest.reset()
            g["day"] = t
            self.st.save()
        return g

    def guest_left(self, uid, ip):
        """あと何本買えるか。Noneは制限なし"""
        s = self.d["settings"]
        g = self.d["guest"]
        u = self.d["users"][uid]
        left = []
        if s["guest_limit"] is not None:
            used = max(u.get("used", 0), g["dev"].get(ip, 0) if ip else 0)
            left.append(s["guest_limit"] + u.get("extra", 0) - used)
        if s["guest_total"] is not None:
            left.append(s["guest_total"] - g["total"])
        return max(0, min(left)) if left else None

    def guest_rebind(self):
        """友達Wi-Fiを出し直すと番号が配り直されるので、ひも付けを外す"""
        for u in self.d["users"].values():
            if "ip" in u:
                u["ip"] = ""
        self.d["guest"]["dev"] = {}

    async def guest_join(self, req, me):
        s = self.d["settings"]
        if not req.guest or not s["guest_on"]:
            raise ApiError("友達Wi-Fiにつないでから開いてください", 403)
        name = text(req.body["name"], 16, "名前")
        dev = device(req.headers.get("user-agent", ""))
        self.idle()
        self.guest_day()
        users = self.d["users"]
        uid = me if me in users and users[me].get("guest") else None    # 入り直しても、さっきの続きから
        if uid is None:
            for i, u in users.items():
                if u.get("guest") and u["ip"] == req.ip and u.get("dev", dev) == dev:      # 番号が別のスマホに配り直されたときは、別の人
                    uid = i
        elif users[uid]["ip"] != req.ip:
            users[uid]["ip"] = req.ip
        if uid is None:         # 同じスマホなら、さっきの続きから
            gs = [i for i, u in users.items() if u.get("guest")]
            if len(gs) >= 20:           # 今つないでいない、まだ何ももらっていない人から片付ける
                idle = [i for i in gs if not users[i]["ip"] and not users[i].get("used")]
                if not idle:
                    raise ApiError("今日の友達アカウント（20人）がいっぱいです")
                self.drop_sessions(idle[0])
                users.pop(idle[0])
            base, n = name[:13], 2
            while self.find(name):
                name = "%s%d" % (base, n)
                n += 1
            uid = self.st.new_id()
            users[uid] = {"name": name, "salt": "", "hash": "", "admin": False, "guest": True, "ip": req.ip,
                          "used": 0, "extra": 0, "balance": s["guest_points"]}
        u = users[uid]
        for v in users.values():        # 同じ番号を使っていた前の人とは切り離す
            if v is not u and v.get("ip") == req.ip:
                v["ip"] = ""
        u["dev"] = dev
        u["out"] = False
        u.setdefault("since", now())
        self.net(uid)
        self.open_session(req, uid)
        self.k.log("info", "友達: %s" % u["name"])
        self.apps.event("friend", uid)
        return {"me": self.me(uid), "net": self.guest.relay.ok}

    async def guest_admin(self, req, uid):
        self.idle()
        s = self.d["settings"]
        b = req.body
        for k, hi, what in (("guest_limit", 10, "1人の本数"), ("guest_total", 99, "全員の本数")):
            if k in b:
                s[k] = None if b[k] is None else number(b[k], 0, hi, what)
        if "guest_points" in b:
            s["guest_points"] = number(b["guest_points"], 0, 9999, "最初のポイント")
        if "pause" in b:
            s["guest_pause"] = bool(b["pause"])
            for i in self.d["users"]:
                self.net(i)
        if "guest_on" in b:
            s["guest_on"] = bool(b["guest_on"])
        if b.get("new_pass") or not s["guest_pass"]:
            s["guest_pass"] = portal.new_pass()
        self.st.save()
        return {"ok": True}

    def find(self, name):
        for uid, u in self.d["users"].items():
            if u["name"] == name:
                return uid
        return None

    def open_session(self, req, uid):
        sid = crypt.token(24)
        s = self.d["sess"]
        while len(s) >= 40:
            s.pop(next(iter(s)))
        dev = device(req.headers.get("user-agent", ""))
        u = self.d["users"][uid]
        if u["admin"] and not any(x["u"] == uid and x["d"] == dev and x["ip"] == req.ip for x in s.values()):
            self.notices.append({"t": now(), "m": "%sさんが新しい端末（%s）でログインしました" % (u["name"], dev)})
            self.notices = self.notices[-10:]
        s[crypt.sha(sid)[:32]] = {"u": uid, "t": now(), "ip": req.ip, "d": dev}
        self.st.save()
        req.cookie = "sid=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=7776000" % sid

    async def register(self, req, _):
        if req.guest:
            raise ApiError("友達Wi-Fiでは「はじめる」を使ってください", 403)
        name = text(req.body["name"], 16, "名前")
        pw = str(req.body["pw"])
        if not 6 <= len(pw) <= 64:
            raise ApiError("パスワードは6〜64文字で入れてください")
        first = not any(u["admin"] for u in self.d["users"].values())
        if first:
            self.throttle("setup")
            if not crypt.same(str(req.body.get("code", "")).strip(), self.cfg["setup_code"]):
                self.failed("setup")
                self.guard.fail(req.ip)
                raise ApiError("初期設定コードがちがいます", 403)
        elif not self.d["settings"]["reg_open"]:
            raise ApiError("今は新しい登録を受け付けていません", 403)
        if len(self.d["users"]) >= 30:
            raise ApiError("登録できる人数（30人）がいっぱいです")
        salt = crypt.token(12)
        h = await crypt.password(pw, salt)
        if self.find(name):         # 計算を待つ間の同時登録もここで防ぐ
            raise ApiError("その名前はもう使われています", 409)
        if first and any(u["admin"] for u in self.d["users"].values()):
            raise ApiError("管理者はもう登録されています", 409)
        uid = self.st.new_id()
        self.d["users"][uid] = {"name": name, "salt": salt, "hash": h, "admin": first,
                                "balance": 0 if first else self.d["settings"]["welcome"]}
        self.open_session(req, uid)
        self.k.log("info", "登録: " + name)
        return {"me": self.me(uid)}

    def throttle(self, key):
        n, until = self.fails.get(key, (0, 0))
        if n >= 5 and time.ticks_diff(until, time.ticks_ms()) > 0:
            raise ApiError("まちがいが続いたので、1分待ってください", 403)

    def failed(self, key):
        n = self.fails.get(key, (0, 0))[0] + 1
        if len(self.fails) > 60:
            self.fails.clear()
        self.fails[key] = (n, time.ticks_add(time.ticks_ms(), 60_000))

    async def login(self, req, _):
        name = str(req.body["name"]).strip()[:16]
        self.throttle(name)
        uid = self.find(name)
        u = self.d["users"].get(uid)
        self.failed(name)           # 先に数え、合っていたら消す（同時に何回も試すのを防ぐ）
        h = await crypt.password(str(req.body["pw"])[:64], u["salt"] if u else "none")
        if not u or u.get("guest") or uid not in self.d["users"] or not crypt.same(h, u["hash"]):
            self.guard.fail(req.ip)
            raise ApiError("名前かパスワードがちがいます", 403)
        self.fails.pop(name, None)
        self.guard.good(req.ip)
        if req.guest:                   # 友達Wi-Fiから家族アカウントで入った
            for v in self.d["users"].values():
                if v.get("ip") == req.ip:
                    v["ip"] = ""
            u["ip"] = req.ip
            u["dev"] = device(req.headers.get("user-agent", ""))
            u["out"] = False
            self.net(uid)
        self.open_session(req, uid)
        return {"me": self.me(uid)}

    async def logout(self, req, uid):
        if req.guest and uid:
            self.d["users"][uid]["out"] = True      # 名前を入れ直すまで、勝手に入り直さない
            self.net(uid)
        self.d["sess"].pop(crypt.sha(req.session())[:32], None)
        self.st.save()
        req.cookie = "sid=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
        return {"ok": True}

    def drop_sessions(self, uid):
        s = self.d["sess"]
        for k in [k for k in s if s[k]["u"] == uid]:
            s.pop(k)

    async def set_pw(self, uid, pw):
        if not 6 <= len(pw) <= 64:
            raise ApiError("パスワードは6〜64文字で入れてください")
        salt = crypt.token(12)
        h = await crypt.password(pw, salt)
        u = self.d["users"][uid]
        u["salt"], u["hash"] = salt, h
        self.drop_sessions(uid)

    async def change_pw(self, req, uid):
        key = "pw" + uid
        self.throttle(key)
        self.failed(key)
        u = self.d["users"][uid]
        if not crypt.same(await crypt.password(str(req.body["old"])[:64], u["salt"]), u["hash"]):
            raise ApiError("今のパスワードがちがいます", 403)
        self.fails.pop(key, None)
        await self.set_pw(uid, str(req.body["pw"]))
        self.open_session(req, uid)
        return {"ok": True}

    # ===== 販売 =====
    def sellable(self, i):
        lane = self.d["lanes"][i]
        return bool(lane["p"] and lane["on"] and lane["stock"] > 0)

    async def state(self, req, uid):
        if not self.lock.locked():
            self.guest_day()
            uid = uid if uid in self.d["users"] else None
        isg = uid and self.d["users"][uid].get("guest")
        if uid and req.guest and not self.d["users"][uid].get("ip") and not self.at(req.ip):
            self.d["users"][uid]["ip"] = req.ip
            self.net(uid)
        known = None
        if req.guest and not uid:
            k = self.at(req.ip)
            if k and self.d["users"][k].get("guest") and self.d["users"][k].get("dev") == device(req.headers.get("user-agent", "")):
                known = self.d["users"][k]["name"]
        out = []
        for i, lane in enumerate(self.d["lanes"]):
            p = self.d["products"].get(lane["p"])
            if p:
                p = dict(p)
                p["price"] = 0
            out.append({"i": i, "id": lane["p"], "p": p, "stock": lane["stock"], "on": lane["on"], "cap": lane.get("cap", 2), "fall": lane.get("fall"),
                        "ok": self.sellable(i) and not (isg and not lane.get("guest", True))})
        return {"pad": self.part("pad", "brief") if uid and self.d["users"][uid]["admin"] and not req.guest else None, "name": self.d["settings"]["name"], "nap": self.nap, "event": self.d["settings"]["event"], "look": self.part("look", "now"), "events": self.d["events"] if self.part("event", "info") else [], "msg": self.part("people", "last") if uid else None, "upd": self.upd["state"] == "work" and not self.lock.locked(), "theme": self.d["settings"]["theme"], "busy": self.busy or ("refill" if self.refill else ""), "going": self.going, "boot": self.boot_id, "lanes": out, "me": self.me(uid),
                "version": self.ver["version"], "token": self.token, "reg": self.d["settings"]["reg_open"],
                "stuck": self.stuck_lane(uid), "known": known, "guest": req.guest, "limit": self.d["settings"]["guest_limit"],
                "first": not any(u["admin"] for u in self.d["users"].values())}

    async def hello(self, req, uid):
        return {"boot": self.boot_id}

    async def handoff(self, req, uid):
        """今のログインを、同じスマホの別のURLへ渡す券。1分だけ、1回だけ使える"""
        if len(self.hand) > 10:
            self.hand.clear()
        k = crypt.token(24)
        self.hand[crypt.sha(k)] = (uid, req.ip, time.ticks_ms())
        return {"k": k}

    async def handoff_use(self, req, _):
        x = self.hand.pop(crypt.sha(str(req.body["k"])[:64]), None)
        if not x or x[1] != req.ip or x[0] not in self.d["users"] or time.ticks_diff(time.ticks_ms(), x[2]) > 60_000:
            raise ApiError("ログインし直してください", 403)
        self.open_session(req, x[0])
        return {"me": self.me(x[0])}

    async def time_now(self, req, uid):
        return {"ms": self.time.ms(), "fine": self.time.ref is not None}

    def part(self, app, fn):
        """アプリが動いていれば、その答え"""
        x = self.apps.on.get(app) if self.apps else None
        return getattr(x, fn)() if x else None

    async def fell(self, req, uid):
        """「今落ちた」。サーボが動き始めてからの時間を、その列に覚える"""
        i = number(req.body["i"], 0, 5, "列")
        if not self.began or self.began[0] != i:
            raise ApiError("先に「出す」を押してください", 409)
        ms = time.ticks_diff(time.ticks_ms(), self.began[1]) - 120      # 押してから届くまでの分を引く
        self.began = None
        if not 150 <= ms <= 6000:
            raise ApiError("時間が合いません。もう一度「出す」からやってください", 409)
        self.d["lanes"][i]["fall"] = ms
        self.st.save()
        return {"ms": ms}

    def stuck_lane(self, uid):
        x = self.apps.on.get("unjam") if self.apps else None
        r = x.recent(uid) if x and uid else None
        return {"i": r[0], "n": r[2]} if r else None

    def wlan_ok(self):
        return self.wlan.isconnected()

    def hw_temp(self):
        return self.hw.temp()

    def hw_blocked(self):
        return self.hw.blocked()

    async def result(self, req, uid):
        r = self.results.get(uid + ":" + req.query.get("rid", ""))
        return {"done": bool(r), "result": r, "known": r is not None}

    def record(self, uid, pname, price, i, res):
        append(SALES, json.dumps({"t": now(), "u": uid, "n": pname, "p": price, "l": i, "r": res}))

    def count_day(self, n, pts):
        days = self.d["days"]
        v = days.setdefault(today(), [0, 0])
        v[0] += n
        v[1] += pts
        while len(days) > 14:
            days.pop(min(days))

    def count_user(self, u, name):
        """その人の今月の本数、今日の本数、よくもらう商品"""
        t = today()
        if t[0] == "2":
            for k, v, n in (("mon", "m", t[:7]), ("dn", "d", t)):
                x = u.get(k) or {}
                u[k] = {v: n, "n": (x.get("n", 0) if x.get(v) == n else 0) + 1}
        c = u.setdefault("cnt", {})
        c[name] = c.get(name, 0) + 1
        if len(c) > 12:
            c.pop(min(c, key=lambda k: c[k] if k != name else 1 << 30))

    def may_buy(self, req, uid, i):
        """その人が今もらえるか。だめなら理由を出す。友達なら、本数を数える住所を返す"""
        u = self.d["users"][uid]
        lane = self.d["lanes"][i]
        dev = None
        if lane["p"] in self.d["products"] and not lane["on"]:
            raise ApiError("この列は停止中です", 409)
        if not self.sellable(i) or lane["p"] not in self.d["products"]:
            raise ApiError("売り切れです", 409)
        if u.get("guest"):
            if not self.d["settings"]["guest_on"]:
                raise ApiError("友達モードは終わりました", 403)
            if not lane.get("guest", True):
                raise ApiError("この商品は友達には出していません", 403)
            dev = req.ip if req.guest else u["ip"]
            if self.guest_left(uid, dev) == 0:
                raise ApiError("今日の分は終わりです。また明日！", 409)
        elif u.get("lim") is not None and not self.home_left(u):
            raise ApiError("今日の分は終わりです。また明日！", 409)
        if self.d["settings"]["sensor"] and self.hw.blocked():
            raise ApiError("取り出し口に何か残っています。取ってから、もう一度押してください", 409)
        if self.d["pending"]:
            raise ApiError("前の1本が出たか確認待ちです。管理者に知らせてください", 409)
        return dev

    async def ready(self, req, uid):
        """長押しを始めたときの下準備。おやすみから起きて、出せるか先に確かめる。何も出さず、何も変えない"""
        i = number(req.body["lane"], 0, 5, "列")
        if self.going:
            raise ApiError("もうすぐ再起動します。予約しておくと、戻ってから出ます", 503)
        if self.refill:
            raise ApiError("今、補充しています。少し待ってください", 409)
        if self.lock.locked():
            raise ApiError("ほかの操作をしています。少し待ってください", 409)
        self.may_buy(req, uid, i)
        return {"ok": True}

    async def buy(self, req, uid):
        i = number(req.body["lane"], 0, 5, "列")
        rid = text(req.body["rid"], 40, "注文番号")
        key = uid + ":" + rid
        if self.results.get(key):
            return self.results[key]
        if self.going:
            raise ApiError("もうすぐ再起動します。予約しておくと、戻ってから出ます", 503)
        if self.refill:
            raise ApiError("今、補充しています。少し待ってください", 409)
        if self.lock.locked() or key in self.results:
            raise ApiError("ほかの操作をしています。少し待ってください", 409)
        async with self.lock:
            u = self.d["users"][uid]
            lane = self.d["lanes"][i]
            p = self.d["products"].get(lane["p"])
            if p is None:
                raise ApiError("売り切れです", 409)
            price, pname = 0, p["name"]
            if req.body.get("price") != price or req.body.get("p") != pname:
                raise ApiError("商品が変わりました。もう一度選んでください", 409)
            isg = u.get("guest")
            dev = self.may_buy(req, uid, i)
            while len(self.results) > 30:
                self.results.pop(next(iter(self.results)))
            self.results[key] = False       # 進行中
            self.busy = "sell"
            try:
                # お金と在庫と「進行中」を一度に保存してから動かす
                u["balance"] -= price
                lane["stock"] -= 1
                self.d["pending"] = {"uid": uid, "lane": i, "price": price, "n": pname, "t": now()}
                try:
                    self.st.save()
                except OSError:
                    u["balance"] += price
                    lane["stock"] += 1
                    self.d["pending"] = None
                    raise ApiError("保存できなかったので、出すのをやめました", 500)
                sv = self.d["servos"][i // 2]
                note("サーボ%dを動かし始めた" % (i // 2 + 1))
                self.apps.event("moved", i // 2, i, "sell")
                self.began = (i, time.ticks_ms())
                ok = await self.hw.push(i // 2, sv["home"], lane["angle"], sv["hold"], self.d["settings"]["sensor"])
                note("サーボ%dが止まった" % (i // 2 + 1))
                self.d["pending"] = None
                if ok:
                    if isg:
                        g = self.d["guest"]
                        u["used"] += 1
                        g["total"] += 1
                        g["dev"][dev] = g["dev"].get(dev, 0) + 1
                    self.count_day(1, price)
                    self.count_user(u, pname)
                    self.apps.event("sold", i)
                    self.apps.event("event_who", uid, i)
                    r = {"ok": True, "msg": pname + "が出ました", "balance": u["balance"]}
                else:
                    u["balance"] += price
                    lane["stock"] += 1
                    lane["on"] = False
                    self.apps.event("missed", i)
                    r = {"ok": False, "msg": "商品が出ませんでした。この列は止めてあります", "balance": u["balance"]}
                    self.k.log("warn", "%d列目で商品が落ちませんでした" % (i + 1))
                self.st.save()
                self.record(uid, pname, price, i, "ok" if ok else "refund")
                self.results[key] = r
                return r
            finally:
                self.busy = ""
                if not self.results.get(key):
                    self.results.pop(key, None)

    async def read_sales(self, uid, limit):
        rows = []
        for path in (SALES + ".old", SALES):
            try:
                os.stat(path)       # 無いファイルは開かない（PC版で別の通信が切れるのを防ぐ）
                with open(path) as f:
                    for n, line in enumerate(f):
                        if n % 10 == 0:
                            await asyncio.sleep_ms(0)
                        try:
                            r = json.loads(line)
                        except ValueError:
                            continue
                        if uid is None or r["u"] == uid:
                            rows.append(r)
                            if len(rows) > limit:
                                rows.pop(0)
            except OSError:
                pass
        rows.reverse()
        return rows

    async def history(self, req, uid):
        return {"rows": await self.read_sales(uid, 30)}

    # ===== 管理 =====
    async def admin(self, req, uid):
        gc.collect()
        v = os.statvfs(".")
        try:
            rssi = self.wlan.status("rssi")
        except Exception:
            rssi = None
        return {
            "products": self.d["products"], "lanes": self.d["lanes"], "servos": self.d["servos"],
            "settings": self.d["settings"], "pending": self.d["pending"],
            "asks": self.d["asks"], "users": [{"id": i, "name": u["name"], "admin": u["admin"], "face": u.get("face"), "color": u.get("color"), "lim": u.get("lim"), "ip": u.get("ip", ""), "dev": u.get("dev", ""), "since": u.get("since", 0),
                       "kb": int(u.get("kb", 0)), "net_off": bool(u.get("net_off")), "blocked": bool(u.get("blocked")), "out": bool(u.get("out")), "invite": bool(u.get("invite")), "guest": bool(u.get("guest")),
                       "used": u.get("used", 0), "left": self.guest_left(i, u.get("ip", "")) if u.get("guest") else None} for i, u in self.d["users"].items()],
            "guest": {"up": self.guest.up, "error": self.guest.error, "ssid": portal.SSID, "relay": self.guest.relay.ok, "old": portal.OLD_RELAY, "total": self.d["guest"]["total"],
                      "traffic": self.guest.relay.stats()},
            "sys": {"mem_free": gc.mem_free(), "mem_used": gc.mem_alloc(), "disk_free": v[0] * v[3], "disk": v[0] * v[2],
                    "uptime": self.k.uptime, "rssi": rssi, "ip": self.wlan.ifconfig()[0], "lan": self.lan, "temp": self.hw.temp(),
                    "slot": self.boot.slot, "note": self.boot.s["note"], "tasks": self.k.tasks, "clock": now()},
            "events": self.k.events[-30:], "alerts": self.alerts(), "boots": self.boots(), "notices": self.notices, "blocked": self.guard.list(), "blocks": self.guard.count,
            "wifi": {"ssid": self.cfg.get("wifi_ssid", ""), "spare": (self.cfg.get("spare") or {}).get("ssid", ""), "now": self.wifi_state}, "version": self.ver, "update": self.upd, "check": self.checking,
            "x": self.apps.info(), "apps": self.apps.rows, "safe": self.safe, "older": self.older(), "core": self.hw.fast, "base": {"ok": self.base.ok, "n": self.base.number, "part": "AB"[self.base.part], "trial": self.base.trial, "note": self.base.s["note"]},
            "repo": self.cfg.get("repo", ""), "can_update": bool(self.cfg.get("update_url")),
        }

    async def sales(self, req, uid):
        names = {i: u["name"] for i, u in self.d["users"].items()}
        rows = await self.read_sales(None, 40)
        for r in rows:
            r["who"] = names.get(r["u"], "退会した人")
        return {"days": self.d["days"], "rows": rows}

    def idle(self):
        if self.lock.locked():
            raise ApiError("商品を出しているか、更新の途中です。終わってから変えてください", 409)

    async def product(self, req, uid):
        self.idle()
        b = req.body
        p = {"name": text(b["name"], 20, "商品名"), "price": number(b["price"], 0, 9999, "値段"),
             "size": b["size"], "temp": b["temp"], "liquid": color(b["liquid"]), "label": color(b["label"]), "cap": color(b["cap"])}
        if p["size"] not in ("L", "S") or p["temp"] not in ("cold", "hot", "room"):
            raise ApiError("選択がおかしいです")
        ps = self.d["products"]
        pid = b.get("id")
        if pid is None:
            if len(ps) >= 40:
                raise ApiError("商品は40個までです")
            pid = self.st.new_id()
        elif pid not in ps:
            raise ApiError("その商品はありません", 404)
        else:
            for k in ("art", "photo"):
                if ps[pid].get(k):
                    p[k] = ps[pid][k]
        for i, lane in enumerate(self.d["lanes"]):
            if lane["p"] == pid and self.d["servos"][i // 2]["size"] != p["size"]:
                raise ApiError("%d列目で使っているので、サイズを変えられません" % (i + 1), 409)
        ps[pid] = p
        self.st.save()
        return {"id": pid}

    async def product_delete(self, req, uid):
        self.idle()
        pid = req.body["id"]
        for i, lane in enumerate(self.d["lanes"]):
            if lane["p"] == pid:
                raise ApiError("%d列目で使っています。先に列から外してください" % (i + 1), 409)
        self.d["products"].pop(pid, None)
        self.st.save()
        return {"ok": True}

    async def lane(self, req, uid):
        self.idle()
        b = req.body
        i = number(b["i"], 0, 5, "列")
        lane = dict(self.d["lanes"][i])
        if "p" in b:
            p = self.d["products"].get(b["p"])
            if b["p"] is not None and not p:
                raise ApiError("その商品はありません", 404)
            if p and p["size"] != self.d["servos"][i // 2]["size"]:
                raise ApiError("この列とボトルのサイズが合いません", 409)
            if b["p"] != lane["p"]:
                lane["stock"] = 0       # ちがう商品の在庫を引き継がない
                lane["exp"] = None
                lane["fall"] = None
            lane["p"] = b["p"]
        if "stock" in b:
            lane["stock"] = number(b["stock"], 0, 30, "在庫") if lane["p"] else 0
        if "on" in b:
            lane["on"] = bool(b["on"])
        if "guest" in b:
            lane["guest"] = bool(b["guest"])
        if "cap" in b:
            lane["cap"] = number(b["cap"], 1, 30, "入る本数")
        if "exp" in b:
            e = b["exp"]
            if e and not (isinstance(e, str) and len(e) == 10 and e[4] == e[7] == "-" and 2020 <= int(e[:4]) <= 2090 and 1 <= int(e[5:7]) <= 12 and 1 <= int(e[8:]) <= 31):
                raise ApiError("日付の形がおかしいです")
            lane["exp"] = e or None
        if "angle" in b:
            lane["angle"] = number(b["angle"], 45, 135, "角度")
        self.d["lanes"][i] = lane
        self.st.save()
        return {"ok": True}

    async def servo(self, req, uid):
        self.idle()
        b = req.body
        n = number(b["n"], 0, 2, "サーボ")
        s = dict(self.d["servos"][n])
        if "home" in b:
            s["home"] = number(b["home"], 5, 175, "角度")
        if "hold" in b:
            s["hold"] = number(b["hold"], 100, 3000, "開く時間")
        if "size" in b:
            if b["size"] not in ("L", "S"):
                raise ApiError("サイズがおかしいです")
            if b["size"] != s["size"]:
                for lane in self.d["lanes"][n * 2:n * 2 + 2]:
                    lane["p"] = None
                    lane["stock"] = 0
            s["size"] = b["size"]
        self.d["servos"][n] = s
        self.st.save()
        return {"ok": True}

    async def test(self, req, uid):
        i = number(req.body["i"], 0, 5, "列")
        self.idle()
        angle = self.d["lanes"][i]["angle"]
        if "angle" in req.body:                 # 保存せずに、別の角度を試す
            angle = number(req.body["angle"], 45, 135, "角度")
        async with self.lock:
            self.busy = "test"
            self.apps.event("moved", i // 2, i, "test")
            self.began = (i, time.ticks_ms())
            try:
                sv = self.d["servos"][i // 2]
                sensor = self.d["settings"]["sensor"]
                ok = await self.hw.push(i // 2, sv["home"], angle, sv["hold"], sensor)
            finally:
                self.busy = ""
        return {"msg": "動かしました" if not sensor else ("落下を確認しました" if ok else "落下センサーは反応しませんでした")}

    async def user(self, req, uid):
        self.idle()
        b = req.body
        users = self.d["users"]
        t = b["id"]
        if t not in users:
            raise ApiError("そのアカウントはありません", 404)
        act = b["action"]
        admins = sum(1 for u in users.values() if u["admin"])
        if act == "extra":
            if not users[t].get("guest"):
                raise ApiError("友達アカウントだけです")
            users[t]["extra"] = users[t].get("extra", 0) + 1
        elif act in ("net", "block"):
            if users[t]["admin"]:
                raise ApiError("管理者は止められません")
            k = "net_off" if act == "net" else "blocked"
            users[t][k] = not users[t].get(k)
            self.net(t)
        elif act == "rename":
            n = text(b["name"], 16, "名前")
            if self.find(n) not in (None, t):
                raise ApiError("その名前はもう使われています", 409)
            users[t]["name"] = n
        elif act == "limit":
            if users[t].get("guest"):
                raise ApiError("友達の本数は「友達Wi-Fi」で決めます")
            users[t]["lim"] = None if b["n"] is None else number(b["n"], 0, 20, "1日の本数")
        elif act == "family":
            if not users[t].get("guest"):
                raise ApiError("友達アカウントだけです")
            users[t]["invite"] = not users[t].get("invite")
        elif act == "admin":
            if users[t].get("guest"):
                raise ApiError("友達アカウントは管理者にできません")
            if users[t]["admin"] and admins == 1:
                raise ApiError("最後の管理者は外せません", 409)
            users[t]["admin"] = not users[t]["admin"]
        elif act == "delete":
            if users[t]["admin"] and admins == 1:
                raise ApiError("最後の管理者は消せません", 409)
            self.drop_sessions(t)
            if users[t].get("ip"):
                self.guest.allow(users[t]["ip"], False)
            users.pop(t)
        elif act == "password":
            if users[t].get("guest"):
                raise ApiError("友達アカウントにパスワードはありません")
            await self.set_pw(t, str(b["pw"]))
        else:
            raise ApiError("操作がおかしいです")
        self.st.save()
        return {"ok": True}

    async def settings(self, req, uid):
        s = self.d["settings"]
        b = req.body
        if "name" in b:
            s["name"] = text(b["name"], 16, "自販機の名前")
        if "welcome" in b:
            s["welcome"] = number(b["welcome"], 0, 9999, "はじめのポイント")
        for k in ("reg_open", "sensor"):
            if k in b:
                s[k] = bool(b[k])
        if "shake" in b:
            s["shake"] = number(b["shake"], 4, 20, "揺らす角度")
        if "theme" in b:
            if b["theme"] not in ("auto", "off", "spring", "summer", "autumn", "winter", "halloween", "xmas", "yearend", "newyear"):
                raise ApiError("そのテーマはありません")
            s["theme"] = b["theme"]
        if "event" in b:
            s["event"] = bool(b["event"])
        if "power_min" in b:
            s["power_min"] = number(b["power_min"], 10, 240, "おやすみまでの時間")
        if "app" in b:                  # アプリのオンとオフ
            if not self.apps.row(b["app"]):
                raise ApiError("そのアプリはありません", 404)
            if self.safe:
                raise ApiError("セーフモードの間は変えられません", 409)
            self.apps.forgive(b["app"])
            self.apps.set(b["app"], bool(b["on"]))
            s["apps_off"] = [r["id"] for r in self.apps.rows if not r["on"] and not r["error"]]
        self.st.save()
        return {"ok": True}

    async def pending(self, req, uid):
        self.idle()
        p = self.d["pending"]
        if p:
            if req.body["refund"]:
                if p["uid"] in self.d["users"]:
                    self.d["users"][p["uid"]]["balance"] += p["price"]
                self.d["lanes"][p["lane"]]["stock"] += 1
            else:
                self.count_day(1, p["price"])
            self.d["pending"] = None
            self.st.save()
            self.record(p["uid"], p["n"], p["price"], p["lane"], "refund" if req.body["refund"] else "ok")
        return {"ok": True}

    # ===== 更新 =====
    def update_base(self):
        base = self.cfg.get("update_url")
        if not base:
            raise ApiError("更新元がまだ設定されていません")
        return base if base.endswith("/") else base + "/"

    async def update_source(self, req, uid):
        """更新元のGitHubを決め、GitHubに登録する鍵を返す"""
        repo = str(req.body["repo"]).strip()
        ok = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-/"
        a, _, b = repo.partition("/")
        if not a or not b or "/" in b or len(repo) > 120 or [c for c in repo if c not in ok]:
            raise ApiError("ユーザー名/リポジトリ名 の形で入れてください")
        self.cfg["repo"] = repo
        self.cfg["update_url"] = "https://raw.githubusercontent.com/%s/release/" % repo
        setup_ap.save_config(self.cfg)
        return {"key": self.cfg["update_key"]}

    async def wifi_again(self, req, uid):
        self.idle()

        async def later():
            await asyncio.sleep(1)
            async with self.lock:
                setup_ap.request_setup("")
        asyncio.create_task(later())
        return {"ok": True}

    async def update_check(self, req, uid):
        """bg なら、すぐ返事をして裏で確かめる。GitHubを待つ間に、スマホとの通信が切れないように"""
        base = self.update_base()
        if not req.body.get("bg"):
            return await self.look_new(base)
        c = self.checking
        if not c["on"]:
            c["on"], c["err"] = True, ""

            async def go():
                try:
                    await self.look_new(base)
                except ApiError as e:
                    c["err"] = e.msg
                except Exception as e:      # 何が起きても、理由を画面に出す
                    c["err"] = "確認の途中で止まりました（%r）" % e
                finally:
                    if c["err"]:
                        self.k.log("warn", "更新の確認: " + c["err"])
                    c["on"] = False
                    c["n"] += 1
            asyncio.create_task(go())
        return {"checking": True, "n": c["n"]}

    async def look_new(self, base):
        try:
            m = await updater.latest(base)
            newer = updater.check(m, self.cfg["update_key"], self.ver["build"])
        except updater.UpdateError as e:
            raise ApiError(str(e))
        except (OSError, asyncio.TimeoutError, EOFError) as e:
            why = e.args[0] if e.args else 0
            raise ApiError("GitHubにつながりません。%s（%r）" % ("住所を調べられませんでした。家のネットがつながっているか確かめてください" if why == -2 else "自販機のメモリが足りません。「本体」から再起動して、もう一度試してください" if isinstance(e, OSError) and (why in (0, 12, -32512) or isinstance(why, str)) else "少し待って、もう一度試してください", e))
        b = self.base.newer(m)
        self.upd["found"] = {"version": m["version"], "build": m["build"], "notes": m["notes"], "os": newer, "base": b["n"] if b else None} if newer or b else None
        return {"found": self.upd["found"]}

    async def update_apply(self, req, uid):
        base = self.update_base()
        self.idle()
        if self.boot.is_trial:
            raise ApiError("新しい版の動作確認中です。1分ほど待ってください", 409)
        if self.base.trial:
            raise ApiError("新しい土台の動作確認中です。4分ほど待ってください", 409)
        if self.upd["state"] == "work":
            raise ApiError("もう更新しています", 409)
        test = bool(req.body.get("test"))
        self.upd = {"state": "work", "progress": 0, "found": self.upd["found"]}
        self.jobs += 1
        self.k.spawn("更新%d" % self.jobs, lambda: self.do_update(base, test))
        return {"ok": True}

    async def t_base_next(self):
        """OSの更新のあと、続けて土台も上げる"""
        await asyncio.sleep(self.cfg.get("base_wait", 15))
        for _ in range(60):
            if self.wlan.isconnected() and not self.lock.locked():
                break
            await asyncio.sleep(2)
        self.upd = {"state": "work", "progress": 0, "found": None}
        await self.do_update(self.update_base(), False)

    async def leave(self, why, secs):
        """再起動の前に、開いている画面ぜんぶに知らせる（画面は4秒ごとに見に来る）"""
        self.going = {"why": why, "s": secs}
        await asyncio.sleep(self.cfg.get("notice", 6))

    async def calm(self):
        """更新の受け取り中に商品を出すときは、出し終わるまで書き込みを休む"""
        while self.lock.locked():
            await asyncio.sleep_ms(50)

    async def do_update(self, base, test=False):
        """OSは、商品を出しながら裏で受け取る。止まるのは最後の再起動だけ。土台は書く間ずっと止める"""
        def progress(n):
            self.upd["progress"] = n
        try:
            m = await updater.latest(base)
            newer = updater.check(m, self.cfg["update_key"], self.ver["build"])
            if test or not newer:
                async with self.lock:
                    self.busy = "update"
                    b = m.get("base_test") if test else self.base.newer(m)
                    if not b or not self.base.ok:
                        raise updater.UpdateError("もう最新です")
                    if self.guest.up:
                        self.guest.relay.stop()     # 書き込み中は中継を休む
                    await self.base.install(base, b, self.cfg["update_key"], progress)
                    self.st.save()
                    self.upd["state"] = "reboot"
                    await self.leave("戻る機能の試験" if test else "土台の更新", 60 if test else 45)
                    await self.base.launch(b)
                    raise updater.UpdateError(self.base.s["note"])
            await updater.install(base, m, self.boot.spare(), progress, self.slot, self.calm)
            async with self.lock:
                self.busy = "update"
                self.boot.stage()
                if self.base.newer(m):
                    with open("data/base_next", "w") as f:
                        f.write("1")
                self.upd["state"] = "reboot"
                self.k.log("info", "更新 %s を入れました。再起動します" % m["version"])
                await self.leave("更新", 40)
                reset("更新のため再起動しました")
        except Exception as e:          # 何が起きても、理由を画面と記録に出す
            if self.guest.up:
                self.guest.relay.start()
                self.guest_rebind()
            self.upd["state"] = "失敗: " + (str(e) or "通信エラー")
            self.k.log("warn", "更新に失敗: %r" % e)
        finally:
            self.busy = ""
            self.going = None

    def older(self):
        """戻れる前の版。無ければ None"""
        old = self.boot.spare()
        try:
            os.stat(old + "/ok")
            with open(old + "/version.json") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    async def rollback(self, req, uid):
        """前の版に戻す。前の版が動かなければ、自動で今の版に帰ってくる"""
        self.idle()
        v = self.older()
        if not v or self.boot.is_trial or self.base.trial or self.upd["state"] == "work":
            raise ApiError("今は前の版に戻せません", 409)
        n = {"day": "", "last": 0, "bad": []}       # 夜の自動更新が、すぐ今の版に戻さないようにする
        try:
            os.stat("data/night.json")
            with open("data/night.json") as f:
                n.update(json.load(f))
        except (OSError, ValueError):
            pass
        if self.ver["build"] not in n["bad"]:
            n["bad"] = (n["bad"] + [self.ver["build"]])[-5:]
        with open("data/night.json", "w") as f:
            json.dump(n, f)
        self.boot.stage()

        async def later():
            async with self.lock:
                await self.leave("前の版に戻すため", 40)
                reset("前の版（%s）に戻しました" % v["version"])
        asyncio.create_task(later())
        return {"ok": True}

    async def reboot(self, req, uid):
        self.idle()

        async def later():
            async with self.lock:
                await self.leave("管理者の操作", 30)
                reset("管理画面から再起動しました")
        asyncio.create_task(later())
        return {"ok": True}

    # ===== 常に動く仕事 =====
    async def t_beat(self):
        last = time.ticks_ms()
        ms = 0
        while True:
            self.boot.beat()
            t = time.ticks_ms()
            ms += time.ticks_diff(t, last)
            last = t
            self.idle_s += ms // 1000 - self.k.uptime
            self.k.uptime = ms // 1000
            await asyncio.sleep(2)

    async def t_relay(self):
        """自販機が動いていることを中継に知らせる。遅れると中継のほうが休む"""
        while True:
            portal.netrelay.beat()
            await asyncio.sleep_ms(1000 if self.nap and not self.guest.up else 100)

    async def t_wifi(self):
        wlan = self.wlan
        wlan.active(True)
        try:
            wlan.config(pm=network.WLAN.PM_PERFORMANCE)
        except Exception:
            pass
        shown = None
        tries = 0
        while True:
            if wlan.isconnected():
                tries = 0
                ip = wlan.ifconfig()[0]
                if ip != shown:
                    shown = ip
                    self.k.log("info", "つながりました http://%s/" % ip)
                await asyncio.sleep(10 if self.nap else 3)
                continue
            shown = None
            nets = [(self.cfg["wifi_ssid"], self.cfg["wifi_pass"], self.cfg.get("wifi_sec"))]
            sp = self.cfg.get("spare")
            if sp:
                nets.append((sp["ssid"], sp["pass"], None))
            ssid, pw, sec = nets[(tries // 2) % len(nets)]      # 2回ずつ交代で試す
            tries += 1
            self.wifi_state = ssid
            if tries < 4 or tries % 10 == 0:
                self.k.log("info", "Wi-Fi「%s」につないでいます（%d回目）" % (ssid, tries))
            st = 0
            try:
                wlan.disconnect()
                await asyncio.sleep(1)
                if sec is None:
                    wlan.connect(ssid, pw)
                else:
                    wlan.connect(ssid, pw, security=sec)
                for n in range(40):
                    if wlan.isconnected():
                        break
                    st = wlan.status()
                    if st < 0 and n > 10:
                        break
                    await asyncio.sleep(0.5)
            except OSError as e:
                self.k.log("warn", "Wi-Fi: %r" % e)
            if wlan.isconnected():
                continue
            if st == -3 and tries < 4:
                self.k.log("warn", "Wi-Fi「%s」のパスワードがちがいます" % ssid)
            if tries % 12 == 0 and not self.guest.up:       # 何度やってもだめなら、無線の部品を入れ直す
                wlan.active(False)
                await asyncio.sleep(2)
                wlan.active(True)
            await asyncio.sleep(min(30, 2 * tries))

    async def t_led(self):
        """点きっぱなし=普段、4秒に1回ひかる=おやすみ、速い点滅=Wi-Fiが切れている"""
        led = self.hw.led
        lit = None
        while True:
            left = self.time.to_new_year() if self.d["settings"]["event"] else None
            if left is not None and -10_000 < left <= 10_000:      # 年越し。10秒前から1秒ごと、0時からは10秒お祝いの点滅
                await asyncio.sleep_ms(left % 1000 if left > 0 else 1)
                led.on()
                await asyncio.sleep_ms(120)
                led.off()
                await asyncio.sleep_ms(60)
                lit = False
                continue
            if not self.wlan.isconnected():
                lit = not lit
                (led.on if lit else led.off)()
                await asyncio.sleep_ms(150)
            elif self.nap:
                led.on()
                await asyncio.sleep_ms(40)
                led.off()
                lit = False
                for _ in range(8):              # 起きたら、すぐ点ける
                    await asyncio.sleep_ms(500)
                    if not self.nap:
                        break
            else:
                if not lit:
                    led.on()
                    lit = True
                await asyncio.sleep_ms(500)

    async def t_memory(self):
        """メモリを見張り、足りなくなったら人がいないときに再起動する"""
        while True:
            await asyncio.sleep(30 if self.nap else 10)
            gc.collect()
            self.low_mem = self.low_mem + 1 if gc.mem_free() < 45_000 else 0
            if self.low_mem == 1:
                self.results.clear()
                self.k.log("warn", "メモリが少なくなりました（残り%dKB）" % (gc.mem_free() // 1024))
            if self.low_mem > 6 and not quiet() and not self.lock.locked() and not self.boot.is_trial:
                async with self.lock:
                    self.st.save()
                    await self.leave("調子を整えるため", 30)
                    reset("メモリが足りなくなったので再起動しました")

    async def t_clock(self):
        host = self.cfg.get("ntp_host")
        if self.cfg.get("test") and not host:
            return
        hosts = (host,) if host else ("ntp.nict.jp", "time.google.com", "pool.ntp.org")
        n = 0
        while True:
            wait = 5
            if self.wlan.isconnected():
                if n == 0:                      # 1時間に1回、時計と一緒に見る
                    self.look_lan()
                h = hosts[n % len(hosts)]
                n += 1
                try:
                    await self.time.sync(h, self.cfg.get("ntp_port", 123))
                    n = 0
                    wait = 3600
                except (OSError, OverflowError):
                    wait = 10 if n < 12 else 60
                    if n % 6 == 3 and not now() and await self.web_time():
                        wait = 600
            await asyncio.sleep(wait)

    def look_lan(self):
        """ルーターが jihanki.lan をこの自販機だと教えているか。ちがえば「本体」に別の開き方を出す"""
        import socket
        try:
            self.lan = socket.getaddrinfo(self.cfg.get("lan_name", HOST), 80)[0][-1][0] == self.wlan.ifconfig()[0]
        except (OSError, IndexError, TypeError):
            self.lan = False

    async def web_time(self):
        """時刻サーバーに届かないとき、更新サーバーの返事に付いている時刻を使う"""
        url = self.cfg.get("update_url")
        if not url:
            return False
        try:
            await updater.latest(url)
        except (updater.UpdateError, OSError, asyncio.TimeoutError, EOFError):
            pass
        t = updater.http_time(updater.served[0])
        if not t:
            return False
        machine.RTC().datetime(t)
        self.k.log("info", "更新サーバーの時刻で時計を合わせました")
        return True

    async def t_health(self):
        """20秒動けば正常。更新直後の版は、Wi-Fiにつながって画面を返せることも条件にする。"""
        await asyncio.sleep(self.cfg.get("health_wait", 20))
        if self.boot.is_trial:
            for _ in range(36):
                if self.wlan.isconnected() and await self.self_test():
                    break
                await asyncio.sleep(5)
            else:
                self.k.log("error", "新しい版が正しく動かないので、やり直します")
                reset("新しい版が正しく動きませんでした")
        self.boot.healthy()
        self.k.remember()
        if self.base.trial:         # 新しい土台は、Wi-Fiと画面が動いて初めて正式採用
            if not self.tls:       # これを採用すると、二度と更新できなくなる
                self.base.back("新しい土台ではGitHubと話せないので、前の土台に戻します")
            for _ in range(self.cfg.get("base_health", 45)):
                if self.wlan.isconnected() and await self.self_test():
                    self.base.healthy()
                    break
                await asyncio.sleep(5)
            else:
                self.base.back("新しい土台でWi-Fiにつながらないので、前の土台に戻します")
        elif take("data/base_next"):
            self.k.spawn("土台の更新", self.t_base_next)
        self.k.log("info", "起動確認OK（%s）" % self.ver["version"])
        await asyncio.sleep(self.cfg.get("old_wait", 600))
        self.drop_old()
        self.safe_count(0)
        if self.d["guest"].get("bad"):          # 10分もったら、止まった回数を忘れる
            self.d["guest"]["bad"] = 0
            self.st.save()

    def drop_old(self):
        """10分無事に動いたら、3.0より前の版を消す。両方だめになったときは土台の中のOSを入れ直せる"""
        if not self.base.ok or self.base.trial or self.boot.is_trial:
            return
        old = self.boot.spare()
        try:
            os.stat(old + "/ok")
            with open(old + "/version.json") as f:
                v = json.load(f)["version"]
        except (OSError, ValueError, KeyError):
            return
        if int(v.split(".")[0]) >= 3 or int(self.ver["version"].split(".")[0]) < 3:
            return
        os.remove(old + "/ok")              # これが無い版は、もう起動されない
        for d in (old + "/www", old):
            for n in os.listdir(d):
                if n != "www":
                    os.remove(d + "/" + n)
        self.k.log("info", "古い版（%s）を消しました" % v)

    async def self_test(self):
        try:
            code, _, size = await self.web.probe("/")
            if code != 200 or size < 5000:
                return False
            code, body, _ = await self.web.probe("/api/state")
            return code == 200 and "lanes" in json.loads(body)
        except Exception as e:
            self.k.log("info", "自己確認: %r" % e)
            return False

    def safe_count(self, n=None):
        """続けて止まった回数。nを渡すと書く"""
        if n is None:
            try:
                os.stat("data/safe")
                with open("data/safe") as f:
                    return int(f.read())
            except (OSError, ValueError):
                return 0
        if n != self.safe_count():
            with open("data/safe", "w") as f:
                f.write(str(n))
        return n

    def safe_mode(self, bad):
        """3回続けて止まったら、販売だけで起動する。普通に再起動すれば戻る"""
        return self.safe_count(self.safe_count() + 1 if bad else 0) >= 3

    async def main(self):
        if self.st.recovered:
            self.k.log("warn", "保存データが壊れていたので、控えから戻しました" + ("。在庫は、控え帳を使って直前の記録に合わせました" if self.st.caught else ""))
        if self.d["pending"]:
            self.k.log("warn", "商品を出す途中で電源が切れたようです。管理画面で確認してください")
        self.k.spawn("見張り", self.t_beat)
        fault = portal.netrelay.crashed() if portal.netrelay else None
        bad, why = last_boot(fault)
        f = self.boot.s
        if not bad and not self.boot.is_trial and f["fails"]:
            f["fails"] -= 1         # 電源の入れ直しや自分での再起動は、失敗に数えない
            self.boot.save()
        self.k.log("error" if bad else "info", why)
        self.safe = self.safe_mode(bad)
        hung = names().get(str((self.box_at or 0))) if bad and "固まった" in why else None
        self.apps = Apps(self, self.safe, hung)
        try:
            append(BOOTS, json.dumps({"t": now(), "m": why, "v": self.ver["version"], "bad": bad}), 4096)
        except OSError:
            pass
        g = self.d["guest"]
        if bad and self.d["settings"]["guest_on"]:      # 前の版に戻る前に、まず友達Wi-Fiを疑う
            g["bad"] = g.get("bad", 0) + 1
            if g["bad"] >= 2:
                g["bad"] = 0
                self.d["settings"]["guest_on"] = False
                self.notices.append({"t": now(), "m": "続けて止まったので、友達Wi-Fiを自動でオフにしました"})
            self.st.save()
        if portal.netrelay:
            self.k.spawn("中継の合図", self.t_relay)
        await self.hw.center(self.d["servos"])
        srv = await self.web.start(self.port)
        self.base.start()
        self.k.spawn("Wi-Fi", self.t_wifi)
        self.k.spawn("ランプ", self.t_led)
        self.guest.on_up = self.guest_rebind
        if not self.safe:
            self.k.spawn("友達Wi-Fi", self.guest.run)
        self.k.spawn("時計", self.t_clock)
        self.k.spawn("メモリ", self.t_memory)
        self.k.spawn("起動確認", self.t_health)
        self.apps.start()
        while True:
            await asyncio.sleep(3600)
            gc.collect()


def bootsel_held():
    """起動してすぐBOOTSELを3秒押し続けると、Wi-Fiの設定をやり直せる"""
    try:
        import rp2
        for _ in range(30):
            if not rp2.bootsel_button():
                return False
            time.sleep_ms(100)
        return True
    except (ImportError, AttributeError):
        return False


def run(boot, slot):
    base.early()
    try:
        network.country("JP")           # 日本のチャンネル12・13も使えるようにする
        network.hostname("jihanki")
    except Exception:
        pass
    cfg = setup_ap.needed()
    if cfg is None:
        for _ in range(20):             # 約2秒だけ、押されるのを待つ
            if bootsel_held():
                cfg = load_config()
                break
            time.sleep_ms(100)
    if cfg is not None:
        return setup_ap.run(boot, slot, cfg)
    a = App(boot, slot)
    asyncio.run(a.main())
