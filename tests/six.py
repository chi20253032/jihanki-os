#!/usr/bin/env python3
"""6.0のOS側（自動化、外へのお知らせ、写真、控え帳、アプリの立て直し、C言語の送信）を試す。
MICROPYTHON=送信の部品（firmware/base/modjsend.c）を入れたMicroPython とすると、C言語の送信も確かめる"""
import base64, concurrent.futures as cf, gzip, http.server, json, os, pathlib, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
import run
from run import OPEN, call, ok, release
run.PORT = PORT = 8420
MP = os.environ.get("MICROPYTHON", "micropython")
JSEND = subprocess.run([MP, "-c", "import jsend"], capture_output=True).returncode == 0
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
got = []; bad = [0]
class N(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = json.loads(s.rfile.read(int(s.headers["Content-Length"])))
        if bad[0]: bad[0] -= 1; s.send_response(503); s.end_headers(); return
        got.append((s.path, b)); s.send_response(200); s.send_header("Content-Length", "2"); s.end_headers(); s.wfile.write(b"{}")
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), N); threading.Thread(target=srv.serve_forever, daemon=True).start()
CF = {"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": 1, "test": True, "plan_step": 1, "push_wait": 0, "push_url": "http://127.0.0.1:%d/" % srv.server_port}
(d / "data/config.json").write_text(json.dumps(CF))
(d / "slot_a/app_stats.py").write_text((d / "slot_a/app_stats.py").read_text() + '''
_i = Main.info
def _boom(s):
    import os
    try: os.stat("BOOM")
    except OSError: return _i(s) if _i else {}
    raise ValueError("わざと")
Main.info = _boom
''' if "def info" in (d / "slot_a/app_stats.py").read_text() else (d / "slot_a/app_stats.py").read_text() + '''
def _boom(s):
    import os
    try: os.stat("BOOM")
    except OSError: return {}
    raise ValueError("わざと")
Main.info = _boom
''')
import atexit
p = run.Pico(d); atexit.register(lambda: p.p.poll() is None and p.kill()); p.boot()
A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]; U = call("POST", "/api/register", {"name": "たけし", "pw": "secret2"})["_sid"]
J = lambda f="state.json": json.loads((d / "data" / f).read_text())
st = lambda: call("GET", "/api/state", sid=A); adm = lambda: call("GET", "/api/admin", sid=A); board = lambda: [x["x"] for x in call("GET", "/api/people", sid=A)["board"]]
lane = lambda i, **k: call("POST", "/api/admin/lane", {"i": i, **k}, A)
k0 = [0]
def buy(i, sid=None):
    k0[0] += 1; q = st()["lanes"][i]; return call("POST", "/api/buy", {"lane": i, "price": 0, "p": q["p"]["name"], "rid": "r%d" % k0[0]}, sid or U)
rule = lambda sid=A, **k: call("POST", "/api/admin/rule", {"n": "a", "when": {"k": "low", "i": None, "n": 1}, "do": [{"k": "board", "v": "{商品}があと{残り}本。{人}さんが最後"}], **k}, sid)
drop = lambda i: call("POST", "/api/admin/rule_del", {"id": i}, A)
def until(f, s=15):
    for _ in range(s * 5):
        if f(): return True
        time.sleep(.2)
    return False
for i in range(4): lane(i, stock=5)
# --- 自動化
r = rule(); buy(0); ok(board() == [], "残り4本では動かない"); lane(0, stock=2); x = buy(0); print(x, board(), "\n".join(l for l in p.text().split("\n") if "SERVO" not in l)[-900:], r) if not board() else 0; ok(board() == ["ONICHA コーン茶があと1本。たけしさんが最後"] and call("GET", "/api/people", sid=U)["board"][0]["n"] == "自販機", "残り1本で、伝言板に自分で書く"); ok(not call("GET", "/api/people", sid=U)["board"][0]["own"], "自販機の伝言は、管理者だけが消せる")
q = call("POST", "/api/admin/rule_try", {"n": "x", "when": {"k": "empty", "i": 1}, "do": [{"k": "off", "v": "same"}, {"k": "say", "v": "{列}が空"}, {"k": "push", "v": "{人}と{商品}"}]}, A)
ok(q["steps"][0] == "2列を止めます" and "2列が空" in q["steps"][1] and "だれかと商品" in q["steps"][2] and "オフなので" in q["steps"][2] and st()["lanes"][1]["on"] and len(adm()["x"]["rules"]["rows"]) == 1, "試し運転は、文で教えるだけで何も変えない")
ok(all(rule(**x)["_s"] == 400 for x in ({"n": ""}, {"when": {"k": "zz"}}, {"when": {"k": "low", "i": 7, "n": 1}}, {"when": {"k": "low", "i": 0, "n": 0}}, {"when": {"k": "time", "at": "25:00"}}, {"do": []}, {"do": [{"k": "off", "v": 9}]}, {"do": [{"k": "off"}]}, {"do": [{"k": "theme", "v": "x"}]}, {"do": [{"k": "look", "v": "x"}]}, {"do": [{"k": "board", "v": "x" * 61}]}, {"do": [{"k": "say", "v": "a"}] * 4}, {"only": {"week": [8]}}, {"only": {"from": "1:0", "to": "02:00"}}, {"when": {"k": "friend"}, "do": [{"k": "off", "v": "same"}]})), "おかしい自動化は断る")
ok(rule(U)["_s"] == 403 and call("POST", "/api/admin/rule_del", {"id": r["id"]}, U)["_s"] == 403, "一般の人は自動化をさわれない"); drop(r["id"])
a = rule(when={"k": "sold", "i": 1}, do=[{"k": "off", "v": "same"}, {"k": "theme", "v": "spring"}])["id"]; b = rule(when={"k": "sold", "i": 2}, do=[{"k": "off", "v": 3}])["id"]; buy(1); s = st(); ok(not s["lanes"][1]["on"] and s["theme"] == "spring" and s["lanes"][3]["on"] and not J()["lanes"][1]["on"], "商品が出たら、その列を止めて飾りも変える。ほかの列の自動化は動かない"); drop(a); drop(b); lane(1, on=True)
h = time.strftime("%H:%M", time.gmtime(time.time() + 9 * 3600 - 7200)); h2 = time.strftime("%H:%M", time.gmtime(time.time() + 9 * 3600 - 3600)); h3 = time.strftime("%H:%M", time.gmtime(time.time() + 9 * 3600 + 3600)); w = (time.gmtime(time.time() + 9 * 3600).tm_wday + 1) % 7; n = len(board())
for o in ({"from": h, "to": h2}, {"week": [w]}): rule(when={"k": "sold", "i": 0}, only=o, do=[{"k": "board", "v": "だめ"}])
c = rule(when={"k": "sold", "i": 0}, only={"from": h2, "to": h3}, do=[{"k": "board", "v": "よい"}])["id"]; lane(0, stock=5); buy(0); ok(board()[0] == "よい" and len(board()) == n + 1, "曜日と時間でしぼれる"); [drop(x["id"]) for x in adm()["x"]["rules"]["rows"]]
at = time.strftime("%H:%M", time.gmtime(time.time() + 9 * 3600 + 62)); rule(when={"k": "time", "at": at}, do=[{"k": "off", "v": 0}, {"k": "say", "v": "時間です"}]); ok(until(lambda: not st()["lanes"][0]["on"], 130) and any(x["m"] == "時間です" for x in adm()["notices"]), "決めた時刻に動く"); lane(0, on=True); [drop(x["id"]) for x in adm()["x"]["rules"]["rows"]]
call("POST", "/api/admin/guest", {"guest_on": True}, A); rule(when={"k": "friend"}, do=[{"k": "board", "v": "{人}さん、いらっしゃい"}]); call("POST", "/api/guest", {"name": "はなこ"}, None, ip="192.168.4.20"); ok(board()[0] == "はなこさん、いらっしゃい", "友達が来たら歓迎する")
r = rule(when={"k": "refilled", "i": None}, do=[{"k": "board", "v": "{列}を足した"}]); call("POST", "/api/admin/full", {"i": 2}, A); ok(board()[0] == "3列を足した", "満タンにしたら動く"); bk = call("GET", "/api/admin/backup", sid=A)
# --- 外へのお知らせ
x = adm()["x"]["push"]; ok(not x["on"] and x["topic"] == "", "外へのお知らせは、最初はオフ。宛先もまだ無い"); lane(3, stock=1); buy(3); time.sleep(4); ok(got == [], "オフの間は、何も送らない")
ok(call("POST", "/api/admin/push_test", {}, A)["_s"] == 409 and call("POST", "/api/admin/push", {"on": True}, U)["_s"] == 403, "オフのときと一般の人は断る"); x = call("POST", "/api/admin/push", {"on": True}, A); T = x["topic"]; ok(x["on"] and len(T) >= 30 and T not in json.dumps(st()), "オンにすると、当てられない宛先ができる。みんなの画面には出ない")
ok(call("POST", "/api/admin/push_test", {}, A)["ok"] and got[-1] == ("/", {"topic": T, "title": "おうち自販機", "message": "お知らせのテストです。届いていれば成功です"}), "テストが届く")
rule(when={"k": "sold", "i": 3}, do=[{"k": "push", "v": "{人}さんが{商品}を取った"}]); lane(3, stock=1); got.clear(); buy(3); ok(until(lambda: len(got) == 2), "売り切れと、自動化のお知らせが届く"); m = json.dumps(got, ensure_ascii=False); ok("4列目が売り切れました" in m and "だれかさんが商品を取った" in m and "たけし" not in m and "Qoo" not in m, "人の名前と商品の名前は送らない")
bad[0] = 2; got.clear(); lane(2, stock=1); buy(2); ok(until(lambda: got) and "3列目" in got[0][1]["message"], "2回断られても、送り直して届ける"); lane(2, stock=1); n = len(got); buy(2); time.sleep(4); ok(len(got) == n, "同じ知らせを、10分以内にくり返さない")
call("POST", "/api/admin/push", {"kinds": []}, A); lane(1, stock=1); buy(1); time.sleep(4); ok(len(got) == n and call("POST", "/api/admin/push", {"kinds": ["x"]}, A)["_s"] == 400, "知らせる種類を選べる"); ok(call("POST", "/api/admin/push", {"new": True}, A)["topic"] != T, "宛先を作り直せる")
# --- 写真
IMG = b"RIFF\0\0\0\0WEBP" + os.urandom(52000); up = lambda pid, b, at, end=False, sid=A: call("POST", "/api/admin/photo", {"id": pid, "at": at, "b": base64.b64encode(b).decode(), "end": end}, sid)
def photo(pid, tag=None):
    q = urllib.request.Request("http://127.0.0.1:%d/api/photo?id=%s" % (PORT, pid), headers={"If-None-Match": tag} if tag else {})
    try:
        with OPEN.open(q) as f: return f.read(), f.headers["ETag"], f.headers["Content-Type"]
    except urllib.error.HTTPError as e: return e.code, None, None
P = 12000; ok(all(up("1", IMG[i:i + P], i, i + P >= len(IMG))["_s"] == 200 for i in range(0, len(IMG), P)) and st()["lanes"][0]["p"]["photo"] == 1, "写真を小さく分けて送る"); x = photo("1"); ok(x[0] == IMG and x[2] == "image/webp" and photo("1", x[1])[0] == 304, "同じ写真が返り、2回目は送り直さない")
ok(up("1", IMG[:100], 500)["_s"] == 409 and up("1", b"<svg>" * 9, 0)["_s"] == 400 and up("99", IMG[:9], 0)["_s"] == 404 and up("../x", IMG[:9], 0)["_s"] == 404 and up("1", IMG[:900], 0, True, U)["_s"] == 403 and up("1", IMG[:P], 0, True, U)["_s"] == 400 and photo("1")[0] == IMG and photo("2")[0] == 404 and photo("../config")[0] == 404, "順番ちがい、写真でない物、場所のごまかし、一般の人を断り、前の写真は残る")
[up("2", IMG[:P], i * P) for i in range(10)]; ok(up("2", IMG[:P], 10 * P)["_s"] == 409, "大きすぎる写真は断る")
q = adm()["products"]["1"]; call("POST", "/api/admin/product", {**{k: q[k] for k in ("name", "price", "size", "temp", "liquid", "label", "cap")}, "id": "1"}, A); ok(adm()["products"]["1"]["photo"] == 1, "商品を直しても写真は残る"); (d / "data/photo/77.img").write_bytes(b"x"); p.kill(); p.boot(); ok(os.listdir(d / "data/photo") == ["1.img"] and photo("1")[0] == IMG, "再起動しても写真は残り、いらないファイルは消える")
call("POST", "/api/admin/photo", {"id": "1"}, A); ok(photo("1")[0] == 404 and "photo" not in st()["lanes"][0]["p"], "写真を外せる")
# --- 送信
def raw(slow=0):
    s = socket.create_connection(("127.0.0.1", PORT)); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"); b = b""
    while True:
        c = s.recv(4096)
        if not c: return b.partition(b"\r\n\r\n")[2]
        b += c; time.sleep(slow)
page = (d / "slot_a/www/index.html.gz").read_bytes()
with cf.ThreadPoolExecutor(8) as ex:
    slow = [ex.submit(raw, .05) for _ in range(3)]; time.sleep(.3); t0 = time.time(); q = [st()["_s"] for _ in range(10)]; dt = time.time() - t0; fast = list(ex.map(lambda _: raw(), range(4))); ok(all(f == page for f in fast) and all(f.result() == page for f in slow), "7人が同時に開いても、画面が1バイトも欠けない（送信: %s）" % ("C言語" if JSEND else "Python"))
ok(q == [200] * 10 and dt < 5, "遅いスマホが3台つないでいても、ほかの人は待たされない（10回で%.2f秒）" % dt); s = socket.create_connection(("127.0.0.1", PORT)); s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"); s.recv(10); s.close(); ok(raw() == page, "途中で切れても、次の人に影響しない")
# --- 控え帳
lane(1, stock=9); buy(1); buy(1); buy(1); z = J(); p.kill(); o = json.loads((d / "data/state.json").read_text()); o["lanes"][1]["stock"] = 9; o["seq"] -= 6; (d / "data/state.json").write_text('{"lan'); [f.unlink() for f in (d / "data").glob("state.json.*")]; (d / "data/state.json.old").write_text(json.dumps(o)); (d / "data/journal.log").open("a").write('[99999, [["1"'); p.boot()
ok(st()["lanes"][1]["stock"] == 6 and J()["lanes"][1]["stock"] == 6 and "控え帳" in p.text(), "古い控えしか残っていなくても、在庫は最後の1本まで合う")
[lane(1, stock=i % 9) for i in range(60)]; ok((d / "data/journal.log").stat().st_size < 7000 and J()["seq"] > z["seq"], "控え帳は大きくなりすぎない")
# --- アプリの立て直し
(d / "BOOM").touch(); row = lambda k: next(r for r in adm()["apps"] if r["id"] == k)
for _ in range(3): adm()
(d / "BOOM").unlink(); x = row("stats"); ok(x["on"] and x["healed"] == 1 and "作り直しました" in p.text(), "エラーが3回続いたアプリだけを、作り直す"); (d / "BOOM").touch()
for _ in range(8): adm()
x = row("stats"); lane(1, stock=3); ok(not x["on"] and "休ませています" in x["error"] and buy(1)["ok"] and row("rules")["on"], "何度もだめなら、そのアプリだけ休む。販売とほかのアプリは動く"); (d / "BOOM").unlink(); call("POST", "/api/admin/settings", {"app": "stats", "on": True}, A); x = row("stats"); ok(x["on"] and not x["error"], "オンにすると、また動く")
p.kill(); (d / "data/hung.json").write_text(json.dumps({"みんなの広場": 2})); p.boot(); x = row("people"); ok(not x["on"] and "固まった" in x["error"] and call("GET", "/api/people", sid=A)["_s"] == 404 and buy(1)["ok"], "2回固まったアプリは、起動のときに休ませる"); call("POST", "/api/admin/settings", {"app": "people", "on": True}, A); ok(row("people")["on"] and J("hung.json") == {}, "オンにすると、固まった回数を忘れる")
call("POST", "/api/admin/restore", bk, A); A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; ok(len(adm()["x"]["rules"]["rows"]) == 2, "控えから戻すと、自動化も戻る")
ok(call("POST", "/api/admin/ai_learn", {"text": "ボス解放", "say": "5列を動かして"}, A)["say"] == [["ボス解放", "5列を動かして"]] and call("GET", "/api/ai", sid=A)["say"] and call("POST", "/api/admin/ai_learn", {"text": "ボス解放", "say": ""}, A)["say"] == [], "AIに言葉を教える、忘れさせる")
ok(p.text().count("Traceback") == p.text().count("_boom"), "わざと起こしたもののほかに、エラーなし"); p.kill()
print("\n6.0: 全部OK（%d項目）" % run.n)
