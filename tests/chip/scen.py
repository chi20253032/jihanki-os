# 本物の base.py を使って、更新→確定→再起動 などを順に試す
import mk
MAIN='''
import sys, os, time, basectl
from machine import reset
sys.path.insert(0,"slot_a")
import base
MODE=%r
print("[BOOT] base", basectl.NUMBER, basectl.info())
if not (MODE=="nobuy" and basectl.info()[2]&1): base.early()
else:
    print("[NOBUY]")
    while 1: time.sleep_ms(200)
print("[NOW]", basectl.info())
B=base.Base(lambda l,m: print("[LOG]",m))
B.start()
def step():
    try: n=int(open("data/step").read())
    except OSError: n=0
    f=open("data/step","w"); f.write(str(n+1)); f.close(); return n
n=step()
print("[STEP]",n,"state",B.s["state"],"bad",B.s["bad"])
if n==0:
    B.s.update({"state":"trial","want":WANT,"from":basectl.NUMBER,"tries":0}); B.save()
    print("[TRY]", basectl.boot(B.other()[0]))
elif B.trial:
    if MODE=="sick": B.back("sick")
    B.healthy(); print("[HEALTHY]"); time.sleep_ms(300); reset()
print("[END] base", basectl.NUMBER, "part", B.part)
'''
for name,mode,img,want in [('up','up','b2',2),('nobuy','nobuy','b2',2),('broken','up','b900',900),('sick','sick','b2',2)]:
    mk.build('/tmp/emu/s_%s.bin'%name,(MAIN%mode).replace('WANT',str(want)),'/tmp/emu/%s.bin'%img)
