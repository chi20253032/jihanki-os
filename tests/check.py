#!/usr/bin/env python3
"""「更新を確認」を画面から試す。GitHubがなかなか返事をしない、切れる、つながる、の3通り（要 playwright）"""
import http.server, json, pathlib, shutil, tempfile, threading, time, atexit
import run
from run import call, ok, release
from playwright.sync_api import sync_playwright
run.PORT = PORT = 8500
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/ok").write_text("1")
rel = t / "rel"; rel.mkdir(); release.release(rel, 2, run.KEY); mode = ["cut"]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        if mode[0] == "cut": time.sleep(3); s.connection.close(); return
        time.sleep(4); b = (rel / s.path.strip("/")).read_bytes(); s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); srv.handle_error = lambda *a: None; threading.Thread(target=srv.serve_forever, daemon=True).start()
(d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "test": True, "update_url": "http://127.0.0.1:%d/" % srv.server_port}))
p = run.Pico(d); atexit.register(lambda: p.p.poll() is None and p.kill()); p.boot()
A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]
with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--disable-gpu", "--disable-3d-apis"]); g = b.new_context(viewport={"width": 390, "height": 844}).new_page(); errs = []; g.on("pageerror", lambda e: errs.append(str(e)))
    g.goto("http://127.0.0.1:%d/" % PORT); g.wait_for_selector("#hold"); g.evaluate("async()=>{const s=await(await fetch('/api/state')).json();await fetch('/api/login',{method:'POST',headers:{'X-Jihanki':s.token},body:JSON.stringify({name:'おや',pw:'secret1'})})}"); g.reload(); g.wait_for_selector('nav button[data-v="admin"]')
    g.wait_for_timeout(2500); g.click('nav button[data-v="admin"]'); g.wait_for_selector("#home"); g.wait_for_timeout(700); g.click('.app[data-a="update"]'); g.wait_for_selector("#ck:not([disabled])")
    long = []; g.on("request", lambda r: long.append([r, time.time(), None])); g.on("requestfinished", lambda r: [x.__setitem__(2, time.time()) for x in long if x[0] == r])
    g.click("#ck"); g.wait_for_function("()=>/GitHubにつながりません/.test(document.querySelector('#um').textContent)", timeout=60000); print(g.inner_text("#um"))
    ok(max((y or time.time()) - x for r, x, y in long if "update_check" in r.url) < 1.5, "GitHubが返事をしなくても、スマホを待たせない。理由が出る"); ok(any("更新の確認" in e["m"] for e in call("GET", "/api/admin", sid=A)["events"]), "理由が記録にも残る")
    mode[0] = "ok"; g.click("#ck"); g.click("#ck", force=True, no_wait_after=True) if g.is_enabled("#ck") else None; g.wait_for_selector("#ap", timeout=30000); ok(True, "おそくても、見つかれば「更新する」が出る")
    release.release(rel, 1, run.KEY); (rel / "manifest.json").exists(); g.click("#ck"); g.wait_for_function("()=>document.querySelector('#um').textContent==='最新です'", timeout=30000); ok(True, "新しい版が無ければ「最新です」"); ok(not errs, "画面のエラーなし %s" % errs)
print("更新の確認: 全部OK")
