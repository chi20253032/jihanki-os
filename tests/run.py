#!/usr/bin/env python3
"""本物のMicroPython（PC版）で、部品だけニセモノにしてOS全体を試す"""
import concurrent.futures as cf, http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release
KEY = "k" * 64
PORT = int(os.environ.get("PORT", 8310))
HEAP = "460k"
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
    def on(s): s.w(1)
    def off(s): s.w(0)
    def w(s,v):
        try: os.stat("LEDLOG")
        except OSError: return
        if s.n == "LED": print("LED", v)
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
import os
def size(): return 16
def begin(b): return 1
def allow(ip, y): print("ALLOW", ".".join(str(x) for x in ip), bool(y))
def stats(ms): return (0,0,0)
def clients(ms):
    try: os.stat('DATA')
    except OSError: return []
    return [(bytes([192,168,4,16]), 5<<20, 3)]
'''}


class Pico:
    def __init__(self, d):
        self.d = d
        self.log = open(d / "out.txt", "ab")
        self.p = None

    def start(self):
        self.p = subprocess.Popen([os.environ.get("MICROPYTHON", "micropython"), "-X", "heapsize=" + HEAP, "main.py"], cwd=self.d, stdout=self.log, stderr=self.log,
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
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), method=m, data=json.dumps(body or {}, ensure_ascii=False).encode() if m == "POST" else None)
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


PARTS = ("setup", "main", "deep", "update")      # 独立して試せるまとまり。何も付けなければ、これまでどおり全部を続けて試す
def main():
    want = sys.argv[1:] or list(PARTS)
    if set(want) - set(PARTS): raise SystemExit("NG まとまりの名前は %s です" % "、".join(PARTS))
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
            H.got.append(s.path)
            if s.path.endswith("/version.json"): time.sleep(H.slow)
            if H.fail: H.fail -= 1; s.connection.close(); return
            super().do_GET()
    H.fail = 0; H.slow = 0; H.got = []; main.H = H
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    if "setup" in want: setup_scenario(d)
    if want == ["setup"]: print("\n全部OK（%d項目）" % n); return
    shutil.rmtree(d / "data"); (d / "data").mkdir()
    (d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": KEY, "setup_code": "123456", "port": PORT, "test": True, "guest_dns": PORT + 2,
        "health_wait": 2, "notice": 1, "backup_wait": 1, "power_step": 1, "friends_step": 2, "sensor_wait": 200, "servo_hold": 1, "update_url": "http://127.0.0.1:%d/" % srv.server_port}))
    p = Pico(d); p.boot()
    try:
        A, U = scenario(p, d) if "main" in want else people()
        cf0 = json.loads((d / "data/config.json").read_text())
        if "deep" in want:
            deep(p, d, A, U, cf0)          # 控えから戻すので、ログインし直す
            A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; U = call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_sid"]
        if "update" in want: update(p, d, rel, A, U, cf0)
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
        (d / "data/bk/x").mkdir(parents=True); (d / "data/bk/2026-01-01.json").write_text("{}"); (d / "data/bk/x/y").write_text("1")
        call("POST", "/api/rescue", {"do": "erase"}); p.p.wait(10); ok(sorted(x.name for x in (d / "data").iterdir()) in (["boot.json"], ["boot.json", "why"]), "控えのフォルダがあっても、全部初期化できる")
        (d / "data/config.json").write_text(json.dumps({"setup_port": PORT, "setup_dns": PORT + 1, "port": PORT, "health_wait": 1}))
        p.start(); time.sleep(3.5); ok(not call("GET", "/api/setup")["has_admin"], "初期化すると最初の設定に戻る"); call("POST", "/api/setup", B); _until(lambda: call("GET", "/api/setup")["status"]["state"] == "ok"); p.kill(); c = json.loads((d / "data/config.json").read_text())
        p.boot(); r = call("POST", "/api/login", {"name": "てんちょう", "pw": "secret9"}); ok(r["me"]["admin"], "設定した管理者でログイン")
        S = r["_sid"]; ok(call("POST", "/api/admin/update_source", {"repo": "a/b/c"}, S)["_s"] == 400, "おかしい更新元を断る")
        ok(call("POST", "/api/admin/update_source", {"repo": "me/jihanki-os"}, S)["key"] == c["update_key"], "更新元を保存して鍵を出す")
        call("POST", "/api/admin/wifi", {}, S); p.p.wait(10); p.start(); time.sleep(3.5); r = call("GET", "/api/setup"); ok(r["has_admin"], "Wi-Fiの設定だけやり直せる")
    finally:
        if p.p.poll() is None: p.kill()


def people():
    """「main」をとばすときの下ごしらえ。使う人を2人作り、1本売っておく"""
    A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]; U = call("POST", "/api/register", {"name": "こ", "pw": "secret2"})["_sid"]
    call("POST", "/api/admin/lane", {"i": 1, "stock": 9}, A)
    if not call("POST", "/api/buy", {"lane": 1, "price": 0, "p": "お～いお茶", "rid": "p0"}, U).get("ok"): raise SystemExit("NG 下ごしらえの販売")
    return A, U


def scenario(p, d):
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
    # アカウントの活用
    M = lambda **b: call("POST", "/api/my", b, U)
    r = M(face="🐱", color="#ff4d8d", fav="2", sound=False)["me"]; ok((r["face"], r["color"], r["fav"], r["sound"]) == ("🐱", "#ff4d8d", "2", False) and call("GET", "/api/state", sid=U)["me"]["face"] == "🐱", "アイコン、お気に入り、音をアカウントに覚える")
    ok(M(fav="999")["_s"] == 404 and M(color="red")["_s"] == 400 and M(face="x" * 9)["_s"] == 400, "おかしい設定を断る")
    ok(M(wait="3", on=True)["me"]["news"] == [], "売り切れの商品を待つ"); call("POST", "/api/admin/lane", {"i": 2, "stock": 1}, A); ok(call("GET", "/api/state", sid=U)["me"]["news"] == ["むぎ茶"], "入ったら知らせる"); M(wait="3", on=False); ok(call("GET", "/api/state", sid=U)["me"]["news"] == [], "知らせたら消える"); call("POST", "/api/admin/lane", {"i": 2, "stock": 0}, A)
    for i in range(3): call("POST", "/api/ask", {"text": "カルピス%d" % i}, U)
    ok(call("POST", "/api/ask", {"text": "x"}, U)["_s"] == 409, "返事待ちのリクエストは3つまで"); q = call("GET", "/api/admin", sid=A)["asks"]; call("POST", "/api/admin/ask", {"id": q[0]["id"], "st": "yes"}, A); ok([x["st"] for x in call("GET", "/api/my", sid=U)["asks"]] == ["yes", "", ""], "リクエストに返事をする")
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
    r = call("GET", "/api/my", sid=sid); ok(r["month"] == 1 and r["top"] == [[1, "ONICHA コーン茶"]], "今月の本数と、よくもらう商品")
    call("POST", "/api/admin/user", {"id": uid, "action": "limit", "n": 1}, A); call("POST", "/api/admin/lane", {"i": 2, "stock": 3}, A); W = {"lane": 2, "price": 0, "p": "むぎ茶"}
    if win == "r2": call("POST", "/api/buy", {**W, "rid": "w0"}, U)
    ok(call("GET", "/api/state", sid=U)["me"]["left"] == 0 and "また明日" in call("POST", "/api/buy", {**W, "rid": "w1"}, U)["error"] and call("POST", "/api/buy", {**W, "rid": "w2"}, A).get("ok"), "家族も1人ずつ、1日の本数を決められる"); call("POST", "/api/admin/user", {"id": uid, "action": "limit", "n": None}, A); ok("left" not in call("GET", "/api/state", sid=U)["me"], "制限なしに戻せる")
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
    class NR(urllib.request.HTTPRedirectHandler):
        def redirect_request(s, *a): return None
    def get(path, ip, host="x.com"):
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), NR()).open(urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), headers={"X-Test-Ip": ip, "Host": host})) as f: return f.status, f.read(), ""
        except urllib.error.HTTPError as e: return e.code, b"", e.headers.get("Location", "")
    ok(get("/hotspot-detect.html", "192.168.4.30")[2].endswith("/login") and len(get("/login", "192.168.4.30", "192.168.4.1")[1]) > 5000, "はじめての人には、ログイン専用画面を出す")
    ok(get("/generate_204", G)[0] == 204 and b"Success" in get("/hotspot-detect.html", G)[1] and b"Microsoft" in get("/connecttest.txt", G)[1], "済んだ人のスマホには、ログイン完了と伝える")
    ok(get("/other", G)[2] == "http://jihanki.lan/" and get("/", G, "jihanki.lan")[0] == 200 and get("/", "192.168.4.30", "jihanki.lan")[0] == 200 and call("GET", "/api/state", ip=G)["known"] == "こ2" and call("GET", "/api/state", ip="192.168.4.30")["known"] is None, "同じスマホなら、別のブラウザでも続きから")
    try: urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:%d/login" % PORT); ok(False, "x")
    except urllib.error.HTTPError as e: ok(e.code == 404, "家のWi-Fiではログイン専用画面を出さない")
    # つないでいる人の管理
    gid = g["me"]["id"]; U1 = lambda act, **x: call("POST", "/api/admin/user", {"id": gid, "action": act, **x}, A); row = lambda: [x for x in call("GET", "/api/admin", sid=A)["users"] if x["id"] == gid][0]
    ok(all(call("POST", "/api/admin/user", {"id": gid, "action": x}, U)["_s"] == 403 for x in ("net", "block", "rename", "limit", "family")) and call("POST", "/api/admin/ask", {}, U)["_s"] == 403, "一般の人は、ほかの人を管理できない")
    k = len(p.text()); call("POST", "/api/guest", {"name": "ほか"}, ip="192.168.4.31"); U1("net"); t2 = p.text()[k:]; ok("ALLOW 192.168.4.16 False" in t2 and "ALLOW 192.168.4.31 False" not in t2 and call("GET", "/api/state", sid=T, ip=G)["me"]["left"] == 2, "1人だけネットを止め、自販機は使える")
    k = len(p.text()); call("POST", "/api/guest", {"name": "こ2"}, T, ip=G); ok("ALLOW 192.168.4.16 True" not in p.text()[k:] and get("/generate_204", G)[0] == 204, "入り直しても、止めたまま"); U1("net"); ok("ALLOW 192.168.4.16 True" in p.text()[k:], "ネットを戻せる")
    U1("block"); ok(call("GET", "/api/state", sid=T, ip=G)["_s"] == 403 and call("POST", "/api/guest", {"name": "べつ"}, ip=G)["_s"] == 403 and call("GET", "/api/state", ip="192.168.4.31")["_s"] == 200, "ブロックした人だけ、自販機も使えない"); U1("block")
    ok(call("POST", "/api/admin/user", {"id": aid, "action": "block"}, A)["_s"] == 400, "管理者はブロックできない")
    U1("rename", name="さくら"); ok(row()["name"] == "さくら" and U1("rename", name="おや")["_s"] == 409, "名前を直す"); U1("rename", name="こ2")
    k = len(p.text()); call("POST", "/api/admin/guest", {"pause": True}, A); t2 = p.text()[k:]; ok("ALLOW 192.168.4.16 False" in t2 and "ALLOW 192.168.4.31 False" in t2, "全員のネットを一時停止"); k = len(p.text()); call("POST", "/api/admin/guest", {"pause": False}, A); ok("ALLOW 192.168.4.31 True" in p.text()[k:], "全員のネットを再開")
    (d / "DATA").touch(); _until(lambda: row()["kb"] >= 5000); time.sleep(3); ok(5000 < row()["kb"] < 5300 and call("GET", "/api/admin", sid=A)["x"]["friends"]["who"][gid] < 90, "1人ずつの通信量と、つながっているかが分かる"); (d / "DATA").unlink()
    call("POST", "/api/admin/guest", {"guest_net": False}, A); ok(call("GET", "/api/admin", sid=A)["settings"]["guest_net"], "ネットはいつもオン")
    call("POST", "/api/logout", {}, call("POST", "/api/guest", {"name": "ほか"}, ip="192.168.4.31")["_sid"], ip="192.168.4.31"); ok(call("GET", "/api/state", ip="192.168.4.31")["known"] is None and get("/generate_204", "192.168.4.31")[0] == 302, "ログアウトした人は、勝手に入り直さない")
    ok(call("GET", "/api/admin", sid=A, ip=G)["_s"] == 403, "友達Wi-Fiから管理画面は開けない")
    call("POST", "/api/admin/lane", {"i": 1, "stock": 9, "on": True, "guest": False}, A); Q2 = {"lane": 1, "price": 0, "p": "お～いお茶"}
    ok("友達には" in call("POST", "/api/buy", {**Q2, "rid": "g0"}, T, ip=G)["error"], "友達に売らない列"); call("POST", "/api/admin/lane", {"i": 1, "guest": True}, A)
    for i in (1, 2): ok(call("POST", "/api/buy", {**Q2, "rid": "g%d" % i}, T, ip=G).get("ok"), "友達が%d本目を買う" % i)
    ok("また明日" in call("POST", "/api/buy", {**Q2, "rid": "g3"}, T, ip=G)["error"], "3本目は断る")
    r2 = call("POST", "/api/guest", {"name": "べつ"}, ip=G); ok(r2["me"]["id"] == g["me"]["id"] and r2["me"]["left"] == 0, "同じスマホで名乗り直しても増えない")
    r3 = call("POST", "/api/guest", {"name": "たろう"}, T, ip="192.168.4.20"); ok(r3["me"]["id"] == g["me"]["id"] and r3["me"]["left"] == 0, "番号が変わっても、同じ友達は増えない"); T = r3["_sid"]; call("POST", "/api/guest", {"name": "たろう"}, T, ip=G)
    call("POST", "/api/admin/user", {"id": g["me"]["id"], "action": "extra"}, A); ok(call("GET", "/api/state", sid=T, ip=G)["me"]["left"] == 1, "管理者が1本増やせる")
    fm = call("POST", "/api/guest", {"name": "なかよし"}, ip="192.168.4.40"); FS = fm["_sid"]; ok(call("POST", "/api/family", {"pw": "friend1"}, FS, ip="192.168.4.40")["_s"] == 403, "OKなしでは家族になれない")
    call("POST", "/api/admin/user", {"id": fm["me"]["id"], "action": "family"}, A); fr = call("POST", "/api/family", {"pw": "friend1"}, FS, ip="192.168.4.40"); ok(not fr["me"]["guest"] and not fr["me"]["admin"] and call("POST", "/api/login", {"name": "なかよし", "pw": "friend1"}, ip="192.168.4.41")["_s"] == 200 and get("/generate_204", "192.168.4.41")[0] == 204, "招待された友達が家族になり、友達Wi-Fiからもログインできる")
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
    call("POST", "/api/admin/backup_now", {}, A); r = call("GET", "/api/admin/backups", sid=A)["rows"]; ok(len(r) == 7 and r[0]["day"] == bk[0]["day"], "控えは新しい7日分だけ残す"); keep7 = [x["day"] for x in r]
    call("POST", "/api/admin/settings", {"name": "かえた3"}, A); ok(call("POST", "/api/admin/backup_use", {"day": bk[0]["day"]}, A)["_s"] == 200 and call("GET", "/api/state")["name"] == "かえた2", "選んだ日の控えに戻す")
    A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; U = call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_sid"]
    ok(any(r["day"].startswith("9999") for r in call("GET", "/api/admin/backups", sid=A)["rows"]), "戻す直前の状態も残る")
    call("POST", "/api/admin/backup_now", {}, A); ok([x["day"] for x in call("GET", "/api/admin/backups", sid=A)["rows"]][1:] == keep7, "戻したあとも、7日分がそのまま残る")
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
    day = lambda k: time.strftime("%Y-%m-%d", time.gmtime(T0 - k * 86400)); sd["lane_days"]["1"] = {"p": "2", "n": {day(3): 2, day(1): 4, day(0): 2}}; (d / "data/state.json").write_text(json.dumps(sd, ensure_ascii=False)); p.boot()
    x = call("GET", "/api/admin", sid=A); ok(x["x"]["stock"]["left"][1] == 2 and any("売り切れそう" in m for m in x["alerts"]), "売り切れる日を予想する")
    ok(call("POST", "/api/admin/theme", {}, A)["_s"] == 404 and call("POST", "/api/admin/settings", {"theme": "x"}, A)["_s"] == 400 and call("POST", "/api/admin/settings", {"theme": "xmas"}, A)["_s"] == 200 and call("GET", "/api/state")["theme"] == "xmas", "季節のテーマを選ぶ")
    # 組み立て案内とセンサー
    k = len(p.text()); r = call("POST", "/api/admin/servo_move", {"n": 1, "angle": 90}, A); ok(r["_s"] == 200 and call("POST", "/api/buy", {**Q, "rid": "mv"}, U)["_s"] == 409, "サーボを動かしている間は商品を出さない")
    k2 = [call("POST", "/api/admin/servo_move", {"n": 1, "angle": x}, A)["_s"] for x in (60, 70, 90)]; ok(k2 == [200, 200, 200], "続けて押しても、すぐ次の角度へ動く")
    ok(call("POST", "/api/admin/servo_move", {"n": 1, "angle": 10}, A)["_s"] == 400, "当たる角度には動かさない"); _until(lambda: call("GET", "/api/state")["busy"] == ""); m = re.findall(r"SERVO (\d+) (\d+)", p.text()[k:]); ok(("3", "1450000") in m and not any(a != "3" and b != "0" for a, b in m) and m[-1][1] == "0", "1個だけ動いて、力が抜ける")
    (d / "DROP").touch(); ok(call("GET", "/api/admin/sensor", sid=A)["r"] == "seen", "センサーの反応を見る"); (d / "DROP").unlink(); (d / "BLOCK").touch(); ok(call("GET", "/api/admin/sensor", sid=A)["r"] == "blocked", "ふさがったままのセンサーに気づく")
    call("POST", "/api/admin/settings", {"sensor": True}, A); r = call("POST", "/api/buy", {**Q, "rid": "bl"}, U); ok(r["_s"] == 409 and "残って" in r["error"], "取り出し口がふさがっていたら出さない"); (d / "BLOCK").unlink(); call("POST", "/api/admin/settings", {"sensor": False}, A)
    # 本体づくりと報告
    mk = lambda k, on: call("POST", "/api/admin/make", {"k": k, "on": on}, A)["_s"]; ok([mk("s1", True), mk("s1", True), mk("s2", True), mk("s1", False), mk("", True), mk("x" * 13, True)] == [200] * 4 + [400] * 2 and call("GET", "/api/admin", sid=A)["x"]["make"] == ["s2"] and call("POST", "/api/admin/make", {"k": "a", "on": True}, U)["_s"] == 403, "本体づくりの進み具合を覚える")
    cf9 = json.loads((d / "data/config.json").read_text()); t = call("GET", "/api/admin/report", sid=A)["text"]; ok("サーボ1: 真ん中90" in t and "慣らし" in t and "電波" in t and not any(w and w in t for w in (cf9.get("wifi_ssid"), cf9.get("wifi_pass"), cf9.get("update_key"), "おや", "こ2")) and call("GET", "/api/admin/report", sid=U)["_s"] == 403, "報告に、調子は入り、名前とWi-Fiの情報は入らない")
    (d / "LEDLOG").touch(); k = len(p.text()); time.sleep(2); ok(p.text()[k:].count("LED") <= 1, "普段はランプが点いたまま")
    # 詰まり対策
    call("POST", "/api/admin/lane", {"i": 1, "stock": 9, "on": True}, A); ok(call("POST", "/api/stuck", {}, A)["_s"] == 409, "出していない人は揺らせない"); call("POST", "/api/buy", {**Q, "rid": "jm"}, U); ok(call("GET", "/api/state", sid=U)["stuck"] == {"i": 1, "n": 0} and call("GET", "/api/state", sid=A)["stuck"] is None, "出した人にだけ「出てこない」が出る")
    k = len(p.text()); s0 = call("GET", "/api/state")["lanes"][1]["stock"]; r = call("POST", "/api/stuck", {}, U); m = [int(b) for a, b in re.findall(r"SERVO (\d+) (\d+)", p.text()[k:]) if a == "2" and b != "0"]; ok(r["left"] == 2 and len(m) == 9 and max(abs(x - 1450000) for x in m) < 110000 and call("GET", "/api/state")["lanes"][1]["stock"] == s0, "止め具が開かない小さい角度だけで揺らし、在庫は減らない")
    call("POST", "/api/stuck", {}, U); call("POST", "/api/stuck", {}, U); ok(call("POST", "/api/stuck", {}, U)["_s"] == 409 and any("3回揺らしても" in x["m"] for x in call("GET", "/api/admin", sid=A)["notices"]) and call("GET", "/api/admin", sid=A)["x"]["unjam"]["1"]["n"] == 1, "3回で止め、管理者に知らせ、詰まりは1回と数える")
    p.kill(); sd = json.loads((d / "data/state.json").read_text()); sd["jams"]["1"] = {"n": 3, "t": 1, "s": 9}; (d / "data/state.json").write_text(json.dumps(sd, ensure_ascii=False)); p.boot(); ok(any("よく詰まります" in x for x in call("GET", "/api/admin", sid=A)["alerts"]), "詰まりやすい列を知らせる")
    ok(call("POST", "/api/admin/run_in", {"i": 1, "ok": 11, "n": 10}, A)["_s"] == 400 and call("POST", "/api/admin/run_in", {"i": 1, "ok": 9, "n": 10}, A)["_s"] == 200 and not any("よく詰まります" in x for x in call("GET", "/api/admin", sid=A)["alerts"]), "慣らしテストを記録すると、数え直す")
    ok(call("POST", "/api/admin/settings", {"shake": 40}, A)["_s"] == 400 and call("POST", "/api/admin/shake", {"i": 1}, U)["_s"] == 403, "開いてしまう角度では揺らせない")
    # 省電力
    cf0 = json.loads((d / "data/config.json").read_text()); (d / "data/config.json").write_text(json.dumps({**cf0, "power_up": 0, "power_test": 3})); p.kill(); p.boot(); (d / "data/config.json").write_text(json.dumps(cf0)); n0 = len(p.text())
    _until(lambda: call("GET", "/api/state")["nap"]); ok("FREQ 75000000" in p.text()[n0:] and "PM 2" in p.text()[n0:], "使われないと、おやすみに入る（画面が開いたままでも）"); k = len(p.text()); time.sleep(9); q = re.findall(r"LED (\d)", p.text()[k:]); ok(2 <= q.count("1") <= 3 and q.count("0") >= 2, "おやすみ中は、4秒に1回だけひかる"); n1 = len(p.text()); call("GET", "/api/admin", sid=A); time.sleep(1.2); ok(re.findall(r"LED (\d)", p.text()[n1:])[-1:] == ["1"], "起きたら、すぐ点く"); (d / "LEDLOG").unlink(); _until(lambda: call("GET", "/api/state")["nap"])
    n1 = len(p.text()); r = call("POST", "/api/buy", {**Q, "rid": "nap"}, U); tx = p.text()[n1:]; ok(r.get("ok") and 0 <= tx.index("FREQ 150000000") < tx.index("SERVO 2 1048888" if False else "SERVO 2 18") and not call("GET", "/api/state")["nap"], "注文が来たら、普段の速さに戻してから動かす")
    # セーフモード
    p.kill(); p.boot()
    for _ in range(3): (d / "FAULT").touch(); p.kill(); p.boot()
    x = call("GET", "/api/admin", sid=A); ok(x["safe"] and not any(r["on"] for r in x["apps"]) and any("セーフモード" in m for m in x["alerts"]) and call("POST", "/api/buy", {**Q, "rid": "sf"}, U).get("ok"), "3回続けて止まったら、出すだけで起動する")
    p.kill(); p.boot(); ok(not call("GET", "/api/admin", sid=A)["safe"], "普通に再起動すれば元に戻る")
    ok(all("○" not in r["about"] for r in x["apps"]), "アプリの説明がある")
    return A, U


def update(p, d, rel, A, U, cf0):
    """更新、自動修復、前の版へ戻る"""
    Q = {"lane": 1, "price": 0, "p": "お～いお茶"}
    time.sleep(3)
    release.release(rel, 0, KEY); ok("古い版" in call("POST", "/api/admin/update_check", {}, A)["error"], "古い版への更新を断る")
    release.release(rel, 2, KEY); m = json.loads((rel / "manifest.json").read_text())
    (rel / "manifest.json").write_text(json.dumps({**m, "version": "9.9.9"})); ok("署名" in call("POST", "/api/admin/update_check", {}, A)["error"], "にせの更新を断る")
    (rel / "manifest.json").write_text(json.dumps(m)); main.H.fail = 2; ok(call("POST", "/api/admin/update_check", {}, A).get("found", {}).get("build") == 2, "通信に2回失敗しても更新を見つける")
    f = rel / "2/version.json"; good = f.read_bytes(); f.write_bytes(good[:-1] + b"#"); call("POST", "/api/admin/update_apply", {}, A); _until(lambda: "失敗" in call("GET", "/api/admin", sid=A)["update"]["state"])
    ok(json.loads((d / "data/boot.json").read_text())["trial"] is None and call("GET", "/api/admin", sid=A)["version"]["build"] == 1, "壊れたファイルは入れない"); f.write_bytes(good); main.H.got.clear()
    before = json.loads((d / "data/state.json").read_text())["users"]
    main.H.slow = 5; call("POST", "/api/admin/lane", {"i": 1, "stock": 9, "on": True}, A); call("POST", "/api/admin/update_apply", {}, A); time.sleep(3); st = call("GET", "/api/state"); r = call("POST", "/api/buy", {**Q, "rid": "up1"}, U)
    ok(st["upd"] and st["busy"] == "" and r.get("ok") and call("POST", "/api/admin/update_apply", {}, A)["_s"] == 409, "更新を受け取っている間も、商品を出せる。二重に更新は始まらない"); p.p.wait(60); main.H.slow = 0; before = json.loads((d / "data/state.json").read_text())["users"]; p.boot(); time.sleep(4)
    b = json.loads((d / "data/boot.json").read_text()); ok(call("GET", "/api/admin", sid=A)["version"]["build"] == 2 and b["active"] == "b" and not b["trial"], "更新して新しい版で動く")
    ok(json.loads((d / "data/state.json").read_text())["users"] == before, "更新してもアカウントが残る")
    ok({x for x in main.H.got if x.startswith("/2/")} == {"/2/version.json", "/2/relay_engine.mpy"}, "変わったファイルだけを受け取る")
    # 自動修復
    good = (d / "slot_b/guard.py").read_bytes(); (d / "slot_b/guard.py").write_bytes(b"broken"); r = call("POST", "/api/admin/repair", {}, A); ok(r["fixed"] == ["guard.py"] and (d / "slot_b/guard.py").read_bytes() == good, "壊れたファイルを、もう一方の版から直す")
    (d / "slot_b/version.json").write_text('{"version": "x", "build": 2}'); r = call("POST", "/api/admin/repair", {}, A); ok(r["fixed"] == ["version.json"] and not r["bad"] and r["ok"] > 25, "もう一方に無ければ、取り直して直す")
    fj = (d / "slot_b/files.json").read_text(); (d / "slot_b/files.json").write_text(fj.replace('"size": ', '"size": 1', 1)); call("POST", "/api/admin/repair", {}, A); ok((d / "slot_b/files.json").read_text() == fj, "一覧が書きかえられていたら、正しい一覧を取り直す")
    # 前の版へ
    ok(call("GET", "/api/admin", sid=A)["older"]["build"] == 1 and call("POST", "/api/admin/rollback", {}, U)["_s"] == 403, "前の版が分かり、一般の人は戻せない")
    call("POST", "/api/admin/rollback", {}, A); p.p.wait(20); p.boot(); time.sleep(4); b = json.loads((d / "data/boot.json").read_text()); ok(call("GET", "/api/admin", sid=A)["version"]["build"] == 1 and b["active"] == "a" and 2 in json.loads((d / "data/night.json").read_text())["bad"], "前の版に戻し、夜に勝手に上げない")
    call("POST", "/api/admin/rollback", {}, A); p.p.wait(20); p.boot(); time.sleep(4); ok(call("GET", "/api/admin", sid=A)["version"]["build"] == 2, "もう一度押すと、新しい版に戻れる")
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


def deep(p, d, A, U, cf0):
    """5.0: 本体の記憶、記録、予定、AI、許可、時計"""
    import socket, struct
    J = lambda n: json.loads((d / "data" / n).read_text())
    x = call("GET", "/api/admin", sid=A); ok(not x["core"] and all("can" in r for r in x["apps"]) and [r["can"] for r in x["apps"] if r["id"] == "stock"] == [[]], "アプリごとの許可が分かる")
    p.kill(); good = (d / "slot_a/app_stock.py").read_text(); (d / "slot_a/app_stock.py").write_text(good.replace("        self.a = a\n", "        self.a = a\n        a.hw.off(0)\n", 1)); p.boot(); x = call("GET", "/api/admin", sid=A)
    ok([r["id"] for r in x["apps"] if r["error"]] == ["stock"] and "許可のない「サーボ」" in p.text(), "許可のないアプリはサーボにさわれない"); p.kill(); (d / "slot_a/app_stock.py").write_text(good)
    (d / "slot_a/app_stock.py").write_text(good.replace("        self.a = a\n", "        self.a = a\n        a.opt('wifi_pass')\n", 1)); p.boot(); ok([r["id"] for r in call("GET", "/api/admin", sid=A)["apps"] if r["error"]] == ["stock"], "許可のないアプリはパスワードを読めない"); p.kill(); (d / "slot_a/app_stock.py").write_text(good)
    # 本体の記憶と提案
    s = J("state.json"); s["lanes"][1].update(stock=30, on=True, angle=128); s["jams"] = {}; s["settings"].update(sensor=False); s["pending"] = None; (d / "data/state.json").write_text(json.dumps(s, ensure_ascii=False)); (d / "data/life.json").unlink(missing_ok=True); (d / "data/stats.json").unlink(missing_ok=True); (d / "data/config.json").write_text(json.dumps({**cf0, "plan_step": 1})); p.boot()
    B = lambda k: call("POST", "/api/buy", {"lane": 1, "price": 0, "p": "お～いお茶", "rid": k}, U)
    for i in range(6):
        if not B("L%d" % i).get("ok"): raise SystemExit("NG 販売 %d" % i)
        if i % 2 == 0: call("POST", "/api/stuck", {}, U)
    x = call("GET", "/api/admin", sid=A)["x"]["life"]; L = x["lane"]["1"]; ok(L["n"] == 6 and L["j"] == 3 and L["h"] == "jojojo" and x["servo"][0] >= 6 + 24, "出した数、詰まり、サーボの回数を覚える")
    ok(x["tip"] == [{"i": 1, "now": 128, "to": 131, "n": 6, "j": 3}], "詰まる列に、少し大きく開く提案を出す")
    k = p.text().count("SERVO 2 1882777"); r = call("POST", "/api/admin/test", {"i": 1, "angle": 131}, A); ok(r["_s"] == 200 and p.text().count("SERVO 2 1882777") > k and call("GET", "/api/admin", sid=A)["lanes"][1]["angle"] == 128, "提案した角度を、保存せずに試せる")
    ok(call("POST", "/api/admin/test", {"i": 1, "angle": 10}, A)["_s"] == 400, "危ない角度は試せない")
    r = call("GET", "/api/admin/ai", sid=A); ok(any(q["i"] == 1 for q in r["signs"]) and any("2列目" in c["t"] for c in r["causes"]), "AIが、詰まりやすい列と原因の候補を出す")
    time.sleep(6); ok(J("life.json")["lane"]["1"]["n"] == 6 and sum(J("stats.json")["days"][max(J("stats.json")["days"])].values()) >= 6, "記録がファイルに残る")
    p.kill(); lf = J("life.json"); lf["servo"][0] = 3100; (d / "data/life.json").write_text(json.dumps(lf)); st = J("stats.json"); T0 = time.time() + 9 * 3600; day = lambda k: time.strftime("%Y-%m-%d", time.gmtime(T0 - k * 86400)); st["days"] = {day(k): {"2": 4} for k in range(1, 15)}; (d / "data/stats.json").write_text(json.dumps(st)); s = J("state.json"); s["lanes"][1]["stock"] = 8; (d / "data/state.json").write_text(json.dumps(s, ensure_ascii=False)); p.boot()
    x = call("GET", "/api/admin", sid=A); ok(any("点検" in m for m in x["alerts"]), "サーボの点検の時期を知らせる"); call("POST", "/api/admin/life_done", {"n": 0}, A); ok(not any("点検" in m for m in call("GET", "/api/admin", sid=A)["alerts"]), "点検が済んだら数え直す")
    r = [q for q in call("GET", "/api/admin/ai", sid=A)["stock"] if q["p"] == "2"][0]; ok(1 <= r["in"] <= 2 and abs(r["rate"] - 4) < .1 and r["sure"], "1日4本のペースで、8本が1〜2日後になくなると予測する")
    r = call("GET", "/api/ai", sid=U); ok(r["pick"] and r["pick"][0]["why"] and call("GET", "/api/ai")["_s"] == 401, "おすすめを理由つきで出す")
    ok(call("POST", "/api/admin/ai_learn", {"text": "いつもの", "k": "pick"}, A)["ex"] == [["いつもの", "pick"]] and call("POST", "/api/admin/ai_learn", {"text": "x", "k": "pick"}, U)["_s"] == 403 and call("GET", "/api/ai", sid=U)["ex"] == [["いつもの", "pick"]], "言い方を覚えさせられる"); ok(call("POST", "/api/admin/ai_learn", {"text": "いつもの", "k": None}, A)["ex"] == [], "忘れさせられる")
    # 5.2
    LK = {"n": "夏", "a": "#112233", "b": "#445566", "bg": "sea", "btn": "round", "snd": "game", "fx": "spin"}; r = call("POST", "/api/admin/look", LK, A); call("POST", "/api/admin/look_use", {"id": r["id"]}, A); ok(call("GET", "/api/state")["look"]["bg"] == "sea" and all(call("POST", "/api/admin/look", {**LK, **x}, A)["_s"] == 400 for x in ({"bg": "x"}, {"a": "red"}, {"n": ""}, {"fx": None})) and call("POST", "/api/admin/look", LK, U)["_s"] == 403 and call("POST", "/api/admin/look_use", {"id": "zz"}, A)["_s"] == 404, "見た目を作って使う。おかしい値と一般の人は断る")
    pid = r["id"]; ok(call("POST", "/api/admin/plan", {"at": "03:00", "do": "look", "v": "zz"}, A)["_s"] == 400, "無い見た目の予定は断る"); i9 = call("POST", "/api/admin/plan", {"at": "03:00", "do": "look", "v": pid}, A)["id"]; call("POST", "/api/admin/plan_del", {"id": i9}, A)
    v0 = call("GET", "/api/state")["lanes"][1]["p"].get("art"); call("POST", "/api/admin/art", {"id": "2", "art": "21AABBCC.10DDEE"}, A); ok(v0 is None and call("GET", "/api/state")["lanes"][1]["p"]["art"] == 1 and call("GET", "/api/art?id=2")["art"] == "21AABBCC.10DDEE", "ラベルに絵を描く"); ok(all(call("POST", "/api/admin/art", {"id": x, "art": y}, A)["_s"] in (400, 404) for x, y in (("2", "x" * 3601), ("2", "<b>"), ("../state", "A"), ("99", "A"))) and call("GET", "/api/art?id=../state")["_s"] == 404, "おかしい絵と場所のごまかしを断る")
    q = call("GET", "/api/admin", sid=A)["products"]["2"]; call("POST", "/api/admin/product", {**{k: q[k] for k in ("name", "price", "size", "temp", "liquid", "label", "cap")}, "id": "2"}, A); ok(call("GET", "/api/admin", sid=A)["products"]["2"]["art"] == 1 and call("GET", "/api/admin/backup", sid=A)["art"] == {"2": "21AABBCC.10DDEE"}, "商品を直しても絵は残り、控えにも入る")
    call("POST", "/api/board", {"text": " むぎ茶  入れたよ "}, U); ok(call("GET", "/api/state", sid=A)["msg"]["x"] == "むぎ茶 入れたよ" and call("GET", "/api/state")["msg"] is None and call("POST", "/api/board", {"text": "x" * 61}, U)["_s"] == 400, "伝言板にはる。ログインしていない人には見せない"); [call("POST", "/api/board", {"text": "a%d" % i}, U) for i in range(4)]; ok(call("POST", "/api/board", {"text": "b"}, U)["_s"] == 409, "伝言は1時間に5つまで")
    bb = call("GET", "/api/people", sid=U)["board"]; call("POST", "/api/board", {"text": "管理者"}, A); a1 = call("GET", "/api/people", sid=A)["board"][0]["id"]; ok(call("POST", "/api/board_del", {"id": a1}, U)["_s"] == 403 and call("POST", "/api/board_del", {"id": bb[0]["id"]}, U)["_s"] == 200 and call("POST", "/api/board_del", {"id": bb[1]["id"]}, A)["_s"] == 200, "自分の伝言だけ消せる。管理者は全部消せる")
    for x in call("GET", "/api/admin", sid=A)["asks"]: call("POST", "/api/admin/ask", {"id": x["id"], "st": "del"}, A)
    call("POST", "/api/ask", {"text": "カルピス"}, U); call("POST", "/api/ask", {"text": "コーラ"}, A); k = {x["x"]: x for x in call("GET", "/api/people", sid=A)["asks"]}; r = call("POST", "/api/like", {"id": k["カルピス"]["id"]}, A); r2 = call("GET", "/api/people", sid=U)["asks"]; ok(r["n"] == 2 and r2[0]["x"] == "カルピス" and call("POST", "/api/like", {"id": k["コーラ"]["id"]}, A)["_s"] == 400 and call("POST", "/api/like", {"id": k["カルピス"]["id"]}, A)["n"] == 1, "リクエストに「ほしい」を押すと多い順に並び、もう一度で取り消せる")
    ok(call("POST", "/api/birthday", {"d": time.strftime("%m-%d", time.gmtime(time.time() + 9 * 3600))}, U)["_s"] == 200 and call("GET", "/api/state", sid=U)["me"]["bday"] and not call("GET", "/api/state", sid=A)["me"]["bday"] and "bd" not in json.dumps(call("GET", "/api/admin", sid=A)["users"]) and all(call("POST", "/api/birthday", {"d": x}, U)["_s"] == 400 for x in ("13-01", "02-30", "1-1", "2010-01-01")), "誕生日の人だけお祝いになり、ほかの人には見えない"); call("POST", "/api/birthday", {"d": None}, U); ok(not call("GET", "/api/state", sid=U)["me"]["bday"], "誕生日を消せる")
    EV = {"n": "会", "m": "おめでとう", "day": "2027-01-16", "at": "18:00", "count": True, "fw": True, "every": False}; e1 = call("POST", "/api/admin/event", EV, A)["id"]; ok(call("GET", "/api/state")["events"][0]["m"] == "おめでとう" and all(call("POST", "/api/admin/event", {**EV, **x}, A)["_s"] == 400 for x in ({"day": "2027-1-1"}, {"at": "25:00"}, {"n": ""}, {"m": "x" * 25})) and call("POST", "/api/admin/event", EV, U)["_s"] == 403, "イベントを作る"); call("POST", "/api/admin/event_del", {"id": e1}, A); ok(call("GET", "/api/state")["events"] == [], "イベントを消す")
    ok(call("POST", "/api/admin/fell", {"i": 1}, A)["_s"] == 409, "出す前に「今落ちた」は押せない"); call("POST", "/api/admin/lane", {"i": 1, "on": True}, A); th = threading.Thread(target=lambda: call("POST", "/api/admin/test", {"i": 1}, A)); th.start(); time.sleep(.9); r = call("POST", "/api/admin/fell", {"i": 1}, A); th.join(); ok(500 < r["ms"] < 1100 and call("GET", "/api/state")["lanes"][1]["fall"] == r["ms"], "落ちる瞬間を列に覚える（%dms）" % r["ms"])
    with OPEN.open("http://127.0.0.1:%d/" % PORT) as f: et = f.headers["ETag"]
    try: OPEN.open(urllib.request.Request("http://127.0.0.1:%d/" % PORT, headers={"If-None-Match": et})); ok(False, "304")
    except urllib.error.HTTPError as e: ok(e.code == 304 and call("GET", "/api/state")["token"] in et, "変わっていない画面は送り直さない")
    call("POST", "/api/admin/look_del", {"id": pid}, A); ok(call("GET", "/api/state")["look"] is None, "使っている見た目を消すと、いつもの見た目に戻る")
    r = call("POST", "/api/ready", {"lane": 1}, U); n5 = J("state.json")["lanes"][1]["stock"]; ok(r["_s"] == 200 and J("state.json")["lanes"][1]["stock"] == n5 and call("POST", "/api/ready", {"lane": 1})["_s"] == 401 and "売り切れ" in call("POST", "/api/ready", {"lane": 5}, U)["error"], "下準備は、出せるか確かめるだけで何も変えない")
    k = call("POST", "/api/handoff", {}, U)["k"]; r = call("POST", "/api/handoff_use", {"k": k}); ok(r["me"]["name"] == "こ" and call("GET", "/api/state", sid=r["_sid"])["me"]["name"] == "こ" and call("POST", "/api/handoff_use", {"k": k})["_s"] == 403, "引き継ぎ券は1回だけ使える")
    k = call("POST", "/api/handoff", {}, U)["k"]; ok(call("POST", "/api/handoff_use", {"k": k}, ip="10.0.0.9")["_s"] == 403 and call("POST", "/api/handoff_use", {"k": "x"})["_s"] == 403 and call("POST", "/api/handoff", {})["_s"] == 401, "ほかの端末では使えない")
    with OPEN.open("http://127.0.0.1:%d/api/hello" % PORT) as f: ok(f.headers["Access-Control-Allow-Origin"] == "*" and list(json.load(f)) == ["boot"], "同じ自販機か確かめる窓口は、起動の番号だけを答える")
    with OPEN.open("http://127.0.0.1:%d/api/state" % PORT) as f: ok(f.headers["Access-Control-Allow-Origin"] is None, "ほかの情報は、別のサイトから読めない")
    y = call("GET", "/api/year"); ok(y["rows"][-1]["n"] >= 6 and y["rows"][-1]["top"][0][1], "今年のまとめ"); ok(len(call("GET", "/api/admin/stats", sid=A)["days"]) >= 14, "グラフの記録")
    # 予定
    at = lambda s: time.strftime("%H:%M", time.gmtime(time.time() + 9 * 3600 + s)); G = lambda **b: call("POST", "/api/admin/plan", b, A)
    ok(all(q["_s"] == 400 for q in (G(at="25:00", do="off", v=1), G(at="1:00", do="off", v=1), G(at="10:00", do="x"), G(at="10:00", do="off", v=9), G(at="10:00", do="off", v=True), G(at="10:00", do="say", v=""), G(at="10:00", do="theme", v="x"), G(at="10:00", do="off", v=1, week=[9]), G(at="10:00", do="off", v=1, day="2026-13-01"))), "おかしい予定を断る")
    if int(time.time()) % 60 > 50: time.sleep(12)
    i1 = G(at=at(60), do="off", v=1)["id"]; i2 = G(at=at(60), do="say", v="おそうじの日", day=time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600 + 60)))["id"]; i3 = G(at=at(60), do="theme", v="yearend", week=[(int((time.time() + 9 * 3600 + 60) // 86400) + 3 + 1) % 7])["id"]
    _until(lambda: not call("GET", "/api/state")["lanes"][1]["on"], 700); time.sleep(1); x = call("GET", "/api/admin", sid=A); ok(any(q["m"] == "おそうじの日" for q in x["notices"]), "予定の時刻に、列を止めてお知らせを出す")
    pl = {q["id"]: q for q in x["x"]["plan"]}; ok(pl[i1]["on"] and not pl[i2]["on"] and x["settings"]["theme"] != "yearend", "毎週の予定は残り、1回だけの予定は終わる。ちがう曜日は動かない")
    for i in (i1, i2, i3): call("POST", "/api/admin/plan_del", {"id": i}, A)
    ok(call("GET", "/api/admin", sid=A)["x"]["plan"] == [], "予定を消す")
    # 時計と年越し
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); srv.bind(("127.0.0.1", 0)); off = 0.35
    def ntp():
        while True:
            q, a = srv.recvfrom(100); t = time.time() + 2208988800 + off; srv.sendto(b"\x1c\x02" + b"\0" * 38 + struct.pack("!II", int(t), int(t % 1 * 2**32)), a)
    threading.Thread(target=ntp, daemon=True).start(); ny = lambda left: int(__import__("calendar").timegm((2027, 1, 1, 0, 0, 0)) - 9 * 3600 - left - time.time())
    p.kill(); (d / "data/config.json").write_text(json.dumps({**cf0, "ntp_host": "127.0.0.1", "ntp_port": srv.getsockname()[1], "power_up": 0, "power_test": 1})); p.boot(); _until(lambda: call("GET", "/api/time")["fine"]); t = [call("GET", "/api/time")["ms"] / 1000 - time.time() for _ in range(5)]; ok(all(abs(v - off) < .08 for v in t), "時計がミリ秒まで合う")
    # 起動に数秒かかるPCでも、5.2秒の測定に0時以降のお祝い点滅を含めない。
    (d / "LEDLOG").touch(); p.kill(); (d / "data/config.json").write_text(json.dumps({**cf0, "ntp_host": "127.0.0.1", "ntp_port": srv.getsockname()[1], "power_up": 0, "power_test": 1, "shift": ny(28)})); p.boot(); time.sleep(5); ok(not call("GET", "/api/state")["nap"], "年越しの前は、おやすみに入らない")
    _until(lambda: 0 < call("GET", "/api/time")["ms"] - 1798729200000 + 9500 < 1500, 240); k = len(p.text()); time.sleep(5.2); n5 = p.text()[k:].count("LED 1"); ok(4 <= n5 <= 7, "10秒前から、ランプが1秒ごとにひかる（5秒で%d回）" % n5)
    _until(lambda: call("GET", "/api/time")["ms"] > 1798729200500, 100); k = len(p.text()); time.sleep(2); ok(p.text()[k:].count("LED 1") >= 8, "0時からランプがお祝いの点滅をする"); (d / "LEDLOG").unlink()
    G(at="00:05", do="reboot"); p.kill(); (d / "data/config.json").write_text(json.dumps({**cf0, "plan_step": 1, "shift": ny(-297)})); p.boot(); time.sleep(6); ok("年越しか更新の確認中" in p.text() and p.p.poll() is None, "年越しの間は、予定の再起動をしない")
    # 停電に強い保存
    p.kill(); s = J("state.json"); s["plans"] = []; s["settings"]["name"] = "あたらしい"; (d / "data/state.json.tmp").write_text(json.dumps(s, ensure_ascii=False)); (d / "data/state.json").unlink(); (d / "data/config.json").write_text(json.dumps(cf0)); p.boot(); ok(call("GET", "/api/state")["name"] == "あたらしい", "入れ替えの途中で電源が切れても、いちばん新しい内容で戻る")
    [q.unlink() for q in (d / "data/bk").glob("2*.json")]
    call("POST", "/api/admin/settings", {"name": "ひかえの日"}, A); call("POST", "/api/admin/backup_now", {}, A); p.kill()
    for q in ("", ".tmp", ".bak", ".old"): (d / ("data/state.json" + q)).write_text('{"lanes": []}')
    p.boot(); ok(call("GET", "/api/state")["name"] == "ひかえの日" and call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_s"] == 200, "保存が全部壊れても、毎日の控えから戻る"); p.kill()
    # 土台4の芯（ニセモノ）
    (d / "mock/jcore.py").write_text(JCORE); s = J("state.json"); s["lanes"][1].update(stock=9, on=True, p="2"); s["settings"]["sensor"] = True; s["settings"]["name"] = "おうち自販機"; (d / "data/state.json").write_text(json.dumps(s, ensure_ascii=False)); (d / "BOX").write_text("1"); p.boot(); time.sleep(3)
    k = len(p.text()); r = call("POST", "/api/login", {"name": "こ", "pw": "secret2"}); r = call("POST", "/api/buy", {"lane": 1, "price": 0, "p": "お～いお茶", "rid": "c1"}, r["_sid"]); t = p.text()[k:]; ok(r["ok"] and "PUSH (0, 1851, 1450, 600, 600, 400, True, 2500)" in t and "BOX サーボ1を動かし始めた" in t and "SERVO" not in t, "土台4では、動きの全部を割り込みに任せる")
    AA = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; x = call("GET", "/api/admin", sid=AA); ok(x["core"] and x["x"]["life"]["lane"]["1"]["ms"] == 480, "落ちるまでの時間を覚える")
    ok("箱 1.5秒 サーボ1を動かし始めた" in call("GET", "/api/admin/report", sid=AA)["text"] and J("tasks.json"), "報告に、固まる前のできごとが入る"); p.kill(); (d / "mock/jcore.py").unlink(); (d / "BOX").unlink(); (d / "data/state.json").write_text(json.dumps({**J("state.json"), "sess": s["sess"], "settings": {**s["settings"], "sensor": False}}, ensure_ascii=False)); (d / "data/config.json").write_text(json.dumps(cf0)); p.boot()


JCORE = '''
import os
_n = 0
def init(p, s): print("CORE", p, s); return True
_t = 0
def ticks():
    global _t
    _t += 6; return _t
def tune(): pass
def set(n, us, ms): print("CSET", n, us, ms)
def push(*a):
    global _n
    print("PUSH", a); _n = 5; return True
def state():
    global _n
    _n -= 1
    return (_n > 0, True, 480)
def put(s): print("BOX", s)
def at(n): pass
def last():
    try: os.stat("BOX")
    except OSError: return None
    return (0, 3, [(1000, "起動"), (1500, "サーボ1を動かし始めた")])
'''


def _quiet(f):
    try: f()
    except Exception: pass


def _try(f):
    try: return f()
    except Exception: return None


def _until(f, n=100):
    for _ in range(n):
        if f(): return
        time.sleep(.1)
    raise SystemExit("NG 待っても変わりません")


if __name__ == "__main__":
    main()
