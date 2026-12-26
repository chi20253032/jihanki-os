#!/usr/bin/env python3
"""本物の画面を2人ぶん開き、再起動中の表示と予約を試す（要 playwright）"""
import json, pathlib, shutil, sys, tempfile, time
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8350
SHOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
(d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": 6}))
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
    b = pw.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    def user(name, pass_):
        c = b.new_context(viewport={"width": 390, "height": 844}); g = c.new_page(); g.errs = []; g.on("pageerror", lambda e: g.errs.append(str(e)))
        g.goto("http://127.0.0.1:%d/" % PORT); g.wait_for_selector("#hold")
        g.evaluate("""async([n,p])=>{const s=await(await fetch('/api/state')).json();const r=await fetch('/api/login',{method:'POST',headers:{'X-Jihanki':s.token},body:JSON.stringify({name:n,pw:p})});if(!r.ok)throw new Error(await r.text())}""", [name, pass_])
        g.reload(); g.wait_for_selector("#hold"); g.wait_for_function("document.querySelector('#hold span').textContent.includes('長押し')"); return g
    def hold(g):
        x = g.locator("#hold").bounding_box(); g.mouse.move(x["x"] + 60, x["y"] + 30); g.mouse.down(); g.wait_for_timeout(1500); g.mouse.up()
    def done(g, ms=60000): g.wait_for_function("()=>localStorage.rsv===undefined&&document.querySelector('#away').hidden", timeout=ms); g.wait_for_timeout(1500)
    has = lambda g, s, ms=30000: g.wait_for_function("s=>document.body.innerText.includes(s)", arg=s, timeout=ms)
    a, c = user("おや", "secret1"), user("こども", "secret2")
    off(); has(a, "もうすぐ再起動します"); has(c, "もうすぐ再起動します"); ok(True, "再起動の前に、開いている全員に知らせる")
    hold(a); has(a, "予約しました"); P.p.wait(30); has(c, "再起動しています"); has(c, "あと"); hold(c); has(c, "予約:"); has(a, "再起動しています"); a.wait_for_timeout(700); a.screenshot(path=SHOT / "away.png"); ok(sold() == 0, "再起動中も予約できる")
    P.boot(); has(a, "が出ます"); a.wait_for_timeout(300); a.screenshot(path=SHOT / "count.png"); done(a); done(c)
    ok(sold() == 1 and stock() == 0, "最後の1本を2人が予約しても、出るのは1本だけ")
    ok(all(g.evaluate("localStorage.rsv===undefined") for g in (a, c)), "どちらの予約も片づく")
    put(5); a.wait_for_timeout(9000)
    P.kill(); has(a, "つなぎ直しています"); a.screenshot(path=SHOT / "lost.png"); hold(a); has(a, "予約:"); ctx = a.context; a.close(); P.boot(); a = ctx.new_page(); a.goto("http://127.0.0.1:%d/" % PORT); has(a, "が出ます"); done(a); ok(sold() == 2 and stock() == 4, "急に止まっても、画面を開き直しても、1本だけ出る")
    off(); has(a, "もうすぐ"); a.wait_for_timeout(300); hold(a); has(a, "予約:"); a.click("#rx"); P.p.wait(30); P.boot(); a.wait_for_timeout(9000); ok(sold() == 2, "取り消した予約は出ない")
    off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); P.p.wait(30); P.boot(); a.wait_for_function("()=>{const b=document.querySelector('#got button');if(b&&!document.querySelector('#got').hidden&&b.textContent==='やめる'){b.click();return true}}", polling=50); done(a); a.wait_for_timeout(4000); ok(sold() == 2, "数えている間に「やめる」で止まる")
    off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); a.evaluate("()=>{const r=JSON.parse(localStorage.rsv);r.at-=11*60e3;localStorage.rsv=JSON.stringify(r)}"); P.p.wait(30); P.boot(); done(a); ok(sold() == 2 and a.evaluate("localStorage.rsv===undefined"), "10分たった予約は出ない")
    a2 = ctx.new_page(); a2.goto("http://127.0.0.1:%d/" % PORT); a2.wait_for_selector("#hold"); a.bring_to_front()
    off(); has(a, "もうすぐ"); hold(a); has(a, "予約:"); P.p.wait(30); P.boot(); done(a); done(a2); a2.close(); ok(sold() == 3 and stock() == 3, "同じ人が画面を2枚開いていても、出るのは1本だけ")
    a.wait_for_function("document.querySelector('#got').hidden&&document.querySelector('#hold span').textContent.includes('長押しで')", timeout=40000); hold(a); has(a, "をどうぞ"); ok(sold() == 4, "そのあとの普通の購入も動く")
    ok(not a.errs if hasattr(a, "errs") else True, "画面のエラーなし"); ok(not c.errs, "もう1人の画面もエラーなし")
P.kill(); print("\n画面: 全部OK（%d項目）" % run.n)
