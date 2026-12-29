# パスワードと署名
import asyncio
import binascii
import hashlib
import os

ROUNDS = 600


def hexed(b):
    return binascii.hexlify(b).decode()


def token(n=16):
    return hexed(os.urandom(n))


def sha(text):
    return hexed(hashlib.sha256(text.encode()).digest())


def _pads(key):
    if len(key) > 64:
        key = hashlib.sha256(key).digest()
    key = key + b"\0" * (64 - len(key))
    return bytes(x ^ 0x36 for x in key), bytes(x ^ 0x5C for x in key)


def _mac(pads, msg):
    h = hashlib.sha256(pads[0])
    h.update(msg)
    o = hashlib.sha256(pads[1])
    o.update(h.digest())
    return o.digest()


def hmac(key, msg):
    return hexed(_mac(_pads(key), msg))


def same(a, b):
    if len(a) != len(b):
        return False
    r = 0
    for x, y in zip(a.encode(), b.encode()):
        r |= x ^ y
    return r == 0


async def password(pw, salt):
    """PBKDF2-HMAC-SHA256。途中でほかの仕事にゆずる。"""
    pads = _pads(pw.encode())
    u = _mac(pads, salt.encode() + b"\0\0\0\1")
    acc = int.from_bytes(u, "big")
    for i in range(1, ROUNDS):
        u = _mac(pads, u)
        acc ^= int.from_bytes(u, "big")
        if i % 25 == 0:
            await asyncio.sleep_ms(0)
    return hexed(acc.to_bytes(32, "big"))
