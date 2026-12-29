#!/usr/bin/env python3
"""7.0のOS側（コントローラー、緊急停止、マクロ、中継所）を試す。
MICROPYTHON=firmware/unix を入れたMicroPython が要る。RELAY=miniflareの入ったフォルダ とすると、本物の中継所とつなぐ"""
import base64, http.server, json, os, pathlib, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
import run
from run import call, ok, release
run.PORT = PORT = 8440
MP = os.environ.get("MICROPYTHON", "micropython")
if subprocess.run([MP, "-c", "import jpad"], capture_output=True).returncode:
    print("jpad の入ったMicroPythonがないので、とばします"); sys.exit(0)
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
CF = {"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "test": True, "relay_plain": True, "relay_wait": 1, "relay_ping": 2}
(d / "data/config.json").write_text(json.dumps(CF))
import atexit
OLDPAD = {"stop": False, "macros": [{"id": "p%d" % i, "n": "古い%d" % i, "x": "# " + "あ" * 900 + "\nA 0.1", "ms": 150, "by": "Claude", "loops": 1, "at": None} for i in range(1, 31)], "sens": [100, 90], "turbo": [], "half": 50, "home": False, "how": "bt", "auto": {"on": False, "from": "00:00", "to": "23:59", "max": 60, "again": False}, "used": ["", 0]}
(d / "data/pad.json").write_text(json.dumps(OLDPAD, ensure_ascii=False))
p = run.Pico(d); atexit.register(lambda: p.p.poll() is None and p.kill()); p.boot()
A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]; U = call("POST", "/api/register", {"name": "こ", "pw": "secret2"})["_sid"]
P = lambda do, sid=None, **k: call("POST", "/api/admin/pad", {"do": do, **k}, sid or A)
def V(): time.sleep(.04); return call("GET", "/api/pad", sid=A)       # Switchへは0.015秒ごとに送る
st = lambda s: call("GET", "/api/state", sid=s)
def until(f, s=10):
    for _ in range(s * 10):
        if f(): return True
        time.sleep(.1)
    return False
import socket, struct
class WS:
    def __init__(s, sid, t=None, origin=None, port=PORT):
        s.c = socket.create_connection(("127.0.0.1", port)); s.c.settimeout(5); s.c.setsockopt(6, 1, 1); s.b = b""; s.n = 0
        t = call("GET", "/api/state")["token"] if t is None else t
        s.c.sendall(("GET /api/pad/ws?t=%s HTTP/1.1\r\nHost: x\r\nOrigin: %s\r\nCookie: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n" % (t, origin or "http://x", sid if "=" in sid else "sid=" + sid)).encode())
        while b"\r\n\r\n" not in s.b: s.b += s.c.recv(999)
        h, _, s.b = s.b.partition(b"\r\n\r\n"); s.head = h.decode(); s.code = int(s.head.split()[1])
    def raw(s, d): m = b"abcd"; h = bytes((129, 128 | len(d))) if len(d) < 126 else bytes((129, 254, len(d) >> 8, len(d) & 255)); return h + m + bytes(x ^ m[i & 3] for i, x in enumerate(d))
    def put(s, b=None, st=(0, 0, 0, 0)): s.n += 1; return s.raw(json.dumps({"n": s.n, **({"b": b, "s": list(st)} if b is not None else {})}).encode())
    def ack(s):
        while len(s.b) < 2 or len(s.b) < 2 + (s.b[1] & 127) + (2 if s.b[1] & 127 == 126 else 0):
            x = s.c.recv(999)
            if not x: raise EOFError
            s.b += x
        k = 4 if s.b[1] == 126 else 2; n = struct.unpack(">H", s.b[2:4])[0] if k == 4 else s.b[1]; d, s.b = s.b[k:k + n], s.b[k + n:]; return json.loads(d)
    def go(s, b=None, st=(0, 0, 0, 0)): s.c.sendall(s.put(b, st)); return s.ack()
def ws_test():
    w = WS(A); ok(w.code == 101 and "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in w.head, "つなぎっぱなしの通信（WebSocket）を始められる")
    ok(WS(U).code == 403 and WS("sid=zz").code == 401 and WS(A, origin="http://evil.example").code == 403 and WS(A, t="0").code == 403, "一般の人、ログインなし、よそのサイト、古い画面からは始められない")
    ok(w.go(["A"], (100, 0, 0, 0)) == {"n": 1, "e": ""} and "A" in V()["b"] and V()["s"][0] == 100, "ボタンとスティックが届く"); w.go([]); ok(V()["b"] == [], "はなす")
    T = []
    for i in range(200): t0 = time.perf_counter(); w.go(["A"], (i % 90 + 1, 0, 0, 0)); T.append(time.perf_counter() - t0)
    t0 = time.perf_counter(); [P("live", b=["A"]) for _ in range(40)]; h = (time.perf_counter() - t0) / 40; T.sort(); ok(T[180] < .01, "スティックは待たせない"); print("   スティックを動かし続けたときの往復: 専用 %.2fミリ秒 / これまで %.1fミリ秒" % (T[100] * 1000, h * 1000))
    T = []
    for i in range(100): t0 = time.perf_counter(); w.go(["A"], (50, 0, 0, 0)); T.append(time.perf_counter() - t0)
    T.sort(); print("   同じ入力の続き: %.2fミリ秒" % (T[50] * 1000)); ok(T[50] < h, "これまでより速い")
    w.go([]); n0 = jp_sent = V()["sent"]; w.c.sendall(w.put(["X"]) + w.put([])); S = []
    for _ in range(12):
        S += call("GET", "/api/pad", sid=A)["b"]
    w.ack(); w.ack(); ok(V()["b"] == [], "押してはなすのが、まとめて届いても順に動く")
    ok(w.go(["A", "B", "X", "Y", "L", "R", "ZL", "ZR", "UP", "DOWN", "LEFT", "RIGHT", "PLUS", "MINUS", "LS", "RS"], (-100, -100, -100, -100))["e"] == "" and len(V()["b"]) == 16, "全部同時に押しても届く（長い通信）"); w.go([])
    ok("HOME" in w.go(["HOME"])["e"] and w.go(["A"])["e"] == "", "だめなものは理由を返し、通信は切れない")
    w.c.close(); time.sleep(.6); ok("A" in V()["b"], "通信が切れても、すぐにははなさない"); w = WS(A); ok(w.go(["A"])["e"] == "" and "A" in V()["b"], "つなぎ直せば、押したまま続く"); w.go([])
    P("run", id=mid, loops=1000); ok("マクロ" in w.go(["A"])["e"] and w.go([])["e"] == "" and V()["run"], "マクロの途中は、さわっても邪魔しない"); P("stop"); ok("緊急停止" in w.go(["A"])["e"] and V()["b"] == [], "緊急停止は、専用の通信より強い"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); P("release"); ok(w.go(["A"])["e"] == "" and "A" in V()["b"], "解除したら、つなぎ直さずに続けられる"); w.go([])
    X = [WS(A) for _ in range(4)]; ok([x.code for x in X].count(503) >= 1 and call("GET", "/api/state")["_s"] == 200, "開きすぎても、ほかの画面は動く"); [x.c.close() for x in X]
    w.c.sendall(w.raw(b"{bad")); 
    try: w.ack(); bad = False
    except (EOFError, OSError): bad = True
    ok(bad and call("GET", "/api/state")["_s"] == 200, "こわれた通信は切るだけ"); time.sleep(.5)
v = V(); ok(len(v["macros"]) == 30 and "x" not in v["macros"][0] and v["sens"] == [100, 90] and "あ" * 900 in P("text", id="p7")["x"] and len(json.dumps(v)) < 6000, "7.1のマクロ30個を、1個ずつのファイルに移す。画面には名前だけ送る"); ok(json.loads((d / "data/pad.json").read_text()) == OLDPAD, "前の版が使うファイルは、そのまま残す")
ok(P("macro_del", ids=["p%d" % i for i in range(1, 31)])["macros"] == [] and list((d / "data/pad").iterdir()) == [], "まとめて消せる"); P("set", sens=[100, 100]); v = V(); ok(v["base"] and v["mode"] == "つないでいません" and v["l"] == 0, "最初は、Switchにはつながない")
ok(call("GET", "/api/pad", sid=U)["_s"] == 403 and P("stop", U)["_s"] == 403 and st(U)["pad"] is None and st(A)["pad"]["m"] == 0, "一般の人には見せず、さわらせない")
ok(P("press", keys="A")["_s"] == 409 and P("run", id="p1")["_s"] == 404, "つながっていないときは断る")
ok(P("link")["_s"] == 200 and until(lambda: V()["l"] == 3), "Switchとつながる（試験用の相手）"); ok(until(lambda: (d / "data/padkey.json").exists()), "つないだ鍵を覚える")
ok(P("press", keys="A", sec=1)["run"]["n"] == "A" and "A" in V()["b"] and V()["mode"] == "操作できます", "つながれば、許可を押さなくてもAが押せる"); ok(until(lambda: V()["b"] == []), "時間が来たら、はなれる")
ok(P("live", b=["B"], s=[50, 0, 0, 0])["_s"] == 200 and "B" in V()["b"] and V()["s"][0] == 50, "画面のボタンとスティック"); time.sleep(1.2); ok("B" in V()["b"], "1秒くらいの途切れでは、はなさない"); ok(until(lambda: V()["b"] == [], 4) and V()["m"] == 1 and P("live", b=["B"])["_s"] == 200, "長く切れたら、はなす。操作はそのまま続けられる"); P("live", b=[], s=[0, 0, 0, 0]); ok(V()["b"] == [], "空を送ると、すぐはなす")
ok(P("live", b=["HOME"])["_s"] == 409 and P("press", keys="HOME")["_s"] == 400, "HOMEは、最初は使えない"); P("set", home=True); ok(P("live", b=["HOME"])["_s"] == 200, "許すと使える"); P("halt"); P("set", home=False)
P("set", sens=[50, 100]); P("live", s=[100, 0, 0, 0]); ok(V()["s"][0] == 50, "スティックの感度"); P("halt"); P("set", sens=[100, 100]); P("set", turbo=["A"], half=100); P("live", b=["A"]); S = set()
for _ in range(12): P("live", b=["A"]); S.add("A" in V()["b"]); time.sleep(.04)
ok(S == {True, False}, "連射"); P("halt"); P("set", turbo=[])
ok(P("macro", n="歩く", x="l(0,100) 0.3\nwait 0.1", loops=3)["macros"][0]["ms"] == 400 and P("macro", n="", x="A 1")["_s"] == 400 and "2行目" in P("macro", n="x", x="A 1\nZ 1")["error"], "マクロを保存する。まちがいは行を教える"); mid = V()["macros"][0]["id"]
ok(P("try", x="L+A 0.2")["n"] >= 1 and P("run", id=mid)["run"]["loops"] == 3 and P("live", b=["A"])["_s"] == 409, "試し運転と、実行。動いている間は重ねない"); ok(until(lambda: any("歩く が終わりました" in h["m"] for h in V()["hist"])) and V()["run"] is None and V()["m"] == 1, "終わったら履歴に残る")
P("run", id=mid, loops=1000); P("halt"); ok(until(lambda: V()["run"] is None and V()["s"][1] == 0), "途中でやめられる")
# --- 緊急停止
P("run", id=mid, loops=1000); r = P("stop"); ok(r["mode"] == "緊急停止" and r["b"] == [] and not r["run"], "緊急停止で全部止まる")
bare = lambda path, b: call("POST", path, b, A, retry=False)["_s"]
ok(bare("/api/admin/pad", {"do": "release"}) == 428, "解除には、もう一度パスワードがいる"); ok(bare("/api/admin/pad", {"do": "stop"}) == 200, "止めるときは、パスワードがいらない"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A)
ok(P("live", b=["A"])["_s"] == 409 and P("press", keys="A")["_s"] == 409 and V()["b"] == [], "緊急停止中は、操作できない"); p.kill(); p.boot(); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); ok(V()["mode"] == "緊急停止" and P("press", keys="A")["_s"] == 409, "再起動しても、緊急停止は続く"); ok(P("release")["mode"] == "つないでいません" and V()["run"] is None, "解除しても、勝手に動き出さない"); ok(P("press", keys="A", sec=.5)["run"]["n"] == "A" and V()["l"] == 3, "操作すると、前のSwitchに自分でつないでから押す"); until(lambda: V()["run"] is None); P("run", id=mid, loops=1000); (d / "SWITCH_OFF").write_text(""); ok(until(lambda: "行目で止まりました" in V()["note"]) and V()["m"] == 0, "Switchとの接続が切れたら止める。どこで止まったか残る"); (d / "SWITCH_OFF").unlink(); ok(until(lambda: V()["l"] == 3 and V()["m"] == 1, 15), "自分でつなぎ直して、すぐ操作できる"); ok(until(lambda: any("つながり直し" in h["m"] for h in V()["hist"]), 3) and V()["run"] is None, "マクロの続きは、勝手に始めない")
P("link", on=False); time.sleep(6); ok(V()["l"] == 0 and P("press", keys="A")["_s"] == 409, "「切る」を押したあとは、自分からはつながない"); P("again"); ok(until(lambda: V()["l"] == 3), "「最後につないだSwitchにつなぐ」でつながる")
P("set", again=True); P("run", id=mid, loops=1000); (d / "SWITCH_OFF").write_text(""); until(lambda: V()["run"] is None); (d / "SWITCH_OFF").unlink(); ok(until(lambda: V()["run"], 15), "設定すれば、つながり直したとき最初からやり直す"); P("halt"); P("set", again=False)
# --- つなぎ直し（7.4）
P("press", keys="A"); time.sleep(.5); P("stop"); (d / "SWITCH_OFF").write_text(""); ok(until(lambda: V()["l"] != 3), "緊急停止の間に、Switchが切れる"); (d / "SWITCH_OFF").unlink(); time.sleep(6); ok(V()["l"] != 3, "緊急停止の間は、呼ばない"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); P("release"); ok(until(lambda: V()["l"] == 3, 12) and V()["run"] is None and V()["b"] == [], "解除すると、何も押さなくてもつなぎ直す。マクロは続けない"); ok(P("press", keys="A")["_s"] == 200, "そのまま操作できる"); time.sleep(.5)
ws_test()
# --- 続けて動かす、振動、止まった場所
P("macro", n="い", x="B 0.3"); P("macro", n="う", x="X 0.3"); I_ = {m["n"]: m["id"] for m in V()["macros"]}; r = P("run", ids=[I_["い"], I_["う"], I_["い"]]); ok(r["run"]["n"] == "い" and r["next"] == ["う", "い"], "続けて動かす"); ok(until(lambda: sum("い が終わりました" in h["m"] for h in V()["hist"]) == 2) and any("う が終わりました" in h["m"] for h in V()["hist"]) and V()["run"] is None, "順番どおり、最後まで進む")
P("macro", n="長い", x="wait 0.1\nrepeat 50\nA 0.1\nwait 9\nend"); lid = V()["macros"][-1]["id"]; P("run", ids=[lid, I_["う"]]); time.sleep(.6); r = P("halt"); ok("4行目" in r["note"] and "1個は動かしていません" in r["note"] and r["next"] == [], "止めたら、何行目かと、残りが分かる"); time.sleep(1.3); ok(V()["run"] is None, "残りは、勝手に動き出さない")
P("macro", n="ゆれ", x="A 0.1\nwait 0.6\nneed 30 0.1\nB 1"); g = V()["macros"][-1]["id"]; P("run", ids=[g, I_["う"]]); ok(until(lambda: "3行目" in V()["note"], 4) and any("来るはずの振動" in h["m"] for h in V()["hist"]) and V()["m"] == 1 and V()["next"] == [], "来るはずの振動が来なければ止まり、続きも動かさない")
P("run", id=g); time.sleep(.25); (d / "RUMBLE").write_text(""); ok(until(lambda: "B" in V()["b"], 3), "振動が来れば進む"); w = P("raw"); ok(w["n"] >= 1 and len(base64.b64decode(w["d"])) == w["n"] * 10 and base64.b64decode(w["d"])[2:4] == b"\0\x79" and P("raw", **{"from": w["n"]})["d"] == "", "振動の波を、届いた形のまま読める"); f = P("felt"); ok(f["n"] == 1 and f["rows"][0][3] == 60 and P("felt", **{"from": 1})["rows"] == [], "来た振動を見られる"); P("halt")
ok(P("macro", n="z", x="repeat 1000\nA 0.1\nwait 0.1\nend")["macros"][-1]["ms"] == 250000, "くり返しは、何回でも場所を取らない")
ok(P("set", look={"t": "retro", "c": ["#112233"] * 4, "size": 110, "pos": {"ls": [3, -4], "bad": [1, 1]}, "sw": True})["look"]["pos"] == {"ls": [3, -4]} and P("set", look={"t": "x", "c": ["red"] * 4, "size": 100, "sw": True})["_s"] == 400, "見た目を覚える")
P("macro_del", ids=[m["id"] for m in V()["macros"] if m["n"] != "歩く"])
for i in range(59): P("macro", n="多い%d" % i, x="# " + "い" * 1300 + "\nA 0.1")
ok(len(V()["macros"]) == 60 and P("macro", n="もう1つ", x="A")["_s"] == 400 and P("press", keys="A")["_s"] == 200, "長いマクロを60個置いても動く")
_b = call("GET", "/api/admin/backup", sid=A); ok(len(_b["data"]["macros"]) >= 5 and _b["macros_left"] + len(_b["data"]["macros"]) == 60, "60個あっても、入る分だけ入れて控えを取れる。残りの数も分かる")
ok(call("POST", "/api/admin/backup_now", {}, A)["_s"] == 200, "毎日の控え"); day = [x["day"] for x in call("GET", "/api/admin/backups", sid=A)["rows"] if x["day"][0] != "9"][0]; P("macro_del", ids=[m["id"] for m in V()["macros"]]); ok(call("POST", "/api/admin/backup_use", {"day": day}, A)["_s"] == 200, "控えから戻す"); A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; ok(len(V()["macros"]) == 60 and "い" * 1300 in P("text", id=V()["macros"][40]["id"])["x"], "毎日の控えからは、60個全部戻る")
r = call("POST", "/api/admin/backup_use", {"day": "9999-before"}, A); A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"]; ok(r["_s"] == 200 and V()["macros"] == [], "戻す直前にも戻れる"); U = call("POST", "/api/login", {"name": "こ", "pw": "secret2"})["_sid"]; P("macro", n="歩く", x="l(0,100) 0.3\nwait 0.1", loops=3); mid = V()["macros"][0]["id"]
# --- 控え
bk = call("GET", "/api/admin/backup", sid=A); s = json.dumps(bk); ok(bk["data"]["macros"][0]["n"] == "歩く" and json.loads((d / "data/padkey.json").read_text())["k"] not in s, "控えにマクロは入り、鍵は入らない")
ok(call("POST", "/api/admin/inbox", {}, A)["_s"] == 404, "GitHubから受け取る道は、もう無い")
# --- 中継所
R = os.environ.get("RELAY"); RP = os.environ.get("RELAY_PORT", "8461")
if R:
    shutil.copy(run.ROOT / "tests/relay.mjs", R + "/relay.mjs"); s = pathlib.Path(R) / "relay.mjs"; os.environ["RELAY_SRC"] = str(run.ROOT / "relay/src/index.js")
    def up():
        q = subprocess.Popen(["node", str(s), RP], stdout=subprocess.PIPE, text=True); assert "READY" in q.stdout.readline(); return q
    q = up(); atexit.register(lambda: q.terminate()); R = lambda **k: call("POST", "/api/admin/relay", k, A)
    ok(R(on=True)["_s"] == 400 and R(url="ftp://a.b")["_s"] == 400 and call("POST", "/api/admin/relay", {"on": True}, U)["_s"] == 403, "おかしいURLと一般の人は断る"); R(url="http://127.0.0.1:%s/abc" % RP, on=True); I = lambda: call("GET", "/api/admin", sid=A)["x"]["relay"]
    ok(until(lambda: I()["up"]), "中継所へ、Picoの方からつながる"); url = call("POST", "/api/admin/relay_key", {}, A)["url"]; key = url.split("/")[-1]; ok(key not in json.dumps(call("GET", "/api/admin", sid=A)) and key not in json.dumps(call("GET", "/api/admin/backup", sid=A)) and call("POST", "/api/admin/relay_key", {}, U)["_s"] == 403, "合言葉は、控えにも管理の画面データにも出ない")
    def rpc(method, params=None, u=None, i=1):
        try:
            x = urllib.request.urlopen(urllib.request.Request(u or url, json.dumps({"jsonrpc": "2.0", "method": method, **({"id": i} if i else {}), "params": params or {}}).encode(), {"Content-Type": "application/json"}), timeout=30); b = x.read(); return json.loads(b) if b else x.status
        except urllib.error.HTTPError as e: return e.code
    def T(tool_, u=None, **a): r = rpc("tools/call", {"name": tool_, "arguments": a}, u)["result"]; x = r["content"][0]["text"]; return x if r["isError"] else json.loads(x)
    ok(rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]["protocolVersion"] == "2025-06-18" and rpc("notifications/initialized", i=None) == 202 and rpc("zz")["error"]["code"] == -32601, "MCPのあいさつ"); L = [x["name"] for x in rpc("tools/list")["result"]["tools"]]; ok(len(L) == 31 and not [x for x in L if "release" in x or "allow" in x or "buy" in x], "道具は31個。解除や、商品を出すことは無い")
    ok(T("state")["mode"] == "操作できます", "様子が見える"); ok(T("press", keys="A", sec=1)["running"]["n"] == "A" and "A" in V()["b"] and any(h["w"] == "Claude" for h in V()["hist"]), "許可を押さなくても動き、だれが動かしたか残る"); until(lambda: V()["run"] is None)
    ok("ボタンはありません" in T("try_macro", text="Q 1") and T("save_macro", name="跳ぶ", text="B 0.1", times=2)["saved"] == "跳ぶ" and "跳ぶ" in [m["name"] for m in T("list_macros")["macros"]] and T("run_macro", name="跳ぶ")["running"]["loops"] == 2, "確かめて、保存して、動かす"); ok("B 0.1" in T("read_macro", name="跳ぶ")["text"] and T("run_macros", names=["跳ぶ", "歩く"])["next"] == ["歩く"], "中身を読む、続けて動かす"); T("halt"); ok(T("vibrations")["n"] >= 1 and T("delete_macros", names=["跳ぶ"])["deleted"] == ["跳ぶ"], "振動を見る、消す"); T("play", text="repeat 100; A 0.1; end"); ok("マクロが動いています" in T("update"), "マクロの途中は、更新を断る"); ok(T("halt")["running"] is None or until(lambda: V()["run"] is None), "やめさせる")
    bad = url[:-1] + ("0" if url[-1] != "0" else "1"); ok("つながっていません" in T("state", bad) and rpc("ping", u=url[:-3]) == 404, "合言葉がちがえば、とどかない")
    T("play", text="repeat 100; A 0.1; end"); ok(T("emergency_stop")["mode"] == "緊急停止" and V()["stop"] and "緊急停止中" in T("press", keys="A") and rpc("tools/call", {"name": "release"}).get("error"), "Claudeも緊急停止はできる。解くことはできない"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); P("release")
    # 署名のない命令を、にせの中継所から送る
    import socket, hashlib, struct
    f = socket.socket(); f.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); f.bind(("127.0.0.1", int(RP) + 1)); f.listen(); f.settimeout(20); R(url="http://127.0.0.1:%d" % (int(RP) + 1)); c, _ = f.accept(); c.settimeout(5); h = b""
    while b"\r\n\r\n" not in h: h += c.recv(999)
    ok(key.encode() not in h, "中継所へも、合言葉そのものは送らない"); nonce = [x for x in h.decode().split("\r\n") if x.lower().startswith("x-nonce")][0].split()[1]; c.sendall(b"HTTP/1.1 101 x\r\n\r\n"); import hmac
    def snd(n, b, k=key, no=nonce): m = ("%s %d %s" % (hmac.new(k.encode(), ("%s\n%d\n%s" % (no, n, b)).encode(), "sha256").hexdigest(), n, b)).encode(); c.sendall(bytes([0x81, 126]) + struct.pack(">H", len(m)) + m)
    def rcv():
        while True:
            try: h = c.recv(2)
            except socket.timeout: return None
            n = h[1] & 127
            if n == 126: n = struct.unpack(">H", c.recv(2))[0]
            m = c.recv(4); b = b""
            while len(b) < n: b += c.recv(n - len(b))
            b = bytes(x ^ m[i & 3] for i, x in enumerate(b))
            if b != b"ping": return json.loads(b)
    now = int(time.time()); s0 = '{"do":"state","t":%d}'; snd(1, s0 % now, "0" * 48); c.settimeout(3); 
    def quiet():
        e = time.time() + 3
        while time.time() < e:
            try: h = c.recv(2)
            except socket.timeout: return True
            n = h[1] & 127; n = struct.unpack(">H", c.recv(2))[0] if n == 126 else n; m = c.recv(4); b = c.recv(n)
            if bytes(x ^ m[i & 3] for i, x in enumerate(b)) != b"ping": return False
        return True
    ok(quiet(), "署名の合わない命令は捨てる"); snd(5, s0 % now); ok(rcv()["n"] == 5, "正しい署名は通る"); snd(5, s0 % now); snd(4, s0 % now); ok(quiet(), "同じ命令の送り直しは効かない"); snd(6, '{"do":"press","keys":"A","t":%d}' % (now - 60)); ok("遅すぎた" in rcv()["e"], "30秒より古い操作は動かさない"); snd(7, '[1]'); ok("形が" in rcv()["e"], "こわれた命令でも止まらない"); c.close(); f.close()
    R(url="http://127.0.0.1:" + RP); ok(until(lambda: I()["up"], 30), "中継所を変えてもつながる"); q.terminate(); q.wait(); ok(until(lambda: not I()["up"], 20) and call("GET", "/api/state", sid=A)["_s"] == 200, "中継所が止まっても、自販機はふつうに動く"); q = up(); ok(until(lambda: I()["up"], 60), "中継所が戻ると、自分でつなぎ直す")
    R(new=True); until(lambda: I()["up"], 30); u2 = call("POST", "/api/admin/relay_key", {}, A)["url"]; ok(u2 != url and until(lambda: "つながっていません" in T("state"), 3) and T("state", u2)["mode"], "合言葉を作り直すと、前のURLは使えなくなる"); R(on=False); ok(until(lambda: not I()["up"]) and until(lambda: "つながっていません" in T("state", u2), 3), "オフにすると切れる")
# --- 販売への影響
call("POST", "/api/admin/lane", {"i": 0, "stock": 3}, A); P("again"); until(lambda: V()["l"] == 3); P("run", id=mid, loops=100); s = st(U); r = call("POST", "/api/buy", {"lane": 0, "price": 0, "p": s["lanes"][0]["p"]["name"], "rid": "z1"}, U); ok(r["_s"] == 200 and until(lambda: st(U)["lanes"][0]["stock"] == 2) and V()["m"] == 1, "マクロの途中でも、商品は出る。マクロも続く")
ok("Traceback" not in p.text(), "エラーが出ていない"); print("全部合格")
