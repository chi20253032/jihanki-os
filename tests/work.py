#!/usr/bin/env python3
"""中継所1.6の作業（1マス幅の橋、動きの終わり待ち、石畳、1周、日付の安全、置く前の確認）を、にせのあつ森とにせのSwitchで試す。
RELAY=miniflare@4とwsの入ったフォルダ python3 tests/work.py"""
import base64, hashlib, json, os, pathlib, re, shutil, subprocess, sys, threading, time
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent; R = os.environ["RELAY"]; PORT = int(os.environ.get("PORT", 8491)); B = "http://127.0.0.1:%d" % PORT; bad = 0
def ok(x, n):
    global bad
    print("OK" if x else "NG", n, flush=True); bad += not x
# 日付の決まりだけを、先に全部の組み合わせで試す
RULE = r'''
import{guard,keys,badDay,strips,around}from'%s';const e=[],t=(n,x)=>{if(!x)e.push(n)};
const D=(...d)=>({flat:true,kind:'date',date:d}),K=s=>keys(s),day=[2026,12,30,1,0],g=(s,v,now=day)=>guard(K(s),v,now);
for(let m=1;m<13;m++)for(let d=1;d<32;d++)for(const h of[0,10,23]){const no=m===12&&(d===31||d===30&&h===23);t(`${m}/${d} ${h}`,!!g('A 0.1',D(2026,m,d,h,0))===no)}
t('読めない',g('A 0.1',{flat:true,kind:'date',date:null}));t('変えてから決定',g('UP 0.1; A 0.1',D(2026,12,30,10,0)));t('スティックで変えて決定',g('l(0,100) 0.2; A 0.1',D(2026,12,30,10,0)));t('右へ動いて決定はよい',!g('repeat 3; RIGHT 0.1; end; A 0.1',D(2026,12,29,10,0)));t('2回は断る',g('A 0.1; A 0.1',D(2026,12,29,10,0)));t('押すだけなら動かせる',!g('UP 0.1',D(2026,12,30,10,0)));
t('HOMEから一気に',g('HOME 0.1; X 0.1; A 0.1; A 0.1; A 0.1; UP 0.1; A 0.1; A 0.1',{flat:false}));t('HOMEから時刻の画面まではよい',!g('HOME 0.1; X 0.1; A 0.1; repeat 8; RIGHT 0.1; end; A 0.1; A 0.1; A 0.1; UP 0.1',{flat:false}));t('くり返しの中の決定も数える',g('HOME 0.1; repeat 5; A 0.1; end',{flat:false}));t('見えないときは厳しく',g('HOME 0.1; repeat 4; A 0.1; end',null)&&!g('HOME 0.1; repeat 2; A 0.1; end',null));
t('31日は時刻の画面で決定できない',g('A 0.1',{flat:true,kind:'clock',date:null},[2026,12,31,1,0])&&!g('A 0.1',{flat:true,kind:'clock'}));t('設定の一覧',g('A 0.1; A 0.1; A 0.1',{flat:true,kind:null}));t('ゲームの中は自由',!g('repeat 40; A 0.1; end',{flat:false}));t('一緒に押す決定',keys('L+A 0.1; l(100,0)+A 0.2').filter(k=>k==='A').length===2);
const s=strips([[1,1],[2,1],[3,1],[5,1],[2,2]],[1,1,9,2]);t('列に分ける',s.length===3&&s[0].n===3);const a=around(['hhh......hhh','hhh......hhh','............'],[0,0],[1,2]);t('家との距離',a.length===2&&a[0].away===1&&a[1].side==='右');
console.log(e.length?'NG '+e.join('、'):'OK')'''
r = subprocess.run(["node", "--input-type=module", "-e", RULE % (ROOT / "relay/src/work.js")], capture_output=True, text=True).stdout.strip(); ok(r == "OK", "12月31日の決定だけを必ず止め、ほかの日は止めない " + (r if r != "OK" else ""))
shutil.copy(ROOT / "tests/relay.mjs", R + "/relay_%d.mjs" % PORT); CMD = pathlib.Path(R) / ("cmd_%d.txt" % PORT); CMD.write_text("")
q = subprocess.Popen(["node", R + "/relay_%d.mjs" % PORT, str(PORT)], stdout=subprocess.PIPE, text=True, env={**os.environ, "RELAY_SRC": str(ROOT / "relay/src/index.js")}); assert "READY" in q.stdout.readline()
KEY = "ab" * 24; ID = base64.urlsafe_b64encode(hashlib.sha256((KEY + ":screen").encode()).digest()).decode()[:24]
(pathlib.Path(R) / ("pico_%d.mjs" % PORT)).write_text('''import W from 'ws';import{appendFileSync}from'fs';const M={'悪い':'HOME 0.1\\nX 0.1\\nrepeat 6\\nA 0.1\\nend'};const w=new W('ws://127.0.0.1:%d/pico/%s',{headers:{'x-nonce':'0'.repeat(32)}});w.on('open',()=>console.log('UP'));
w.on('message',m=>{if(m=='pong')return;const[,n,...b]=String(m).split(' ');const c=JSON.parse(b.join(' '));let t=c.do==='play'?c.text:c.do==='press'?c.keys+' '+(c.sec||.1):c.do==='run'?M[c.name]:'';if(t)appendFileSync('%s',JSON.stringify(t)+'\\n');w.send(JSON.stringify({n:+n,r:c.do==='read'?{name:c.name,text:M[c.name]}:{running:null,note:'',link:'つながっています'}}))});''' % (PORT, hashlib.sha256(KEY.encode()).hexdigest(), CMD))
# にせの島：横に流れる川に、1マス幅の橋が1本。家が2けん。工事中はAで石畳。HOMEからは、にせのSwitchの設定
GAME = r'''
(()=>{const C=document.createElement('canvas');C.width=1920;C.height=1080;const g=C.getContext('2d');const CX=1586.5,CY=797.75,K=3.003;
const G=window.G={x:50,y:40,vx:0,vy:0,f:[0,1],q:[],mode:'map',t:performance.now(),log:[],late:250,tile:new Set,craft:0,skip:0,said:0,talk:[],opts:[],pick:0,chose:[],date:[2026,12,29,20,5],net:true,row:0,col:0,saves:0,quits:0,started:[],built:0,bad31:0,down:0};
const house=()=>G.built&&G.date[2]===30||G.done?[[60,30,5,5],[96,50,8,5]]:[[96,50,8,5]];
const solid=(x,y)=>{if(y<20||y>95||x<30||x>112)return 1;if(y>=66&&y<76&&!(x>=57&&x<58))return 1;return house().some(b=>x>=b[0]&&x<b[0]+b[2]&&y>=b[1]&&y<b[1]+b[3])};
const rect=(x,y,w,h,c)=>{g.fillStyle=c;g.fillRect(CX+(x-32)*K,CY+(y-16)*K,w*K,h*K)};
function draw(){g.fillStyle=G.mode==='black'?'#060606':'#3a5a8a';g.fillRect(0,0,1920,1080);if(G.mode==='black')return;
 if(['home','set','clock','date'].includes(G.mode)){g.fillStyle='rgb(239,239,239)';g.fillRect(0,0,1920,1080);g.fillStyle='rgb(0,111,247)';if(G.mode==='date')g.fillRect(1432,462,256,112);if(G.mode==='clock'&&G.net)g.fillRect(1494,230,72,38);return}
 if(['talk','pick','saving'].includes(G.mode)){g.fillStyle='rgb(254,253,226)';g.beginPath();g.roundRect(390,680,1150,310,90);g.fill();if(G.mode!=='pick'){g.fillStyle='rgb(255,183,0)';g.beginPath();g.moveTo(936,962);g.lineTo(984,962);g.lineTo(960,994);g.fill()}
  else{g.fillStyle='rgb(255,239,150)';g.beginPath();g.roundRect(1356,304,484,400,60);g.fill();g.fillStyle='rgb(255,205,0)';g.fillRect(1430,385+G.pick*82,260,28)}return}
 if(['room','anim','title'].includes(G.mode)){g.fillStyle='#c08040';g.fillRect(200,100,1500,800);return}
 if(G.craft){g.fillStyle='rgb(253,250,226)';g.fillRect(1716,60,12,126);g.fillRect(1852,60,12,126);g.fillStyle='rgb(136,127,99)';g.fillRect(1826,46,36,40)}
 g.fillStyle='rgb(252,251,226)';g.fillRect(1494,746,400,304);g.fillStyle='rgb(138,220,186)';g.fillRect(1503,755,381,286);rect(30,20,82,75,'rgb(57,127,57)');rect(30,66,82,10,'rgb(138,220,186)');rect(57,66,1,10,'rgb(57,127,57)');for(const b of house())rect(...b,'rgb(255,175,0)');for(const t of G.tile){const[x,y]=t.split(',').map(Number);rect(x,y,1,1,'rgb(190,171,99)')}
 const px=CX+(G.x-32)*K,py=CY+(G.y-.4-16)*K-.8;g.fillStyle='rgb(252,251,226)';g.beginPath();g.arc(px,py-22,16,0,7);g.fill();g.fillStyle='rgb(255,100,25)';g.beginPath();g.arc(px,py-22,13,Math.PI,0);g.lineTo(px,py);g.closePath();g.fill();g.fillStyle='rgb(252,251,226)';g.beginPath();g.arc(px,py-22,4.5,0,7);g.fill()}
G.run=t=>{const L=t.split(/[\n;]/).map(x=>x.trim()).filter(Boolean),one=(i,out)=>{for(;i<L.length;i++){const[a,b]=L[i].split(/\s+/);if(a==='end')return i;if(a==='repeat'){const q=[];i=one(i+1,q);for(let k=0;k<+b;k++)out.push(...q.map(x=>[...x]));continue}const m=a.match(/^l\((-?\d+),(-?\d+)\)(\+[AB])?$/);if(a==='wait'||a==='free')out.push([0,0,+(b||.02),'']);else if(m){const k=m[3]==='+B'?1.42:1;out.push([m[1]/100*k,m[2]/100*k,+b,m[3]==='+A'?'A':''])}else out.push([0,0,+(b||.1),a])}return i};const o=[];one(0,o);G.q=o;G.log.push(t)};
const go=(m,ms,n,f)=>{G.mode=m;setTimeout(()=>{G.mode=n;f&&f()},ms)};
const say=(talk,opts=[])=>{G.talk=talk;G.opts=opts;G.said=0;G.pick=0;G.mode='talk'};
const key=k=>{const m=G.mode;
 if(k==='HOME'){if(['map','saving','room'].includes(m)||m==='talk'){G.was=m;G.mode='home';G.hx=0;G.hm='game'}else if(m!=='black'){G.mode='home';G.hm='game'}return}
 if(m==='home'){if(k==='X'&&G.was==='saving'){G.hm='ask'}else if(k==='A'){if(G.hm==='ask'){G.quits++;G.hm='game';G.was='off'}else if(G.hm==='set'){G.mode='set';G.row=0}else if(G.hm==='game'){G.hm='user'}else if(G.hm==='user'){G.hm='x';G.started.push(G.date.slice(0,4).join('/'));if(G.date[1]===12&&G.date[2]===31)G.bad31++;go('black',47000,'title')}}else if(k==='DOWN')G.hm='row';else if(k==='RIGHT'&&G.hm==='row'){if(++G.hx>=8)G.hm='set'}return}
 if(m==='title'&&k==='A'){go('black',1500,'map',()=>{G.craft=0;G.net=G.net;if(G.date[2]===30)say(['しずえ：おはようございます','あたらしい　おうちが　できました']);});return}
 if(m==='set'){if(k==='A')G.mode='clock',G.row=0;return}
 if(m==='clock'){if(k==='A'&&G.row===0){G.net=!G.net}else if(k==='A'&&G.row===2&&!G.net){G.mode='date';G.col=0}else if(k==='DOWN')G.row=Math.min(G.net?1:2,G.row+1);else if(k==='UP')G.row=Math.max(0,G.row-1);else if(k==='B')G.mode='set';return}
 if(m==='date'){const d=k==='UP'?1:k==='DOWN'?-1:0;if(d&&G.col<5)G.date[G.col]+=d*(G.jam&&G.col===2?2:1);if(k==='RIGHT')G.col=Math.min(5,G.col+1);if(k==='LEFT')G.col=Math.max(0,G.col-1);if(k==='A'){G.oks=(G.oks||[]).concat(G.date.slice(1,4).join('/'));G.mode='clock'}return}
 if(m==='map'&&k==='A'&&G.craft){G.lock=performance.now()+640;const p=[Math.floor(G.x)+G.f[0],Math.floor(G.y)+G.f[1]].join();if(G.skip>0&&!G.tile.has(p)){G.skip--;return}if(G.erase)G.tile.delete(p);else if(!G.tile.has(p))G.tile.add(p);return}
 if(m==='map'&&k==='MINUS'){setTimeout(()=>{if(!G.nosave){G.saves++;G.mode='saving';G.talk=['記録が終わりました！'];G.said=0}else G.mode='anim'},2500);return}
 if(m==='map'&&k==='A'&&Math.abs(G.x-100)<1.2&&G.y<56.2&&G.y>54.9){go('black',900,'room',()=>{G.down=0});return}
 if(k==='B'&&m==='talk'||k==='A'&&m==='talk'){G.said++;if(G.said>=G.talk.length)G.mode=G.opts.length?'pick':G.inside?'room':'map';return}
 if(m==='pick'){if(k==='DOWN')G.pick=Math.min(G.opts.length-1,G.pick+1);if(k==='UP')G.pick=Math.max(0,G.pick-1);if(k==='A'){G.chose.push(G.opts[G.pick]);const n=G.chose.length;n===1?say(['どうしますか？'],['増築したい','やめる']):n===2?(G.built=1,say(['わかりました！'])):say(['はい'])}}};
setInterval(()=>{const n=performance.now();let dt=Math.min(.1,(n-G.t)/1000);G.t=n;let sx=0,sy=0;while(dt>=0&&G.q.length){const c=G.q[0];if(c[0]||c[1]){if(Math.abs(c[0])>.3||Math.abs(c[1])>.3)G.f=Math.abs(c[0])>Math.abs(c[1])?[Math.sign(c[0]),0]:[0,-Math.sign(c[1])]}if(c[3]&&!c[4]){c[4]=1;key(c[3])}sx=c[0];sy=c[1];c[2]-=dt;if(c[2]<=0)G.q.shift();break}
 if(G.mode==='room'){G.inside=1;G.down=sy<-.5?G.down+dt:0;if(sx>.5&&!G.sat){G.sat=1;setTimeout(()=>say(['たぬきち：いらっしゃい'],['家についての相談','やめる']),2500)}if(G.down>1){G.inside=0;G.down=0;G.x=100;G.y=56.5;go('black',900,'map')}}
 if(performance.now()<G.lock)sx=sy=0;const w=G.craft?.75:1,k=Math.min(1,dt*(G.craft?12:4));G.vx+=(sx*3.7*w-G.vx)*k;G.vy+=(-sy*3.7*w-G.vy)*k;if(G.mode==='map'){const x=G.x+G.vx*dt,y=G.y+G.vy*dt,r=.3;if(![-r,r].some(o=>solid(x+Math.sign(G.vx)*r,G.y+o)))G.x=x;if(![-r,r].some(o=>solid(G.x+o,y+Math.sign(G.vy)*r)))G.y=y}draw()},16);
const st=C.captureStream(30);draw();navigator.mediaDevices.enumerateDevices=async()=>[{kind:'videoinput',deviceId:'x',groupId:'g',label:'USB Capture HDMI'}];navigator.mediaDevices.getUserMedia=async c=>{if(c.audio)throw new Error('no');return new MediaStream(st.getVideoTracks().map(t=>t.clone()))};
setInterval(async()=>{try{for(const l of(await(await fetch('/fakecmd')).text()).split('\n'))if(l)setTimeout(()=>G.run(JSON.parse(l)),G.late)}catch{}},30)})();
'''
OCRJS = r"""window.OCR={n:0,async load(){},async read(c){const w=c.width,h=c.height,L=(...t)=>({ms:1,lines:t.filter(x=>x!=='').map((t,i)=>({text:String(t),conf:.99,box:[80,75+i*82,200,40]}))}),D=G.date;
 if(w===420&&h===75)return L(G.mode==='clock'?'日付と時刻':G.mode==='date'?'現在の日付と時刻':'');if(w===640&&h===90||w===350&&h===70)return L(`${D[0]}/${D[1]}/${D[2]} ${D[3]}:${String(D[4]).padStart(2,'0')}`);
 if(G.mode==='date'){if(w===200){this.n=0;return L(D[0])}if(w===110)return L(D[1]);if(w===118)return L(G.blur?'':this.n++%2?D[3]:D[2]);if(w===120)return L(D[4])}
 return G.mode==='pick'&&w<600?L(...G.opts):['talk','pick','saving'].includes(G.mode)?L(G.talk[Math.min(G.said,G.talk.length-1)]):L('')}}"""
seen = [0]
def cmds(r):
    t = CMD.read_text(); new = t[seen[0]:]; seen[0] = len(t); r.fulfill(body=new, content_type="text/plain")
pi = None
try:
    pi = subprocess.Popen(["node", R + "/pico_%d.mjs" % PORT], stdout=subprocess.PIPE, text=True); assert "UP" in pi.stdout.readline()
    with sync_playwright() as p:
        br = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"]); c = br.new_context(viewport={"width": 1000, "height": 640}); a = c.new_page(); er = []; a.on("pageerror", lambda e: er.append(str(e))); a.set_default_timeout(120000)
        a.add_init_script(GAME); a.route("**/fakecmd", cmds); a.route("**/ocr/ocr.js", lambda r: r.fulfill(body=OCRJS, content_type="text/javascript"))
        a.goto(B + "/screen#" + ID); a.evaluate("()=>{role='src';S.set('role','src');start()}"); [a.wait_for_timeout(300) for _ in range(60) if not a.evaluate("!!vt&&document.querySelector('#s1').textContent.includes('見えます')")]
        def call(name, /, **x):
            r = a.evaluate("async([k,n,x])=>(await(await fetch('/mcp/'+k,{method:'POST',body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:n,arguments:x}})})).json()).result", [KEY, name, x]); t = r["content"][-1]["text"]
            try: return json.loads(t)
            except ValueError: return t
        def full(name, /, n=14, **x):
            for k in range(n):
                s = call(name, **x); print("   ", json.dumps(s, ensure_ascii=False)[:260], flush=True)
                if name == "lap": x = {}
                if not (isinstance(s, dict) and s.get("more")): break
            return s
        G = lambda k: a.evaluate("G." + k); put = lambda x, y, m="": (a.evaluate("([x,y])=>{G.q=[];G.vx=G.vy=0;G.x=x;G.y=y;G.mode='map';%s}" % m, [x, y]), a.wait_for_timeout(500))
        only = os.environ.get("ONLY", "walk,pave,day,lap").split(",")
        if "walk" in only:
            t = time.time(); s = full("go", at=[70, 84]); t = time.time() - t; ok(s["ok"] and G("y") > 82, "1マス幅の橋を、自分で渡る（%.0f秒）" % t)
            t = time.time(); s = full("go", at=[45, 55]); t = time.time() - t; ok(s["ok"] and G("y") < 57, "反対からも渡る（%.0f秒）" % t); a.evaluate("G.log=[]"); s = full("go", at=[70, 84]); ok(s["ok"] and any("+B" in x for x in G("log")), "前に通った所は走る")
            a.evaluate("G.mode='anim';setTimeout(()=>G.mode='map',9000)"); s = call("go", at=[50, 50]); ok(s["ok"], "植えたり着替えたりで地図が9秒消えても、待ってから歩く")
            s = call("spot"); print("   ", s); ok(abs(s["houses"][0]["at"][0] - 100) < 1 and abs(s["houses"][0]["at"][1] - 52.5) < 1 and s["houses"][0]["side"][0] == "右", "置く前に、いちばん近い家までのマス数を出す")
        if "pave" in only:
            put(40, 45); s = call("pave", **{"from": [44, 45], "to": [50, 45]}); ok(not s["ok"] and "工事中" in s["why"] and not G("tile.size"), "工事中でなければ敷かない")
            put(40, 45, "G.craft=1;G.skip=2"); t = time.time(); s = full("pave", **{"from": [44, 44], "to": [57, 46]}); t = time.time() - t; T = a.evaluate("[...G.tile]"); W = {"%d,%d" % (x, y) for x in range(44, 58) for y in range(44, 47)}; print("    %.0f秒 余分" % t, sorted(set(T) - W)); ok(s["ok"] and W <= set(T), "3列×14マスを一気に敷き、2か所の失敗を見つけて直す"); ok(not set(T) - W, "四角の外には敷かない")
            t = time.time(); s = full("pave", **{"from": [44, 44], "to": [57, 46]}); ok(s["ok"] and s["worked"] == 0, "もう敷いてあれば、何もしない")
            a.evaluate("G.erase=1"); s = full("pave", **{"from": [50, 44], "to": [57, 46], "erase": True}); ok(s["ok"] and set(a.evaluate("[...G.tile]")) == {"%d,%d" % (x, y) for x in range(44, 50) for y in range(44, 47)}, "消すときは、頼んだ所だけ消す"); a.evaluate("G.craft=0;G.erase=0")
        if "day" in only:
            ok("31日には" in str(call("lap", days=[31])) and "31日には" in str(call("lap", days=[29, 31])), "31日は頼めない")
            put(50, 40, "G.mode='date';G.date=[2026,12,31,10,0]"); n = len(G("log")); s = call("press", keys="A"); ok("12月31日" in str(s) and len(G("log")) == n, "31日の画面では、決定が届かない")
            ok("12月31日" in str(call("play", text="wait 0.1; A 0.1")) and "12月31日" in str(call("play_look", text="A 0.1")) and len(G("log")) == n, "手順からも押せない")
            a.evaluate("G.date[2]=30;G.blur=1"); ok("読めない" in str(call("press", keys="A")) and len(G("log")) == n, "日付が読めないときも押せない"); a.evaluate("G.blur=0")
            ok("12月31日" in str(call("play", text="UP 0.1; wait 0.2; A 0.1")) and G("date")[2] == 30, "変える操作と決定は、1回では送れない"); ok("12月31日" in str(call("run_macro", name="悪い")) and len(G("log")) == n, "保存したマクロも、動かす前に中を見る")
            call("press", keys="A"); a.wait_for_timeout(700); ok(G("oks") == ["12/30/10"], "30日なら押せる")
            put(50, 40, "G.nosave=1"); s = full("lap", days=[30]); ok(not s["ok"] and "セーブ" in s["why"] and G("quits") == 0, "セーブを確かめられなければ、ソフトを終了しない"); call("lap", stop=True); a.evaluate("G.nosave=0")
            put(50, 40, "G.mode='date';G.jam=1;G.date=[2026,12,28,10,0];G.col=0;G.oks=[]"); a.evaluate("G.mode='map'"); a.wait_for_timeout(400)
            s = full("lap", days=[30]) ; ok(not s["ok"] and "決定は押していません" in s["why"] and G("oks") == [], "日付がずれたら、決定を押さずに止まる"); call("lap", stop=True); a.evaluate("G.jam=0")
        if "lap" in only:
            put(98, 62, "G.date=[2026,12,29,20,5];G.net=true;G.saves=G.quits=0;G.started=[];G.oks=[];G.was=''"); call("places", save="案内所", at=[100, 56.4]); t = time.time()
            s = full("lap", n=16, days=[30, 29], ask=["家についての相談", "増築したい"], house=[62, 35]); t = time.time() - t; print("    %.0f秒" % t, G("started"), G("oks"), G("chose"), G("saves"), G("quits"), G("mode"), G("log").__getitem__(slice(-4, None)))
            ok(s["ok"] and G("chose") == ["家についての相談", "増築したい"], "たぬきちに頼む"); ok(G("started") == ["2026/12/30/10", "2026/12/29/10"] and G("oks") == ["12/30/10", "12/29/10"], "30日→29日の順に、朝10時で始める"); ok(G("saves") == 3 and G("quits") == 2, "毎回セーブしてから終了する"); ok(s.get("house") == "できていました" and any("おはよう" in x for x in s["said"]), "家ができたことを地図で確かめ、朝の会話も進める"); ok(G("bad31") == 0, "31日では一度も始めない")
        ok(not er, "画面のエラーなし"); er and print(er); br.close()
finally:
    q.terminate(); pi and pi.terminate()
print("作業: 全部OK" if not bad else "作業: NG %d" % bad); sys.exit(bool(bad))
