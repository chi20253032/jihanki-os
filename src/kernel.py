# カーネル：仕事（タスク）の管理、ログ、時計
import asyncio
import json
import os
import sys
import time
import machine

try:
    import jcore                # 土台4から。再起動しても消えない「ブラックボックス」
except ImportError:
    jcore = None

SHIFT = 0                       # テストで時計をずらす秒数
LOG = "data/events.log"
BOOTS = "data/boots.log"
WHY = "data/why"
JST = 9 * 3600


def now():
    """時計が合っていれば秒数、まだなら0"""
    t = time.time() + SHIFT
    return t if t > 1_700_000_000 else 0


def today():
    t = now()
    if not t:
        return "日付なし"
    d = time.gmtime(t + JST)
    return "%04d-%02d-%02d" % (d[0], d[1], d[2])


def quiet():
    """年越しの前後（12/31の23時から1/1の0時半）。この間は、おやすみ・自動更新・予定の再起動をしない"""
    t = now()
    if not t:
        return False
    d = time.gmtime(t + JST)
    return d[1] == 12 and d[2] == 31 and d[3] == 23 or d[1] == 1 and d[2] == 1 and d[3] == 0 and d[4] < 30


def note(s):
    """できごとを1行、ブラックボックスに残す"""
    if jcore:
        jcore.put(s)


def black_box():
    """前の起動の最後の記録。(していた仕事の番号, [(ミリ秒, できごと)])。電源を切っていたら None"""
    r = jcore.last() if jcore else None
    return (r[1], r[2]) if r else None


class Step:
    """仕事を1歩ずつ進め、どの仕事の途中かを残す。固まったとき、原因の仕事が分かる"""

    def __init__(self, co, n):
        self.co = co
        self.n = n

    def __iter__(self):
        return self

    def __next__(self):
        jcore.at(self.n)
        try:
            return self.co.send(None)
        finally:
            jcore.at(0)

    def throw(self, *a):
        return self.co.throw(*a)

    def close(self):
        self.co.close()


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
    box = black_box()
    if fault:
        return True, "土台のエラーで止まりました（場所 %x、呼び出し元 %x、%x）" % tuple(fault)
    if why:
        return False, why
    if crash[0]:
        return True, "プログラムのエラーで止まりました: " + crash[-1][:120]
    if machine.reset_cause() == machine.PWRON_RESET:
        if box and box[1]:              # 電源を抜いたなら、メモリは消えているはず
            return False, "電圧が一瞬下がったようです（直前: %s）" % box[1][-1][1]
        return False, "電源が入りました"
    if box:
        t = names().get(str(box[0]))
        last = box[1][-1][1] if box[1] else ""
        return True, "固まったので、見張り番が再起動しました（仕事: %s、直前: %s）" % (t or "画面の返事など", last or "なし")
    return True, "固まったので、見張り番が再起動しました"


def names(d=None):
    """仕事の番号と名前。次の起動で読めるよう、ファイルに残す"""
    try:
        if d is None:
            os.stat("data/tasks.json")
            with open("data/tasks.json") as f:
                return json.load(f)
        with open("data/tasks.json", "w") as f:
            json.dump(d, f)
    except (OSError, ValueError):
        pass
    return {}


class Kernel:
    def __init__(self):
        self.tasks = {}
        self.jobs = {}
        self.events = []
        self.started = time.ticks_ms()
        self.ids = []
        self.uptime = 0
        self.on_fail = None         # 仕事が何度も止まったとき、アプリごと入れ直す

    def log(self, level, msg):
        print("[%s] %s" % (level, msg))
        note(msg)
        self.events.append({"t": now(), "l": level, "m": msg})
        if len(self.events) > 50:
            self.events.pop(0)
        if level != "info":
            try:
                append(LOG, "%d %s %s" % (now(), level, msg), 8192)
            except OSError:
                pass

    def remember(self):
        """仕事の名前を残す。起動が落ち着いたころに1回だけ呼ぶ"""
        d = {str(i + 1): x for i, x in enumerate(self.ids)}
        if jcore and names() != d:
            names(d)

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
        if name not in self.ids and len(self.ids) < 60:
            self.ids.append(name)
        n = self.ids.index(name) + 1 if name in self.ids else 0
        while True:
            try:
                await (Step(fn(), n) if jcore else fn())
                t["state"] = "完了"
                self.jobs.pop(name, None)
                return
            except Exception as e:
                sys.print_exception(e)
                t["restarts"] += 1
                t["state"] = "再起動待ち"
                self.log("error", "%sが止まりました: %r" % (name, e))
                await asyncio.sleep(min(30, 2 ** min(5, t["restarts"])))
                if t["restarts"] % 3 == 0 and self.on_fail and self.on_fail(name):
                    return              # アプリごと新しく作り直した。この仕事はもう使わない
                t["state"] = "動作中"
