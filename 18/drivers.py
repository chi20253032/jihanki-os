# ドライバ：サーボ、落下センサー、LED、温度
import asyncio
import time
from machine import ADC, PWM, Pin, Timer

try:
    import jcore                # 土台4から。サーボを割り込みで動かすので、画面や通信が混んでも遅れない
except ImportError:
    jcore = None

SERVO_PINS = (2, 3, 4)      # サーボ1〜3の信号線（GP番号）
SENSOR_PIN = 15             # 落下センサー（通ると0になるタイプ）
LIMIT_MS = 4000             # 1回の合図でこれより長く力を入れない。OSが固まっても、ここで必ず力が抜ける


def pulse(angle):
    """角度を、サーボへの信号の長さ（マイクロ秒）に"""
    return 500 + 1900 * max(5, min(175, angle)) // 180


class Hardware:
    def __init__(self):
        self.servos = []
        self.until = [None] * len(SERVO_PINS)
        self.drop_ms = None         # 最後に落ちるまでの時間（センサーと土台4があるとき）
        self.fast = jcore is not None
        self.sensor = Pin(SENSOR_PIN, Pin.IN, Pin.PULL_UP)
        if self.fast:
            self.fast = jcore.init(SERVO_PINS, SENSOR_PIN)
            if self.fast:
                t = jcore.ticks()
                time.sleep_ms(30)
                self.fast = jcore.ticks() - t >= 3      # 割り込みが来ないなら、前からの動かし方にする
        if not self.fast:
            for n in SERVO_PINS:
                p = PWM(Pin(n))
                p.freq(50)
                p.duty_ns(0)
                self.servos.append(p)
            self._cb = self._stop_late
            self.timer = None
            for opt in ({"hard": True}, {}):
                try:
                    self.timer = Timer(period=100, callback=self._cb, **opt)
                    break
                except (TypeError, ValueError, OSError):    # タイマーが取れなくても、起動はする
                    pass
        self.led = Pin("LED", Pin.OUT)
        try:
            self.adc = ADC(ADC.CORE_TEMP)
        except (AttributeError, ValueError):
            self.adc = None

    def _stop_late(self, _):
        """OSが固まって止められなくても、時間が来たら力を抜く（割り込みから呼ばれる）"""
        for n in range(3):
            t = self.until[n]
            if t is not None and time.ticks_diff(t, time.ticks_ms()) < 0:
                self.until[n] = None
                self.servos[n].duty_ns(0)

    def retune(self):
        if self.fast:
            return jcore.tune()
        for p in self.servos:
            p.freq(50)
            p.duty_ns(0)

    def set(self, n, angle):
        if self.fast:
            return jcore.set(n, pulse(angle), LIMIT_MS)
        self.until[n] = time.ticks_add(time.ticks_ms(), LIMIT_MS)
        self.servos[n].duty_ns(500_000 + 1_900_000 * max(5, min(175, angle)) // 180)

    def off(self, n):
        if self.fast:
            return jcore.set(n, 0, 1)
        self.until[n] = None
        self.servos[n].duty_ns(0)

    async def center(self, servos):
        for n, s in enumerate(servos):      # 電気を使いすぎないよう1個ずつ
            self.set(n, s["home"])
            await asyncio.sleep_ms(500)
            self.off(n)

    def blocked(self):
        """センサーの前に、ずっと何かがあるか"""
        for _ in range(5):
            if self.sensor.value():
                return False
            time.sleep_ms(2)
        return True

    async def push(self, n, home, angle, hold, watch):
        """止め具を動かして戻す。watchなら落下を見張り、落ちたかどうかを返す。"""
        self.drop_ms = None
        if self.fast:
            return await self._push_fast(n, home, angle, hold, watch)
        dropped = clear = False

        async def wait(ms):
            nonlocal dropped, clear
            end = time.ticks_add(time.ticks_ms(), ms)
            while time.ticks_diff(end, time.ticks_ms()) > 0:
                if watch:
                    if self.sensor.value():
                        clear = True
                    elif clear:             # 何もない状態から、ふさがったときだけ「落ちた」
                        dropped = True
                await asyncio.sleep_ms(4)

        try:
            self.set(n, angle)
            await wait(hold)
            for k in range(1, 31):              # 0.6秒かけて戻す。速いと勢いで反対の列に当たる
                self.set(n, angle + (home - angle) * k // 30)
                await wait(20)
            await wait(300)
        finally:
            self.set(n, home)
            await asyncio.sleep_ms(100)
            self.off(n)
        if watch and not dropped:
            for _ in range(25):
                await wait(100)
                if dropped:
                    break
        return dropped if watch else True

    async def _push_fast(self, n, home, angle, hold, watch):
        """動きの全部を土台に任せる。途中でOSが止まっても、真ん中に戻って力が抜ける"""
        for _ in range(100):            # 前の動きの後始末を待つ
            if not jcore.state()[0]:
                break
            await asyncio.sleep_ms(20)
        if not jcore.push(n, pulse(angle), pulse(home), hold, 600, 400, watch, 2500):
            raise OSError(16)
        try:
            t0 = time.ticks_ms()
            end = time.ticks_add(t0, hold + 5000)
            while jcore.state()[0]:
                if not watch and time.ticks_diff(time.ticks_ms(), t0) > hold + 680:
                    return True             # 棒は真ん中に戻った。力を抜くのは、このあと割り込みがする
                if time.ticks_diff(end, time.ticks_ms()) < 0:
                    raise OSError(110)
                await asyncio.sleep_ms(20)
        except BaseException:
            jcore.set(n, 0, 1)
            raise
        _, dropped, ms = jcore.state()
        if watch and dropped:
            self.drop_ms = ms
        return dropped if watch else True

    async def shake(self, n, home, amp):
        """止め具が開かない小さい角度で、左右に揺らして詰まりをほぐす"""
        try:
            for k in range(8):
                self.set(n, home + (amp if k % 2 else -amp))
                await asyncio.sleep_ms(140)
        finally:
            self.set(n, home)
            await asyncio.sleep_ms(200)
            self.off(n)

    def temp(self):
        if not self.adc:
            return None
        return round(27 - (self.adc.read_u16() * 3.3 / 65535 - 0.706) / 0.001721, 1)
