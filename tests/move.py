#!/usr/bin/env python3
"""前の並びから新しい並びへの引っ越しを、いろいろな瞬間に電源を切って試す"""
import os, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parent.parent
T = pathlib.Path(tempfile.mkdtemp())
subprocess.run([sys.executable, str(ROOT / "tools/make_factory.py"), str(T / "m")], check=True)
(T / "m/vfs.py").write_text("from os import VfsLfs2, mount, umount\n")
(T / "m/rp2.py").write_text('''
class Cut(Exception): pass
M = bytearray(b"\\xff" * 0x400000)
left = [10**9]
writes = [0]
class Flash:
    def __init__(s, start=0, len=0x400000): s.a = start; s.n = len
    def readblocks(s, b, buf, o=0):
        a = s.a + b * 4096 + o; memoryview(buf)[:] = memoryview(M)[a:a + len(buf)]
    def writeblocks(s, b, buf, o=None):
        a = s.a + b * 4096 + (o or 0); assert a + len(buf) <= s.a + s.n and a >= 0x100000, hex(a)
        n = len(buf); writes[0] += 1
        if left[0] <= 0: raise Cut
        left[0] -= 1
        if left[0] == 0: n //= 2          # 書いている途中で切れた
        if o is None: M[a:a + len(buf)] = b"\\xff" * len(buf)
        M[a:a + n] = memoryview(buf)[:n]
        if left[0] == 0: raise Cut
    def ioctl(s, op, x):
        if op == 4: return s.n // 4096
        if op == 5: return 4096
        if op == 6:
            writes[0] += 1
            if left[0] <= 0: raise Cut
            left[0] -= 1
            M[s.a + x * 4096:s.a + x * 4096 + 4096] = b"\\xff" * 4096
        return 0
''')
(T / "t.py").write_text('''
import sys, os, gc
sys.path.insert(0, "m")
import rp2, vfs, jihanki_fs as J
old = vfs.VfsLfs2.mkfs(J.dev(J.OLD), progsize=256)
fs = J.mount(J.OLD); want = {}
def rnd(n, s=[7]):
    b = bytearray(n)
    for i in range(n): s[0] = (s[0] * 1103515245 + 12345) & 0x7fffffff; b[i] = s[0] >> 16 & 255
    return bytes(b)
for d in ("/data", "/slot_a", "/slot_a/www", "/slot_b", "/slot_b/www"): fs.mkdir(d)
for p, n in (("/data/state.json", 9000), ("/data/config.json", 300), ("/data/sales.jsonl", 16000), ("/slot_a/app.py", 40000), ("/slot_a/www/index.html.gz", 33000), ("/slot_b/app.py", 41000), ("/slot_b/ok", 1), ("/slot_b/empty", 0)):
    want[p] = rnd(n)
    with fs.open(p, "wb") as f: f.write(want[p])
with fs.open("/data/x.tmp", "wb") as f: f.write(b"x")
with fs.open("/main.py", "wb") as f: f.write(b"old")
snap = bytes(rp2.M)
def look(fs):
    got = {}
    for p, n in J.walk(fs):
        with fs.open(p, "rb") as f: got[p] = f.read()
    return got == want
rp2.writes[0] = 0; fs, did = J.prepare(); total = rp2.writes[0]; assert did == "moved" and look(fs); print("OK 引っ越し（書き込み%d回）" % total)
fs, did = J.prepare(); assert did == "" and look(fs); print("OK 2回目は何もしない")
step = max(1, total // CUTS); n = 0
for k in range(1, total + 1, step):
    rp2.M[:] = snap; rp2.left[0] = k; fs = None
    try: J.prepare(); assert False
    except rp2.Cut: pass
    except OSError: pass
    j = 0
    while True:                              # 起動し直す。さらにもう1回切れることもある
        rp2.left[0] = 7 + k % 40 if j == 0 else 10**9; j += 1
        try: fs, did = J.prepare(); break
        except rp2.Cut: pass
        except OSError as e: assert j < 4, (k, e)
    rp2.left[0] = 10**9
    assert look(fs), k
    n += 1
    if n % 20 == 0: gc.collect()
print("OK %d通りの瞬間に電源を切っても、データが全部残る" % n)
rp2.M[:] = b"\\xff" * len(rp2.M); fs, did = J.prepare(); assert did == "new"; print("OK まっさらな本体")
import jihanki_factory as F, deflate, io
Z = lambda b: deflate.DeflateIO(io.BytesIO(b), deflate.ZLIB).read()
WANT = [(n, b"".join(Z(F.CHUNKS[i][0]) for i in b) if z < 0 else Z(b) if z else b) for n, b, z in F.FILES]
C = Z(F.CODE); at = 0
for n, z in F.PY: WANT.append((n, C[at:at + z])); at += z
assert at == len(C) and len(F.PY) > 25
def got(p):                                     # 画面は、gzipとして正しく読めるかも見る
    b = _o(p, "rb").read()
    return deflate.DeflateIO(io.BytesIO(b), deflate.GZIP).read() if p.endswith(".gz") else b
def put(x):
    f = _o("/f/slot_a/version.json", "w"); f.write(x); f.close()
vfs.mount(fs, "/f"); import os as O
class P:                                        # 置き場の頭に /f を付けて factory() を試す
    def __getattr__(s, k): return (lambda *a: getattr(O, k)(*["/f" + x for x in a]))
J.os = P(); _o = open; J.open = lambda p, m="r": _o("/f" + p, m)
assert J.factory() and _o("/f/main.py", "rb").read() == F.MAIN and all(got("/f/slot_a/" + n) == b for n, b in WANT) and _o("/f/slot_a/ok").read() == "0"
assert not J.factory()
put('{"version": "2.0.3", "build": 4}'); assert J.upgrade() and not J.upgrade()
import json
assert json.loads(_o("/f/data/boot.json").read())["trial"] == "b" and all(got("/f/slot_b/" + n) == b for n, b in WANT) and _o("/f/slot_b/ok").read() == "0"
put('{"version": "99.0.0", "build": 4}'); assert not J.upgrade(); print("OK 引っ越しのとき、古いOSのときだけ新しいOSを試す")
print("OK OSが無ければ、土台に入っているOSを入れる")
'''.replace("CUTS", str(int(os.environ.get("CUTS", "150")))))
r = subprocess.run(["micropython", "-X", "heapsize=60m", "t.py"], cwd=T, capture_output=True, text=True)
# 途中で切れたファイルの後始末の警告（実物では起きない）は省く
print("\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.startswith("OK") or "Assertion" in l or "t.py" in l))
sys.exit(r.returncode)
