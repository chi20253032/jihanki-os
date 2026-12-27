#!/usr/bin/env python3
"""7.0の画面（コントローラー、緊急停止、マクロ、Claudeとつなぐ、AI）を、本物のOSにつないで試す。本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright と、firmware/unix を入れたMicroPython = 環境変数 MICROPYTHON）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8480
SHOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
import calendar
NY = calendar.timegm((2027, 1, 1, 0, 0, 0)) - 9 * 3600
CF = {"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": 2, "test": True, "servo_hold": 1}
(d / "data/config.json").write_text(json.dumps(CF))
import atexit
P = run.Pico(d); atexit.register(lambda: P.p.poll() is None and P.kill()); P.boot()
A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]
call("POST", "/api/register", {"name": "こども", "pw": "secret2"})
stock = lambda i=0: json.loads((d / "data/state.json").read_text())["lanes"][i]["stock"]
sold = lambda: P.text().count("SERVO 2 1048888")
def put(n, i=0): call("POST", "/api/admin/lane", {"i": i, "stock": n}, A)
def off(): call("POST", "/api/admin/reboot", {}, A)
put(1); put(4, 1)
with sync_playwright() as pw:
    # 3Dは切る。試験機では3Dを全部CPUで描くので、0.5秒より長く画面が止まり、安全のための停止が先に働いてしまう
    b = pw.chromium.launch(args=["--disable-gpu", "--disable-3d-apis", "--host-resolver-rules=MAP 192.168.4.1:80 127.0.0.1:%d" % PORT])
    def user(name, pass_):
        c = b.new_context(viewport={"width": 390, "height": 844}); g = c.new_page(); g.errs = []; g.on("pageerror", lambda e: g.errs.append(str(e)))
        g.goto("http://127.0.0.1:%d/" % PORT); g.wait_for_selector("#hold")
        g.evaluate("""async([n,p])=>{const s=await(await fetch('/api/state')).json();const r=await fetch('/api/login',{method:'POST',headers:{'X-Jihanki':s.token},body:JSON.stringify({name:n,pw:p})});if(!r.ok)throw new Error(await r.text())}""", [name, pass_])
        g.reload(); g.wait_for_selector("#hold"); g.wait_for_function("document.querySelector('#hold span').textContent.includes('長押し')"); return g
    def hold(g):
        g.bring_to_front(); 
        try: g.wait_for_function("()=>!document.querySelector('#hold').disabled&&document.querySelector('#got').hidden", timeout=60000)
        except Exception: print("--- 押せない:", g.evaluate("[document.querySelector('#hold').outerHTML.slice(0,300),document.querySelector('#got').hidden,document.querySelector('#toast').textContent,localStorage.rsv||'',document.hidden]"), call("GET", "/api/state")["busy"], g.errs if hasattr(g, "errs") else "", P.text()[-600:]); raise
        g.evaluate("()=>{window.P=[];for(const k of ['pointerdown','pointerup','pointercancel','blur'])document.querySelector('#hold').addEventListener(k,e=>P.push(k+Math.round(performance.now())));new MutationObserver(()=>P.push('描き直し'+Math.round(performance.now()))).observe(document.querySelector('#shop'),{childList:true})}")
        x = g.locator("#hold").bounding_box(); g.mouse.move(x["x"] + 60, x["y"] + 30); g.mouse.down(); g.wait_for_timeout(900); g.wait_for_function("()=>!document.querySelector('#hold.press')", timeout=20000); g.mouse.up()       # 描画の遅い試験機でも、長押しが終わるまで待つ
    def done(g, ms=60000): g.wait_for_function("()=>localStorage.rsv===undefined&&document.querySelector('#away').hidden", timeout=ms); g.wait_for_timeout(1500)
    _has = lambda g, s, ms: g.wait_for_function("s=>document.body.innerText.includes(s)", arg=s, timeout=ms)
    def has(g, s, ms=30000):
        try: _has(g, s, ms)
        except Exception: print("--- 無い:", s, "/", g.inner_text("body")[:500].replace("\n", "|"), "/", g.evaluate("[document.querySelector('#toast').textContent,document.querySelector('#got').innerText,localStorage.rsv||'',JSON.stringify(window.P||0)]"), sold(), getattr(g, "errs", "")); raise
    def shift(left):
        (d / "data/config.json").write_text(json.dumps({**CF, "shift": int(NY - left - time.time())})); P.kill(); P.boot()
    import time
    a, c = user("おや", "secret1"), user("こども", "secret2")
    pw1 = lambda p="secret1": (a.wait_for_selector("dialog[open] input[type=password]"), a.fill("dialog[open] input[type=password]", p), a.click("dialog[open] button:not([type])"))
    V = lambda: call("GET", "/api/pad", sid=A)
    def until(f, s=10):
        for _ in range(s * 20):
            if f(): return True
            a.wait_for_timeout(50)
        return False
    def app(k):
        if not a.query_selector("#home"):
            if a.query_selector("#back"): a.click("#back")
            else: a.click('nav button[data-v="admin"]')
        a.wait_for_selector("#home"); a.wait_for_timeout(900); a.click('.app[data-a="%s"]' % k); a.wait_for_timeout(1000)
    app("pad"); has(a, "つないでいません"); ok(a.query_selector("#estop") is None, "使っていない間は、緊急停止を出しっぱなしにしない"); a.click("#lk1"); pw1(); a.wait_for_selector("#pa"); ok(a.is_visible("#estop") and not a.is_visible("#p3"), "つながると、緊急停止が出る。許可の前はボタンを出さない")
    ok(c.evaluate("async()=>(await(await fetch('/api/state')).json()).pad") is None and c.query_selector("#estop") is None, "一般の人の画面には出ない")
    a.click("#pa"); a.wait_for_selector("#p3:not([hidden])"); a.wait_for_timeout(1200); a.screenshot(path=SHOT / "pad.png")
    def down(q): x = a.locator(q).bounding_box(); a.mouse.move(x["x"] + x["width"] / 2, x["y"] + x["height"] / 2); a.mouse.down(); return x
    down('.pb[data-k="A"]'); ok(until(lambda: "A" in V()["b"]), "Aをさわると、Aが押される"); a.wait_for_timeout(1500); ok("A" in V()["b"], "さわっている間は、ずっと押す"); a.mouse.up(); ok(until(lambda: V()["b"] == []) and V()["m"] == 1, "はなすと、はなれる。許可は残る")
    x = down('.stk[data-s="0"]'); a.mouse.move(x["x"] + x["width"] - 6, x["y"] + x["height"] / 2, steps=4); ok(until(lambda: V()["s"][0] >= 95 and abs(V()["s"][1]) < 15), "スティックを右へ"); a.mouse.up(); ok(until(lambda: V()["s"] == [0, 0, 0, 0]), "はなすと、真ん中へ戻る")
    n = V()["hist"]; a.evaluate("()=>{const b=document.querySelector('.pb[data-k=B]'),o=t=>b.dispatchEvent(new PointerEvent(t,{pointerId:9,bubbles:true}));window.sent=[];const f=window.fetch;window.fetch=(u,o)=>{if(o&&o.body)sent.push(o.body);return f(u,o)};o('pointerdown');o('pointerup')}"); a.wait_for_timeout(700); s = a.evaluate("sent"); ok(any('"B"' in x for x in s) and '"halt"' in s[-1], "一瞬さわっただけでも、1回届く")
    down('.pb[data-k="A"]'); until(lambda: "A" in V()["b"]); a.context.set_offline(True); ok(until(lambda: V()["b"] == [] and V()["m"] == 0, 4), "通信が切れると、自販機の方ではなして待機に戻る"); a.mouse.up(); a.context.set_offline(False); a.wait_for_selector("#pa", timeout=20000)
    # マクロ
    a.click("#mn"); a.fill("#mf [name=n]", "ためし"); a.fill("#mf [name=x]", "Z 1"); a.click("#mtry"); a.wait_for_function("()=>document.querySelector('#mf .err').textContent.includes('1行目')"); ok(True, "まちがいの行を教える"); a.fill("#mf [name=x]", ""); a.click('#dlg [data-i="7"]'); a.click("#mtry"); a.wait_for_selector("#mt0 li"); a.screenshot(path=SHOT / "macro.png"); a.click("#mf button:not([type])"); has(a, "ためし"); ok(V()["macros"][0]["n"] == "ためし" and V()["run"] is None, "確かめてから保存する。保存しただけでは動かない")
    a.click("#pa"); a.wait_for_selector("[data-r]:not([disabled])"); a.click("[data-r]"); ok(until(lambda: any("ためし" in h["m"] for h in V()["hist"])), "ボタンで動かす")
    a.wait_for_function("()=>!document.querySelector('#ph')"); a.click("#p5 summary >> nth=0"); a.click('[data-tb="A"]'); ok(until(lambda: V()["turbo"] == ["A"]), "連射を選ぶ"); a.wait_for_timeout(1500); ok(a.is_visible('[data-tb="A"]'), "設定の折りたたみが、勝手に閉じない"); a.click('[data-tb="A"]')
    # 緊急停止
    a.click('nav button[data-v="shop"]'); a.wait_for_timeout(900); a.screenshot(path=SHOT / "es.png"); ok(a.is_visible("#estop"), "自販機の画面にも、緊急停止がある"); a.click("#estop"); ok(until(lambda: V()["stop"]), "どの画面からでも止まる。確認もパスワードもいらない"); a.click("#estop"); a.wait_for_selector("#pr")
    a.click("#pr"); a.wait_for_timeout(600); ok(V()["stop"] and not a.query_selector("dialog[open]"), "軽くさわっただけでは解けない"); a.wait_for_timeout(500); down("#pr"); a.wait_for_timeout(1800); a.mouse.up(); pw1(); ok(until(lambda: not V()["stop"]) and V()["m"] == 0, "長押しとパスワードで、待機に戻る")
    a.wait_for_selector("#pa"); a.click("#pa"); a.wait_for_selector("#pi"); a.keyboard.press("Escape"); a.wait_for_timeout(150); a.keyboard.press("Escape"); ok(until(lambda: V()["stop"]), "Escを2回でも止まる"); call("POST", "/api/admin/pad", {"do": "release"}, A); call("POST", "/api/admin/pad", {"do": "allow"}, A)
    # AI
    def say(g, t):
        if not g.query_selector("#cf"): g.click('nav button[data-v="ai"]'); g.wait_for_selector("#cf"); g.wait_for_timeout(800)
        g.fill("#cf input", t); g.press("#cf input", "Enter"); g.wait_for_function("()=>!document.querySelector('.dots')"); g.wait_for_timeout(300); return g.evaluate("[...document.querySelectorAll('.msg')].pop().innerText")
    ok("Aを3回押します" in say(a, "Aを3回押して"), "AIが、ボタンの頼みを読む"); a.click('.acts [data-b="0"]'); ok(until(lambda: any(h["m"] == "A 3回" for h in V()["hist"])), "確認してから押す"); until(lambda: V()["run"] is None); ok("2回動かします" in say(a, "マクロためしを2回"), "名前でマクロを呼ぶ"); ok("解除できません" in say(a, "緊急停止を解除して") and "止めました" not in say(a, "むぎ茶あと何本"), "AIは解除しない"); say(a, "緊急停止して"); ok(until(lambda: V()["stop"]), "AIに言っても止まる"); ok("緊急" not in say(c, "緊急停止して") , "一般の人のAIからは、さわれない")
    # Claudeとつなぐ
    app("relay"); has(a, "いまはオフです"); a.screenshot(path=SHOT / "relay.png", full_page=True); ok(a.get_attribute(".sec a", "href").startswith("https://deploy.workers.cloudflare.com/?url=https://github.com/chi20253032/jihanki-os"), "中継所を置くリンク"); a.fill("#rf input", "jihanki-relay.example.workers.dev/abc"); a.evaluate("document.querySelector('#rf').noValidate=true"); a.click("#rf .btn"); a.wait_for_timeout(500)
    if a.query_selector("dialog[open] input[type=password]"): pw1()
    a.wait_for_selector("#rk", timeout=20000); a.click("#rk"); a.wait_for_selector("#rk0 code"); ok(a.inner_text("#rk0").startswith("https://jihanki-relay.example.workers.dev/mcp/"), "Claude用のURLが出る")
    ok(not a.errs and not c.errs, "画面のエラーなし %s" % (a.errs + c.errs)); print("\n画面: 全部OK（%d項目）" % run.n)
