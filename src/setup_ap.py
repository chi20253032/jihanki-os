# はじめての設定：Picoが自分でWi-Fiを出し、スマホから家のWi-Fiと管理者を登録する
import asyncio
import json
import os
import machine
import network

import crypt
import portal
from kernel import reset
from store import Store
from web import ApiError, Server

AP_NAME = "JIHANKI-SETUP"
AP_PASS = "jihanki2026"
AP_IP = "192.168.4.1"
CONFIG = "data/config.json"
REASK = "data/setup_note"


def save_config(cfg):
    with open(CONFIG + ".tmp", "w") as f:
        json.dump(cfg, f)
    os.rename(CONFIG + ".tmp", CONFIG)


def wipe(d, keep=""):
    """中のフォルダごと消す"""
    for n in os.listdir(d):
        p = d + "/" + n
        if n == keep:
            continue
        if os.stat(p)[0] & 0x4000:
            wipe(p)
            os.rmdir(p)
        else:
            os.remove(p)


def request_setup(note):
    """次の起動で設定モードに入る"""
    with open(REASK, "w") as f:
        f.write(note)
    reset("Wi-Fiの設定をやり直します")


class Setup:
    def __init__(self, boot, slot, cfg):
        self.boot = boot
        self.cfg = cfg
        self.store = Store()
        self.port = cfg.get("setup_port", 80)
        self.has_admin = any(u["admin"] for u in self.store.d["users"].values())
        self.status = {"state": "", "ip": ""}
        self.nets = []
        self.sig = {}
        try:
            os.stat(REASK)
            with open(REASK) as f:
                self.note = f.read()
        except OSError:
            self.note = ""
        self.sta = network.WLAN(network.STA_IF)
        self.ap = network.WLAN(network.AP_IF)
        self.web = Server(self.dispatch, slot, lambda *a: print(*a), "setup", True)

    async def dispatch(self, req):
        if req.method == "GET" and req.path == "/api/setup":
            return {"nets": self.nets, "sig": self.sig, "has_admin": self.has_admin, "status": self.status, "note": self.note, "can_back": self.can_back()}
        if req.method == "POST" and req.path == "/api/setup":
            return await self.submit(req.body)
        if req.method == "POST" and req.path == "/api/rescue":
            return self.rescue(str(req.body["do"]))
        raise ApiError("見つかりません", 404)

    def can_back(self):
        try:
            os.stat(self.boot.spare() + "/ok")
            return True
        except OSError:
            return False

    def rescue(self, what):
        """USBなしの復旧。設定モードに入るには本体のボタンが要る"""
        if self.status["state"] in ("work", "ok"):
            raise ApiError("設定の途中です", 409)
        if what == "back":
            if not self.can_back():
                raise ApiError("前の版が残っていません", 409)
            self.boot.s.update({"active": self.boot.spare()[-1], "trial": None, "tries": 0, "fails": 0, "note": "設定モードから前の版に戻しました"})
            self.boot.save()
            try:
                os.remove(REASK)
            except OSError:
                pass
            why = "前の版に戻しました"
        elif what == "erase":
            wipe("data", "boot.json")
            why = "初期化しました"
        else:
            raise ApiError("操作がおかしいです")

        async def later():
            await asyncio.sleep(1)
            reset(why)
        asyncio.create_task(later())
        return {"ok": True}

    async def submit(self, b):
        if self.status["state"] in ("work", "ok"):
            raise ApiError("設定の途中です", 409)
        ssid = str(b["ssid"]).strip()
        if not 1 <= len(ssid.encode()) <= 32:
            raise ApiError("Wi-Fi名を入れてください")
        pw = str(b["pass"])
        if pw and not 8 <= len(pw) <= 64:
            raise ApiError("Wi-Fiのパスワードは8文字以上です")
        if not self.has_admin:
            name = str(b["name"]).strip()
            upw = str(b["pw"])
            if not 1 <= len(name) <= 16:
                raise ApiError("管理者の名前は1〜16文字で入れてください")
            if not 6 <= len(upw) <= 64:
                raise ApiError("管理者のパスワードは6〜64文字で入れてください")
            self.status = {"state": "work", "ip": ""}
            salt = crypt.token(12)
            h = await crypt.password(upw, salt)
            self.admin = {"name": name, "salt": salt, "hash": h, "admin": True, "balance": 0}
        self.status = {"state": "work", "ip": ""}
        asyncio.create_task(self.join(ssid, pw))
        return {"ok": True}

    async def attempt(self, ssid, pw, sec):
        """1回つないでみる。つながれば空、だめなら理由を返す"""
        try:
            self.sta.disconnect()
        except OSError:
            pass
        await asyncio.sleep(1)
        if sec is None:
            self.sta.connect(ssid, pw)
        else:
            self.sta.connect(ssid, pw, security=sec)
        st = 0
        for n in range(40):
            if self.sta.isconnected():
                return ""
            st = self.sta.status()
            print("Wi-Fi", n // 2, "秒 状態", st)
            if st < 0 and n > 6:
                break
            await asyncio.sleep(0.5)
        return {-3: "auth", -2: "none", 2: "noip"}.get(st, "fail")

    async def join(self, ssid, pw):
        try:
            await asyncio.sleep(1)
            # まずこのまま。だめなら設定用Wi-Fiを一度消し、家のWi-Fiだけに集中してやり直す
            sec = None
            why = await self.attempt(ssid, pw, None)
            if why:
                self.ap.active(False)
                for sec in ((None, 0x01400004) if pw else (None,)):      # ふつう → WPA2/WPA3混合
                    w = await self.attempt(ssid, pw, sec)
                    if not w:
                        why = ""
                        break
                    if w != "fail" or why == "fail":
                        why = w
            if why:
                self.sta.disconnect()
                self.start_ap()
                self.status = {"state": "fail", "ip": "", "why": why}
                return
            ip = self.sta.ifconfig()[0]
            if not self.has_admin:
                d = self.store.d
                for uid in [k for k in d["users"] if d["users"][k]["name"] == self.admin["name"]]:
                    d["users"].pop(uid)
                d["users"][self.store.new_id()] = self.admin
                self.store.save()
                self.has_admin = True
            c = self.cfg
            c["wifi_ssid"] = ssid
            c["wifi_pass"] = pw
            c["wifi_sec"] = sec
            c.setdefault("update_key", crypt.token(32))
            c.setdefault("update_url", "")
            c.setdefault("setup_code", crypt.token(8))
            save_config(c)
            try:
                os.remove(REASK)
            except OSError:
                pass
            self.status = {"state": "ok", "ip": ip}
            if not self.ap.active():
                self.start_ap()
            await asyncio.sleep(60)     # スマホがアドレスを読むまで待つ
            reset("Wi-Fiの設定が終わりました")
        except Exception as e:
            print("setup:", repr(e))
            self.status = {"state": "fail", "ip": "", "why": "fail"}
            if not self.ap.active():
                self.start_ap()

    def start_ap(self):
        self.ap.config(ssid=AP_NAME, password=AP_PASS)
        self.ap.active(True)

    async def main(self):
        led = machine.Pin("LED", machine.Pin.OUT)
        self.sta.active(True)
        try:
            found = {}
            for n in self.sta.scan():
                name = n[0].decode()
                if name and n[3] > found.get(name, -999):
                    found[name] = n[3]
            self.nets = sorted(found, key=lambda k: -found[k])[:15]
            self.sig = {k: found[k] for k in self.nets}
        except (OSError, ValueError, UnicodeError) as e:
            print("scan:", repr(e))
        self.start_ap()
        await self.web.start(self.port)
        asyncio.create_task(portal.dns(AP_IP, self.cfg.get("setup_dns", 53)))
        print("設定モード: Wi-Fi「%s」につないで http://%s/" % (AP_NAME, AP_IP))
        if not self.boot.is_trial:
            self.boot.healthy()
        while True:                     # ゆっくり点滅＝設定待ち
            self.boot.beat()
            led.on()
            await asyncio.sleep(0.5)
            led.off()
            await asyncio.sleep(0.5)


def needed():
    """設定モードに入る必要があれば、今の設定を返す"""
    try:
        os.stat(CONFIG)
        with open(CONFIG) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return {}
    try:
        os.stat(REASK)
        return cfg
    except OSError:
        return None if cfg.get("wifi_ssid") else cfg


def run(boot, slot, cfg):
    asyncio.run(Setup(boot, slot, cfg).main())
