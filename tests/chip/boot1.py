import mk,sys
mk.build('/tmp/emu/stale.bin','import time,basectl\nfrom machine import reset\nprint("[BOOT]",basectl.NUMBER,basectl.info())\ntry:\n  open("data/z").close(); n=1\nexcept OSError: n=0\nif not n:\n  f=open("data/z","w");f.close();print("[TRY]");basectl.boot(0x2000)\nfor i in range(130):\n  time.sleep_ms(200)\nprint("[END]")\n','/tmp/emu/b2.bin')
