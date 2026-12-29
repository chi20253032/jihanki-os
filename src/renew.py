# 更新の本体。app.py から、更新するときだけ読みこむ（self は App）
import asyncio
import gc

import updater
from kernel import reset


async def with_base(self, base, b, progress):
    """OSのあとに続けて土台も書く。だめなら False（OSだけ先に入れて、土台は次の起動のあとで入れ直す）"""
    try:
        if self.guest.up:
            self.guest.relay.stop()
        gc.collect()
        await self.base.install(base, b, self.cfg["update_key"], lambda n: progress(60 + n * 4 // 10))
        return True
    except (updater.UpdateError, OSError, asyncio.TimeoutError, EOFError, MemoryError) as e:
        self.k.log("warn", "土台は、OSの再起動のあとで入れます（%r）" % e)
        return False


async def go(self, base, test=False):
    """OSは、商品を出しながら裏で受け取る。止まるのは最後の再起動だけ。土台は書く間ずっと止める"""
    def progress(n):
        self.upd["progress"] = n
    try:
        m = await updater.latest(base)
        newer = updater.check(m, self.cfg["update_key"], self.ver["build"])
        if test or not newer:
            async with self.lock:
                self.busy = "update"
                b = m.get("base_test") if test else self.base.newer(m)
                if not b or not self.base.ok:
                    raise updater.UpdateError("もう最新です")
                if self.guest.up:
                    self.guest.relay.stop()     # 書き込み中は中継を休む
                await self.base.install(base, b, self.cfg["update_key"], progress)
                self.st.save()
                self.upd["state"] = "reboot"
                await self.leave("戻る機能の試験" if test else "土台の更新", 60 if test else 45)
                await self.base.launch(b)
                raise updater.UpdateError(self.base.s["note"])
        b = self.base.newer(m)
        await updater.install(base, m, self.boot.spare(), (lambda n: progress(n * 6 // 10)) if b else progress, self.slot, self.calm)
        async with self.lock:
            self.busy = "update"
            if b and await with_base(self, base, b, progress):       # 土台も先に入れて、再起動は1回で済ませる
                self.st.save()
                self.upd["state"] = "reboot"
                await self.leave("更新", 60)
                self.boot.stage()
                await self.base.launch(b, "とOS %s" % m["version"])
                self.k.log("warn", self.base.s["note"])     # 土台を起動できなかった。OSだけ新しくする
            elif b:
                with open("data/base_next", "w") as f:
                    f.write("1")
            self.boot.stage()
            self.upd["state"] = "reboot"
            self.k.log("info", "更新 %s を入れました。再起動します" % m["version"])
            await self.leave("更新", 40)
            reset("更新のため再起動しました")
    except Exception as e:          # 何が起きても、理由を画面と記録に出す
        if self.guest.up:
            self.guest.relay.start()
            self.guest_rebind()
        self.upd["state"] = "失敗: " + (str(e) or "通信エラー")
        self.k.log("warn", "更新に失敗: %r" % e)
    finally:
        self.busy = ""
        self.going = None
