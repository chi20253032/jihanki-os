"""PC版MicroPythonと本物のTCPで試す。--full で60秒測定も行う。"""
import json
import pathlib
import shutil
import socket
import sys
import tempfile

import run
from run import call, ok, release
import measure

run.PORT = 8390
ip = "127.0.0.1"
api = "/api/admin/lan"


def test(d):
    admin = call("POST", "/api/register", {"name": "親", "pw": "secret1", "code": "123456"}, ip=ip)["_sid"]
    user = call("POST", "/api/register", {"name": "子", "pw": "secret2"}, ip=ip)["_sid"]

    def post(start=True, sid=admin, peer=ip):
        return call("POST", api, {"start": start}, sid, ip=peer)

    def status():
        return call("GET", api, sid=admin, ip=ip)

    ok(post(sid=user)["_s"] == 403, "一般ユーザーから測定できない")
    ok(post(peer="192.168.4.16")["_s"] == 403, "友達Wi-Fiから測定できない")
    ok(post(peer="10.1.1.2")["_s"] == 400, "別のネットワークにはつながない")
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((ip, measure.PORT))
        server.listen(1)
        server.settimeout(5)

        def connect():
            result = post()
            ok(result.get("running"), "測定開始 " + str(result))
            conn, _ = server.accept()
            conn.settimeout(4)
            return conn

        with connect() as conn:
            conn.sendall(b"JHKLAN1\nhello")
            ok(conn.recv(5, socket.MSG_WAITALL) == b"hello", "送った内容が返る")
            ok(status()["running"] and post()["_s"] == 400, "使用中の二重起動を断る")
            ok(not post(False)["running"] and not conn.recv(1), "中止すると切断する")
        with connect() as conn:
            conn.sendall(b"badhello")
            ok(not conn.recv(1), "専用の合図がなければ送らない")
        run._until(lambda: not status()["running"])
        if "--full" in sys.argv:
            with connect() as conn:
                ok(measure.measure(conn), "60秒測定")
            run._until(lambda: not status()["running"])
            ok("終わりました" in status()["message"], "正常終了")
        with connect() as conn:
            call("POST", "/api/admin/settings", {"app": "check", "on": False}, admin, ip=ip)
            ok(not conn.recv(1) and status()["_s"] == 404, "健康診断を切ると通信も止まる")


with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    (root / "mock").mkdir()
    (root / "data").mkdir()
    for k, v in run.MOCK.items():
        (root / "mock" / k).write_text(v.replace('("192.168.1.9",)', '("127.0.0.2","255.255.255.0")'))
    shutil.copy(run.ROOT / "main.py", root)
    release.make_slot(root / "slot_a", 1)
    (root / "slot_a/relay_engine.mpy").unlink()
    (root / "slot_a/ok").write_text("1")
    (root / "data/config.json").write_text(json.dumps(dict(wifi_ssid="x", wifi_pass="x", update_key=run.KEY,
        setup_code="123456", port=run.PORT, guest_dns=run.PORT + 2, health_wait=1, test=True)))
    p = run.Pico(root)
    try:
        p.boot()
        test(root)
    except BaseException:
        print(p.text()[-1000:])
        raise
    finally:
        if p.p.poll() is None:
            p.kill()
