# 省電力。使われていない時間が続いたら、Wi-FiとCPUをゆっくりにする。画面の画質や動きには関係しない
import asyncio
import machine
import network

from kernel import quiet

SLOW = 75_000_000       # Wi-Fiの部品と話せる、十分に余裕のある速さ


class Main:
    title = "省電力"
    about = "使われていない時間が続いたら、おやすみに入ります"
    can = ("servo", "wifi", "system")

    def __init__(self, a):
        self.a = a
        self.asleep = False
        self.light = False
        self.total = 0
        self.drops = 0
        try:
            self.full = machine.freq()
        except AttributeError:
            self.full = 0
        a.wake = self.wake

    def routes(self):
        return {}

    def _pm(self, name):
        try:
            self.a.wlan.config(pm=getattr(network.WLAN, name))
        except Exception:
            pass

    def _clock(self, hz):
        if self.full and machine.freq() != hz:
            machine.freq(hz)
            self.a.hw.retune()          # サーボの信号はCPUの速さから作るので、作り直す

    def sleep(self):
        self.asleep = True
        self.a.nap = True
        self.light = self.a.guest.up    # 友達Wi-Fiを出している間は、電波もCPUも落とさない
        if not self.light:
            if self.drops < 2:
                self._pm("PM_POWERSAVE")
            self._clock(SLOW)
        self.a.k.log("info", "おやすみに入ります")

    def wake(self):
        if not self.asleep:
            return
        self.asleep = self.a.nap = False
        if not self.light:
            self._clock(self.full)
            self._pm("PM_PERFORMANCE")

    def stop(self):
        self.wake()
        self.a.wake = lambda: None

    def ready(self):
        a = self.a
        return not (a.lock.locked() or a.going or a.refill or a.boot.is_trial or a.base.trial) and not quiet() and a.upd["state"] != "work" and a.k.uptime > a.opt("power_up", 600) and a.wlan.isconnected()

    async def run(self):
        a = self.a
        step = a.opt("power_step", 10)
        while True:
            await asyncio.sleep(step)
            if a.idle_s >= a.opt("power_test", a.d["settings"].get("power_min", 60) * 60) and not self.asleep and self.ready():
                self.sleep()
            if self.asleep and quiet():         # 年越しは起きて待つ
                self.wake()
                a.idle_s = 0
            if self.asleep:
                self.total += step
                if a.guest.up and not self.light:
                    self.wake()                 # 友達Wi-Fiが出たら、普段の速さに戻す
                    a.idle_s = 0
                elif not a.wlan.isconnected():
                    self.drops += 1
                    self.wake()
                    a.idle_s = 0
                    if self.drops == 2:
                        a.k.log("warn", "おやすみ中にWi-Fiが切れたので、次からはWi-Fiを普段のままにします")

    def info(self):
        return {"asleep": self.asleep, "light": self.light, "total": self.total, "idle": self.a.idle_s, "drops": self.drops}
