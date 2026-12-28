#!/usr/bin/env python3
"""更新を、本物と同じ暗号通信（HTTPS）で受け取れるか。土台に ssl が無くても、OSの ssl.py だけで話せること"""
import http.server, os, pathlib, ssl, struct, subprocess, sys, tempfile, threading
R = pathlib.Path(__file__).resolve().parent.parent; t = pathlib.Path(tempfile.mkdtemp()); (t / "f").write_bytes(b"x" * 5000)
ONLY = "--only" in sys.argv; BINS = [pathlib.Path(a) for a in sys.argv[1:] if a != "--only"]      # --only 土台.bin とすると、その土台だけを見る
def talk():
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", t / "k", "-out", t / "c", "-subj", "/CN=raw.githubusercontent.com", "-days", "9"], check=True, capture_output=True)
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(s, *a): super().__init__(*a, directory=t)
        def log_message(s, *a): pass
    h = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(t / "c", t / "k"); h.socket = c.wrap_socket(h.socket, server_side=True); threading.Thread(target=h.serve_forever, daemon=True).start()
    (t / "t.py").write_text('import sys\nsys.path.insert(0, "%s")\nimport ssl, asyncio, updater\nassert "src" in ssl.__file__\nassert updater.can_tls()\nb = bytearray()\nasyncio.run(updater.fetch("https://127.0.0.1:%d/f", b.extend, 9000))\nprint("GOT", len(b))\n' % (R / "src", h.server_port))
    r = subprocess.run([os.environ.get("MICROPYTHON", "micropython"), str(t / "t.py")], capture_output=True, text=True, timeout=60)
    if "GOT 5000" not in r.stdout: print(r.stdout, r.stderr); sys.exit("NG HTTPSで受け取れない")
    print("OK OSの部品だけで、HTTPSで受け取れる")
if not ONLY: talk()
for p in BINS or sorted((R / "firmware/dist").glob("base-*.bin")):
    if b"ssl.py" not in p.read_bytes(): sys.exit("NG %s に ssl が入っていない" % p.name)
    n = int(p.stem.split("-")[1])           # 名前と中の番号がちがうと、いつまでも更新が終わらない
    if struct.pack("<II", 0x0248, 1 << 16 | n) not in p.read_bytes(): sys.exit("NG %s の中の番号がちがう" % p.name)
    print("OK %s に ssl が入っていて、番号も合っている" % p.name)
