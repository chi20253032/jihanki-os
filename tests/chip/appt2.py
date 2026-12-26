import sys, mk
from littlefs import LittleFS
import json
ROOT='/home/claude/jihanki-repo/'
W='''
import sys
class WLAN:
    IF_STA=0; IF_AP=1; PM_NONE=0; PM_PERFORMANCE=0; SEC_WPA2=3
    def __init__(s,i=0): s.i=i; s.a=False
    def active(s,v=None):
        if v is None: return s.a
        s.a=v
    def isconnected(s): return s.i==0
    def ifconfig(s,*a): return ("192.168.0.9","255.255.255.0","192.168.0.1","192.168.0.1")
    def ipconfig(s,*a,**k): return ("192.168.0.9","255.255.255.0")
    def status(s,*a): return -50 if a else 3
    def config(s,*a,**k): return b"123456" if a else None
    def connect(s,*a,**k): pass
    def disconnect(s): pass
    def scan(s): return []
    def deinit(s): pass
class N: pass
n=N(); n.WLAN=WLAN; n.STA_IF=0; n.AP_IF=1
for k in ("country","hostname"): setattr(n,k,lambda *a:None)
n.STAT_WRONG_PASSWORD=-3; n.STAT_NO_AP_FOUND=-2; n.STAT_CONNECT_FAIL=-1
sys.modules["network"]=n
import drivers
P=drivers.Pin
class Pn:
    IN=P.IN; OUT=P.OUT; PULL_UP=P.PULL_UP
    def __new__(c,*a,**k):
        if a[0]=="LED": return Led()
        return P(*a,**k)
class Led:
    def __getattr__(s,k): return lambda *a:0
drivers.Pin=Pn
import app0, asyncio, gc, json, time
async def drive(a):
    await asyncio.sleep(3)
    for n in range(6):
        t=time.ticks_ms(); print("[ADMIN]",n)
        r=await a.admin(None,"1"); b=json.dumps(r); print("[LEN]",len(b),gc.mem_free(),time.ticks_diff(time.ticks_ms(),t))
        await asyncio.sleep(1)
    print("[END]")
M=app0.App.main
async def main(s):
    asyncio.create_task(drive(s)); await M(s)
app0.App.main=main
def run(boot,slot):
    app0.App.GUEST=GUEST
    app0.run(boot,slot)
'''
for g in (0,1):
    mk.build('/tmp/emu/a%d.bin'%g,'x','/tmp/emu/b2.bin')
    f=bytearray(open('/tmp/emu/a%d.bin'%g,'rb').read());fs=LittleFS(block_size=4096,block_count=512,mount=False,prog_size=256,read_size=32,cache_size=256,lookahead_size=32);fs.context.buffer=bytearray(f[0x200000:]);fs.mount()
    wr=lambda p,b:(lambda h:(h.write(b),h.close()))(fs.open(p,'wb'))
    sys.path.insert(0,'/home/claude/jihanki-repo/src')
    import re
    import os
    wr('slot_a/app0.py',open(ROOT+'src/app.py','rb').read()); [wr('slot_a/'+x,open(ROOT+'src/'+x,'rb').read()) for x in ('store.py','drivers.py','base.py','portal.py','web.py','guard.py')]; wr('slot_a/app.py',W.replace('GUEST=GUEST','GUEST=%d'%g).encode())
    src=open(ROOT+'src/store.py').read().split('def arms')[0].split('class Store')[0];ns={};exec(src,ns);d=ns['DEFAULT'];d['settings']['guest_on']=bool(g);d['settings']['guest_pass']='abcdefgh1234'
    d['users']={'1':{'name':'おや','balance':100,'hash':'x','admin':True,'salt':'x'}}
    wr('data/state.json',json.dumps(d).encode());wr('data/config.json',json.dumps({'wifi_ssid':'x','wifi_pass':'xxxxxxxx','update_key':'k'*32,'setup_code':'123456','repo':'a/b','update_url':'http://x/','health_wait':2}).encode())
    [fs.mkdir('slot_b')]; [wr('slot_b/'+n,fs.open('slot_a/'+n,'rb').read()) for n in fs.listdir('slot_a') if n!='www']; fs.mkdir('slot_b/www'); [wr('slot_b/www/'+n,fs.open('slot_a/www/'+n,'rb').read()) for n in fs.listdir('slot_a/www')]; wr('data/boot.json',b'{"active":"a","trial":"b","tries":0,"fails":0,"note":""}')
    f[0x200000:]=fs.context.buffer;open('/tmp/emu/a%d.bin'%g,'wb').write(f)
