#!/usr/bin/env python3
"""メモリが少ないときの試験。ふだんの試験（460k）より小さいメモリでも、答え続け、写真を分けて受け取れること。
HEAP=360k のようにすると、大きさを変えて限界を調べられる"""
import atexit, base64, json, os, pathlib, re, shutil, tempfile
import run
from run import OPEN, call, ok, release
run.PORT = PORT = 8450
run.HEAP = os.environ.get("HEAP", "400k")
# 1回に送る大きさは、本物の画面（ui/plus.js）と同じにする。画面のほうが大きくなったら、ここで分かる
P = int(float(re.search(r"async function sendPhoto\(id,b,go\)\{const P=([0-9.e]+);", (run.ROOT / "ui/plus.js").read_text(encoding="utf-8"))[1]))
t = pathlib.Path(tempfile.mkdtemp()); d = t / "pico"; (d / "mock").mkdir(parents=True); (d / "data").mkdir()
for k, v in run.MOCK.items(): (d / "mock" / k).write_text(v)
shutil.copy(run.ROOT / "main.py", d); release.make_slot(d / "slot_a", 1); (d / "slot_a/relay_engine.mpy").unlink(); (d / "slot_a/ok").write_text("1")
(d / "data/config.json").write_text(json.dumps({"wifi_ssid": "x", "wifi_pass": "x", "update_key": run.KEY, "setup_code": "123456", "port": PORT, "guest_dns": PORT + 2, "health_wait": 1, "notice": 1, "test": True}))
p = run.Pico(d); atexit.register(lambda: p.p.poll() is None and p.kill()); p.boot()
A = call("POST", "/api/register", {"name": "おや", "pw": "secret1", "code": "123456"})["_sid"]
adm = lambda: call("GET", "/api/admin", sid=A)
IMG = b"RIFF\0\0\0\0WEBP" + bytes(range(256)) * 450             # 画面が送るいちばん大きい写真（118KB）くらい
print("   メモリ %s、1回に%dバイト、写真%dバイト、空き%s" % (run.HEAP, P, len(IMG), adm()["sys"]["mem_free"]))
x = adm(); ok(x["_s"] == 200 and len(x["apps"]) >= 7 and all(r["on"] and not r["error"] for r in x["apps"]), "メモリが少なくても、アプリが全部動く")
with OPEN.open("http://127.0.0.1:%d/" % PORT) as f: ok(f.status == 200 and f.read() == (d / "slot_a/www/index.html.gz").read_bytes(), "メモリが少なくても、画面が全部届く")
def send(pid): return [call("POST", "/api/admin/photo", {"id": pid, "at": i, "b": base64.b64encode(IMG[i:i + P]).decode(), "end": i + P >= len(IMG)}, A)["_s"] for i in range(0, len(IMG), P)]
r = send("1"); print("   返事:", r) if set(r) != {200} else 0; ok(set(r) == {200}, "メモリが少なくても、写真を小さく分けて受け取れる（%d回）" % len(r))
def photo(pid):
    with OPEN.open("http://127.0.0.1:%d/api/photo?id=%s" % (PORT, pid)) as f: return f.read()
ok(photo("1") == IMG, "受け取った写真が、1バイトもちがわない")
r = send("2"); ok(set(r) == {200} and photo("2") == IMG, "続けて2枚目も受け取れる")
call("POST", "/api/admin/lane", {"i": 0, "stock": 2}, A); ok(call("POST", "/api/buy", {"lane": 0, "price": 0, "p": call("GET", "/api/state")["lanes"][0]["p"]["name"], "rid": "m1"}, A).get("ok") and all(adm()["_s"] == 200 for _ in range(10)), "そのあとも、商品が出て、管理の画面も答える")
ok(p.p.poll() is None and "メモリが足りず" not in p.text() and "MemoryError" not in p.text() and "Traceback" not in p.text(), "メモリ不足が1回も起きていない")
print("メモリの試験: 全部OK（%d項目）" % run.n)
