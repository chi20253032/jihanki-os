#!/usr/bin/env python3
"""本物のMicroPython（PC版）で、部品だけニセモノにしてOS全体を試す"""
import concurrent.futures as cf, http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release
KEY = "k" * 64
PORT = 8310
MOCK = {
"machine.py": '''
import sys, os
PWRON_RESET=1
def reset_cause(): return 1
_f=150_000_000
def freq(h=None):
    global _f
    if h is None: return _f
    print("FREQ", h); _f=h
def reset(): print("RESET"); sys.exit(42)
class Timer:
    def __init__(s,**k): pass
    def deinit(s): pass
class Pin:
    OUT=1; IN=0; PULL_UP=2
    def __init__(s,n,*a): s.n=n
    def on(s): pass
    def off(s): pass
    def value(s):
        try: os.stat("BLOCK"); return 0
        except OSError: pass
        try: os.stat("DROP")
        except OSError: return 1
        s.c = getattr(s, "c", 0) + 1
        return 0 if s.c % 60 > 20 else 1
class PWM:
    def __init__(s,p): s.n=p.n
    def freq(s,f): pass
    def duty_ns(s,v): print("SERVO",s.n,v)
class ADC:
    CORE_TEMP=4
    def __init__(s,n): pass
    def read_u16(s): return 14000
''',
"network.py": '''
import os
STA_IF=0
AP_IF=1
def hostname(n): pass
def country(n): pass
class WLAN:
    PM_PERFORMANCE=0
    PM_POWERSAVE=2
    def __init__(s,*a): pass
    def active(s,*a): return True
    def config(s,**k):
        if 'pm' in k: print("PM", k['pm'])
    def isconnected(s):
        try: os.stat("NOWIFI"); return False
        except OSError: return True
    def disconnect(s): pass
    def connect(s,*a,**k): print('CONNECT',a,k)
    def status(s,*a): return -50 if a else -3
    def scan(s): return [(b'home',b'',6,-40,3,0),(b'home',b'',1,-70,3,0),(b'far',b'',1,-90,3,0)]
    def ifconfig(s): return ("192.168.1.9",)
''',
"ntptime.py": "def settime(): pass\n",
"netrelay.py": '''
import os
def install(a): print("INSTALL", bool(a))
def beat(): pass
def stats(): return (0,0,0,0,0)
def crashed():
    try: os.stat("FAULT")
    except OSError: return None
    os.remove("FAULT"); return (0x10012345, 0x1000abcd, 0x20081000)
''',
"relay_engine.py": '''
def size(): return 16
def begin(b): return 1
def allow(ip, y): print("ALLOW", ".".join(str(x) for x in ip), bool(y))
def stats(ms): return (0,0,0)
'''}


class Pico:
    def __init__(self, d):
        self.d = d
        self.log = open(d / "out.txt", "ab")
        self.p = None

    def start(self):
        self.p = subprocess.Popen(["micropython", "-X", "heapsize=460k", "main.py"], cwd=self.d, stdout=self.log, stderr=self.log,
                                  env={**os.environ, "MICROPYPATH": ".frozen:" + str(self.d / "mock")})

    def boot(self):
        self.start()
        self.up()

    def up(self):
        for _ in range(100):
            try:
                return call("GET", "/api/state")
            except OSError:
                time.sleep(.1)
        raise SystemExit("起動しません\n" + (self.d / "out.txt").read_text()[-2000:])

    def kill(self):
        self.p.kill(); self.p.wait()

    def text(self):
        return (self.d / "out.txt").read_text()


TOKEN = "1"
def call(m, path, body=None, sid=None, hdr=True, ip=None, tok=None, retry=True):
    global TOKEN
    out = _call(m, path, body, sid, hdr, ip, tok or TOKEN)
    if out["_s"] == 426 and hdr and not tok:      # 本物の画面と同じく、版を合わせ直す
        TOKEN = _call("GET", "/api/state", None, None, True, None, "1")["token"]
        out = _call(m, path, body, sid, hdr, ip, TOKEN)
    if out["_s"] == 428 and retry:
        for pw in ("secret1", "secret9"):
            if _call("POST", "/api/admin/sudo", {"pw": pw}, sid, True, ip, TOKEN)["_s"] == 200: break
        out = _call(m, path, body, sid, hdr, ip, TOKEN)
    return out


def _call(m, path, body, sid, hdr, ip, tok):
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), method=m, data=json.dumps(body or {}).encode() if m == "POST" else None)
    if hdr: r.add_header("X-Jihanki", tok)
    if ip: r.add_header("X-Test-Ip", ip)
    if sid: r.add_header("Cookie", "sid=" + sid)
    try:
        with OPEN.open(r, timeout=40) as f:
            out = json.load(f); out["_s"] = 200
            c = f.headers.get("Set-Cookie")
            if c: out["_sid"] = re.match("sid=([^;]*)", c)[1]
            return out
    except urllib.error.HTTPError as e:
        return {**json.load(e), "_s": e.code}


OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))
n = 0
def ok(cond, what):
    global n
    if not cond: raise SystemExit("NG " + what)
    n += 1; print("OK", what)


def main():
    t = pathlib.Path(tempfile.mkdtemp())
    d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
    for k, v in MOCK.items(): (d / "mock" / k).write_text(v)
    shutil.copy(ROOT / "main.py", d)
    release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
    rel = t / "rel"; rel.mkdir()
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(s, *a): super().__init__(*a, directory=str(rel))
        def log_message(s, *a): pass
        def do_GET(s):
            if H.fail: H.fail -= 1; s.connection.close(); return
            super().do_GET()
    H.fail = 0; main.H = H
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    setup_scenario(d)
    shutil.rmtree(d / "data"); (d / "data").mkdir()
    (d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": KEY, "setup_code": "123456", "port": PORT, "test": True, "guest_dns": PORT + 2,
        "health_wait": 2, "notice": 1, "backup_wait": 1, "power_step": 1, "friends_step": 2, "sensor_wait": 200, "servo_hold": 1, "update_url": "http://127.0.0.1:%d/" % srv.server_port}))
    p = Pico(d); p.boot()
    try:
        scenario(p, d, rel)
    finally:
        if p.p.poll() is None: p.kill()
    print("\n全部OK（%d項目）" % n)


def setup_scenario(d):
    import socket
    (d / "data/config.json").write_text(json.dumps({"setup_port": PORT, "setup_dns": PORT + 1, "port": PORT, "health_wait": 1}))
    p = Pico(d); p.start()
    try:
        for _ in range(100):
            try: r = call("GET", "/api/setup"); break
            except OSError: time.sleep(.1)
        ok(r["nets"] == ["home", "far"] and not r["has_admin"], "設定モード: Wi-Fiを一覧にする")
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3)
        s.sendto(b"\x12\x34\1\0\0\1\0\0\0\0\0\0\7captive\5apple\3com\0\0\1\0\1", ("127.0.0.1", PORT + 1))
        a = s.recv(300); ok(a[:2] == b"\x12\x34" and a[-4:] == bytes([192, 168, 4, 1]), "設定画面が自動で開くしくみ")
        with OPEN.open("http://127.0.0.1:%d/hotspot-detect.html" % PORT) as f: ok(f.status == 200, "どのURLでも設定画面")
        B = {"ssid": "home", "pass": "12345678", "name": "てんちょう", "pw": "secret9"}
        ok(call("POST", "/api/setup", {**B, "pw": "x"})["_s"] == 400, "短いパスワードを断る")
        (d / "NOWIFI").touch(); call("POST", "/api/setup", B); time.sleep(1); _until(lambda: call("GET", "/api/setup")["status"]["state"] == "fail", 400)
        ok(call("GET", "/api/setup")["status"]["why"] == "auth" and p.text().count("CONNECT") == 3, "3通り試し、だめなら理由を出してやり直せる"); (d / "NOWIFI").unlink()
        ok(call("POST", "/api/setup", B)["_s"] == 200, "設定を送る")
        _until(lambda: call("GET", "/api/setup")["status"]["state"] == "ok"); p.kill()
        c = json.loads((d / "data/config.json").read_text()); ok(c["wifi_ssid"] == "home" and len(c["update_key"]) == 64, "Wi-Fiと更新の鍵を保存")
        shutil.copy(d / "data/config.json", d / "c.json"); (d / "data/setup_note").write_text(""); p.start(); time.sleep(3.5)
        ok(call("POST", "/api/rescue", {"do": "back"})["_s"] == 409, "前の版が無ければ戻せない")
        call("POST", "/api/rescue", {"do": "erase"}); p.p.wait(10); ok(sorted(x.name for x in (d / "data").iterdir()) in (["boot.json"], ["boot.json", "why"]), "ボタンから初期化できる")
        (d / "data/config.json").write_text(json.dumps({"setup_port": PORT, "setup_dns": PORT + 1, "port": PORT, "health_wait": 1}))
        p.start(); time.sleep(3.5); ok(not call("GET", "/api/setup")["has_admin"], "初期化すると最初の設定に戻る"); call("POST", "/api/setup", B); _until(lambda: call("GET", "/api/setup")["status"]["state"] == "ok"); p.kill(); c = json.loads((d / "data/config.json").read_text())
        p.boot(); r = call("POST", "/api/login", {"name": "てんちょう", "pw": "secret9"}); ok(r["me"]["admin"], "設定した管理者でログイン")
        S = r["_sid"]; ok(call("POST", "/api/admin/update_source", {"repo": "a/b/c"}, S)["_s"] == 400, "おかしい更新元を断る")
        ok(call("POST", "/api/admin/update_source", {"repo": "me/jihanki-os"}, S)["key"] == c["update_key"], "更新元を保存して鍵を出す")
        call("POST", "/api/admin/wifi", {}, S); p.p.wait(10); p.start(); time.sleep(3.5); r = call("GET", "/api/setup"); ok(r["has_admin"], "Wi-Fiの設定だけやり直せる")
    finally:
        if p.p.poll() is None: p.kill()


def scenario(p, d, rel):
    # 画面
    with OPEN.open("http://127.0.0.1:%d/" % PORT) as f: ok(f.status == 200 and f.headers["Content-Encoding"] == "gzip" and len(f.read()) > 1000, "画面が開く")
    # アカウント
    ok(call("GET", "/api/state")["first"], "最初は管理者がいない")
    ok(call("POST", "/api/register", {"name": "a", "pw": "secret1", "code": "000000"})["_s"] == 403, "コードなしで管理者になれない")
    a = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"}); A = a["_sid"]; ok(a["me"]["admin"], "最初の人が管理者")
    u = call("POST", "/api/register", {"name": "こ", "pw": "secret2"}); U = u["_sid"]; uid = u["me"]["id"]; ok(not u["me"]["admin"], "次の人は一般")
    ok(call("POST", "/api/register", {"name": "こ", "pw": "secret2"})["_s"] == 409, "同じ名前は使えない")
    ok(call("GET", "/api/admin", sid=U)["_s"] == 403 and call("GET", "/api/admin")["_s"] == 401, "一般は管理画面を開けない")
    for r in ("sudo", "unblock", "notices", "restore", "wifi_spare", "guest", "product", "product_delete", "lane", "servo", "test", "user", "settings", "pending", "update_check", "update_apply", "reboot"):
        if call("POST", "/api/admin/" + r, {}, U)["_s"] != 403: raise SystemExit("NG " + r)
    ok(True, "一般は管理の操作を全部断られる")
    ok(call("POST", "/api/login", {"name": "こ", "pw": "secret2"}, hdr=False)["_s"] == 403, "別サイトからの操作を断る")
    ok(call("POST", "/api/login", {"name": "こ", "pw": "bad"})["_s"] == 403 and call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_s"] == 200, "ログイン")
    for _ in range(5): call("POST", "/api/login", {"name": "だれか", "pw": "x"})
    ok("1分" in call("POST", "/api/login", {"name": "だれか", "pw": "x"})["error"], "まちがいが続くと止まる")
    raw = (d / "data/state.json").read_text(); ok("secret1" not in raw and A not in raw, "パスワードもログイン情報もそのままは保存しない")
    # 商品と列
    ok(call("POST", "/api/admin/lane", {"i": 0, "stock": 1}, A)["_s"] == 200 and call("POST", "/api/admin/lane", {"i": 1, "stock": 3}, A)["_s"] == 200, "在庫を入れる")
    new = call("POST", "/api/admin/product", {"name": "小さいお茶", "price": 100, "size": "S", "temp": "hot", "liquid": "#112233", "label": "#112233", "cap": "#112233"}, A)
    ok(call("POST", "/api/admin/lane", {"i": 4, "p": new["id"]}, A)["_s"] == 409, "サイズの合わない商品は入らない")
    call("POST", "/api/admin/servo", {"n": 2, "size": "S"}, A); ok(call("POST", "/api/admin/lane", {"i": 4, "p": new["id"], "stock": 2}, A)["_s"] == 200, "列を小にすると入る")
    ok(call("POST", "/api/admin/product_delete", {"id": new["id"]}, A)["_s"] == 409, "使用中の商品は消せない")
    ok(call("POST", "/api/admin/product", {"name": "x", "price": -5, "size": "S", "temp": "hot", "liquid": "#112233", "label": "#112233", "cap": "#112233"}, A)["_s"] == 400, "おかしい値段を断る")
    # 永久無料
    aid = a["me"]["id"]; call("POST", "/api/admin/settings", {"free": False}, A); st = call("GET", "/api/state"); ok(all(x["p"]["price"] == 0 for x in st["lanes"] if x["p"]), "ずっと無料（オフにできない）")
    ok(call("POST", "/api/admin/user", {"id": uid, "action": "points", "n": 5}, A)["_s"] == 400, "ポイントの操作は無くなった")
    ok(json.loads((d / "data/state.json").read_text())["products"]["2"]["price"] == 150, "前の版のために値段のデータは残す")
    P = {"lane": 0, "price": 0, "p": "ONICHA コーン茶"}
    ok(call("POST", "/api/buy", {**P, "price": 1, "rid": "r0"}, U)["_s"] == 409, "おかしい注文を断る")
    with cf.ThreadPoolExecutor() as ex:
        r = list(ex.map(lambda x: call("POST", "/api/buy", {**P, "rid": x[0]}, x[1]), [("r1", U), ("r2", A)]))
    ok(sorted(x["_s"] for x in r) == [200, 409], "2台同時に買っても1本だけ")
    win, sid = (("r1", U) if r[0]["_s"] == 200 else ("r2", A))
    s = json.loads((d / "data/state.json").read_text())
    ok(s["lanes"][0]["stock"] == 0 and not s["pending"], "在庫がぴったり")
    again = call("POST", "/api/buy", {**P, "rid": win}, sid); ok(again["ok"] and json.loads((d / "data/state.json").read_text())["lanes"][0]["stock"] == 0, "同じ注文を送り直しても二重に買わない")
    ok("売り切れ" in call("POST", "/api/buy", {**P, "rid": "r3"}, U)["error"], "売り切れ")
    sv = re.findall(r"SERVO (\d+) (\d+)", p.text()); ok(("2", "1048888") in sv and sv[-1][1] == "0", "正しいサーボが動いて止まる")
    v = [int(b) for a, b in sv if a == "2" and b != "0"]; v = v[max(i for i, x in enumerate(v) if x == 1048888):]; ok(len(v) > 28 and v == sorted(v) and v[-1] == 1450000 and max(b - a for a, b in zip(v, v[1:])) < 40000, "棒はゆっくり真ん中へ戻る")
    # 落下センサー
    call("POST", "/api/admin/settings", {"sensor": True}, A); Q = {"lane": 1, "price": 0, "p": "お～いお茶"}
    r = call("POST", "/api/buy", {**Q, "rid": "s1"}, U)
    st = call("GET", "/api/state", sid=U); ok(not r["ok"] and not st["lanes"][1]["on"] and st["lanes"][1]["stock"] == 3, "出なかったら在庫を戻して列を止める")
    (d / "DROP").touch(); call("POST", "/api/admin/lane", {"i": 1, "on": True}, A)
    ok(call("POST", "/api/buy", {**Q, "rid": "s2"}, U)["ok"], "落下を確認して販売"); (d / "DROP").unlink()
    call("POST", "/api/admin/settings", {"sensor": False}, A)
    ok(len(call("GET", "/api/history", sid=U)["rows"]) >= 2 and call("GET", "/api/admin/sales", sid=A)["rows"][0]["who"], "履歴と売上")
    ok(call("POST", "/api/admin/user", {"id": aid, "action": "delete"}, A)["_s"] == 409, "最後の管理者は消せない")
    # 守り
    ok(call("POST", "/api/login", {"name": "こ", "pw": "secret2"}, tok="1.1.0-0")["_s"] == 426, "古い画面からの操作を断る")
    na = call("POST", "/api/login", {"name": "おや", "pw": "secret1"}, ip="10.0.0.5"); NA = na["_sid"]
    ok(call("POST", "/api/admin/lane", {"i": 5, "on": True}, NA, retry=False)["_s"] == 428, "変更の前に管理者パスワードを確認する")
    ad = call("GET", "/api/admin", sid=A); ok(any("新しい端末" in x["m"] for x in ad["notices"]), "新しい端末のログインを知らせる")
    dv = call("GET", "/api/devices", sid=A)["rows"]; ok(len(dv) == 2, "端末の一覧")
    call("POST", "/api/device_out", {"id": "others"}, A); ok(call("GET", "/api/admin", sid=NA)["_s"] == 401, "ほかの端末をログアウトさせる")
    for i in range(10): call("POST", "/api/login", {"name": "z%d" % i, "pw": "xxxxxx"}, ip="10.0.0.66")
    ok(call("GET", "/api/state", ip="10.0.0.66")["_s"] == 429 and call("GET", "/api/state", ip="10.0.0.7")["_s"] == 200, "まちがい続けた端末だけ止める")
    call("POST", "/api/admin/unblock", {"ip": "10.0.0.66"}, A); ok(call("GET", "/api/state", ip="10.0.0.66")["_s"] == 200, "手動で解除")
    rs = [call("GET", "/api/state", ip="10.0.0.77")["_s"] for _ in range(100)]; ok(rs[0] == 200 and rs[-1] == 429, "連続アクセスを止める")
    ok(call("POST", "/api/login", {"name": "a" * 9000, "pw": "x"})["_s"] == 400, "大きすぎる内容を断る")
    bk = call("GET", "/api/admin/backup", sid=A); bk.pop("_s"); ok(bk["data"]["sess"] == {} and bk["data"]["sessions"] == {} and len(json.dumps(bk)) > 1500, "控えを書き出す")
    call("POST", "/api/admin/settings", {"name": "かえた"}, A); ok("壊れて" in call("POST", "/api/admin/restore", {"data": {}}, A)["error"], "おかしい控えを断る")
    big = {**bk, "pad": "x" * 9000}; ok(call("POST", "/api/admin/restore", big, U)["_s"] == 400, "一般は大きい内容を送れない")
    ok(call("POST", "/api/admin/restore", big, A)["_s"] == 200 and call("GET", "/api/state")["name"] == "おうち自販機", "控えから復元")
    old = json.loads(json.dumps(bk)); old["data"]["lanes"][0]["angle"] = 10; old["data"]["lanes"][1]["angle"] = 170; call("POST", "/api/admin/restore", old, A)
    ok([x["angle"] for x in json.loads((d / "data/state.json").read_text())["lanes"][:2]] == [52, 128] and call("POST", "/api/admin/lane", {"i": 0, "angle": 20}, A)["_s"] != 200, "前の版の角度は、棒が当たらない角度に直る")
    A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; U = call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_sid"]
    # 友達
    G = "192.168.4.16"
    ok(call("POST", "/api/guest", {"name": "たろう"}, ip=G)["_s"] == 403, "友達モードがオフなら入れない")
    call("POST", "/api/admin/guest", {"guest_on": True}, A); time.sleep(1.5)
    ad = call("GET", "/api/admin", sid=A); ok(ad["guest"]["up"] and len(ad["settings"]["guest_pass"]) == 12, "友達Wi-Fiを出す（パスワードは12文字）")
    ok(call("POST", "/api/guest", {"name": "たろう"})["_s"] == 403, "家のWi-Fiからは友達になれない")
    class N(urllib.request.HTTPRedirectHandler):
        def redirect_request(s, *a): return None
    try: urllib.request.build_opener(urllib.request.ProxyHandler({}), N()).open(urllib.request.Request("http://127.0.0.1:%d/generate_204" % PORT, headers={"X-Test-Ip": G})); ok(False, "x")
    except urllib.error.HTTPError as e: ok(e.code == 302, "ようこそ画面へ案内する")
    g = call("POST", "/api/guest", {"name": "こ"}, ip=G); T = g["_sid"]; ok(g["me"]["name"] == "こ2" and g["me"]["left"] == 2, "名前だけで始められる")
    ok("ALLOW 192.168.4.16 True" in p.text(), "「はじめる」で中継を許可する")
    ok(call("GET", "/api/admin", sid=A, ip=G)["_s"] == 403, "友達Wi-Fiから管理画面は開けない")
    call("POST", "/api/admin/lane", {"i": 1, "stock": 9, "on": True, "guest": False}, A); Q2 = {"lane": 1, "price": 0, "p": "お～いお茶"}
    ok("友達には" in call("POST", "/api/buy", {**Q2, "rid": "g0"}, T, ip=G)["error"], "友達に売らない列"); call("POST", "/api/admin/lane", {"i": 1, "guest": True}, A)
    for i in (1, 2): ok(call("POST", "/api/buy", {**Q2, "rid": "g%d" % i}, T, ip=G).get("ok"), "友達が%d本目を買う" % i)
    ok("また明日" in call("POST", "/api/buy", {**Q2, "rid": "g3"}, T, ip=G)["error"], "3本目は断る")
    r2 = call("POST", "/api/guest", {"name": "べつ"}, ip=G); ok(r2["me"]["id"] == g["me"]["id"] and r2["me"]["left"] == 0, "同じスマホで名乗り直しても増えない")
    r3 = call("POST", "/api/guest", {"name": "たろう"}, T, ip="192.168.4.20"); ok(r3["me"]["id"] == g["me"]["id"] and r3["me"]["left"] == 0, "番号が変わっても、同じ友達は増えない"); T = r3["_sid"]; call("POST", "/api/guest", {"name": "たろう"}, T, ip=G)
    call("POST", "/api/admin/user", {"id": g["me"]["id"], "action": "extra"}, A); ok(call("GET", "/api/state", sid=T, ip=G)["me"]["left"] == 1, "管理者が1本増やせる")
    call("POST", "/api/admin/guest", {"guest_total": 2}, A); ok(call("GET", "/api/state", sid=T, ip=G)["me"]["left"] == 0, "全員の合計で止まる")
    s = json.loads((d / "data/state.json").read_text()); ok(s["guest"]["total"] == 2, "本数を保存している")
    for i in (1, 2): (d / "FAULT").touch(); p.kill(); p.boot(); time.sleep(1.5); st = call("GET", "/api/admin", sid=A); ok(st["settings"]["guest_on"] == (i == 1), "%d回目の異常停止で友達Wi-Fiは%s" % (i, "まだオン" if i == 1 else "自動でオフ"))
    ok(st["boots"][-1]["bad"] and "10012345" in st["boots"][-1]["m"] and any("自動でオフ" in x["m"] for x in st["notices"]), "落ちた場所を記録して知らせる")
    ok("終わりました" in call("POST", "/api/buy", {**Q2, "rid": "g4"}, T, ip=G)["error"], "友達モードをオフにすると買えない")
    import socket
    q = socket.create_connection(("127.0.0.1", PORT)); q.settimeout(9)
    try: q.sendall(b"GET / HTTP/1.1\r\nX: " + b"a" * 30000); r0 = q.recv(10)
    except OSError: r0 = b""
    ok(r0 == b"" and call("GET", "/api/state")["_s"] == 200, "長すぎる見出しを断って動き続ける"); q.close()
    # 停電
    th = threading.Thread(target=lambda: _quiet(lambda: call("POST", "/api/buy", {**Q, "rid": "z"}, U))); th.start(); time.sleep(.4); p.kill(); th.join(); p.boot()
    ad = call("GET", "/api/admin", sid=A); ok(ad["pending"]["n"] == "お～いお茶", "販売中の停電を覚えていて、ログインも続く")
    ok("確認待ち" in call("POST", "/api/buy", {**Q, "rid": "z2"}, U)["error"], "確認が済むまで売らない")
    k0 = call("GET", "/api/state")["lanes"][1]["stock"]; call("POST", "/api/admin/pending", {"refund": True}, A); ok(call("GET", "/api/state")["lanes"][1]["stock"] == k0 + 1, "出ていなければ在庫に戻す")
    p.kill(); (d / "data/state.json").write_text('{"bro'); p.boot(); ok(call("GET", "/api/state", sid=A)["me"]["admin"], "保存が壊れても控えから戻る")
    for _ in range(8): p.kill(); p.boot()
    ok(json.loads((d / "data/boot.json").read_text())["fails"] <= 3 and call("GET", "/api/admin", sid=A)["sys"]["slot"] == "a", "電源を何度入れ直しても、前の版に戻らない")
    # アプリ
    x = call("GET", "/api/admin", sid=A); ok(len(x["apps"]) >= 7 and all(r["on"] and not r["error"] for r in x["apps"]), "アプリが全部動く")
    _until(lambda: call("GET", "/api/admin/backups", sid=A)["rows"]); bk = call("GET", "/api/admin/backups", sid=A)["rows"]; ok(bk[0]["day"][:2] == "20", "毎日の控えを自動で取る")
    call("POST", "/api/admin/settings", {"name": "かえた2"}, A); ok(call("POST", "/api/admin/backup_use", {"day": "../state"}, A)["_s"] == 404, "控えの名前のごまかしを断る")
    for i in range(1, 12): shutil.copy(d / ("data/bk/%s.json" % bk[0]["day"]), d / ("data/bk/2020-01-%02d.json" % i))
    call("POST", "/api/admin/backup_now", {}, A); r = call("GET", "/api/admin/backups", sid=A)["rows"]; ok(len(r) == 7 and r[0]["day"] == bk[0]["day"], "控えは新しい7日分だけ残す")
    call("POST", "/api/admin/settings", {"name": "かえた3"}, A); ok(call("POST", "/api/admin/backup_use", {"day": bk[0]["day"]}, A)["_s"] == 200 and call("GET", "/api/state")["name"] == "かえた2", "選んだ日の控えに戻す")
    A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; U = call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_sid"]
    ok(any(r["day"].startswith("9999") for r in call("GET", "/api/admin/backups", sid=A)["rows"]), "戻す直前の状態も残る")
    c = call("GET", "/api/admin/check", sid=A)["rows"]; ok(len(c) >= 11 and all(x["m"] and x["s"] in (0, 1, 2) for x in c) and all(x["f"] for x in c if x["s"] == 2 and x["n"] != "友達Wi-Fi"), "健康診断が全部調べる")
    ok(call("GET", "/api/admin/check", sid=U)["_s"] == 403 and call("GET", "/api/admin/backups", sid=A, ip="192.168.4.16")["_s"] == 403, "一般と友達Wi-Fiからは開けない")
    call("POST", "/api/admin/settings", {"app": "check", "on": False}, A); ok(call("GET", "/api/admin/check", sid=A)["_s"] == 404, "アプリを切ると使えなくなる")
    p.kill(); p.boot(); ok(call("GET", "/api/admin/check", sid=A)["_s"] == 404, "切ったことを再起動しても覚えている")
    call("POST", "/api/admin/settings", {"app": "check", "on": True}, A); ok(call("GET", "/api/admin/check", sid=A)["_s"] == 200, "動いたままオンに戻せる")
    good = (d / "slot_a/app_night.py").read_text(); (d / "slot_a/app_night.py").write_text("x = 1 / 0\n"); p.kill(); p.boot(); x = call("GET", "/api/admin", sid=A)
    ok([r["id"] for r in x["apps"] if r["error"]] == ["night"] and call("POST", "/api/admin/lane", {"i": 1, "stock": 5, "on": True}, A)["_s"] == 200 and call("POST", "/api/buy", {**Q, "rid": "ap"}, U).get("ok"), "アプリが1つ壊れても、ほかは動いて商品も出る"); (d / "slot_a/app_night.py").write_text(good)
    # 補充と在庫
    ps = call("GET", "/api/state")["lanes"]; sd = json.loads((d / "data/state.json").read_text()); ok({"ボス カフェオレ", "LEMONMADE"} <= {x["name"] for x in sd["products"].values()} and sd["seed"] == 1, "カフェオレとLEMONMADEを1回だけ足す")
    call("POST", "/api/admin/refill", {"on": True}, A); r = call("POST", "/api/buy", {**Q, "rid": "rf"}, U); ok(call("GET", "/api/state")["busy"] == "refill" and "補充" in r["error"], "補充中は商品を出さない")
    call("POST", "/api/admin/lane", {"i": 1, "cap": 4, "exp": "2020-01-01"}, A); call("POST", "/api/admin/full", {"i": 1}, A); call("POST", "/api/admin/refill", {"on": False}, A); st = call("GET", "/api/state"); ok(st["lanes"][1]["stock"] == 4 and st["busy"] == "", "満タンボタンで在庫がそろう")
    x = call("GET", "/api/admin", sid=A); ok(any("賞味期限が過ぎて" in m for m in x["alerts"]) and x["x"]["stock"]["exp"][1] < 0, "賞味期限が過ぎたら知らせる"); call("POST", "/api/admin/lane", {"i": 1, "exp": None}, A)
    ok(call("POST", "/api/admin/lane", {"i": 1, "exp": "2026/1/1xx"}, A)["_s"] == 400 and call("POST", "/api/admin/full", {"i": 9}, A)["_s"] == 400, "おかしい日付と列を断る")
    ok(x["x"]["stock"]["left"][1] is None, "3日分たまるまでは予想しない"); p.kill(); sd = json.loads((d / "data/state.json").read_text()); T0 = time.time() + 9 * 3600
    day = lambda k: time.strftime("%Y-%m-%d", time.gmtime(T0 - k * 86400)); sd["lane_days"]["1"] = {"p": "2", "n": {day(3): 2, day(1): 4, day(0): 2}}; (d / "data/state.json").write_text(json.dumps(sd)); p.boot()
    x = call("GET", "/api/admin", sid=A); ok(x["x"]["stock"]["left"][1] == 2 and any("売り切れそう" in m for m in x["alerts"]), "売り切れる日を予想する")
    ok(call("POST", "/api/admin/theme", {}, A)["_s"] == 404 and call("POST", "/api/admin/settings", {"theme": "x"}, A)["_s"] == 400 and call("POST", "/api/admin/settings", {"theme": "xmas"}, A)["_s"] == 200 and call("GET", "/api/state")["theme"] == "xmas", "季節のテーマを選ぶ")
    # 組み立て案内とセンサー
    k = len(p.text()); r = call("POST", "/api/admin/servo_move", {"n": 1, "angle": 90}, A); ok(r["_s"] == 200 and call("POST", "/api/buy", {**Q, "rid": "mv"}, U)["_s"] == 409, "サーボを動かしている間は商品を出さない")
    ok(call("POST", "/api/admin/servo_move", {"n": 1, "angle": 10}, A)["_s"] == 400, "当たる角度には動かさない"); _until(lambda: call("GET", "/api/state")["busy"] == ""); m = re.findall(r"SERVO (\d+) (\d+)", p.text()[k:]); ok(("3", "1450000") in m and not any(a != "3" and b != "0" for a, b in m) and m[-1][1] == "0", "1個だけ動いて、力が抜ける")
    (d / "DROP").touch(); ok(call("GET", "/api/admin/sensor", sid=A)["r"] == "seen", "センサーの反応を見る"); (d / "DROP").unlink(); (d / "BLOCK").touch(); ok(call("GET", "/api/admin/sensor", sid=A)["r"] == "blocked", "ふさがったままのセンサーに気づく")
    call("POST", "/api/admin/settings", {"sensor": True}, A); r = call("POST", "/api/buy", {**Q, "rid": "bl"}, U); ok(r["_s"] == 409 and "残って" in r["error"], "取り出し口がふさがっていたら出さない"); (d / "BLOCK").unlink(); call("POST", "/api/admin/settings", {"sensor": False}, A)
    # 省電力
    cf0 = json.loads((d / "data/config.json").read_text()); (d / "data/config.json").write_text(json.dumps({**cf0, "power_up": 0, "power_test": 3})); p.kill(); p.boot(); (d / "data/config.json").write_text(json.dumps(cf0)); n0 = len(p.text())
    _until(lambda: call("GET", "/api/state")["nap"]); ok("FREQ 75000000" in p.text()[n0:] and "PM 2" in p.text()[n0:], "使われないと、おやすみに入る（画面が開いたままでも）")
    n1 = len(p.text()); r = call("POST", "/api/buy", {**Q, "rid": "nap"}, U); tx = p.text()[n1:]; ok(r.get("ok") and 0 <= tx.index("FREQ 150000000") < tx.index("SERVO 2 1048888" if False else "SERVO 2 18") and not call("GET", "/api/state")["nap"], "注文が来たら、普段の速さに戻してから動かす")
    # セーフモード
    p.kill(); p.boot()
    for _ in range(3): (d / "FAULT").touch(); p.kill(); p.boot()
    x = call("GET", "/api/admin", sid=A); ok(x["safe"] and not any(r["on"] for r in x["apps"]) and any("セーフモード" in m for m in x["alerts"]) and call("POST", "/api/buy", {**Q, "rid": "sf"}, U).get("ok"), "3回続けて止まったら、出すだけで起動する")
    p.kill(); p.boot(); ok(not call("GET", "/api/admin", sid=A)["safe"], "普通に再起動すれば元に戻る")
    ok(all("○" not in r["about"] for r in x["apps"]), "アプリの説明がある")
    # 更新
    time.sleep(3)
    release.release(rel, 0, KEY); ok("古い版" in call("POST", "/api/admin/update_check", {}, A)["error"], "古い版への更新を断る")
    release.release(rel, 2, KEY); m = json.loads((rel / "manifest.json").read_text())
    (rel / "manifest.json").write_text(json.dumps({**m, "version": "9.9.9"})); ok("署名" in call("POST", "/api/admin/update_check", {}, A)["error"], "にせの更新を断る")
    (rel / "manifest.json").write_text(json.dumps(m)); main.H.fail = 2; ok(call("POST", "/api/admin/update_check", {}, A).get("found", {}).get("build") == 2, "通信に2回失敗しても更新を見つける")
    f = rel / "2/web.py"; good = f.read_bytes(); f.write_bytes(good[:-1] + b"#"); call("POST", "/api/admin/update_apply", {}, A); _until(lambda: "失敗" in call("GET", "/api/admin", sid=A)["update"]["state"])
    ok(json.loads((d / "data/boot.json").read_text())["trial"] is None and call("GET", "/api/admin", sid=A)["version"]["build"] == 1, "壊れたファイルは入れない"); f.write_bytes(good)
    before = json.loads((d / "data/state.json").read_text())["users"]
    call("POST", "/api/admin/update_apply", {}, A); p.p.wait(60); p.boot(); time.sleep(4)
    b = json.loads((d / "data/boot.json").read_text()); ok(call("GET", "/api/admin", sid=A)["version"]["build"] == 2 and b["active"] == "b" and not b["trial"], "更新して新しい版で動く")
    ok(json.loads((d / "data/state.json").read_text())["users"] == before, "更新してもアカウントが残る")
    # 起動できない版（署名は正しい）
    src = ROOT / "src"; tmp = d / "bad"; shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns(".git", "secret", "demo"))
    (tmp / "src/app.py").write_text("raise RuntimeError('broken')\n")
    subprocess.run([sys.executable, str(tmp / "tools/release.py"), "--build", "3", "--out", str(rel)], env={**os.environ, "UPDATE_KEY": KEY}, check=True, stdout=subprocess.DEVNULL)
    p.kill(); (d / "data/config.json").write_text(json.dumps({**cf0, "night_test": True})); (d / "data/night.json").unlink(missing_ok=True)
    p.start(); p.p.wait(60); ok("夜の自動更新を始めます" in p.text(), "夜の自動更新が動く")
    for _ in range(2): p.start(); ok(p.p.wait(20) == 42, "起動できない版は自分で再起動する")
    p.boot(); ad = call("GET", "/api/admin", sid=A); ok(ad["version"]["build"] == 2 and "戻しました" in ad["sys"]["note"], "前の版に自動で戻る")
    nj = json.loads((d / "data/night.json").read_text()); nj["day"] = ""; (d / "data/night.json").write_text(json.dumps(nj)); p.kill(); n2 = p.text().count("夜の自動更新を始めます"); p.boot(); time.sleep(6)
    ok(nj["bad"] == [3] and p.text().count("夜の自動更新を始めます") == n2 and p.p.poll() is None, "失敗した版を、夜にもう一度入れない")
    print("空きメモリ(heap 460k中):", ad["sys"]["mem_free"])


def _quiet(f):
    try: f()
    except Exception: pass


def _until(f, n=100):
    for _ in range(n):
        if f(): return
        time.sleep(.1)
    raise SystemExit("NG 待っても変わりません")


if __name__ == "__main__":
    main()
