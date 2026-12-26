import sys
from littlefs import LittleFS
def build(out,main,b):
    f=bytearray(open('/tmp/emu/installed.bin','rb').read())
    fs=LittleFS(block_size=4096,block_count=512,mount=False,prog_size=256,read_size=32,cache_size=256,lookahead_size=32)
    fs.context.buffer=bytearray(f[0x200000:]);fs.mount()
    with fs.open('slot_a/app.py','wb') as g:g.write(main.encode())
    f[0x200000:]=fs.context.buffer
    with fs.open('slot_a/version.json','wb') as g:g.write(b'{"version":"99.0.0","build":1}')
    with fs.open('slot_a/base.py','wb') as g:g.write(open('/home/claude/jihanki-repo/src/base.py','rb').read())
    f[0x200000:]=fs.context.buffer
    a=open('/tmp/emu/b1.bin','rb').read();f[0x2000:0x100000]=a+b'\xff'*(0xfe000-len(a))
    b=open(b,'rb').read();f[0x100000:0x200000]=b+b'\xff'*(0x100000-len(b))
    open(out,'wb').write(f);return fs
if __name__=='__main__':
    fs=build('/tmp/emu/x.bin','print(1)','/tmp/emu/b2.bin');print(fs.listdir('/'),fs.listdir('/slot_a')[:40])
