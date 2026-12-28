#!/usr/bin/env python3
"""Switchの画面を見る機能（relay/src/screen.html と look / play_look）を、偽のボードと偽の自販機で試す。
RELAY=miniflareとwsの入ったフォルダ python3 tests/screen.py"""
import base64, hashlib, io, json, os, pathlib, re, shutil, subprocess, sys, time, urllib.error, urllib.request
from PIL import Image
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent; R = os.environ["RELAY"]; PORT = os.environ.get("RELAY_PORT", "8477"); B = "http://127.0.0.1:" + PORT; bad = 0
def ok(x, n):
    global bad
    print("OK" if x else "NG", n, flush=True); bad += not x
shutil.copy(ROOT / "tests/relay.mjs", R + "/relay.mjs")
q = subprocess.Popen(["node", R + "/relay.mjs", PORT], stdout=subprocess.PIPE, text=True, env={**os.environ, "RELAY_SRC": str(ROOT / "relay/src/index.js")}); assert "READY" in q.stdout.readline()
KEY = "ab" * 24; ID = base64.urlsafe_b64encode(hashlib.sha256((KEY + ":screen").encode()).digest()).decode()[:24]
(pathlib.Path(R) / "pico.mjs").write_text('''import W from 'ws';const w=new W('ws://127.0.0.1:%s/pico/%s',{headers:{'x-nonce':'0'.repeat(32)}});w.on('open',()=>console.log('UP'));
w.on('message',m=>{const[,n,...b]=String(m).split(' ');if(m=='pong')return;const c=JSON.parse(b.join(' '));console.log(c.do);w.send(JSON.stringify({n:+n,r:c.do==='play'?{running:{sec:/long/.test(c.text)?60:1}}:{note:'マクロが終わりました',running:null,link:'つながっています'}}))});''' % (PORT, hashlib.sha256(KEY.encode()).hexdigest()))
def get(p, h={}):
    try:
        with urllib.request.urlopen(urllib.request.Request(B + p, headers=h)) as f: return f.status, f.read().decode(), dict(f.headers)
    except urllib.error.HTTPError as e: return e.code, "", dict(e.headers)
def call(name, **a):
    r = urllib.request.Request(B + "/mcp/" + KEY, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}).encode(), {"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())["result"]
img = lambda r: [Image.open(io.BytesIO(base64.b64decode(c["data"]))) for c in r["content"] if c["type"] == "image"]
def until(f, n=20):
    t = time.time()
    while time.time() - t < n:
        if f(): return True
        time.sleep(.3)
    return False
try:
    s, h, H = get("/screen"); ok(s == 200 and "frame-ancestors 'none'" in H["content-security-policy"], "ページが開き、守りの設定が付いている")
    ok(get("/mcp/" + KEY)[0] == 405 and get("/mcp/" + KEY, {"accept": "text/event-stream"})[0] == 405 and get("/mcp/" + KEY, {"accept": "text/html"})[0] == 200, "Claude用のURLは、ブラウザで開いたときだけページになる")
    ok(get("/eye/" + ID)[0] == 426 and get("/eye/" + ID, {"upgrade": "websocket", "connection": "Upgrade", "sec-websocket-key": "x" * 22 + "==", "sec-websocket-version": "13", "origin": "https://evil.example"})[0] == 403 and get("/eye/x")[0] == 404, "別のサイトからは画面につなげない")
    b = get("/brave-start.bat")[1]; e = get("/brave-stop.bat")[1]
    ok("msedge" not in (b + e).lower() and "chrome.exe" not in (b + e).lower() and b.count("brave.exe") == 3 and "https://127.0.0.1:%s/screen" % PORT in b and ID not in b and KEY not in b and "\r\n" in b and "\\\\" not in b, "設定ファイルはBraveだけを使い、合言葉は入っていない")
    r = call("look"); ok(r["isError"] and "届いていません" in r["content"][0]["text"], "ページが動いていないときは、そう伝える")
    with sync_playwright() as p:
        br = p.chromium.launch(args=["--use-fake-device-for-media-stream=device-count=1,fps=60", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        er = []
        c1 = br.new_context(viewport={"width": 1280, "height": 720}); a = c1.new_page(); a.on("pageerror", lambda e: er.append(str(e))); a.on("console", lambda m: m.type == "error" and er.append(m.text))
        a.goto(B + "/screen"); a.fill("#u", "https://x/mcp/1"); a.click("#ok"); ok("形がちがいます" in a.inner_text("dialog"), "まちがったURLは断る"); a.screenshot(path="/tmp/s1.png")
        a.fill("#u", B + "/mcp/" + KEY); a.click("#ok"); a.click("[data-r=src]"); a.wait_for_selector("[data-i]"); time.sleep(.5); ok(call("look")["isError"], "ふつうのカメラは、選ぶまで見せない"); a.screenshot(path="/tmp/s2.png")
        a.click("[data-i='0']"); ok(until(lambda: "見えます" in a.inner_text("#s1")), "選ぶと始まる")
        ok(KEY not in a.evaluate("JSON.stringify(localStorage)") and ID in a.evaluate("JSON.stringify(localStorage)"), "保存するのは、見るだけの合言葉")
        t = time.time(); r = call("look"); i = img(r); t = time.time() - t; W = a.evaluate("[v.videoWidth,v.videoHeight,vt.getSettings().frameRate]"); print("  ", W, "%.2f秒" % t, r["content"][-1]["text"], len(r["content"][0].get("data", "")))
        ok(len(i) == 1 and list(i[0].size) == W[:2] and i[0].convert("L").getextrema()[1] > 50, "写真が、映像と同じ大きさで届く"); ok(W[1] >= 1080, "上限なしで、いちばん大きい画質を選ぶ")
        i = img(call("look", times=3, gap=.4)); ok(len(i) == 3 and len({x.tobytes() for x in i}) == 3, "続けて3枚撮れて、全部ちがう瞬間")
        i = img(call("look", area=[50, 50, 75, 75])); ok(len(i) == 1 and i[0].size[0] >= 960 and call("look", area=[50, 50, 40, 60])["isError"], "一部だけを大きく見られる")
        r = call("play_look", text="A 0.1"); ok("つながっていません" in r["content"][0]["text"], "自販機が無いときは動かさない")
        pi = subprocess.Popen(["node", R + "/pico.mjs"], stdout=subprocess.PIPE, text=True); assert "UP" in pi.stdout.readline(); time.sleep(.5)
        t = time.time(); r = call("play_look", text="A 0.1", wait=0); t = time.time() - t; print("   1秒の手順に %.2f秒" % t); ok(len(img(r)) == 1 and "終わりました" in r["content"][-1]["text"] and t < 1.6, "押して、終わったあとの画面が1回で届く。むだに待たない"); L = [pi.stdout.readline().strip() for _ in range(2)]
        t = time.time(); r = call("play_look", text="long"); L.append(pi.stdout.readline().strip()); ok(not img(r) and "look" in r["content"][0]["text"] and time.time() - t < 1 and L == ["play", "state", "play"], "長い手順は、動かし始めてすぐ返る")
        c2 = br.new_context(viewport={"width": 390, "height": 800}, user_agent="Mozilla/5.0 (Linux; Android 15) Chrome/140 Mobile", is_mobile=True, has_touch=True); f = c2.new_page(); f.on("pageerror", lambda e: er.append(str(e))); f.on("console", lambda m: m.type == "error" and er.append(m.text))
        f.goto(B + "/screen#" + ID); ok(until(lambda: f.evaluate("v.videoWidth") > 0 and "映しています" in f.inner_text("#s1"), 25), "スマホに、同じ画面が映る"); ok("#" not in f.url, "合言葉はアドレスから消える")
        until(lambda: f.evaluate("v.videoWidth") == W[0], 15); print("   スマホ側", f.evaluate("[v.videoWidth,v.videoHeight]")); ok(f.evaluate("v.videoWidth") == W[0], "スマホ側も小さくしない"); time.sleep(1.5); f.screenshot(path="/tmp/s3.png")
        ok(len(img(call("look"))) == 1, "スマホで見ながらでも、写真が届く")
        a.click("#set"); time.sleep(.3); a.screenshot(path="/tmp/s4.png"); a.click("#x")
        a.evaluate("ws.close()"); ok(until(lambda: "見えます" in a.inner_text("#s1") and not call("look")["isError"], 10), "切れても、自分でつなぎ直す")
        a.reload(); ok(until(lambda: "見えます" in a.inner_text("#s1")) and len(img(call("look"))) == 1, "次に開いたときは、何も押さずに始まる")
        ok(until(lambda: "映しています" in f.inner_text("#s1"), 25), "パソコンを開き直しても、スマホの映像が戻る")
        a.close(); ok(until(lambda: "つながっていません" in f.inner_text("#s1")) and call("look")["isError"], "ページを閉じると、見えなくなる")
        ok(not er, "画面のエラーなし"); er and print(er); br.close(); pi.terminate()
finally: q.terminate()
print("画面: 全部OK" if not bad else "画面: NG %d" % bad); sys.exit(bool(bad))
