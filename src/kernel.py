# カーネル：仕事（タスク）の管理、ログ、時計
import asyncio
import os
import sys
import time
import machine

LOG = "data/events.log"
BOOTS = "data/boots.log"
WHY = "data/why"
JST = 9 * 3600


def now():
    """時計が合っていれば秒数、まだなら0"""
    t = time.time()
    return t if t > 1_700_000_000 else 0


def today():
    t = now()
    if not t:
        return "日付なし"
    d = time.gmtime(t + JST)
    return "%04d-%02d-%02d" % (d[0], d[1], d[2])


def append(path, line, limit=16_384):
    """追記。大きくなったら1世代だけ残して新しくする。"""
    try:
        if os.stat(path)[6] > limit:
            os.rename(path, path + ".old")
    except OSError:
        pass
    with open(path, "a") as f:
        f.write(line + "\n")


def reset(why):
    """理由を残してから再起動する"""
    try:
        with open(WHY, "w") as f:
            f.write(why)
    except OSError:
        pass
    machine.reset()


def take(path):
    """読んでから消す。無ければ空"""
    try:
        os.stat(path)
        with open(path) as f:
            s = f.read()
        os.remove(path)
        return s
    except (OSError, UnicodeError):
        return ""


def last_boot(fault):
    """前回止まった理由を調べる。(異常か, 説明)"""
    why = take(WHY)
    crash = take("data/crash.log").strip().split("\n")
    if fault:
        return True, "土台のエラーで止まりました（場所 %x、呼び出し元 %x、%x）" % tuple(fault)
    if why:
        return False, why
    if crash[0]:
        return True, "プログラムのエラーで止まりました: " + crash[-1][:120]
    if machine.reset_cause() == machine.PWRON_RESET:
        return False, "電源が入りました"
    return True, "固まったので、見張り番が再起動しました"


class Kernel:
    def __init__(self):
        self.tasks = {}
        self.jobs = {}
        self.events = []
        self.started = time.ticks_ms()
        self.uptime = 0

    def log(self, level, msg):
        print("[%s] %s" % (level, msg))
        self.events.append({"t": now(), "l": level, "m": msg})
        if len(self.events) > 50:
            self.events.pop(0)
        if level != "info":
            try:
                append(LOG, "%d %s %s" % (now(), level, msg), 8192)
            except OSError:
                pass

    def spawn(self, name, fn):
        self.tasks[name] = {"state": "動作中", "restarts": 0}
        self.jobs[name] = asyncio.create_task(self._supervise(name, fn))

    def stop(self, name):
        j = self.jobs.pop(name, None)
        if j:
            j.cancel()
        self.tasks.pop(name, None)

    async def _supervise(self, name, fn):
        t = self.tasks[name]
        while True:
            try:
                await fn()
                t["state"] = "完了"
                self.jobs.pop(name, None)
                return
            except Exception as e:
                sys.print_exception(e)
                t["restarts"] += 1
                t["state"] = "再起動待ち"
                self.log("error", "%sが止まりました: %r" % (name, e))
                await asyncio.sleep(min(30, 2 ** min(5, t["restarts"])))
                t["state"] = "動作中"
