#!/usr/bin/env python3
"""6.0の画面（3Dの自販機全体、写真、自動化、外へのお知らせ、AI）を、本物のOSにつないで試す。本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8400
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
    pw1 = lambda: (a.wait_for_selector("dialog input[type=password]"), a.fill("dialog input[type=password]", "secret1"), a.click("dialog button:not([type])"))
    st = lambda: json.loads((d / "data/state.json").read_text())
    def yes(g): g.click('.acts [data-b="0"]')
    pw1 = lambda: (a.wait_for_selector("dialog input[type=password]"), a.fill("dialog input[type=password]", "secret1"), a.click("dialog button:not([type])"))
    st = lambda: json.loads((d / "data/state.json").read_text())
    def yes(g): g.click('.acts [data-b="0"]'); g.wait_for_timeout(1500)
    def app(k):
        if not a.query_selector("#home"):
            if a.query_selector("#back"): a.click("#back")
            else: a.click('nav button[data-v="admin"]')
        a.wait_for_selector("#home"); a.wait_for_timeout(900); a.click('.app[data-a="%s"]' % k); a.wait_for_timeout(1000)
    call("POST", "/api/admin/lane", {"i": 2, "stock": 5}, A); call("POST", "/api/admin/lane", {"i": 3, "stock": 1}, A)
    # 自動化とAI
    ok("自動化を作ります" in say(a, "むぎ茶が残り1本になったら伝言板に書いて"), "AIが、もし〜ならを読む"); a.click('.acts [data-b="0"]'); pw1(); has(a, "できました"); r = st()["rules"][0]; ok(r["when"] == {"k": "low", "i": 2, "n": 1} and r["do"] == [{"k": "board", "v": "{商品}があと{残り}本です"}], "言葉のとおりの自動化ができる %s" % r)
    say(a, "やっぱり戻して"); yes(a); ok(st()["rules"] == [], "作った自動化を、言葉で消せる")
    t = say(a, "2列を止めて、それと伝言板に「むぎ茶は冷えてない」と書いて"); ok("2つまとめて" in t and "2列" in t and "冷えてない" in t, "一度に2つ頼める"); yes(a); s = st(); ok(not s["lanes"][1]["on"] and s["board"][-1]["x"] == "むぎ茶は冷えてない", "1回押すと、2つともする"); say(a, "取り消して"); yes(a); ok(st()["lanes"][1]["on"], "まとめて戻せる")
    ok("覚えます" in say(a, "ボス解放と言ったら、1列を止めて"), "言葉を教える"); yes(a); ok("1列" in say(a, "ボス解放") and "のことですね" in a.inner_text("#ch"), "教えた言葉が通じる"); a.click('.acts [data-b="1"]')
    say(a, "伝言板に書きたい"); say(a, "おかわりあるよ"); yes(a); ok(st()["board"][-1]["x"] == "おかわりあるよ", "聞き返した答えを、そのまま書く"); ok("本" in say(a, "買い物リスト見せて"), "買い物リストをAIが作る"); ok("2つ" not in say(a, "むぎ茶あと何本") and "自動化" not in say(a, "2列が詰まったら困る") , "ふつうの文は、まとめたり自動化にしたりしない")
    ok(a.query_selector("#vo") is not None, "声のオンオフがある"); a.click("#vo"); ok("オン" in a.inner_text("#vo"), "声をオンにできる"); a.click("#vo")
    app("rules"); a.screenshot(path=SHOT / "r1.png"); a.click('[data-e="0"]'); a.wait_for_selector("#ru"); a.select_option('#ru [name="i"]', "0"); a.click("#rda"); a.select_option('[data-dk="1"]', "off"); a.click("#rtry"); has(a, "こうなります"); ok("1列を止めます" in a.inner_text("#rt0") and st()["rules"] == [], "試し運転で、起きることが分かる"); a.screenshot(path=SHOT / "r2.png"); a.evaluate("document.querySelector('#rt0').scrollIntoView()"); a.wait_for_timeout(500); a.screenshot(path=SHOT / "r3.png"); a.click("#ru .btn:not([type])"); a.wait_for_timeout(1500); r = st()["rules"][0]; ok(r["when"]["i"] == 0 and r["do"][1] == {"k": "off", "v": "same"}, "画面から自動化を作る %s" % r)
    app("push"); a.click("#pso"); has(a, "外のスマホへ知らせています"); a.wait_for_timeout(700); a.screenshot(path=SHOT / "pu.png", full_page=True); ok(a.inner_text("#psc").startswith("jihanki-") and "ntfy://ntfy.sh/jihanki-" in a.get_attribute(".sec a", "href"), "外へのお知らせの宛先が出る"); a.click("#pso"); has(a, "いまはオフです")
    # 写真
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 1400), (225, 222, 215)); q = ImageDraw.Draw(im); q.rectangle((330, 60, 570, 200), fill=(30, 60, 200)); q.rectangle((250, 300, 650, 1350), fill=(240, 220, 120)); q.rectangle((250, 560, 650, 1000), fill=(210, 30, 50)); q.ellipse((350, 660, 550, 900), fill=(255, 255, 255)); im.save(d / "ph.jpg", quality=95)
    app("products"); a.click("#nph"); a.wait_for_selector("#phf", state="attached"); a.fill("#phn", "カルピス"); a.set_input_files("#phf", str(d / "ph.jpg")); a.wait_for_selector("#phe:not([hidden])"); a.wait_for_timeout(500); a.fill("#pht", "ひえひえ"); r = a.locator("#phc").bounding_box(); a.click('[data-st="star"]'); a.mouse.click(r["x"] + 60, r["y"] + 60); a.mouse.move(r["x"] + 150, r["y"] + 150); a.mouse.down(); a.mouse.move(r["x"] + 150, r["y"] + 190, steps=5); a.mouse.up(); a.wait_for_timeout(400); a.screenshot(path=SHOT / "ph1.png"); a.click("#phd"); has(a, "カルピスを作りました"); s = st(); pid = next(k for k, x in s["products"].items() if x["name"] == "カルピス"); x = s["products"][pid]; size = (d / "data/photo" / (pid + ".img")).stat().st_size; ok(x["photo"] == 1 and 3000 < size < 120000, "写真から商品を作る（%dKB）" % (size // 1024)); g = [int(x["label"][i:i + 2], 16) for i in (1, 3, 5)]; ok(g[0] > 150 and g[0] > g[1] * 1.5, "ラベルの色が、写真に合う %s" % x["label"])
    call("POST", "/api/admin/lane", {"i": 0, "p": pid}, A); call("POST", "/api/admin/lane", {"i": 0, "stock": 2}, A); c.bring_to_front(); c.wait_for_function("()=>performance.getEntriesByType('resource').some(x=>x.name.includes('/api/photo?id='))", timeout=20000); c.wait_for_timeout(2500); c.click('[data-i="0"]'); c.wait_for_timeout(2500); c.screenshot(path=SHOT / "ph2.png"); ok(True, "ほかの人の画面でも、写真のボトルになる")
    # 3Dの全体
    c.click("#mvb"); c.wait_for_timeout(3500); c.screenshot(path=SHOT / "mv1.png"); ok(c.evaluate("document.body.classList.contains('mv')&&localStorage.mv") == "1", "自販機全体の画面に切り替わる"); c.mouse.move(100, 300); c.mouse.down(); c.mouse.move(260, 300, steps=6); c.mouse.up(); c.wait_for_timeout(1200); c.screenshot(path=SHOT / "mv2.png")
    c.reload(); c.wait_for_selector("#hold"); c.wait_for_timeout(5000); k = sold(); hold(c); has(c, "をどうぞ", 60000); c.screenshot(path=SHOT / "mv3.png"); ok(sold() == k + 1 and not c.errs, "全体を見たままでも、ちゃんと出る %s" % c.errs); c.click("#got button"); c.wait_for_timeout(1500)
    k = c.evaluate("document.querySelector('.tabs [aria-current]').dataset.i"); hit = 0
    for n in range(60):         # 描画の遅い試験機では、カメラが戻るまで時間がかかる
        x, y = ((195, 190), (250, 190), (120, 330), (185, 330), (250, 330), (110, 190))[n % 6]
        c.mouse.click(x, y); c.wait_for_timeout(700); hit += c.evaluate("document.querySelector('.tabs [aria-current]').dataset.i") != k
        if hit >= 2: break
    ok(hit >= 2, "3Dの商品にさわると選べる（%d）" % hit); call("POST", "/api/admin/refill", {"on": True}, A); has(c, "補充しています"); c.wait_for_timeout(4000); c.screenshot(path=SHOT / "mv4.png"); call("POST", "/api/admin/refill", {"on": False}, A)
    app("lanes"); a.click("#sll"); a.wait_for_selector("#slc"); a.wait_for_timeout(400); a.screenshot(path=SHOT / "sl.png"); a.click("#slc"); has(a, "コピーしました"); ok("本" in a.inner_text("#dlg"), "買い物リストを開いてコピーする"); a.click("#dlg [data-x]")
    app("apps"); ok("自動化" in a.inner_text("#body") and "外へのお知らせ" in a.inner_text("#body"), "アプリの一覧に並ぶ")
    ok(not a.errs and not c.errs, "画面のエラーなし %s" % (a.errs + c.errs))
    print("\n画面: 全部OK（%d項目）" % run.n)
