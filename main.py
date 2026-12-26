# 自販機OS ブートローダー
# 2つの置き場所（slot_a / slot_b）を切り替えて起動し、新しい版が失敗したら前の版に戻す。
# このファイルはWi-Fi更新では書き換わらない。変えるときは必ずUSBで入れて試すこと。
import json
import os
import sys
import time
import machine

BOOT_FILE = "data/boot.json"
HANG_MS = 60_000        # この時間、OSから合図がなければ再起動
TRIAL_LIMIT = 2         # 新しい版を試す回数
CRASH_LIMIT = 5         # 今の版が続けて起動に失敗したら前の版へ


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


class Boot:
    def __init__(self):
        self.s = {"active": "a", "trial": None, "tries": 0, "fails": 0, "note": ""}
        try:
            os.stat(BOOT_FILE)
            with open(BOOT_FILE) as f:
                self.s.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.slot = None
        self.is_trial = False
        self.last = time.ticks_ms()
        self.timer = None
        self._cb = self._check

    def save(self):
        with open(BOOT_FILE + ".tmp", "w") as f:
            json.dump(self.s, f)
        os.rename(BOOT_FILE + ".tmp", BOOT_FILE)

    @staticmethod
    def other(slot):
        return "b" if slot == "a" else "a"

    def choose(self):
        s = self.s
        if s["trial"]:
            if s["tries"] >= TRIAL_LIMIT:
                s["note"] = "新しい版が起動できなかったので、前の版に戻しました"
                s["trial"] = None
                s["tries"] = 0
            else:
                s["tries"] += 1
                self.is_trial = True
        if not self.is_trial:
            s["fails"] += 1
            old = self.other(s["active"])
            if s["fails"] > CRASH_LIMIT and exists("slot_%s/ok" % old):
                s["active"] = old
                s["fails"] = 1
                s["note"] = "起動に続けて失敗したので、もう一方の版に切り替えました"
        if s["fails"] > 14 or not (exists("slot_a/ok") or exists("slot_b/ok")):
            try:                        # どちらの版も動かない。土台に入っているOSを入れ直す
                import jihanki_fs
                jihanki_fs.factory(True)
                s.update({"active": "a", "trial": None, "tries": 0, "fails": 1, "note": "両方の版が動かないので、OSを入れ直しました"})
                self.is_trial = False
            except (ImportError, OSError) as e:
                print("factory:", repr(e))
        self.slot = s["trial"] if self.is_trial else s["active"]
        self.save()
        return "slot_" + self.slot

    # --- 見張り番 ---
    def _check(self, _):
        if time.ticks_diff(time.ticks_ms(), self.last) > HANG_MS:
            machine.reset()

    def arm(self):
        self.last = time.ticks_ms()
        try:
            self.timer = machine.Timer(period=2000, callback=self._cb, hard=True)
        except (TypeError, ValueError):
            self.timer = machine.Timer(period=2000, callback=self._cb)

    def disarm(self):
        if self.timer:
            self.timer.deinit()
            self.timer = None

    # --- OSから呼ぶ ---
    def beat(self):
        self.last = time.ticks_ms()

    def healthy(self):
        """無事に動いた、という合図。試し中の版ならここで正式採用になる。"""
        s = self.s
        if self.is_trial:
            s["active"] = s["trial"]
            s["trial"] = None
            s["note"] = "更新に成功しました"
            self.is_trial = False
        s["tries"] = 0
        s["fails"] = 0
        self.save()

    def spare(self):
        return "slot_" + self.other(self.s["active"])

    def stage(self):
        """使っていない側に入れた新しい版を、次の起動で試す。"""
        self.s["trial"] = self.other(self.s["active"])
        self.s["tries"] = 0
        self.s["note"] = ""
        self.save()


def run():
    try:
        os.mkdir("data")
    except OSError:
        pass
    boot = Boot()
    slot = boot.choose()
    print("自販機OS を %s から起動します" % slot)
    boot.arm()
    try:
        sys.path.insert(0, slot)
        try:
            import basectl
            basectl.feed()      # お試しの土台なら、OSを読み込む時間を確保する
        except ImportError:
            pass
        import app
        app.run(boot, slot)
    except KeyboardInterrupt:
        boot.disarm()
        print("止めました")
        return
    except Exception as e:
        boot.disarm()
        sys.print_exception(e)
        try:
            with open("data/crash.log", "w") as f:
                f.write(slot + "\n")
                sys.print_exception(e, f)
        except OSError:
            pass
        time.sleep(3)
    machine.reset()


run()
