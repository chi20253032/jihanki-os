#!/usr/bin/env python3
"""画面を読んで自動で歩く機能（vision.txt、see / go / leave / talk / choose）を、にせのあつ森で試す。
本物の画面は使わない。地図、ピン、会話の色と大きさだけを本物に合わせて描き、にせの自販機に届いた操作で動かす。
RELAY=miniflare@4とwsの入ったフォルダ python3 tests/walk.py"""
import base64, hashlib, json, os, pathlib, shutil, subprocess, sys, time
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent; R = os.environ["RELAY"]; PORT = int(os.environ.get("PORT", 8487)); B = "http://127.0.0.1:%d" % PORT; bad = 0
def ok(x, n):
    global bad
    print("OK" if x else "NG", n, flush=True); bad += not x
shutil.copy(ROOT / "tests/relay.mjs", R + "/relay2.mjs"); CMD = pathlib.Path(R) / "cmd.txt"; CMD.write_text("")
q = subprocess.Popen(["node", R + "/relay2.mjs", str(PORT)], stdout=subprocess.PIPE, text=True, env={**os.environ, "RELAY_SRC": str(ROOT / "relay/src/index.js")}); assert "READY" in q.stdout.readline()
KEY = "cd" * 24; ID = base64.urlsafe_b64encode(hashlib.sha256((KEY + ":screen").encode()).digest()).decode()[:24]
(pathlib.Path(R) / "pico2.mjs").write_text('''import W from 'ws';import{appendFileSync}from'fs';const w=new W('ws://127.0.0.1:%d/pico/%s',{headers:{'x-nonce':'0'.repeat(32)}});w.on('open',()=>console.log('UP'));
w.on('message',m=>{if(m=='pong')return;const[,n,...b]=String(m).split(' ');const c=JSON.parse(b.join(' '));if(c.do==='play')appendFileSync('%s',JSON.stringify(c.text)+'\\n');w.send(JSON.stringify({n:+n,r:{running:null,note:'',link:'つながっています'}}))});''' % (PORT, hashlib.sha256(KEY.encode()).hexdigest(), CMD))
# にせの島：横128×縦104マス。水の川に橋が1つ、家、地図に無い見えない箱が1つ
GAME = r'''
(()=>{const C=document.createElement('canvas');C.width=1920;C.height=1080;const g=C.getContext('2d');const CX=1586.5,CY=797.75,K=3.003;
const G=window.G={x:50,y:40,vx:0,vy:0,q:[],mode:'map',said:0,pick:0,t:performance.now(),log:[],box:[73,38,3,5],talk:['しずえ：こんばんは','きょうは　なにを　しますか？'],opts:['はなす','さようなら'],chose:null,late:350};
const solid=(x,y)=>{if(y<20||y>85||x<30||x>112)return 1;if(x>=80&&x<86&&!(y>=60&&y<64))return 1;if(x>=60&&x<65&&y>=30&&y<36)return 1;const b=G.box;return x>=b[0]&&x<b[0]+b[2]&&y>=b[1]&&y<b[1]+b[3]||x>=96&&x<104&&y>=50&&y<55};
const rect=(x,y,w,h,c)=>{g.fillStyle=c;g.fillRect(CX+(x-32)*K,CY+(y-16)*K,w*K,h*K)};
function draw(){g.fillStyle=G.mode==='black'?'#060606':'#3a5a8a';g.fillRect(0,0,1920,1080);if(G.mode==='black')return;
 if(G.mode==='talk'||G.mode==='pick'){g.fillStyle='rgb(254,253,226)';g.beginPath();g.roundRect(390,680,1150,310,90);g.fill();if(G.mode==='talk'){g.fillStyle='rgb(255,183,0)';g.beginPath();g.moveTo(936,962);g.lineTo(984,962);g.lineTo(960,994);g.fill()}
  if(G.mode==='pick'){g.fillStyle='rgb(255,239,150)';g.beginPath();g.roundRect(1356,304,484,400,60);g.fill();g.fillStyle='rgb(255,205,0)';g.fillRect(1430,385+G.pick*82,260,28)}return}
 if(G.mode==='room'){g.fillStyle='#c08040';g.fillRect(200,100,1500,800);return}
 g.fillStyle='rgb(252,251,226)';g.fillRect(1494,746,400,304);g.fillStyle='rgb(138,220,186)';g.fillRect(1503,755,381,286);rect(30,20,82,65,'rgb(57,127,57)');rect(34,58,76,8,'rgb(190,171,99)');rect(80,20,6,65,'rgb(138,220,186)');rect(80,60,6,4,'rgb(125,120,112)');rect(60,30,5,6,'rgb(255,175,0)');rect(96,50,8,5,'rgb(255,175,0)');
 const px=CX+(G.x-32)*K,py=CY+(G.y-.4-16)*K-.8;g.fillStyle='rgb(252,251,226)';g.beginPath();g.arc(px,py-22,16,0,7);g.fill();g.fillStyle='rgb(255,100,25)';g.beginPath();g.arc(px,py-22,13,Math.PI,0);g.lineTo(px,py);g.closePath();g.fill();g.fillStyle='rgb(252,251,226)';g.beginPath();g.arc(px,py-22,4.5,0,7);g.fill()}
G.run=t=>{const L=[];let keep='';for(const s of t.split(/[\n;]/).map(x=>x.trim()).filter(Boolean)){const[a,b]=s.split(/\s+/),m=a.match(/^l\((-?\d+),(-?\d+)\)(\+B)?$/);if(a==='wait')L.push([0,0,+b,'']);else if(m){const k=m[3]?1.42:1;L.push([m[1]/100*k,m[2]/100*k,+b,''])}else if(a!=='free')L.push([0,0,+(b||.1),a])}G.q=L;G.log.push(t)};
const key=k=>{if(k==='A'&&G.mode==='map'&&Math.abs(G.x-100)<1.2&&G.y<56.2&&G.y>54.9)go('black',900,'room');else if(k==='B'&&G.mode==='talk'){G.said++;if(G.said>=G.talk.length){G.mode='pick'}}else if(G.mode==='pick'){if(k==='DOWN')G.pick=Math.min(1,G.pick+1);if(k==='UP')G.pick=Math.max(0,G.pick-1);if(k==='A'){G.chose=G.opts[G.pick];go('black',400,'map')}}};
const go=(m,ms,n)=>{G.mode=m;setTimeout(()=>{G.mode=n;if(n==='room')G.in=1},ms)};
setInterval(()=>{const n=performance.now();let dt=Math.min(.1,(n-G.t)/1000);G.t=n;let sx=0,sy=0;if(G.q.length){const c=G.q[0];if(c[3]&&!c[4]){c[4]=1;key(c[3])}sx=c[0];sy=c[1];c[2]-=dt;if(c[2]<=0)G.q.shift()}
 if(G.mode==='room'&&sy<-.5&&G.in){G.in=0;G.x=100;G.y=56.5;go('black',700,'map')}
 const k=Math.min(1,dt*4);G.vx+=(sx*3.7-G.vx)*k;G.vy+=(-sy*3.7-G.vy)*k;if(G.mode==='map'){const x=G.x+G.vx*dt,y=G.y+G.vy*dt;if(!solid(x+Math.sign(G.vx)*.3,G.y))G.x=x;if(!solid(G.x,y+Math.sign(G.vy)*.3))G.y=y}draw()},16);
const st=C.captureStream(30);draw();navigator.mediaDevices.enumerateDevices=async()=>[{kind:'videoinput',deviceId:'x',groupId:'g',label:'USB Capture HDMI'}];navigator.mediaDevices.getUserMedia=async c=>{if(c.audio)throw new Error('no');return new MediaStream(st.getVideoTracks().map(t=>t.clone()))};
setInterval(async()=>{try{for(const l of(await(await fetch('/fakecmd')).text()).split('\n'))if(l)setTimeout(()=>G.run(JSON.parse(l)),G.late)}catch{}},30)})();
'''
OCRJS = "window.OCR={async load(){},async read(c){const t=G.mode==='pick'&&c.width<600?G.opts.map((t,i)=>({text:t,conf:.99,box:[80,75+i*82,200,40]})):G.mode==='talk'||G.mode==='pick'?[{text:G.talk[Math.min(G.said,G.talk.length-1)],conf:.98,box:[10,60,300,40]}]:[{text:'AM 0:24',conf:.5,box:[60,900,200,50]}];return{lines:t,ms:1}}}"
seen = [0]
def cmds(r):
    t = CMD.read_text(); new = t[seen[0]:]; seen[0] = len(t); r.fulfill(body=new, content_type="text/plain")
pi = None
try:
    pi = subprocess.Popen(["node", R + "/pico2.mjs"], stdout=subprocess.PIPE, text=True); assert "UP" in pi.stdout.readline()
    with sync_playwright() as p:
        br = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"]); c = br.new_context(viewport={"width": 1000, "height": 640}); a = c.new_page(); er = []; a.on("pageerror", lambda e: er.append(str(e)))
        a.add_init_script(GAME); a.route("**/fakecmd", cmds); a.route("**/ocr/ocr.js", lambda r: r.fulfill(body=OCRJS, content_type="text/javascript"))
        a.goto(B + "/screen#" + ID); a.evaluate("()=>{role='src';S.set('role','src');start()}"); [a.wait_for_timeout(300) for _ in range(60) if not a.evaluate("!!vt&&document.querySelector('#s1').textContent.includes('見えます')")]
        def call(name, **x):
            r = a.evaluate("async([k,n,x])=>(await(await fetch('/mcp/'+k,{method:'POST',body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:n,arguments:x}})})).json()).result", [KEY, name, x]); t = r["content"][0]["text"]
            try: return json.loads(t)
            except ValueError: return t
        G = lambda k: a.evaluate("G." + k)
        a.wait_for_timeout(500); s = call("see"); print("  ", s, er); ok(s["what"] == "歩ける" and abs(s["pos"][0] - 50) < .7 and abs(s["pos"][1] - 40) < .7, "地図のピンから、今の場所が1マス以内で分かる")
        s = call("see", text=True); ok("AM 0:24（あやしい）" in s["text"], "読めた文字を返し、自信がない所は印を付ける")
        m = call("island"); ok("=" in m and "~" in m and "h" in m and ":" in m, "島の水、橋、道、家が、文字の地図になる")
        call("places", save="家", at=[100, 57]); ok(call("places") == {"家": [100, 57]}, "場所に名前を付けて覚える")
        ok("覚えていません" in call("go", to="どこか"), "知らない場所には行かない")
        t = time.time(); s = call("go", at=[74.5, 47]); t = time.time() - t; print("   %.1f秒" % t, s, G("x"), G("y")); ok(s["ok"] and abs(G("x") - 74.5) < 1.1 and abs(G("y") - 47) < 1.1, "見えない箱があっても、よけて着く")
        t = time.time(); s = call("go", to="家", enter=True); t = time.time() - t; n = len(G("log")); print("   %.1f秒 操作%d回" % (t, n), s); ok(s.get("inside") and G("mode") == "room", "橋を渡って家の前へ行き、中に入る"); ok(t < 45, "通信が0.35秒遅れても、行きすぎてうろうろしない")
        s = call("leave"); ok(s["ok"] and G("mode") == "map", "外へ出る")
        a.evaluate("G.x=50;G.y=40;G.box=[0,0,0,0]"); a.wait_for_timeout(300); s = call("go", at=[90, 75]); ok(s["ok"] and G("x") > 86, "川は橋からだけ渡る"); s = call("go", at=[83, 30]); ok(not s["ok"], "水の上へは行かない")
        a.evaluate("G.mode='talk'"); a.wait_for_timeout(200); s = call("see"); ok(s["what"] == "文の終わり" and s["pos"] is None, "会話の画面だと分かる")
        s = call("talk"); print("  ", s); ok(s["said"][:2] == ["しずえ：こんばんは", "きょうは　なにを　しますか？"] and s["choice"] == ["はなす", "さようなら"] and s["pick"] == "はなす" and G("chose") is None, "会話を読んで進め、選ぶ所で止まる")
        s = call("choose", text="おかね"); ok(not s["ok"] and G("chose") is None, "無い選択肢は押さない"); s = call("choose", text="さようなら"); a.wait_for_timeout(700); ok(s["ok"] and G("chose") == "さようなら", "選んだものだけを押す")
        a.wait_for_timeout(400); a.evaluate("G.mode='map';G.x=69;G.y=40.5;G.box=[73,30,3,14]"); a.wait_for_timeout(500); t = time.time(); s = call("go", at=[78, 40.5]); t1 = time.time() - t; call("go", at=[69, 40.5]); t = time.time(); s2 = call("go", at=[78, 40.5]); t2 = time.time() - t; print("   壁を回る 1回目%.1f秒 2回目%.1f秒" % (t1, t2)); ok(s["ok"] and s2["ok"] and t2 <= t1 + .5, "知らない壁を回り、2回目は覚えた道で行く"); a.evaluate("G.box=[0,0,0,0]")
        a.evaluate("G.x=50;G.y=40"); a.wait_for_timeout(300); s = call("check", box=[78, 58, 87, 65]); ok(s["count"].get("=", 0) >= 18 and len(s["rows"]) == 8 and "60×60" in call("check", box=[0, 0, 99, 99]), "地図の一部を、1マスずつ確かめられる")
        s = call("rules"); ok("島クリエイター" in s["topics"] and "崖" in json.dumps(call("rules", topic="島クリエイター"), ensure_ascii=False), "決まりのメモを引ける")
        a.wait_for_timeout(500); a.evaluate("G.mode='black'"); a.wait_for_timeout(300); s = call("go", at=[60, 60]); ok(not s["ok"] and "地図" in s["why"], "地図が見えないときは、歩かずに止まる")
        ok(not er, "画面のエラーなし"); er and print(er); br.close()
finally:
    q.terminate(); pi and pi.terminate()
print("歩く: 全部OK" if not bad else "歩く: NG %d" % bad); sys.exit(bool(bad))
