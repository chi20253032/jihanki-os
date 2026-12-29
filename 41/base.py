# 土台（MicroPython本体）の更新。使っていない区画に書き、お試しで起動し、だめなら戻る
import asyncio
import hashlib
import json
import os
import time

import crypt
import updater
from kernel import reset

try:
    import basectl
    import rp2
except ImportError:
    basectl = None          # 2つ持ちに対応していない土台

FILE = "data/base.json"
PARTS = ((0x002000, 0x0FE000), (0x100000, 0x100000))    # (場所, 大きさ)
BLOCK = 4096
TRIES = 3


def signed(b):
    """tools/release.py と同じ形にすること"""
    return ("jihanki-base-1\n%d\n%d\n%s\n%s" % (b["n"], b["size"], b["sha256"], b["path"])).encode()


def early():
    """起動してすぐ呼ぶ。お試しの土台は16秒以内に採用しないと、前の土台に戻る"""
    if basectl and basectl.info()[2] & 1:
        r = basectl.buy()
        print("新しい土台の仮採用:", "できました" if r == 0 and not basectl.info()[2] & 1 else "失敗（%d）" % r)


class Base:
    def __init__(self, log):
        self.log = log
        self.ok = basectl is not None
        self.number = basectl.NUMBER if self.ok else 0
        self.s = {"state": "", "want": 0, "from": 0, "tries": 0, "bad": [], "note": ""}
        try:
            os.stat(FILE)
            with open(FILE) as f:
                self.s.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.part = 0
        if self.ok:
            p, kind, tbyb = basectl.info()
            self.part = 1 if p == 1 else 0
            self.log("info", "土台%d（区画%s、起動%d、%d）" % (self.number, "AB"[self.part], kind, tbyb))

    def save(self):
        with open(FILE + ".tmp", "w") as f:
            json.dump(self.s, f)
        os.rename(FILE + ".tmp", FILE)

    def other(self):
        return PARTS[1 - self.part]

    @property
    def trial(self):
        return self.ok and self.s["state"] == "trial" and self.number == self.s["want"]

    def start(self, why="", os_back=False):
        """画面を出せるようになったら呼ぶ。whyは前回止まった理由、os_backはOSのほうが前の版に戻ったとき"""
        s = self.s
        if not self.ok:
            return
        if s["state"] not in ("trial", "back"):
            return
        if self.number == s["want"] and s["state"] == "trial":
            s["tries"] += 1
            self.save()
            if basectl.info()[2] & 1:       # 採用できていない。このままでは次の再起動で消える
                self.back("新しい土台を採用できなかったので、前の土台に戻します")
            elif s["tries"] > TRIES:
                self.back("新しい土台が続けて止まったので、前の土台に戻します")
        elif self.number == s["want"]:          # 戻す途中で電源が切れた
            self.back(s["note"])
        elif s["state"] == "trial" and not s["tries"] and "試すため" not in why:
            s.update({"state": "", "tries": 0, "note": "土台を入れ替える前に電源が切れました。もう一度更新できます"})    # 試していないので、だめな土台とはみなさない
            self.save()
            self.log("warn", s["note"])
        else:
            self.failed(s["note"] or "新しい土台が起動しなかったので、前の土台に自動で戻りました", os_back)

    def failed(self, note, os_back=False):
        """前の土台に戻ってきた。だめだったほうを二度と起動しないように消す"""
        rp2.Flash(start=self.other()[0], len=BLOCK).writeblocks(0, b"\xff" * BLOCK)
        self.s.update({"state": "", "tries": 0, "note": note})
        if self.s["want"] not in self.s["bad"] and not (os_back and self.s.get("os")):         # OSのせいで戻ったなら、土台はもう一度試してよい
            self.s["bad"] = (self.s["bad"] + [self.s["want"]])[-8:]
        self.save()
        self.log("warn", note)

    def back(self, note):
        self.s.update({"state": "back", "note": note})
        self.save()
        self.log("error", note)
        time.sleep(1)
        with open("data/why", "w") as f:
            f.write(note)
        basectl.boot(self.other()[0])

    def healthy(self):
        if self.trial:
            self.s.update({"state": "", "tries": 0, "note": "土台を%dに更新しました" % self.number})
            self.save()
            self.log("info", self.s["note"])

    def newer(self, m):
        """manifestにある、入れてよい土台"""
        b = m.get("base")
        if not self.ok or not b or b["n"] <= self.number or b["n"] in self.s["bad"]:
            return None
        return b

    def check(self, b, key):
        if not crypt.same(crypt.hmac(key.encode(), signed(b)), b["sign"]):
            raise updater.UpdateError("土台の署名が合いません")
        p = b["path"]
        if not 65536 < b["size"] <= self.other()[1] or ".." in p or p[0] == "/" or [c for c in p if c not in updater.OK_CHARS]:
            raise updater.UpdateError("土台の情報がおかしいです")

    async def install(self, base, b, key, progress):
        self.check(b, key)
        at, size = self.other()
        flash = rp2.Flash(start=at, len=size)
        buf = bytearray(BLOCK)
        st = {}

        def sink(d):
            i = 0
            while i < len(d):
                k = min(BLOCK - st["n"], len(d) - i)
                buf[st["n"]:st["n"] + k] = d[i:i + k]
                st["n"] += k
                i += k
                if st["n"] == BLOCK:
                    flush()

        def flush():
            for j in range(st["n"], BLOCK):
                buf[j] = 0xFF
            flash.writeblocks(st["b"], buf)
            st["b"] += 1
            st["n"] = 0
            progress(min(99, st["b"] * BLOCK * 100 // b["size"]))

        async def go():
            st["n"] = st["b"] = 0
            await updater.fetch(base + b["path"], sink, b["size"])
            if st["n"]:
                flush()
        flash.writeblocks(0, b"\xff" * BLOCK)       # 書き終わるまで、起動できない状態にしておく
        await updater.retry(go)
        h = hashlib.sha256()
        left = b["size"]
        n = 0
        while left:                                 # フラッシュから読み直して確かめる
            flash.readblocks(n, buf)
            k = min(left, BLOCK)
            h.update(memoryview(buf)[:k])
            left -= k
            n += 1
            if n % 16 == 0:
                await asyncio.sleep_ms(0)
        if crypt.hexed(h.digest()) != b["sha256"]:
            flash.writeblocks(0, b"\xff" * BLOCK)
            raise updater.UpdateError("土台のファイルが壊れています")

    async def launch(self, b, more=""):
        """moreは、いっしょに入れたOSの版"""
        self.s.update({"state": "trial", "want": b["n"], "from": self.number, "tries": 0, "note": "", "os": bool(more)})
        self.save()
        self.log("info", "土台%d%sを試します。再起動します" % (b["n"], more))
        await asyncio.sleep(3)
        with open("data/why", "w") as f:
            f.write("土台%d%sを試すため再起動しました" % (b["n"], more))
        r = basectl.boot(self.other()[0])
        self.failed("新しい土台を起動できませんでした（%d）" % r)       # 成功すればここには来ない
