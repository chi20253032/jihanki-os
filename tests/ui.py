#!/usr/bin/env python3
"""本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright）。UI_PART=1,2 とすると、そのまとまり（1〜4）だけを試す。
管理のページは多いので、UI_PAGES=0/2 と 1/2 のように、手分けして開ける"""
import json, os, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = int(os.environ.get("PORT", 8350)); PART = {int(x) for x in os.environ.get("UI_PART", "1,2,3,4").split(",")}; HALF = os.environ.get("UI_HALF", "ab"); PG, OF = (int(x) for x in os.environ.get("UI_PAGES", "0/1").split("/"))
SHOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
(d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": int(os.environ.get("NOTICE", 6)), "test": True}))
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
        c = b.new_context(viewport={"width": 390, "height": 844}); c.set_default_timeout(90000); g = c.new_page(); g.errs = []; g.on("pageerror", lambda e: g.errs.append(str(e)))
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
    def has(g, s, ms=60000):
        try: _has(g, s, ms)
        except Exception: print("--- 無い:", s, "/", g.inner_text("body")[:500].replace("\n", "|"), "/", g.evaluate("[document.querySelector('#toast').textContent,document.querySelector('#got').innerText,localStorage.rsv||'',JSON.stringify(window.P||0)]"), sold(), getattr(g, "errs", "")); raise
    a, c = user("おや", "secret1"), user("こども", "secret2")
    if 1 in PART and "a" in HALF:       # 再起動と予約
        off(); has(a, "もうすぐ再起動します"); has(c, "もうすぐ再起動します"); ok(True, "再起動の前に、開いている全員に知らせる")
        hold(a); has(a, "予約しました"); P.p.wait(30); has(c, "再起動しています"); has(c, "あと"); hold(c); has(c, "予約:"); has(a, "再起動しています"); a.wait_for_timeout(700); a.screenshot(path=SHOT / "away.png"); ok(sold() == 0, "再起動中も予約できる")
        P.boot(); has(a, "が出ます"); a.wait_for_timeout(300); a.screenshot(path=SHOT / "count.png"); done(a); done(c)
        ok(sold() == 1 and stock() == 0, "最後の1本を2人が予約しても、出るのは1本だけ")
        ok(all(g.evaluate("localStorage.rsv===undefined") for g in (a, c)), "どちらの予約も片づく")
    if 1 in PART and "b" in HALF:       # 急に止まったとき、取り消し、古い予約
        Z = sold()
        put(5); a.wait_for_timeout(9000)
        P.kill(); has(a, "つなぎ直しています"); a.screenshot(path=SHOT / "lost.png"); hold(a); has(a, "予約:"); ctx = a.context; a.close(); P.boot(); a = ctx.new_page(); a.errs = []; a.on("pageerror", lambda e: a.errs.append(str(e))); a.goto("http://127.0.0.1:%d/" % PORT); has(a, "が出ます"); done(a); ok(sold() == Z + 1 and stock() == 4, "急に止まっても、画面を開き直しても、1本だけ出る")
        off(); has(a, "もうすぐ"); a.wait_for_timeout(300); hold(a); has(a, "予約:"); a.click("#rx"); P.p.wait(30); P.boot(); a.wait_for_timeout(9000); ok(sold() == Z + 1, "取り消した予約は出ない")
        off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); P.p.wait(30); P.boot(); a.wait_for_function("()=>{const b=document.querySelector('#got button');if(b&&!document.querySelector('#got').hidden&&b.textContent==='やめる'){b.click();return true}}", polling=50); done(a); a.wait_for_timeout(4000); ok(sold() == Z + 1, "数えている間に「やめる」で止まる")
        off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); a.evaluate("()=>{const r=JSON.parse(localStorage.rsv);r.at-=11*60e3;localStorage.rsv=JSON.stringify(r)}"); P.p.wait(30); P.boot(); done(a); ok(sold() == Z + 1 and a.evaluate("localStorage.rsv===undefined"), "10分たった予約は出ない")
    if 2 in PART:       # 予約のあとしまつと、ふつうの購入
        if 1 not in PART or "b" not in HALF: put(4)
        ctx = a.context; Z = sold()      # ここまでに出た本数
        # 予約が消えたあと、自販機の様子が何も変わらなくても、ボタンはまた押せる
        a.wait_for_timeout(9000); a.evaluate("()=>{localStorage.rsv=JSON.stringify({i:0,p:'x',price:0,uid:'x',at:Date.now()-11*60e3,rid:'old',sent:false})}"); a.reload(); a.wait_for_selector("#hold"); a.wait_for_function("()=>localStorage.rsv===undefined", timeout=20000); a.wait_for_timeout(1500)
        ok(a.evaluate("!document.querySelector('#hold').disabled"), "予約が消えたら、ボタンがすぐ押せるようになる")
        a2 = ctx.new_page(); a2.goto("http://127.0.0.1:%d/" % PORT); a2.wait_for_selector("#hold"); a.bring_to_front()
        off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); P.p.wait(30); P.boot(); done(a); done(a2); a2.close(); ok(sold() == Z + 1 and stock() == 3, "同じ人が画面を2枚開いていても、出るのは1本だけ")
        a.wait_for_function("document.querySelector('#got').hidden&&document.querySelector('#hold span').textContent.includes('長押しで')", timeout=40000); run._until(lambda: call("GET", "/api/state")["busy"] == ""); a.wait_for_timeout(5000); hold(a); has(a, "をどうぞ"); ok(sold() == Z + 2, "そのあとの普通の購入も動く")
        ok(not a.errs if hasattr(a, "errs") else True, "画面のエラーなし"); ok(not c.errs, "もう1人の画面もエラーなし")
    if 3 in PART:       # 管理のページ
        if 2 not in PART and not call("POST", "/api/buy", {"lane": 0, "price": 0, "p": call("GET", "/api/state")["lanes"][0]["p"]["name"], "rid": "u3"}, A).get("ok"): raise SystemExit("NG 下ごしらえの販売")     # 履歴がある画面を見る
        # 管理のページを全部開いて、エラーと旧い言葉がないかを見る
        call("POST", "/api/admin/guest", {"guest_on": True}, A)
        a.wait_for_function("document.querySelector('#got').hidden"); a.wait_for_timeout(800); words = ""
        if PG == 0: a.click('nav button[data-v="me"]'); has(a, "もらったもの"); a.wait_for_timeout(1500); a.screenshot(path=SHOT / "me.png"); words = a.inner_text("#page")
        a.click('nav button[data-v="admin"]'); a.wait_for_selector(".app"); a.screenshot(path=SHOT / "admin.png"); ids = a.evaluate("[...document.querySelectorAll('.app')].map(b=>b.dataset.a)")
        for i in ids[PG::OF]:
            a.click('.app[data-a="%s"]' % i); a.wait_for_timeout(1500); words += a.inner_text("#page"); a.screenshot(path=SHOT / ("a_%s.png" % i), full_page=True); a.click("#back"); a.wait_for_selector(".app")
        if PG == 0: a.click('.app[data-a="users"]'); a.wait_for_selector("[data-id]"); a.click("[data-id]"); a.wait_for_timeout(500); words += a.inner_text("#dlg")
        old = [w for w in ("ポイント", "残高", "買", "売上", "返金", "有料", "値段", "無料") if w in words.replace("買い物リスト", "")]; ok(not old and len(ids) >= 12, "管理のページが全部開き、お金の言葉が残っていない %s" % old); ok(not a.errs if hasattr(a, "errs") else True, "管理のページもエラーなし")
        if PG == 0: a.click("#dlg [data-x]"); a.click("#back")
    if 4 in PART:       # 並べ替え、季節、起動の演出
        if 3 not in PART: a.click('nav button[data-v="admin"]'); a.wait_for_selector(".app"); ids = a.evaluate("[...document.querySelectorAll('.app')].map(b=>b.dataset.a)")
        a.wait_for_selector("#ed"); a.wait_for_timeout(1500); a.click("#ed"); a.wait_for_timeout(600); a.evaluate("scrollTo(0,0)"); q = a.locator("#home .app"); f, t = q.nth(0).bounding_box(), q.nth(4).bounding_box()
        a.mouse.move(f["x"] + 30, f["y"] + 30); a.mouse.down(); a.mouse.move(t["x"] + 40, t["y"] + 40, steps=8); a.mouse.up(); a.click("#ed"); a.reload(); a.wait_for_selector("#hold"); a.click('nav button[data-v="admin"]'); a.wait_for_selector("#home")
        ok(a.evaluate("[...document.querySelectorAll('#home .app')].findIndex(b=>b.dataset.a==='%s')" % ids[0]) == 4, "ホームのアイコンを並べ替え、読み直しても残る")
        for k in ("spring", "summer", "autumn", "halloween", "winter", "xmas", "newyear"):
            call("POST", "/api/admin/settings", {"theme": k}, A)
            if k in ("spring", "winter"): a.click('nav button[data-v="shop"]'); a.wait_for_timeout(15000); a.screenshot(path=SHOT / ("t_%s.png" % k))
        n = b.new_context(viewport={"width": 390, "height": 844}).new_page(); n.errs = []; n.on("pageerror", lambda e: n.errs.append(str(e))); n.add_init_script("document.addEventListener('DOMContentLoaded',()=>new MutationObserver(()=>window.bootSeen=(window.bootSeen||0)+1).observe(document.querySelector('#boot'),{attributes:true,attributeFilter:['hidden']}))"); n.goto("http://127.0.0.1:%d/" % PORT)
        n.wait_for_function("()=>window.bootSeen>=2&&document.querySelector('#boot').hidden", timeout=60000); ok(not n.errs and not a.errs, "起動の演出が出て、ひとりでに消える")
P.kill(); print("\n画面: 全部OK（%d項目）" % run.n)
