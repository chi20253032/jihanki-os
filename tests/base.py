#!/usr/bin/env python3
"""土台の更新を、チップの起動の動きをまねて試す（お試し起動、採用、16秒の時間切れ、戻る）"""
import hashlib, hmac, http.server, json, os, pathlib, re, shutil, sys, tempfile, threading, time
import run
from run import call, ok, release, KEY
run.PORT = PORT = 8330
AT = (0x2000, 0x100000)
MOCK = {**run.MOCK,
"rp2.py": '''
def bootsel_button(): return 0
class Flash:
    def __init__(s, start=0, len=0): s.a = start; s.n = len
    def writeblocks(s, b, buf, o=0):
        a = s.a + b * 4096; assert len(buf) <= s.n - b * 4096
        with open("flash.bin", "r+b") as f: f.seek(a); f.write(buf)
    def readblocks(s, b, buf, o=0):
        with open("flash.bin", "rb") as f: f.seek(s.a + b * 4096); f.readinto(buf)
''',
"basectl.py": '''
import json, sys
with open("chip.json") as f: C = json.load(f)
NUMBER = C["n"]
def save():
    with open("chip.json", "w") as f: json.dump(C, f)
def info(): return (C["part"], C["type"], C["tbyb"])
def feed(): pass
def buy():
    try: open("NOBUY").close(); return -4
    except OSError: pass
    C["tbyb"] = 0; C["bought"] = 1; save(); print("BUY"); return 0
def boot(at): C["try"] = at; save(); print("TRY", at); sys.exit(43)
'''}


class Chip(run.Pico):
    """区画に書かれた土台を見て、どれを起動するか決める。中身は b"BASE" 番号 種類"""
    def img(self, p):
        f = (self.d / "flash.bin").read_bytes()[AT[p]:AT[p] + 16]
        return (int(f[4:8]), chr(f[8])) if f[:4] == b"BASE" else None

    def power(self, trial=None):
        c = json.loads((self.d / "chip.json").read_text())
        if c["bought"]: c["unbought"] = [x for x in c["unbought"] if x != c["part"]]; c["good"] = c.get("good", []) + [[c["part"], c["n"]]]
        if trial is None:
            ok_ = [(self.img(p)[0], p) for p in (0, 1) if self.img(p) and (self.img(p)[1] != "B") and p not in c["unbought"]]
            part, kind, tb = max(ok_)[1], 0, 0
        else:
            part, kind, tb = trial, 4, int(trial in c["unbought"] or c["fresh"] == trial)
        c.update({"part": part, "type": kind, "tbyb": tb, "n": self.img(part)[0], "try": None, "bought": 0})
        (self.d / "chip.json").write_text(json.dumps(c)); self.start()

    def settle(self, limit=60):
        """止まるたびに、チップと同じように次の起動先を選ぶ。落ち着いたら終わり"""
        t = time.time()
        while time.time() - t < limit:
            if self.p.poll() is None:
                try:
                    if call("GET", "/api/state")["lanes"]: return
                except OSError: pass
                time.sleep(.1); continue
            c = json.loads((self.d / "chip.json").read_text())
            if c["bought"]: c["unbought"] = [x for x in c["unbought"] if x != c["part"]]; c["good"] = c.get("good", []) + [[c["part"], c["n"]]]
            t2 = c["try"]
            if t2 is not None:
                p = AT.index(t2); i = self.img(p); c["fresh"] = p if i and i[0] > 1 and i[0] != c["n"] and p not in c.get("old", []) and [p, i[0]] not in c.get("good", []) else None      # 一度採用した土台は、もうお試しではない
                if c["fresh"] is not None: c["unbought"] = sorted(set(c["unbought"]) | {p})
                (self.d / "chip.json").write_text(json.dumps(c))
                if not i or i[1] == "B": self.log.write(b"TIMEOUT 16s\n"); self.log.flush(); self.power()
                else: c["old"] = [0, 1]; (self.d / "chip.json").write_text(json.dumps({**c, "old": []})); self.power(p)
            else:
                (self.d / "chip.json").write_text(json.dumps(c)); self.power()
        raise SystemExit("NG 落ち着きません\n" + self.text()[-1500:])


def image(n, kind="G"):
    return (b"BASE%04d" % n + kind.encode()).ljust(16, b".") + bytes(range(256)) * 300 + b"end"


def main():
    t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
    for k, v in MOCK.items(): (d / "mock" / k).write_text(v)
    f = bytearray(b"\xff" * 0x200000); f[AT[0]:AT[0] + len(image(1))] = image(1); (d / "flash.bin").write_bytes(f)
    (d / "chip.json").write_text(json.dumps({"unbought": [], "fresh": None, "bought": 0, "try": None}))
    shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 5); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("5")
    rel = t / "rel"; (rel / "base").mkdir(parents=True)
    class H(http.server.SimpleHTTPRequestHandler):
        fail = 0
        def __init__(s, *a): super().__init__(*a, directory=str(rel))
        def log_message(s, *a): pass
        def do_GET(s):
            if H.fail and s.path.endswith(".bin"):
                H.fail -= 1; b = (rel / s.path[1:]).read_bytes(); s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b[:20000]); s.wfile.flush(); s.connection.close(); return
            super().do_GET()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    (d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": KEY, "setup_code": "123456", "port": PORT, "test": True, "guest_dns": PORT + 1,
        "health_wait": 1, "base_wait": 1, "notice": 1, "old_wait": 2, "base_health": 2, "update_url": "http://127.0.0.1:%d/" % srv.server_port}))
    def entry(n, kind="G", bad=False):
        b = image(n, kind); p = "base/x-%d.bin" % n; (rel / p).write_bytes(b)
        e = {"n": n, "size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "path": p}
        e["sign"] = hmac.new(KEY.encode(), ("jihanki-base-1\n%d\n%d\n%s\n%s" % (n, e["size"], e["sha256"], p)).encode(), hashlib.sha256).hexdigest()
        if bad: e["size"] -= 1
        return e
    def manifest(build, base=None, test=None):
        shutil.rmtree(rel / str(build), ignore_errors=True); m = release.release(rel, build, KEY); m.pop("base", None); m.pop("base_test", None)
        if base: m["base"] = base
        if test: m["base_test"] = test
        (rel / "manifest.json").write_text(json.dumps(m))
    shutil.copytree(d / "slot_a", d / "slot_b"); (d / "slot_b/version.json").write_text('{"version": "2.0.3", "build": 4}')
    c = Chip(d); c.power(); c.settle()
    try:
        A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]; call("POST", "/api/admin/lane", {"i": 0, "stock": 7}, A); time.sleep(2)
        adm = lambda: call("GET", "/api/admin", sid=A)
        def go(test=False, wait="失敗"):
            r = call("POST", "/api/admin/update_apply", {"test": test}, A); assert r.get("ok"), r; t = time.time()
            while c.p.poll() is None and time.time() - t < 40:
                try:
                    if adm()["update"]["state"].startswith("失敗"): return adm()["update"]["state"]
                except (OSError, KeyError): pass
                time.sleep(.2)
            c.settle(); time.sleep(3); return ""
        ok(adm()["base"]["n"] == 1, "土台1で動いている")
        time.sleep(3); ok(not (d / "slot_b/ok").exists() and not (d / "slot_b/app.py").exists() and call("GET", "/api/state")["lanes"], "無事に動いたら、3.0より前の版を消す")
        manifest(5, entry(2, bad=True)); ok("署名" in go(), "にせの土台を断る")
        e = entry(2); (rel / e["path"]).write_bytes(image(2)[:-1] + b"X"); manifest(5, e); ok("壊れて" in go() and c.img(1) is None, "壊れた土台は起動できない状態のまま")
        manifest(5, entry(2)); f0 = call("POST", "/api/admin/update_check", {}, A)["found"]; ok(f0["base"] == 2 and not f0["os"], "土台だけの更新を見つける")
        H.fail = 2; go(); run._until(lambda: (run._try(adm) or {"base": {"trial": True}})["base"].get("trial") is False, 300); a = adm(); ok(a["base"]["n"] == 2 and a["base"]["part"] == "B" and "更新しました" in a["base"]["note"] and "BUY" in c.text(), "途中で2回切れても、土台2に上がって正式採用")
        ok(call("GET", "/api/state")["lanes"][0]["stock"] == 7 and json.loads((d / "data/base.json").read_text())["state"] == "", "在庫もそのまま")
        c.kill(); c.power(); c.settle(); ok(adm()["base"]["n"] == 2, "電源を入れ直しても土台2")
        manifest(5, entry(2), entry(900, "B")); go(True); a = adm(); ok(a["base"]["n"] == 2 and "自動で戻りました" in a["base"]["note"] and "TIMEOUT" in c.text() and c.img(0) is None, "起動しない土台から自動で戻り、だめなほうを消す")
        n0 = c.text().count("TRY"); z0 = len(c.text()); manifest(6, entry(3)); go(); t = time.time()
        while time.time() - t < 40 and not (c.p.poll() is None and _q(lambda: adm()["base"]["n"] == 3)): c.settle(); time.sleep(.3)
        a = adm(); ok(a["version"]["build"] == 6 and a["base"]["n"] == 3 and a["base"]["part"] == "A", "1回の操作でOSと土台の両方が上がる"); ok(c.text().count("TRY") - n0 == 1 and "RESET" not in c.text()[z0:] and adm()["update"]["state"] == "", "再起動は1回だけ"); time.sleep(3)
        manifest(6, entry(4)); r = call("POST", "/api/admin/update_apply", {}, A); t = time.time()
        while c.p.poll() is None and time.time() - t < 40: time.sleep(.05)
        (d / "NOWIFI").touch(); c.settle(); t = time.time()
        while time.time() - t < 45 and not (c.p.poll() is None and _q(lambda: adm()["base"]["n"] == 3)): c.settle(); time.sleep(.3)
        (d / "NOWIFI").unlink(); a = adm(); ok(a["base"]["n"] == 3 and "Wi-Fi" in a["base"]["note"], "新しい土台でWi-Fiにつながらなければ、前の土台へ戻る")
        ok(call("POST", "/api/admin/update_check", {}, A)["found"] is None, "失敗した土台は、もう勧めない")
        (d / "NOBUY").touch(); manifest(6, entry(5)); go(); time.sleep(1); a = adm()
        ok(a["base"]["n"] == 3 and "採用できなかった" in a["base"]["note"], "土台を採用できなければ、更新できたとは言わずに前の土台へ戻る"); (d / "NOBUY").unlink()
        both(c, d, H, manifest, entry, adm, go, A)
    finally:
        if c.p.poll() is None: c.kill()
    print("\n土台: 全部OK（%d項目）" % run.n)


def both(c, d, H, manifest, entry, adm, go, A):
    """OSと土台を1つにまとめた更新で、どこで失敗しても起動できること"""
    import random
    def calm(want, limit=90):
        t = time.time(); good = 0
        while time.time() - t < limit:
            if c.p.poll() is not None: c.settle(); good = 0
            a = _q(adm); good = good + 1 if a and a.get("version") and not a["base"]["trial"] and want(a) and json.loads((d / "data/boot.json").read_text())["trial"] is None else 0
            if good > 3: return a
            time.sleep(.25)
        return _q(adm)
    on = lambda b, n: lambda a: a["version"]["build"] == b and a["base"]["n"] == n
    manifest(7, entry(6)); H.fail = 9; r = call("POST", "/api/admin/update_apply", {}, A); t = time.time()
    while time.time() - t < 60 and "あとで入れます" not in c.text(): time.sleep(.2)
    H.fail = 0; a = calm(on(7, 6)); ok(on(7, 6)(a), "土台の受け取りに失敗しても、OSを先に入れ、続けて土台も入れる")
    manifest(8, entry(20, "B")); call("POST", "/api/admin/update_apply", {}, A); t = time.time()
    while c.p.poll() is None and time.time() - t < 60: time.sleep(.05)
    a = calm(on(8, 6)); ok(on(8, 6)(a) and 20 in json.loads((d / "data/base.json").read_text())["bad"], "土台だけ起動できなければ、土台は前に戻り、OSは新しくなる")
    app = run.ROOT / "src/app.py"; src = app.read_text(encoding="utf-8")
    try: app.write_text(src.replace("def run(boot, slot):", "def run(boot, slot):\n    raise ValueError('わざと')"), encoding="utf-8"); manifest(9, entry(21))
    finally: app.write_text(src, encoding="utf-8")
    call("POST", "/api/admin/update_apply", {}, A); t = time.time()
    while c.p.poll() is None and time.time() - t < 60: time.sleep(.05)
    a = calm(lambda a: a["version"]["build"] == 8, 150); ok(a["version"]["build"] == 8 and call("GET", "/api/state")["lanes"][0]["stock"] == 7 and 21 not in json.loads((d / "data/base.json").read_text())["bad"], "新しいOSが起動できなければ、前の版に戻る。在庫も残り、土台のせいにはしない")
    n = a["base"]["n"]; random.seed(4); cuts = []
    for i in range(int(os.environ.get("CUTS", 14))):                     # 更新の始めから終わりまで、いろいろな所で電源を切る
        b = 10 + i; k = 30 + i; manifest(b, entry(k)); was = _q(adm)["version"]["build"]; call("POST", "/api/admin/update_apply", {}, A); time.sleep(random.random() * (9 if i % 2 else 1.2)); st = _q(lambda: adm()["update"]["state"]) or "再起動"
        if c.p.poll() is None: c.kill()
        c.power(); c.settle(); a = calm(lambda a: a["version"]["build"] in (was, b)); cuts.append((st, a["version"]["build"] == b, a["base"]["n"]))
        if not a or a["version"]["build"] not in (was, b) or call("GET", "/api/state")["lanes"][0]["stock"] != 7: ok(False, "%d回目に電源を切ったあと起動しない %s" % (i, cuts))
        A = call("POST", "/api/login", {"name": "おや", "pw": "secret1"})["_sid"] if adm().get("_s") != 200 else A
    print("   切ったときの様子と、そのあとの版:", cuts); ok(True, "更新のどこで電源が切れても起動でき、在庫も残る")
    manifest(60, entry(90)); go(); a = calm(on(60, 90)); ok(on(60, 90)(a), "切れたあとでも、もう一度更新すれば両方入る")


def _q(f):
    try: return f()
    except (OSError, KeyError): return False


main()
