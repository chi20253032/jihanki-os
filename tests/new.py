#!/usr/bin/env python3
"""5.0の画面（AI、年越し、予定、据え置き）を、本物のOSにつないで試す。本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8370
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
    b = pw.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--host-resolver-rules=MAP 192.168.4.1:80 127.0.0.1:%d" % PORT])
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
    # AI
    def say(g, t):
        if not g.query_selector("#cf"): g.click('nav button[data-v="ai"]'); g.wait_for_selector("#cf"); g.wait_for_timeout(800)
        g.fill("#cf input", t); g.press("#cf input", "Enter"); g.wait_for_function("()=>!document.querySelector('.dots')"); g.wait_for_timeout(300); return g.evaluate("[...document.querySelectorAll('.msg')].pop().innerText")
    ok("止めます" in say(a, "2列を止めて") and call("GET", "/api/state")["lanes"][1]["on"], "AIは、確認するまで動かさない")
    a.click('.acts [data-b="0"]')
    a.wait_for_selector("dialog input[type=password]"); a.fill("dialog input[type=password]", "secret1"); a.click("dialog button:not([type])"); has(a, "できました"); ok(not call("GET", "/api/state")["lanes"][1]["on"], "管理者のパスワードを確かめてから、AIで列を止める")
    ok("管理者だけ" in say(c, "2列を動かして") and not call("GET", "/api/state")["lanes"][1]["on"], "ほかの人は、AIでも管理の操作はできない"); say(a, "2列を動かして"); a.click('.acts [data-b="0"]'); has(a, "できました"); ok(call("GET", "/api/state")["lanes"][1]["on"], "AIで列を動かす")
    ok("<img" in say(c, "<img src=x onerror=1>") or not c.query_selector(".msg img"), "変な言葉を入れても、画面が壊れない")
    ok("ちゃ" in say(a, "てんちょの気まぐれ") or a.query_selector(".acts"), "分からない言葉には、候補を出す"); a.click(".wrong"); a.click('#dlg [data-k="pick"]'); a.wait_for_timeout(800); say(a, "てんちょの気まぐれ"); ok(json.loads((d / "data/ai.json").read_text())["ex"] == [["てんちょの気まぐれ", "pick"]] and "どうですか" in a.evaluate("[...document.querySelectorAll('.msg')].pop().innerText"), "教えると覚えて、次から分かる"); a.screenshot(path=SHOT / "ai.png")
    # 検索、予定、本体づくりから組み立てへ
    a.click('nav button[data-v="admin"]'); a.wait_for_selector("#fnd"); a.fill("#fnd", "前の版"); a.wait_for_timeout(200); a.click('#fr [data-go="update"]'); has(a, "今の版"); a.click("#back"); a.wait_for_selector("#home"); ok(True, "検索から、その設定へ飛ぶ")
    a.wait_for_timeout(700); a.click('.app[data-a="plan"]'); a.wait_for_selector("#pn0"); a.click("#pn0"); a.fill('#pf2 [name="at"]', "22:15"); a.select_option('#pf2 [name="do"]', "say"); a.fill('#pf2 [name="v"]', "そろそろ寝る"); a.click("#pf2 .btn:not([type])"); has(a, "そろそろ寝る"); ok(json.loads((d / "data/state.json").read_text())["plans"][0]["at"] == "22:15", "予定を画面から作る"); a.click("[data-p]"); a.click("#pd"); a.wait_for_timeout(1200); ok(json.loads((d / "data/state.json").read_text())["plans"] == [], "予定を画面から消す")
    a.click("#back"); a.wait_for_selector("#home"); a.wait_for_timeout(700); a.click('.app[data-a="make"]'); a.wait_for_selector('[data-k="s16"]', state='attached'); a.wait_for_timeout(1500); a.evaluate("document.querySelectorAll('details').forEach(x=>x.open=true)"); a.click('[data-k="s16"]'); a.wait_for_selector("#yes"); a.click("#yes"); has(a, "真ん中を決める"); a.wait_for_timeout(600); a.click("[data-m]"); run._until(lambda: P.text().count("SERVO 2 1450000") >= 2); ok(True, "配線が終わったら、そのままサーボを試せる")
    # 据え置き画面
    c.click('nav button[data-v="shop"]'); c.evaluate("localStorage.kiosk='1'"); c.reload(); c.wait_for_function("()=>!document.querySelector('#kio').hidden", timeout=40000); c.wait_for_timeout(1500); c.screenshot(path=SHOT / "kio.png"); ok(":" in c.inner_text("#kc"), "据え置き画面に、時計と商品が出る")
    c.mouse.click(190, 400); c.wait_for_timeout(400); ok(c.evaluate("document.querySelector('#kio').hidden"), "さわると、いつもの画面で選べる"); c.evaluate("localStorage.removeItem('kiosk')"); c.reload(); c.wait_for_selector("#hold")
    # 年越し。2台の時計がそろっているか
    put(3); shift(62); a.bring_to_front(); a.reload(); c.reload(); num = lambda g: g.evaluate("(document.querySelector('.nyn')||{}).textContent||''")
    for g in (a, c): g.wait_for_function("()=>{const n=document.querySelector('.nyn');return n&&+n.textContent<50}", timeout=60000)
    t = [(int(num(a)), int(num(c)), (NY - (time.time() + json.loads((d / 'data/config.json').read_text())['shift']))) for _ in range(3)]; ok(all(abs(x - y) <= 1 and abs(x - z) < 2.6 for x, y, z in t), "2台の残り時間が、自販機の時計とそろう %s" % [(x, y, round(z, 1)) for x, y, z in t])
    a.click("#ncl"); a.wait_for_timeout(500); hold(a); has(a, "をどうぞ"); ok(sold() == 1, "カウントダウンをとじれば、いつもどおり商品が出る")
    c.bring_to_front(); c.wait_for_function("()=>document.querySelector('#ny').className.includes('zero')", timeout=90000); ok("2027" in c.inner_text("#ny") and "ひつじ" in c.inner_text("#ny"), "0時に、新年のあいさつが出る")
    c.wait_for_timeout(6000); c.screenshot(path=SHOT / "zero.png"); c.click("#ncl"); c.wait_for_timeout(400); ok(c.evaluate("document.querySelector('#ny').hidden"), "とじると、お正月の自販機になる")
    call("POST", "/api/admin/settings", {"event": False}, A); c.wait_for_timeout(6000); ok(c.evaluate("document.querySelector('#evb').hidden"), "イベントを切ると、飾りもお知らせも消える")
    ok(not a.errs and not c.errs, "画面のエラーなし %s" % (a.errs + c.errs))
    print("\n画面: 全部OK（%d項目）" % run.n)
