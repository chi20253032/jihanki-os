#!/usr/bin/env python3
"""5.2の画面（続きの会話、見た目、お絵かき、広場、自作イベント）を、本物のOSにつないで試す。本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8390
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
    # 続きの会話
    say(a, "2列を止めて"); yes(a); pw1(); has(a, "できました"); ok(not st()["lanes"][1]["on"], "AIで2列を止める")
    say(a, "1列も"); yes(a); a.wait_for_timeout(1500); ok(not st()["lanes"][0]["on"], "「1列も」で、同じことを続けられる")
    ok("また出せる" in say(a, "やっぱり戻して"), "「やっぱり戻して」で、直前のことを戻す"); yes(a); a.wait_for_timeout(1500); ok(st()["lanes"][0]["on"] and not st()["lanes"][1]["on"], "戻すのは、直前の1つだけ")
    say(a, "2列を動かして"); yes(a); a.wait_for_timeout(1500); t = say(a, "平日の夜10時半に全部止めて"); ok("月火水木金曜 22:30" in t and "全部の列を止めます" in t, "言葉から予定を読む: " + t.replace("\n", " ")[:60]); yes(a); a.wait_for_timeout(1500); p = st()["plans"]; ok(p[0]["at"] == "22:30" and p[0]["week"] == [0, 1, 2, 3, 4] and p[0]["v"] == "all", "確認してから予定に入れる")
    say(a, "取り消して"); yes(a); a.wait_for_timeout(1500); ok(st()["plans"] == [], "作った予定を、言葉で取り消す"); t = say(a, "毎朝7時に「おはよう」と知らせて"); ok("毎日 07:00" in t and "おはよう" in t, "お知らせの予定も言葉で作れる"); ok("何をしますか" not in say(a, "むぎ茶あと何本"), "ふつうの質問は予定にしない")
    # 見た目
    def app(k):
        if not a.query_selector("#home"):
            if a.query_selector("#back"): a.click("#back")
            else: a.click('nav button[data-v="admin"]')
        a.wait_for_selector("#home"); a.wait_for_timeout(900); a.click('.app[data-a="%s"]' % k); a.wait_for_timeout(1000)
    app("look"); a.click("#ln"); a.fill('#lk [name="n"]', "夏"); a.click('[data-k="bg"][data-v="sea"]'); a.click('[data-k="btn"][data-v="square"]'); a.click('[data-k="fx"][data-v="rocket"]'); a.wait_for_timeout(1500); a.screenshot(path=SHOT / "look.png"); a.click("#lk .btn:not([type])"); has(a, "いま使っています"); ok(st()["looks"][0]["bg"] == "sea" and a.evaluate("document.documentElement.dataset.btn") == "square", "見た目を作ると、すぐ変わる")
    c.wait_for_function("()=>document.documentElement.dataset.btn==='square'", timeout=20000); ok(True, "ほかの人の画面も変わる")
    # お絵かき
    a.click('[data-p="1"]'); a.wait_for_selector("#cv"); a.wait_for_timeout(500); r = a.locator("#cv").bounding_box(); a.click('.pl [data-c="2"]'); a.click('[data-w="2"]'); a.mouse.move(r["x"] + 60, r["y"] + 60); a.mouse.down(); a.mouse.move(r["x"] + 240, r["y"] + 200, steps=12); a.mouse.move(r["x"] + 80, r["y"] + 220, steps=12); a.mouse.up(); a.screenshot(path=SHOT / "paint.png"); a.click("#ps1"); has(a, "絵があります"); x = (d / "data/art/1.txt").read_text(); ok(x.startswith("22") and len(x) > 30, "ラベルに描いた絵が保存される")
    c.wait_for_timeout(6000); ok(c.evaluate("performance.getEntriesByType('resource').some(x=>x.name.includes('/api/art?id=1'))"), "ほかの人のボトルにも絵が付く"); c.wait_for_timeout(1500); c.screenshot(path=SHOT / "art.png")
    # 出る瞬間を覚える
    app("build"); a.click('[data-fl="0"]'); a.wait_for_selector("#f1"); a.click("#f1"); a.wait_for_timeout(700); a.click("#f2"); has(a, "覚えました"); f = st()["lanes"][0]["fall"]; ok(300 < f < 5000, "「今落ちた」で、画面の動きを本物に合わせる（%dms）" % f)
    call("POST", "/api/admin/lane", {"i": 0, "on": True, "stock": 5}, A); a.click('nav button[data-v="shop"]'); a.wait_for_timeout(5000); hold(a); has(a, "をどうぞ"); ok(sold() >= 1 and not a.errs, "打ち上げの動きと、覚えた時間でも、ちゃんと出る %s" % a.errs); a.click("#got button")
    # 広場
    c.click('nav button[data-v="me"]'); c.wait_for_selector("#bf"); c.fill("#bf input", "おやつあるよ"); c.click("#bf button"); has(c, "おやつあるよ"); a.wait_for_function("()=>document.querySelector('#evb')?.innerText.includes('おやつあるよ')", timeout=20000); ok(True, "伝言が、ほかの人の画面に出る")
    c.fill("#af input", "カルピス"); c.click("#af button"); a.click('nav button[data-v="me"]'); a.wait_for_selector("[data-lk]"); a.click("[data-lk]"); has(a, "2人がほしい"); ok(True, "ほしいを押す")
    td = time.gmtime(time.time() + 9 * 3600); c.wait_for_selector("#b1"); c.select_option("#b2", str(td.tm_mday)); c.wait_for_timeout(700); c.select_option("#b1", str(td.tm_mon)); c.wait_for_timeout(1500); c.click('nav button[data-v="shop"]'); has(c, "誕生日おめでとう"); ok(not a.evaluate("document.body.innerText.includes('誕生日おめでとう')"), "誕生日の人だけ、お祝いになる"); c.wait_for_timeout(2500); c.screenshot(path=SHOT / "bday.png")
    # 自分で作ったイベント
    w = time.gmtime(time.time() + 9 * 3600 + 130); EV = {"n": "ジュース会", "m": "かんぱーい", "day": time.strftime("%Y-%m-%d", w), "at": time.strftime("%H:%M", w), "count": True, "fw": False, "every": False}; app("event"); a.click("#en"); [a.fill('#ef2 [name="%s"]' % k, EV[k]) for k in ("n", "m", "day", "at")]; a.click('#ef2 [name="fw"]'); a.click("#ef2 .btn:not([type])"); a.wait_for_timeout(1500); ok(st()["events"][0]["n"] == "ジュース会" and not st()["events"][0]["fw"], "イベントを画面から作る")
    c.wait_for_function("()=>document.querySelector('#ny').innerText.includes('ジュース会まで')", timeout=20000); ok(True, "ほかの人の画面にも、残り時間が出る"); c.wait_for_function("()=>document.querySelector('#ny').classList.contains('zero')", timeout=180000); ok("かんぱーい" in c.inner_text("#ny"), "時刻になると、決めたことばが出る"); c.wait_for_timeout(1500); c.screenshot(path=SHOT / "own.png"); c.click("#ncl"); a.click("#ncl")
    app("event"); a.click('[data-e="hallo"]'); a.wait_for_timeout(3000); ok("ハロウィン" in a.inner_text("#evb") and "ハロウィン" not in c.inner_text("#evb"), "季節のイベントを、管理者の画面だけで試せる")
    ok(not a.errs and not c.errs, "画面のエラーなし %s" % (a.errs + c.errs))
    print("\n画面: 全部OK（%d項目）" % run.n)
