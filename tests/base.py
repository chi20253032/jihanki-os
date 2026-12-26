#!/usr/bin/env python3
"""土台の更新を、チップの起動の動きをまねて試す（お試し起動、採用、16秒の時間切れ、戻る）"""
import hashlib, hmac, http.server, json, pathlib, re, shutil, sys, tempfile, threading, time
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
        if c["bought"]: c["unbought"] = [x for x in c["unbought"] if x != c["part"]]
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
            if c["bought"]: c["unbought"] = [x for x in c["unbought"] if x != c["part"]]
            t2 = c["try"]
            if t2 is not None:
                p = AT.index(t2); i = self.img(p); c["fresh"] = p if i and i[0] > 1 and i[0] != c["n"] and p not in c.get("old", []) else None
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
        manifest(6, entry(3)); go(); t = time.time()
        while time.time() - t < 40 and not (c.p.poll() is None and _q(lambda: adm()["base"]["n"] == 3)): c.settle(); time.sleep(.3)
        a = adm(); ok(a["version"]["build"] == 6 and a["base"]["n"] == 3 and a["base"]["part"] == "A", "1回の操作でOSと土台の両方が上がる"); time.sleep(3)
        manifest(6, entry(4)); r = call("POST", "/api/admin/update_apply", {}, A); t = time.time()
        while c.p.poll() is None and time.time() - t < 40: time.sleep(.05)
        (d / "NOWIFI").touch(); c.settle(); t = time.time()
        while time.time() - t < 45 and not (c.p.poll() is None and _q(lambda: adm()["base"]["n"] == 3)): c.settle(); time.sleep(.3)
        (d / "NOWIFI").unlink(); a = adm(); ok(a["base"]["n"] == 3 and "Wi-Fi" in a["base"]["note"], "新しい土台でWi-Fiにつながらなければ、前の土台へ戻る")
        ok(call("POST", "/api/admin/update_check", {}, A)["found"] is None, "失敗した土台は、もう勧めない")
        (d / "NOBUY").touch(); manifest(6, entry(5)); go(); time.sleep(1); a = adm()
        ok(a["base"]["n"] == 3 and "採用できなかった" in a["base"]["note"], "土台を採用できなければ、更新できたとは言わずに前の土台へ戻る")
    finally:
        if c.p.poll() is None: c.kill()
    print("\n土台: 全部OK（%d項目）" % run.n)


def _q(f):
    try: return f()
    except (OSError, KeyError): return False


main()
