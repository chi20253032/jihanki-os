#!/usr/bin/env python3
"""友達のログイン専用画面、つないでいる人の管理、最初の設定画面を、本物の操作で試す（要 playwright）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8370
SHOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
(d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": 6, "test": True}))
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
        x = g.locator("#hold").bounding_box(); g.mouse.move(x["x"] + 60, x["y"] + 30); g.mouse.down(); g.wait_for_timeout(900); g.wait_for_function("()=>!document.querySelector('#hold.press')", timeout=20000); g.mouse.up()       # 描画の遅い試験機でも、長押しが終わるまで待つ
    def done(g, ms=60000): g.wait_for_function("()=>localStorage.rsv===undefined&&document.querySelector('#away').hidden", timeout=ms); g.wait_for_timeout(1500)
    def has(g, s, ms=30000):
        try: _has(g, s, ms)
        except Exception: print("--- 無い:", s, "/", g.inner_text("body")[:400].replace("\n", "|"), g.errs if hasattr(g, "errs") else ""); raise
    _has = lambda g, s, ms: g.wait_for_function("s=>document.body.innerText.includes(s)", arg=s, timeout=ms)
    a = user("おや", "secret1")
    call("POST", "/api/admin/guest", {"guest_on": True}, A)
    # 出てこない
    put(5); a.wait_for_timeout(5000); hold(a); has(a, "をどうぞ"); a.screenshot(path=SHOT / "got.png"); k = P.text().count("SERVO 2 "); a.click("#gs"); has(a, "出てきませんか"); a.click("#yes"); has(a, "揺らしました"); ok(stock() == 4 and P.text().count("SERVO 2 ") > k + 8 and not a.errs, "「出てこない」を押すと、小さく揺れて、在庫は減らない")
    a.wait_for_timeout(1500); has(a, "出てこない"); a.screenshot(path=SHOT / "stuck.png"); a.click('nav button[data-v="admin"]'); a.wait_for_selector("#home"); a.click('.app[data-a="build"]'); has(a, "慣らしテスト"); a.wait_for_timeout(1200); a.screenshot(path=SHOT / "build.png", full_page=True); a.click("#back"); a.wait_for_selector("#home")
    a.click('.app[data-a="make"]'); has(a, "まで終わりました"); a.click('[data-k="g1"]'); has(a, "1まで終わりました"); a.wait_for_timeout(900); a.screenshot(path=SHOT / "make0.png", full_page=True)
    for i in (1, 2, 3): a.click('[data-p="%d"]' % i); a.wait_for_timeout(900); a.screenshot(path=SHOT / ("make%d.png" % i), full_page=True)
    a.click("#back"); a.wait_for_selector("#home"); a.click('.app[data-a="check"]'); has(a, "報告をコピーする", 60000); a.click("#rp"); has(a, "コピーしました", 60000); t = a.input_value("#rt"); ok("サーボ1" in t and "おや" not in t and a.evaluate("getSelection()+''") is not None and not a.errs, "手順にチェックが付き、報告を1回でコピーできる"); a.screenshot(path=SHOT / "report.png"); a.click("#dlg [data-x]"); a.click("#back"); a.wait_for_selector("#home")
    # 友達のログイン専用画面
    def phone(ip):
        c = b.new_context(viewport={"width": 390, "height": 844}, extra_http_headers={"X-Test-Ip": ip}); g = c.new_page(); g.errs = []; g.on("pageerror", lambda e: g.errs.append(str(e))); return g
    call("POST", "/api/admin/settings", {"theme": "off"}, A); f = phone("192.168.4.16"); f.goto("http://192.168.4.1/generate_204"); has(f, "同意してはじめる"); f.wait_for_timeout(2500); f.screenshot(path=SHOT / "login.png")
    ok(f.url.endswith("/login") and f.locator("nav").count() == 0 and "長押し" not in f.inner_text("body"), "つなぐと、ログイン専用画面だけが出る")
    f.fill("[name=name]", "たろう"); f.click("form button"); has(f, "ログインできました"); f.wait_for_timeout(1500); f.screenshot(path=SHOT / "login2.png"); f.close()
    f = phone("192.168.4.16"); f.goto("http://192.168.4.1/"); f.wait_for_selector("#hold"); has(f, "長押しでもらう"); ok(f.evaluate("document.querySelector('.wallet .nm').textContent") == "たろう", "閉じたあとに自販機を開くと、名前を入れ直さずに使える")
    f.click('nav button[data-v="me"]'); has(f, "入れてほしい商品"); f.click("#fe"); f.click('[data-f="🐸"]'); f.click("#fs"); f.wait_for_function("document.querySelector('.prof .face').textContent==='🐸'"); f.fill("#af [name=text]", "カルピス"); f.click("#af button"); has(f, "返事待ち"); f.wait_for_timeout(1200); f.screenshot(path=SHOT / "me2.png", full_page=True); ok(not f.errs, "アイコンを変えて、リクエストを送る")
    a.click('nav button[data-v="admin"]'); a.wait_for_selector("#home"); a.wait_for_timeout(700); a.click('.app[data-a="inbox"]'); has(a, "返事を待っているリクエストが1つ"); a.click("#back"); a.wait_for_selector("#home"); a.wait_for_timeout(700); a.click('.app[data-a="guest"]'); has(a, "たろう"); a.wait_for_timeout(1200); a.screenshot(path=SHOT / "people.png"); a.click("[data-u]"); a.wait_for_timeout(700); a.screenshot(path=SHOT / "people2.png"); a.click('[data-k="block"]'); has(a, "管理者の確認"); a.fill("dialog:last-of-type input[type=password]", "secret1"); a.click("dialog:last-of-type button:not([type])"); has(a, "ブロック中"); has(f, "この自販機は使えません"); ok(not a.errs, "一覧から1人をブロックすると、その人の画面が止まる"); f.close()
P.kill()
# 最初の設定
import os
(d / "data/config.json").write_text(json.dumps({"setup_port": PORT, "setup_dns": PORT + 1, "port": PORT, "health_wait": 1})); os.remove(d / "data/state.json"); [x.unlink() for x in (d / "data").glob("state.json.*")]; shutil.rmtree(d / "data/bk", ignore_errors=True)
P.start(); run._until(lambda: run._try(lambda: call("GET", "/api/setup")))
with sync_playwright() as pw:
    g = pw.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"]).new_page(viewport={"width": 390, "height": 844}); g.errs = []; g.on("pageerror", lambda e: g.errs.append(str(e)))
    has = lambda g, s, ms=60000: g.wait_for_function("s=>document.body.innerText.includes(s)", arg=s, timeout=ms)
    g.goto("http://127.0.0.1:%d/hotspot-detect.html" % PORT); has(g, "家のWi-Fiを選ぶ"); g.wait_for_timeout(2500); g.screenshot(path=SHOT / "setup1.png"); g.click('[data-i="0"]'); has(g, "文字を見せる"); g.fill("[name=pass]", "123"); g.click("form button"); has(g, "8文字以上"); g.fill("[name=pass]", "12345678"); g.click("form button"); has(g, "管理者を決める"); g.wait_for_timeout(800); g.screenshot(path=SHOT / "setup2.png")
    (d / "NOWIFI").touch(); g.fill("[name=name]", "てんちょう"); g.fill("[name=pw]", "secret9"); g.click("form button"); has(g, "つないでいます"); has(g, "パスワードがちがうようです", 120000); ok(True, "設定に失敗したら、理由を出して入れ直せる"); (d / "NOWIFI").unlink()
    g.click("form button"); has(g, "管理者を決める"); g.fill("[name=name]", "てんちょう"); g.fill("[name=pw]", "secret9"); g.click("form button"); has(g, "つながりました", 90000); g.wait_for_timeout(1200); g.screenshot(path=SHOT / "setup3.png"); ok(g.locator("svg.qr").count() == 1 and not g.errs, "新しい設定画面で、最後まで設定できる")
P.kill(); print("\n画面: 全部OK（%d項目）" % run.n)
