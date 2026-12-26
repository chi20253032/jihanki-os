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
        try: os.stat("DROP"); return 0
        except OSError: return 1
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
    def __init__(s,*a): pass
    def active(s,*a): return True
    def config(s,**k): pass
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
        "health_wait": 2, "notice": 1, "update_url": "http://127.0.0.1:%d/" % srv.server_port}))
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
    # 無料
    call("POST", "/api/admin/user", {"id": uid, "action": "points", "n": 5}, A); ok(call("GET", "/api/state")["lanes"][1]["p"]["price"] == 0, "はじめは全商品無料")
    fr = call("POST", "/api/buy", {"lane": 1, "price": 0, "p": "お～いお茶", "rid": "fr"}, U); ok(fr["ok"] and fr["balance"] == 5, "無料ならポイントが減らない")
    call("POST", "/api/admin/user", {"id": uid, "action": "points", "n": -5}, A); call("POST", "/api/admin/lane", {"i": 1, "stock": 3}, A)
    call("POST", "/api/admin/settings", {"free": False}, A); ok(call("GET", "/api/state")["lanes"][1]["p"]["price"] == 150, "無料をやめると元の値段に戻る")
    # 購入
    P = {"lane": 0, "price": 150, "p": "ONICHA コーン茶"}
    ok("足りません" in call("POST", "/api/buy", {**P, "rid": "r0"}, U)["error"], "残高不足")
    call("POST", "/api/admin/user", {"id": uid, "action": "points", "n": 1000}, A)
    ok(call("POST", "/api/buy", {**P, "price": 1, "rid": "r0"}, U)["_s"] == 409, "値段のごまかしを断る")
    aid = a["me"]["id"]; call("POST", "/api/admin/user", {"id": aid, "action": "points", "n": 1000}, A)
    with cf.ThreadPoolExecutor() as ex:
        r = list(ex.map(lambda x: call("POST", "/api/buy", {**P, "rid": x[0]}, x[1]), [("r1", U), ("r2", A)]))
    ok(sorted(x["_s"] for x in r) == [200, 409], "2台同時に買っても1本だけ")
    win, sid = (("r1", U) if r[0]["_s"] == 200 else ("r2", A))
    s = json.loads((d / "data/state.json").read_text())
    ok(s["lanes"][0]["stock"] == 0 and sum(x["balance"] for x in s["users"].values()) == 1850 and not s["pending"], "在庫と残高がぴったり")
    again = call("POST", "/api/buy", {**P, "rid": win}, sid); ok(again["ok"] and json.loads((d / "data/state.json").read_text())["lanes"][0]["stock"] == 0, "同じ注文を送り直しても二重に買わない")
    ok("売り切れ" in call("POST", "/api/buy", {**P, "rid": "r3"}, U)["error"], "売り切れ")
    sv = re.findall(r"SERVO (\d+) (\d+)", p.text()); ok(("2", "1048888") in sv and sv[-1][1] == "0", "正しいサーボが動いて止まる")
    v = [int(b) for a, b in sv if a == "2" and b != "0"]; v = v[max(i for i, x in enumerate(v) if x == 1048888):]; ok(len(v) > 28 and v == sorted(v) and v[-1] == 1450000 and max(b - a for a, b in zip(v, v[1:])) < 40000, "棒はゆっくり真ん中へ戻る")
    # 落下センサー
    call("POST", "/api/admin/settings", {"sensor": True}, A); Q = {"lane": 1, "price": 150, "p": "お～いお茶"}
    before = call("GET", "/api/state", sid=U)["me"]["balance"]; r = call("POST", "/api/buy", {**Q, "rid": "s1"}, U)
    st = call("GET", "/api/state", sid=U); ok(not r["ok"] and st["me"]["balance"] == before and not st["lanes"][1]["on"] and st["lanes"][1]["stock"] == 3, "出なかったら返金して列を止める")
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
    call("POST", "/api/admin/guest", {"guest_on": True, "guest_points": 900}, A); time.sleep(1.5)
    ad = call("GET", "/api/admin", sid=A); ok(ad["guest"]["up"] and len(ad["settings"]["guest_pass"]) == 12, "友達Wi-Fiを出す（パスワードは12文字）")
    ok(call("POST", "/api/guest", {"name": "たろう"})["_s"] == 403, "家のWi-Fiからは友達になれない")
    class N(urllib.request.HTTPRedirectHandler):
        def redirect_request(s, *a): return None
    try: urllib.request.build_opener(urllib.request.ProxyHandler({}), N()).open(urllib.request.Request("http://127.0.0.1:%d/generate_204" % PORT, headers={"X-Test-Ip": G})); ok(False, "x")
    except urllib.error.HTTPError as e: ok(e.code == 302, "ようこそ画面へ案内する")
    g = call("POST", "/api/guest", {"name": "こ"}, ip=G); T = g["_sid"]; ok(g["me"]["name"] == "こ2" and g["me"]["left"] == 2 and g["me"]["balance"] == 900, "名前だけで始められる")
    ok("ALLOW 192.168.4.16 True" in p.text(), "「はじめる」で中継を許可する")
    ok(call("GET", "/api/admin", sid=A, ip=G)["_s"] == 403, "友達Wi-Fiから管理画面は開けない")
    call("POST", "/api/admin/lane", {"i": 1, "stock": 9, "on": True, "guest": False}, A); Q2 = {"lane": 1, "price": 150, "p": "お～いお茶"}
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
    bal = call("GET", "/api/state", sid=U)["me"]["balance"]
    th = threading.Thread(target=lambda: _quiet(lambda: call("POST", "/api/buy", {**Q, "rid": "z"}, U))); th.start(); time.sleep(.4); p.kill(); th.join(); p.boot()
    ad = call("GET", "/api/admin", sid=A); ok(ad["pending"]["price"] == 150, "販売中の停電を覚えていて、ログインも続く")
    ok("確認待ち" in call("POST", "/api/buy", {**Q, "rid": "z2"}, U)["error"], "確認が済むまで売らない")
    call("POST", "/api/admin/pending", {"refund": True}, A); ok(call("GET", "/api/state", sid=U)["me"]["balance"] == bal, "停電ぶんを返金")
    p.kill(); (d / "data/state.json").write_text('{"bro'); p.boot(); ok(call("GET", "/api/state", sid=A)["me"]["admin"], "保存が壊れても控えから戻る")
    for _ in range(8): p.kill(); p.boot()
    ok(json.loads((d / "data/boot.json").read_text())["fails"] <= 3 and call("GET", "/api/admin", sid=A)["sys"]["slot"] == "a", "電源を何度入れ直しても、前の版に戻らない")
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
    call("POST", "/api/admin/update_apply", {}, A); p.p.wait(60)
    for _ in range(2): p.start(); ok(p.p.wait(20) == 42, "起動できない版は自分で再起動する")
    p.boot(); ad = call("GET", "/api/admin", sid=A); ok(ad["version"]["build"] == 2 and "戻しました" in ad["sys"]["note"], "前の版に自動で戻る")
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
