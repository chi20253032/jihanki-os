#!/usr/bin/env python3
"""7.0のOS側（コントローラー、緊急停止、マクロ、中継所）を試す。
MICROPYTHON=firmware/unix を入れたMicroPython が要る。RELAY=miniflareの入ったフォルダ とすると、本物の中継所とつなぐ"""
import http.server, json, os, pathlib, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
import run
from run import call, ok, release
run.PORT = PORT = 8440
MP = os.environ.get("MICROPYTHON", "micropython")
if subprocess.run([MP, "-c", "import jpad"], capture_output=True).returncode:
    print("jpad の入ったMicroPythonがないので、とばします"); sys.exit(0)
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
box = [{"macros": [{"name": "あいさつ", "text": "A 0.1\nwait 0.5", "times": 2}, {"name": "だめ", "text": "Q 1"}]}]
class N(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        b = json.dumps(box[0]).encode() if box[0] is not None else b""
        s.send_response(200 if b else 404); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), N); threading.Thread(target=srv.serve_forever, daemon=True).start()
CF = {"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "test": True, "relay_plain": True, "relay_wait": 1, "relay_ping": 2, "inbox_url": "http://127.0.0.1:%d/inbox.json" % srv.server_port}
(d / "data/config.json").write_text(json.dumps(CF))
import atexit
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
v = V(); ok(v["base"] and v["mode"] == "待機" and v["l"] == 0, "最初は「待機」。Switchにはつながない")
ok(call("GET", "/api/pad", sid=U)["_s"] == 403 and P("stop", U)["_s"] == 403 and st(U)["pad"] is None and st(A)["pad"]["m"] == 0, "一般の人には見せず、さわらせない")
ok(P("press", keys="A")["_s"] == 409 and P("run", id="p1")["_s"] == 404, "つながっていないときは断る")
ok(P("link")["_s"] == 200 and until(lambda: V()["l"] == 3), "Switchとつながる（試験用の相手）"); ok(until(lambda: (d / "data/padkey.json").exists()), "つないだ鍵を覚える")
ok(P("press", keys="A")["_s"] == 409 and P("live", b=["A"])["_s"] == 409, "「待機」の間は、何も送らない")
ok(P("allow")["mode"] == "操作許可" and P("press", keys="A", sec=1)["run"]["n"] == "A" and "A" in V()["b"], "許可すると、Aが押される"); ok(until(lambda: V()["b"] == []), "時間が来たら、はなれる")
ok(P("live", b=["B"], s=[50, 0, 0, 0])["_s"] == 200 and "B" in V()["b"] and V()["s"][0] == 50, "画面のボタンとスティック"); ok(until(lambda: V()["m"] == 0, 3) and V()["b"] == [] and "途絶えた" in V()["why"], "送られて来なくなると、0.5秒ではなして待機に戻る")
P("allow"); ok(P("live", b=["HOME"])["_s"] == 409 and P("press", keys="HOME")["_s"] == 400, "HOMEは、最初は使えない"); P("set", home=True); ok(P("live", b=["HOME"])["_s"] == 200, "許すと使える"); P("halt"); P("set", home=False)
P("set", sens=[50, 100]); P("live", s=[100, 0, 0, 0]); ok(V()["s"][0] == 50, "スティックの感度"); P("halt"); P("set", sens=[100, 100]); P("set", turbo=["A"], half=100); P("live", b=["A"]); S = set()
for _ in range(12): P("live", b=["A"]); S.add("A" in V()["b"]); time.sleep(.04)
ok(S == {True, False}, "連射"); P("halt"); P("set", turbo=[])
ok(P("macro", n="歩く", x="l(0,100) 0.3\nwait 0.1", loops=3)["macros"][0]["ms"] == 400 and P("macro", n="", x="A 1")["_s"] == 400 and "2行目" in P("macro", n="x", x="A 1\nZ 1")["error"], "マクロを保存する。まちがいは行を教える"); mid = V()["macros"][0]["id"]
ok(P("try", x="L+A 0.2")["n"] >= 1 and P("run", id=mid)["run"]["loops"] == 3 and P("live", b=["A"])["_s"] == 409, "試し運転と、実行。動いている間は重ねない"); ok(until(lambda: any("終わりました" in h["m"] for h in V()["hist"])) and V()["run"] is None and V()["m"] == 1, "終わったら履歴に残る")
P("run", id=mid, loops=1000); P("halt"); ok(until(lambda: V()["run"] is None and V()["s"][1] == 0), "途中でやめられる")
# --- 緊急停止
P("run", id=mid, loops=1000); r = P("stop"); ok(r["mode"] == "緊急停止" and r["b"] == [] and not r["run"], "緊急停止で全部止まる")
bare = lambda path, b: call("POST", path, b, A, retry=False)["_s"]
ok(bare("/api/admin/pad", {"do": "release"}) == 428, "解除には、もう一度パスワードがいる"); ok(bare("/api/admin/pad", {"do": "stop"}) == 200, "止めるときは、パスワードがいらない"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A)
ok(P("allow")["_s"] == 409 and P("press", keys="A")["_s"] == 409, "緊急停止中は、許可も操作もできない"); p.kill(); p.boot(); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); ok(V()["mode"] == "緊急停止" and P("allow")["_s"] == 409, "再起動しても、緊急停止は続く"); ok(P("release")["mode"] == "待機" and P("press", keys="A")["_s"] == 409, "解除しても「待機」。勝手に動き出さない")
P("again"); ok(until(lambda: V()["l"] == 3), "前のSwitchに、もう一度つなぐ"); P("allow"); P("run", id=mid, loops=1000); (d / "SWITCH_OFF").write_text(""); ok(until(lambda: "途中" in V()["note"]) and V()["m"] == 0 and "切れた" in V()["why"], "接続が切れたら止める。どこで止まったか残る"); (d / "SWITCH_OFF").unlink(); time.sleep(2); ok(V()["m"] == 0 and V()["run"] is None, "つながり直しても、勝手に続きを始めない")
# --- 控え
bk = call("GET", "/api/admin/backup", sid=A); s = json.dumps(bk); ok(bk["data"]["macros"][0]["n"] == "歩く" and json.loads((d / "data/padkey.json").read_text())["k"] not in s, "控えにマクロは入り、鍵は入らない")
r = call("POST", "/api/admin/inbox", {}, A); ok(r["got"] == ["あいさつ"] and "1行目" in r["bad"][0] and V()["run"] is None, "GitHubの予備から受け取る。保存するだけ"); box[0] = None; ok(call("POST", "/api/admin/inbox", {}, A)["_s"] == 404, "何も無ければ、そう言う")
# --- 中継所
R = os.environ.get("RELAY")
if R:
    shutil.copy(run.ROOT / "tests/relay.mjs", R + "/relay.mjs"); s = (pathlib.Path(R) / "relay.mjs"); s.write_text(s.read_text().replace("new URL('../relay/src/index.js', import.meta.url)", json.dumps(str(run.ROOT / "relay/src/index.js"))))
    def up():
        q = subprocess.Popen(["node", str(s), "8461"], stdout=subprocess.PIPE, text=True); assert "READY" in q.stdout.readline(); return q
    q = up(); atexit.register(lambda: q.terminate()); R = lambda **k: call("POST", "/api/admin/relay", k, A)
    ok(R(on=True)["_s"] == 400 and R(url="ftp://a.b")["_s"] == 400 and call("POST", "/api/admin/relay", {"on": True}, U)["_s"] == 403, "おかしいURLと一般の人は断る"); R(url="http://127.0.0.1:8461/abc", on=True); I = lambda: call("GET", "/api/admin", sid=A)["x"]["relay"]
    ok(until(lambda: I()["up"]), "中継所へ、Picoの方からつながる"); url = call("POST", "/api/admin/relay_key", {}, A)["url"]; key = url.split("/")[-1]; ok(key not in json.dumps(call("GET", "/api/admin", sid=A)) and key not in json.dumps(call("GET", "/api/admin/backup", sid=A)) and call("POST", "/api/admin/relay_key", {}, U)["_s"] == 403, "合言葉は、控えにも管理の画面データにも出ない")
    def rpc(method, params=None, u=None, i=1):
        try:
            x = urllib.request.urlopen(urllib.request.Request(u or url, json.dumps({"jsonrpc": "2.0", "method": method, **({"id": i} if i else {}), "params": params or {}}).encode(), {"Content-Type": "application/json"}), timeout=30); b = x.read(); return json.loads(b) if b else x.status
        except urllib.error.HTTPError as e: return e.code
    def T(tool_, u=None, **a): r = rpc("tools/call", {"name": tool_, "arguments": a}, u)["result"]; x = r["content"][0]["text"]; return x if r["isError"] else json.loads(x)
    ok(rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]["protocolVersion"] == "2025-06-18" and rpc("notifications/initialized", i=None) == 202 and rpc("zz")["error"]["code"] == -32601, "MCPのあいさつ"); L = [x["name"] for x in rpc("tools/list")["result"]["tools"]]; ok(len(L) == 9 and not [x for x in L if "release" in x or "allow" in x or "buy" in x], "道具は9つ。解除、許可、商品を出すことは無い")
    P("again"); until(lambda: V()["l"] == 3); ok(T("state")["mode"] == "待機" and "操作許可" in T("press", keys="A"), "「待機」の間は、Claudeからも動かせない"); P("allow"); ok(T("press", keys="A", sec=1)["running"]["n"] == "A" and "A" in V()["b"] and any(h["w"] == "Claude" for h in V()["hist"]), "許可の間だけ動き、だれが動かしたか残る"); until(lambda: V()["run"] is None)
    ok("ボタンはありません" in T("try_macro", text="Q 1") and T("save_macro", name="跳ぶ", text="B 0.1", times=2)["saved"] == "跳ぶ" and "跳ぶ" in [m["name"] for m in T("list_macros")["macros"]] and T("run_macro", name="跳ぶ")["running"]["loops"] == 2, "確かめて、保存して、動かす"); T("play", text="repeat 100; A 0.1; end"); ok(T("halt")["running"] is None or until(lambda: V()["run"] is None), "やめさせる")
    bad = url[:-1] + ("0" if url[-1] != "0" else "1"); ok("つながっていません" in T("state", bad) and rpc("ping", u=url[:-3]) == 404, "合言葉がちがえば、とどかない")
    T("play", text="repeat 100; A 0.1; end"); ok(T("emergency_stop")["mode"] == "緊急停止" and V()["stop"] and "緊急停止中" in T("press", keys="A") and rpc("tools/call", {"name": "release"}).get("error"), "Claudeも緊急停止はできる。解くことはできない"); call("POST", "/api/admin/sudo", {"pw": "secret1"}, A); P("release")
    # 署名のない命令を、にせの中継所から送る
    import socket, hashlib, struct
    f = socket.socket(); f.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); f.bind(("127.0.0.1", 8462)); f.listen(); f.settimeout(20); R(url="http://127.0.0.1:8462"); c, _ = f.accept(); c.settimeout(5); h = b""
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
    R(url="http://127.0.0.1:8461"); ok(until(lambda: I()["up"], 30), "中継所を変えてもつながる"); q.terminate(); q.wait(); ok(until(lambda: not I()["up"], 20) and call("GET", "/api/state", sid=A)["_s"] == 200, "中継所が止まっても、自販機はふつうに動く"); q = up(); ok(until(lambda: I()["up"], 60), "中継所が戻ると、自分でつなぎ直す")
    R(new=True); until(lambda: I()["up"], 30); u2 = call("POST", "/api/admin/relay_key", {}, A)["url"]; ok(u2 != url and until(lambda: "つながっていません" in T("state"), 3) and T("state", u2)["mode"], "合言葉を作り直すと、前のURLは使えなくなる"); R(on=False); ok(until(lambda: not I()["up"]) and until(lambda: "つながっていません" in T("state", u2), 3), "オフにすると切れる")
# --- 販売への影響
call("POST", "/api/admin/lane", {"i": 0, "stock": 3}, A); P("again"); until(lambda: V()["l"] == 3); P("allow"); P("run", id=mid, loops=100); s = st(U); r = call("POST", "/api/buy", {"lane": 0, "price": 0, "p": s["lanes"][0]["p"]["name"], "rid": "z1"}, U); ok(r["_s"] == 200 and until(lambda: st(U)["lanes"][0]["stock"] == 2) and V()["m"] == 1, "マクロの途中でも、商品は出る。マクロも続く")
ok("Traceback" not in p.text(), "エラーが出ていない"); print("全部合格")
