# 更新：GitHubに置いた新しい版を、使っていない側の置き場所に入れる
import asyncio
import gc
import hashlib
import json
import os

import crypt


class UpdateError(Exception):
    pass


def can_tls():
    """GitHubと話すための部品がそろっているか。無い土台は採用しない"""
    gc.collect()
    try:
        import ssl
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return True
    except (ImportError, AttributeError, OSError, ValueError, MemoryError):
        return False


OK_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-/"


def signed_text(m):
    """tools/release.py と同じ形にすること"""
    lines = ["jihanki-1", str(m["build"]), m["version"], m["notes"]]
    for f in m["files"]:
        lines.append("%s\t%d\t%s" % (f["path"], f["size"], f["sha256"]))
    return "\n".join(lines).encode()


def check(m, key, current):
    if not crypt.same(crypt.hmac(key.encode(), signed_text(m)), m["sign"]):
        raise UpdateError("署名が合いません。更新用の鍵を確認してください")
    if not isinstance(m["build"], int):
        raise UpdateError("版の番号がおかしいです")
    for f in m["files"]:
        p = f["path"]
        if not p or p[0] == "/" or ".." in p or p.count("/") > 1 or [c for c in p if c not in OK_CHARS]:
            raise UpdateError("ファイル名がおかしいです")
    if m["build"] < current:
        raise UpdateError("今より古い版なので入れません")
    return m["build"] > current


async def retry(fn):
    """通信の失敗は、メモリを片付けて3回までやり直す"""
    for n in range(3):
        gc.collect()
        try:
            return await fn()
        except (OSError, asyncio.TimeoutError, EOFError, MemoryError) as e:
            print("更新の通信:", repr(e))
            if n == 2:
                raise OSError(e.args[0] if e.args else 0) if isinstance(e, MemoryError) else e
            await asyncio.sleep(2 + 3 * n)


served = [b""]              # 最後に話したサーバーの時刻


def http_time(h):
    """b"date: sat, 26 dec 2026 03:36:00 gmt" を (年,月,日,曜日,時,分,秒,0) に。読めなければ None"""
    try:
        p = h.decode().split()
        m = "janfebmaraprmayjunjulaugsepoctnovdec".index(p[3]) // 3 + 1
        t = [int(x) for x in p[5].split(":")]
        d, y = int(p[2]), int(p[4])
        return (y, m, d, 0, t[0], t[1], t[2], 0) if y >= 2026 and p[6] == "gmt" else None
    except (ValueError, IndexError, UnicodeError):
        return None


async def fetch(url, sink, limit, calm=None):
    """urlを読み、少しずつsinkに渡す"""
    scheme, _, rest = url.partition("://")
    host, _, path = rest.partition("/")
    tls = scheme == "https"
    host, _, port = host.partition(":")
    port = int(port) if port else (443 if tls else 80)
    if tls:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port, True, host), 25)
    else:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), 10)
    try:
        w.write(("GET /%s HTTP/1.1\r\nHost: %s\r\nUser-Agent: jihanki-os\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n" % (path, host)).encode())
        await asyncio.wait_for(w.drain(), 15)
        line = (await asyncio.wait_for(r.readline(), 15)).split()
        if len(line) < 2:
            raise OSError(104)          # 返事の前に切れた。やり直す
        status = int(line[1])
        size = None
        while True:
            h = await asyncio.wait_for(r.readline(), 10)
            if h in (b"\r\n", b""):
                break
            h = h.lower()
            if h.startswith(b"date:"):
                served[0] = h
            if h.startswith(b"content-length:"):
                size = int(h.split(b":")[1])
        if status != 200:
            raise UpdateError("更新ファイルが見つかりません（%d）" % status)
        if size is None or size > limit:
            raise UpdateError("更新ファイルの大きさがおかしいです")
        got = 0
        while got < size:
            b = await asyncio.wait_for(r.read(min(1024, size - got)), 15)
            if not b:
                raise OSError(104)      # 途中で切れた。やり直す
            if calm:
                await calm()
            got += len(b)
            sink(b)
    finally:
        w.close()
        try:
            await w.wait_closed()
        except Exception:
            pass


async def post(url, obj):
    """JSONを1つ送る。返事が200番台なら成功（お知らせに使う）"""
    scheme, _, rest = url.partition("://")
    host, _, path = rest.partition("/")
    tls = scheme == "https"
    host, _, port = host.partition(":")
    port = int(port) if port else (443 if tls else 80)
    data = json.dumps(obj).encode()
    gc.collect()
    r, w = await asyncio.wait_for(asyncio.open_connection(host, port, True, host) if tls else asyncio.open_connection(host, port), 25)
    try:
        w.write(("POST /%s HTTP/1.1\r\nHost: %s\r\nUser-Agent: jihanki-os\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (path, host, len(data))).encode() + data)
        await asyncio.wait_for(w.drain(), 15)
        line = (await asyncio.wait_for(r.readline(), 15)).split()
        if len(line) < 2 or line[1][:1] != b"2":
            raise UpdateError("相手の返事: %s" % (line[1].decode() if len(line) > 1 else "なし"))
        for _ in range(20):             # 返事を最後まで受け取ってから切る
            if not await asyncio.wait_for(r.read(512), 10):
                break
    finally:
        w.close()
        try:
            await w.wait_closed()
        except Exception:
            pass


async def latest(base):
    async def go():
        parts = []
        await fetch(base + "manifest.json", parts.append, 8192)
        return parts
    parts = await retry(go)
    try:
        return json.loads(b"".join(parts))
    except ValueError:
        raise UpdateError("更新の情報が壊れています")


def wipe(path):
    try:
        items = list(os.ilistdir(path))
    except OSError:
        return
    for it in items:
        p = path + "/" + it[0]
        if it[1] & 0x4000:
            wipe(p)
        else:
            os.remove(p)
    os.rmdir(path)


def file_sha(path):
    h = hashlib.sha256()
    buf = bytearray(1024)
    mv = memoryview(buf)
    with open(path, "rb") as f:
        while True:
            n = f.readinto(buf)
            if not n:
                break
            h.update(mv[:n])
    return crypt.hexed(h.digest())


def reuse(have, f, path):
    """今の版に同じ中身のファイルがあれば、写して済ませる"""
    if not have:
        return False
    try:
        old = have + "/" + f["path"]
        if os.stat(old)[6] != f["size"] or file_sha(old) != f["sha256"]:
            return False
        with open(old, "rb") as a:
            with open(path, "wb") as b:
                while True:
                    d = a.read(1024)
                    if not d:
                        return True
                    b.write(d)
    except OSError:
        return False


async def install(base, m, slot, progress, have=None, calm=None):
    total = sum(f["size"] for f in m["files"])
    wipe(slot)
    v = os.statvfs(".")
    if total + 40_000 > v[0] * v[3]:
        raise UpdateError("空き容量が足りません")
    os.mkdir(slot)
    done = 0
    for f in m["files"]:
        path = slot + "/" + f["path"]
        if "/" in f["path"]:
            try:
                os.mkdir(slot + "/" + f["path"].split("/")[0])
            except OSError:
                pass
        async def go():
            with open(path, "wb") as out:
                await fetch("%s%d/%s" % (base, m["build"], f["path"]), out.write, f["size"], calm)
        if calm:
            await calm()
        if not reuse(have, f, path):
            await retry(go)
        if file_sha(path) != f["sha256"]:       # フラッシュから読み直して確認
            raise UpdateError("ファイルが壊れています: " + f["path"])
        done += f["size"]
        progress(done * 100 // total)
        await asyncio.sleep_ms(0)
    with open(slot + "/files.json", "w") as out:    # あとで壊れていないか確かめるための一覧（署名つき）
        json.dump({k: m[k] for k in ("version", "build", "notes", "files", "sign")}, out)
    with open(slot + "/ok", "w") as out:
        out.write(str(m["build"]))
