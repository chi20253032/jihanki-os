#!/usr/bin/env python3
"""自販機OSの「健康診断」と組み合わせる。PCのPython 3.9以上、追加ライブラリ不要。"""
import ipaddress
import os
import socket
import threading
import time

PORT = 39727
TARGET = 12.128


def measure(conn):
    data = os.urandom(32768)
    conn.settimeout(8)
    conn.sendall(b"JHKLAN1\n")
    stop = threading.Event()

    def send():
        try:
            while not stop.is_set():
                conn.sendall(data)
            conn.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    start = last = time.monotonic()
    n = total = offset = 0
    rates = []
    try:
        while last - start < 60:
            chunk = conn.recv(len(data) - offset)
            if not chunk:
                raise ConnectionError("測定が途中で終了しました")
            if chunk != data[offset:offset + len(chunk)]:
                raise ConnectionError("受信データが一致しません")
            offset = (offset + len(chunk)) % len(data)
            n += len(chunk)
            total += len(chunk)
            now = time.monotonic()
            if now - last >= 5:
                rate = n * 8 / (now - last) / 1e6
                rates.append(rate)
                print(f"{now-start:.0f}秒　各方向 {rate:.2f} Mbps", flush=True)
                last, n = now, 0
    finally:
        stop.set()
    # PC側の送信終了をPicoに伝え、転送中の応答を読み切る。
    while conn.recv(32768):
        if time.monotonic() - last > 8:
            raise TimeoutError("終了待ちが長すぎます")
    sender.join(1)
    print(f"最低 {min(rates):.2f} Mbps　平均 {total*8/(last-start)/1e6:.2f} Mbps")
    print("暗号化ありの試験に進めます" if min(rates) >= TARGET else "12.128 Mbpsに届かない区間がありました")
    print("家庭内TCPの結果です。YouTube配信や36時間の安定性は未確認です。")
    return rates


def main():
    pico = ipaddress.IPv4Address(input("自販機のIPv4アドレス（例 192.168.0.20）: ").strip())
    if not any(pico in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("家庭内のIPv4アドレスを入力してください")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((str(pico), PORT))
        host = probe.getsockname()[0]
    with socket.socket() as server:
        server.bind((host, PORT))
        server.listen(1)
        server.settimeout(120)
        print(f"このPCで http://{pico}/ を開き、管理 → 健康診断 → 通信速度を測る を押してください。")
        print(f"待ち受け {host} TCP {PORT}（2分間）")
        conn, addr = server.accept()
        with conn:
            if addr[0] != str(pico):
                raise ConnectionError("自販機以外からの接続を断りました")
            measure(conn)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"測定できませんでした。{exc}")
