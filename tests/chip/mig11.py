# 2.0 が入っているPicoに、使った跡（設定・在庫・アカウント）を足し、最後のUSB用ファイルを上から書く
import struct,json,hashlib,sys
from littlefs import LittleFS
def put(f,p):
    raw=open(p,'rb').read()
    done=set()
    for i in range(0,len(raw),512):
        h=struct.unpack('<8I',raw[i:i+32]);o=h[3]-0x10000000
        if o>=0x400000: continue
        s=o&~4095
        if s not in done: f[s:s+4096]=b'\xff'*4096;done.add(s)
        f[o:o+h[4]]=raw[i+32:i+32+h[4]]
def openfs(f,o,n):
    fs=LittleFS(block_size=4096,block_count=n//4096,mount=False,prog_size=256,read_size=32,cache_size=256,lookahead_size=32)
    fs.context.buffer=bytearray(f[o:o+n]);fs.mount();return fs
D={'settings.json':json.dumps({'name':'おうち自販機','x':list(range(900))}).encode(),'users.json':b'{"a":"b"}'*700,'log.txt':b'log line\n'*3000}
if sys.argv[1]=='make':
    f=bytearray(b'\xff'*0x400000);put(f,'/home/claude/out/jihanki-os-1.1.uf2')
    fs=openfs(f,0x180000,0x280000)
    for k,v in D.items():
        with fs.open('data/'+k,'wb') as g:g.write(v)
    fs.mkdir('slot_b')
    for n in fs.listdir('slot_a'):
        if n!='www':
            h=fs.open('slot_a/'+n,'rb').read(); g=fs.open('slot_b/'+n,'wb'); g.write(h if n!='version.json' else b'{"version":"2.0.3","build":4}'); g.close()
    g=fs.open('data/boot.json','wb'); g.write(b'{"active":"a","trial":null,"tries":0,"fails":1,"note":""}'); g.close()
    f[0x180000:]=fs.context.buffer
    before=bytes(f[0x100000:]);put(f,'last.uf2');assert before==bytes(f[0x100000:]);print('0x100000より後ろは無傷')
    open('s_mig.bin','wb').write(f)
else:
    f=open('after_mig.bin','rb').read();fs=openfs(f,0x200000,0x200000)
    for k,v in D.items(): print(k, fs.open('data/'+k,'rb').read()==v)
    print(fs.listdir('/'),fs.listdir('/slot_a')[:30])
