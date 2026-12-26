# ドライバ：サーボ、落下センサー、LED、温度
import asyncio
import time
from machine import ADC, PWM, Pin

SERVO_PINS = (2, 3, 4)      # サーボ1〜3の信号線（GP番号）
SENSOR_PIN = 15             # 落下センサー（通ると0になるタイプ）


class Hardware:
    def __init__(self):
        self.servos = []
        for n in SERVO_PINS:
            p = PWM(Pin(n))
            p.freq(50)
            p.duty_ns(0)
            self.servos.append(p)
        self.sensor = Pin(SENSOR_PIN, Pin.IN, Pin.PULL_UP)
        self.led = Pin("LED", Pin.OUT)
        try:
            self.adc = ADC(ADC.CORE_TEMP)
        except (AttributeError, ValueError):
            self.adc = None

    def retune(self):
        for p in self.servos:
            p.freq(50)
            p.duty_ns(0)

    def set(self, n, angle):
        angle = max(5, min(175, angle))
        self.servos[n].duty_ns(500_000 + 1_900_000 * angle // 180)

    def off(self, n):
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
