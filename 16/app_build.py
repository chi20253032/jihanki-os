# サーボと落下センサーの組み立て案内。1個ずつ動かして確かめる
import asyncio

from web import ApiError


class Main:
    title = "組み立て案内"
    about = "サーボを1個ずつ動かして、付ける位置を決めます"
    can = ("servo",)

    def __init__(self, a):
        self.a = a
        self.job = None

    def routes(self):
        return {"POST /api/admin/servo_move": (self.move, 2), "GET /api/admin/sensor": (self.sensor, 2)}

    def stop(self):
        if self.job:
            self.job.cancel()
            self.job = None
        for n in range(3):
            self.a.hw.off(n)

    async def move(self, req, uid):
        n, angle = req.body["n"], req.body["angle"]
        if n not in (0, 1, 2) or isinstance(angle, bool) or not isinstance(angle, int) or not 45 <= angle <= 135:
            raise ApiError("サーボか角度がおかしいです")
        if self.job and not self.job.done():
            self.stop()                     # 前の動きをやめて、すぐ次へ。電気を使いすぎないよう、いつも1個だけ
            for _ in range(20):
                if not self.a.lock.locked():
                    break
                await asyncio.sleep_ms(5)
        self.a.idle()

        async def hold():
            async with self.a.lock:         # 動かしている間は商品を出さない
                self.a.busy = "test"
                try:
                    self.a.hw.set(n, angle)
                    self.a.apps.event("moved", n, None, "test")
                    await asyncio.sleep(self.a.opt("servo_hold", 3))
                finally:
                    self.a.hw.off(n)
                    self.a.busy = ""
        self.job = asyncio.create_task(hold())
        return {"ok": True}

    async def sensor(self, req, uid):
        """8秒見張り、何かが通ったか、ふさがったままかを返す"""
        hw = self.a.hw
        if hw.blocked():
            return {"r": "blocked"}
        for _ in range(self.a.opt("sensor_wait", 2000)):
            if not hw.sensor.value():
                return {"r": "seen"}
            await asyncio.sleep_ms(4)
        return {"r": "none"}
