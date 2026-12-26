# 今の実物と同じ状態: 新しい並び、1.1.0が動作中、試しに失敗した3.0.1が残る。そこへ新しいUSB用ファイル
import json,sys
sys.argv=['x','none'];exec(open('/tmp/emu/mig11.py').read().split("if sys.argv")[0])
f=bytearray(open('/tmp/emu/after_mig.bin','rb').read());fs=openfs(f,0x200000,0x200000)
w=lambda p,b:(lambda h:(h.write(b),h.close()))(fs.open(p,'wb'))
w('data/boot.json',b'{"active":"a","trial":null,"tries":0,"fails":0,"note":""}')
f[0x200000:]=fs.context.buffer;b=bytes(f[0x100000:]);put(f,'last.uf2');assert b==bytes(f[0x100000:]);open('s_now.bin','wb').write(f)
