# 健康診断から明示的に開始したときだけ、操作中のPCと1分間往復する。
import asyncio
import time
from web import ApiError


class Test:
    def __init__(self):
        self.task = None
        self.message = "測定前です"

    def start(self, ip, wlan):
        if self.task:
            raise ApiError("すでに測定中です")
        # 接続先は管理画面を開いた端末だけ。外部や友達用Wi-Fiには接続しない。
        addr, mask = wlan.ifconfig()[:2]
        if not ip or len(ip.split(".")) != 4 or ip == addr or ip.startswith("192.168.4."):
            raise ApiError("家庭内のPCから操作してください")
        for a, b, m in zip(addr.split("."), ip.split("."), mask.split(".")):
            if (int(a) ^ int(b)) & int(m):
                raise ApiError("自販機と同じネットワークのPCから操作してください")
        self.message = "PCに接続しています"
        self.task = asyncio.create_task(self.run(ip))

    def stop(self):
        if self.task:
            self.task.cancel()
            self.task = None
            self.message = "中止しました"

    async def run(self, ip):
        task = self.task
        try:
            await asyncio.wait_for(self.echo(ip), 75)
            self.message = "通信が終わりました。測定結果はPCで確認してください"
        except (OSError, EOFError, asyncio.TimeoutError, MemoryError):
            self.message = "測定できません。PCの待ち受けと接続を確認してください"
        finally:
            if self.task is task:
                self.task = None

    async def echo(self, ip):
        r, w = await asyncio.open_connection(ip, 39727)
        try:
            if await r.readexactly(8) != b"JHKLAN1\n":
                raise OSError()
            self.message = "測定中です。約60秒かかります"
            start = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), start) < 65000:
                data = await r.read(4096)
                if not data:
                    if time.ticks_diff(time.ticks_ms(), start) < 59000:
                        raise OSError()
                    return
                w.write(data)
                await w.drain()
                await asyncio.sleep_ms(0)
            raise OSError()
        finally:
            w.close()
            await w.wait_closed()
