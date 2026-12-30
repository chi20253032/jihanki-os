// tools/make_relay.py が vision.txt から作る。直すのは vision.txt のほう
'use strict';
/* Switchの画面を、写真を送らずに読み取る。あつ森の地図（右下）、今の場所、会話や読み込みの見分け、道選び。
   入り口は全部、ふつうの配列（RGBA）。だから、写真1枚でも試せる。座標は1920×1080に合わせた目盛り */
const VISION=(()=>{
const MX=1494,MY=746,MW=400,MH=304;                 // 右下の地図
const CX=1586.5,CY=797.75,CELL=3.003;               // 点線（16マスごと）の交わる所と、1マスの大きさ
const GW=128,GH=104;                                // マス目。地図の外側の海も入れる
const px2=(x,y)=>[(x-CX)/CELL+32,(y-CY)/CELL+16];
const near=(r,g,b,R,G,B,t)=>Math.abs(r-R)<t&&Math.abs(g-G)<t&&Math.abs(b-B)<t;

/* ---- 地図が出ているか。白い枠で見る */
function framed(m){let n=0,k=0;const at=(x,y)=>{const i=(y*MW+x)*4;k++;if(m[i]>236&&m[i+1]>236&&m[i+2]>200&&m[i+2]<250&&m[i]-m[i+2]>8)n++};
 for(let y=6;y<MH-6;y+=6){at(4,y);at(395,y)}for(let x=6;x<MW-8;x+=6){at(x,4);at(x,299)}return n/k>.85}
/* ---- ピン。いちばん大きいオレンジのかたまり */
function pin(m){const on=new Uint8Array(MW*MH);for(let i=0,j=0;j<on.length;i+=4,j++){const g=m[i+1];if(m[i]>225&&g>60&&g<160&&m[i+2]<60)on[j]=1}
 let best=null;const st=[];for(let s=0;s<on.length;s++){if(on[s]!==1)continue;let n=0,sx=0,x0=1e9,x1=0,y0=1e9,y1=0;st.push(s);on[s]=2;
  while(st.length){const p=st.pop(),x=p%MW,y=p/MW|0;n++;sx+=x;if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y;
   for(const q of[x>0?p-1:-1,x<MW-1?p+1:-1,p-MW,p+MW])if(q>=0&&q<on.length&&on[q]===1){on[q]=2;st.push(q)}}
  if(!best||n>best.n)best={n,x:sx/n,x0,x1,y0,y1}}
 if(!best||best.n<330||best.n>700||best.x1-best.x0<20||best.x1-best.x0>31||best.y1-best.y0<28||best.y1-best.y0>41)return null;
 const[x,y]=px2(MX+best.x,MY+best.y1+3);return{x:+x.toFixed(2),y:+(y+.4).toFixed(2),box:[best.x0-5,best.y0-5,best.x1+5,best.y1+8]}}

/* ---- 地図の色を、マス目にする。
   . 草  : 道  s 砂浜  = 橋  # 広場  ^ 高い段  | 階段  ~ 水  * 岩  h 家  o 建物の印  ? まだ見えていない */
function kind(r,g,b){
 if(near(r,g,b,138,220,186,26)||near(r,g,b,112,204,172,22))return'~';
 if(near(r,g,b,57,127,57,24)||near(r,g,b,86,146,86,16))return'.';
 if(near(r,g,b,190,171,99,24))return':';
 if(near(r,g,b,251,234,148,22))return's';
 if(near(r,g,b,115,121,150,16)&&b-r>18)return'*';
 if(g>r+38&&g>b+38)return'^';
 if(near(r,g,b,172,154,122,14))return'#';
 if(r>=104&&r<152&&g>=104&&g<154&&b>=74&&b<128&&Math.abs(r-g)<34)return'=';
 if(near(r,g,b,206,214,142,26))return'|';
 if(r>225&&g>150&&g<200&&b<60||r>225&&g<150&&b>120&&b<215)return'h';
 if(r<96&&g<90&&b<84||r>238&&g>238&&b>236)return'o';
 return''}
function cells(m,old,box){const out=(old&&old.length===GW*GH?old:'?'.repeat(GW*GH)).split('');
 for(let cy=0;cy<GH;cy++)for(let cx=0;cx<GW;cx++){const x0=CX+(cx-32)*CELL-MX,y0=CY+(cy-16)*CELL-MY;if(x0<9||y0<9||x0>MW-13||y0>MH-13)continue;
  if(box&&x0+3>box[0]&&x0<box[2]&&y0+3>box[1]&&y0<box[3])continue;
  const c={};let top='',n=0;for(let dy=0;dy<3;dy++)for(let dx=0;dx<3;dx++){const i=((Math.round(y0)+dy)*MW+Math.round(x0)+dx)*4,k=kind(m[i],m[i+1],m[i+2]);if(k){c[k]=(c[k]||0)+1;if(c[k]>n){n=c[k];top=k}}}
  if(top&&n>=3)out[cy*GW+cx]=top}
 return out.join('')}

/* 丸い建物の印を、1つずつ見つけて見分ける。重なっていても、黒い輪の形で分ける */
const SIGN={'博物館':'011111110010111010010100010011111110011111110010101011011010110011111110000111000','案内所':'000000000000111000111000111000010000111011111101000100101000100111111111000000000','桟橋':'001111100011000110011000110011010110011011100111000000100111111000011110000000000','たぬき商店':'000000001000111000001111100011111110011111111011110011011110001011110000000000000','飛行場':'000110000000010000000111000111111110111111111000010000000010000000010000000110000','仕立て屋':'000000000001000110111100111111101111111101111001101110011111110011111110000111000','キャンプサイト':'000000000000111000001111110011111110011000111011000111000000000000000000000000000'};
const darkAt=(m,x,y)=>{x=Math.round(x);y=Math.round(y);if(x<0||y<0||x>=MW||y>=MH)return false;const i=(y*MW+x)*4;return m[i]<112&&m[i+1]<106&&m[i+2]<100},whiteAt=(m,x,y)=>{const i=(Math.round(y)*MW+Math.round(x))*4;return m[i]+m[i+1]+m[i+2]>600};
const RING=[...Array(32)].map((_,i)=>[Math.cos(i*Math.PI/16),Math.sin(i*Math.PI/16)]);
function signs(m,box){const L=[];for(let y=22;y<MH-18;y++)for(let x=22;x<MW-18;x++){let n=0;for(let k=0;k<32;k+=4)if(darkAt(m,x+RING[k][0]*11.7,y+RING[k][1]*11.7))n++;if(n<5)continue;
  let a=0,b=0;for(const[c,d]of RING){if(darkAt(m,x+c*11.7,y+d*11.7))a++;if(darkAt(m,x+c*12.6,y+d*12.6))a++;if(!darkAt(m,x+c*15.6,y+d*15.6))b++}if(a>=44&&b>=14)L.push([a+b*.6,x,y])}
 L.sort((a,b)=>b[0]-a[0]);const out=[];for(const[q,x,y]of L){if(out.some(o=>Math.hypot(o.px-x,o.py-y)<9))continue;const same=L.filter(l=>l[0]>=q-1.5&&Math.hypot(l[1]-x,l[2]-y)<4),cx=same.reduce((t,l)=>t+l[1],0)/same.length,cy=same.reduce((t,l)=>t+l[2],0)/same.length;
  let sig='';for(let v=-4;v<=4;v++)for(let u=-4;u<=4;u++)sig+=whiteAt(m,cx+u*2.1,cy+v*2.1)?1:0;
  let name='',best=99;for(const k in SIGN){let d=0;for(let t=0;t<81;t++)if(SIGN[k][t]!==sig[t])d++;if(d<best){best=d;name=k}}
  const hid=box&&cx+13>box[0]&&cx-13<box[2]&&cy+13>box[1]&&cy-13<box[3],[X,Y]=px2(MX+cx+.5,MY+cy+.5);out.push({px:cx,py:cy,x:+X.toFixed(1),y:+Y.toFixed(1),name:best<=13?name:'',sig,hid})}return out}
/* ---- 道選び。A*。止まった所は bad に覚えて、よけて通る */
const COST={'.':1.15,':':1,'s':1.35,'=':1,'#':1,'o':8,'?':3,'|':99,'^':99,'h':99,'~':99,'*':99};
function route(grid,bad,from,to,trod,marks){const W=GW,N=GW*GH,cost=new Float32Array(N);
 for(let i=0;i<N;i++){let c=COST[grid[i]]||99;if(bad&&bad[i])c=99;cost[i]=c}
 for(const[cx,cy]of marks||[])for(let y=Math.floor(cy-5);y<=cy+5;y++)for(let x=Math.floor(cx-5);x<=cx+5;x++)if(x>=0&&y>=0&&x<W&&y<GH&&Math.hypot(x+.5-cx,y+.5-cy)<5.4&&'o?=|^h'.includes(grid[y*W+x])&&!(bad&&bad[y*W+x]))cost[y*W+x]=1;      // 印の絵にかくれた地面は、歩ける所とみなす
 for(const[cx,cy]of marks||[])for(let y=Math.floor(cy-2.2);y<cy+.4;y++)for(let x=Math.floor(cx-3.6);x<cx+3.6;x++)if(x>=0&&y>=0&&x<W&&y<GH)cost[y*W+x]=99;      // 丸い印の下の、建物の本体
 for(const k in trod||{}){const i=+k;if(!(bad&&bad[i])&&cost[i]<99||'^|?'.includes(grid[i])&&!(bad&&bad[i]))cost[i]=.75}      // 前に歩けた所を優先する
 const wall=new Float32Array(N);for(let i=0;i<N;i++)if(cost[i]>=99){const x=i%W;for(const d of[1,-1,W,-W]){const j=i+d;if(j>=0&&j<N&&Math.abs(j%W-x)<2)wall[j]=Math.max(wall[j],1.2)}}
 const id=p=>Math.max(0,Math.min(GH-1,Math.floor(p[1])))*W+Math.max(0,Math.min(W-1,Math.floor(p[0])));
 const s=id(from),e=id(to),tx=e%W,ty=e/W|0,h=i=>{const a=Math.abs(i%W-tx),b=Math.abs((i/W|0)-ty);return .75*(Math.max(a,b)+.414*Math.min(a,b))};
 const g=new Float32Array(N).fill(1e9),via=new Int32Array(N).fill(-1),done=new Uint8Array(N),H=[];
 const push=(i,f)=>{H.push([f,i]);let k=H.length-1;while(k){const p=k-1>>1;if(H[p][0]<=H[k][0])break;[H[p],H[k]]=[H[k],H[p]];k=p}};
 const pop=()=>{const r=H[0],l=H.pop();if(H.length){H[0]=l;let k=0;for(;;){let a=2*k+1;if(a>=H.length)break;if(a+1<H.length&&H[a+1][0]<H[a][0])a++;if(H[k][0]<=H[a][0])break;[H[k],H[a]]=[H[a],H[k]];k=a}}return r[1]};
 g[s]=0;push(s,h(s));let near0=s,nd=h(s);
 while(H.length){const i=pop();if(done[i])continue;done[i]=1;if(h(i)<nd){nd=h(i);near0=i}if(i===e)break;const x=i%W,y=i/W|0;
  for(let dy=-1;dy<2;dy++)for(let dx=-1;dx<2;dx++){if(!dx&&!dy)continue;const X=x+dx,Y=y+dy;if(X<0||Y<0||X>=W||Y>=GH)continue;const j=Y*W+X;if(cost[j]>=99&&j!==e)continue;
   if(dx&&dy&&(cost[y*W+X]>=99||cost[Y*W+x]>=99))continue;const c=g[i]+(dx&&dy?1.414:1)*(j===e?1:cost[j]+wall[j]);if(c<g[j]){g[j]=c;via[j]=i;push(j,c+h(j))}}}
 nd/=.75;const got=done[e]&&g[e]<1e9,p=[];for(let i=got?e:near0;i>=0;i=via[i])p.push([i%W+.5,(i/W|0)+.5]);p.reverse();
 return{ok:!!got,path:p,left:got?0:nd,cost}}
/* まっすぐ歩ける所まで、先のマスを1つ選ぶ */
function ahead(cost,path,pos){const end=path[path.length-1]||pos,inside=cost[Math.floor(pos[1])*GW+Math.floor(pos[0])]>5;const free=(x,y)=>{const i=Math.floor(y)*GW+Math.floor(x);return cost[i]<5||cost[i]<99&&(inside||Math.hypot(x-end[0],y-end[1])<4.5)};   // 建物の印の中は、行き先のそばだけ通る
 let k=0,b=1e9;path.forEach((p,i)=>{const d=Math.hypot(p[0]-pos[0],p[1]-pos[1]);if(d<b){b=d;k=i}});let pick=Math.min(k+1,path.length-1);
 for(let j=pick+1;j<path.length&&j<k+26;j++){const[a,c]=path[j],n=Math.ceil(Math.hypot(a-pos[0],c-pos[1])*3);let ok=true;
  for(let i=1;i<=n&&ok;i++){const x=pos[0]+(a-pos[0])*i/n,y=pos[1]+(c-pos[1])*i/n;ok=free(x,y)&&free(x-.38,y)&&free(x+.38,y)&&free(x,y-.38)&&free(x,y+.38)}
  if(ok)pick=j;else break}
 return path[pick]||pos}

/* 曲がる回数がいちばん少ない道にする。まっすぐ見通せる所どうしを結び、1回曲がるごとに3.5マス分の損とみなす */
function legs(grid,cost,path,pos,trod){const P=[pos,...path.slice(1).filter((_,i,a)=>i%2===0||i===a.length-1)],n=P.length,end=P[n-1],soft=i=>cost[i]<5;
 const line=(a,b,w)=>{const l=Math.hypot(b[0]-a[0],b[1]-a[1]),k=Math.ceil(l*2.5)||1,nx=-(b[1]-a[1])/(l||1)*w,ny=(b[0]-a[0])/(l||1)*w;for(let i=0;i<=k;i++){const x=a[0]+(b[0]-a[0])*i/k,y=a[1]+(b[1]-a[1])*i/k,near0=Math.hypot(x-pos[0],y-pos[1])<1.6,nearE=Math.hypot(x-end[0],y-end[1])<4.5;
   for(const s of near0?[0]:[0,1,-1]){const c=cost[Math.floor(y+ny*s)*GW+Math.floor(x+nx*s)];if(!(c<5||(near0||nearE)&&c<99))return false}}return true};
 const D=Array(n).fill(1e9),V=Array(n).fill(-1);D[0]=0;
 for(let i=0;i<n-1;i++){if(D[i]>1e8)continue;for(let j=i+1;j<n;j++){const l=Math.hypot(P[j][0]-P[i][0],P[j][1]-P[i][1]);if(l<.3&&j<n-1)continue;const c=D[i]+l+3.5;if(c>=D[j])continue;const ok=line(P[i],P[j],.62)?0:line(P[i],P[j],.4)?1.5:j===i+1?3:-1;if(ok>=0&&c+ok<D[j]){D[j]=c+ok;V[j]=i}}}
 const pts=[];for(let i=n-1;i>=0;i=V[i])pts.push(P[i]);pts.reverse();
 const run=(a,b)=>{const l=Math.hypot(b[0]-a[0],b[1]-a[1]),k=Math.ceil(l*2);for(let i=0;i<=k;i++){const c=Math.floor(a[1]+(b[1]-a[1])*i/k)*GW+Math.floor(a[0]+(b[0]-a[0])*i/k);if(!':=#s'.includes(grid[c])&&!(trod&&grid[c]!=='o'&&(trod[c]||trod[c-1]||trod[c+1]||trod[c-GW]||trod[c+GW])))return false}return true};      // 走るのは、花の無い道、橋、広場、砂浜と、前に通った所だけ
 return{pts,run:pts.slice(1).map((b,i)=>run(pts[i],b))}}

/* 1マス幅の橋や道。両わきが水や崖で（当たった印は数えない）、通れないマスが3つ以上続く所の、入口と出口を返す */
function narrow(grid,cost,path,pos){const w=(x,y)=>x<0||y<0||x>=GW||y>=GH||cost[y*GW+x]>=99&&'~^*'.includes(grid[y*GW+x]),at=i=>[Math.floor(path[i][0]),Math.floor(path[i][1])];
 const ax=i=>{const[x,y]=at(i),v=w(x-1,y)&&w(x+1,y),h=w(x,y-1)&&w(x,y+1);return v===h?0:v?1:2};
 for(let i=0;i<path.length;i++){const a=ax(i);if(!a)continue;let j=i;while(j+1<path.length&&ax(j+1)===a&&(a===1?at(j+1)[0]===at(i)[0]:at(j+1)[1]===at(i)[1]))j++;if(j-i<2){i=j;continue}
  const s=a===1?[0,Math.sign(path[j][1]-path[i][1])]:[Math.sign(path[j][0]-path[i][0]),0],c=path[i],e=path[j];if(Math.abs((pos[0]-e[0])*s[0]+(pos[1]-e[1])*s[1])<.6&&Math.hypot(pos[0]-e[0],pos[1]-e[1])<.7){i=j;continue}
  const near0=Math.hypot(...path.slice(0,i+1).reduce((n,p)=>[Math.min(n[0],Math.hypot(p[0]-pos[0],p[1]-pos[1])),0],[9,0]));
  return{at:[c[0]-s[0]*1.2,c[1]-s[1]*1.2],to:[e[0]+s[0],e[1]+s[1]],dir:s,in:Math.abs(a===1?pos[0]-c[0]:pos[1]-c[1])<.5&&(pos[0]-c[0])*s[0]+(pos[1]-c[1])*s[1]>-.6&&near0<1}}
 return null}
/* ---- Switchの設定の画面。背景が一色 */
const p4=(s,x,y)=>{const i=((y>>2)*480+(x>>2))*4;return[s[i],s[i+1],s[i+2]]};
function flat(s){const L=[[40,20],[1880,540],[1880,20],[40,540],[960,1060]].map(p=>p4(s,...p)),v=L.map(c=>c[0]);return L.every(c=>Math.max(...c)-Math.min(...c)<9&&c[0]>22)&&Math.max(...v)-Math.min(...v)<9}
const blue=c=>c[2]>200&&c[0]<70&&c[1]<150;
function setup(s){return blue(p4(s,1460,480))&&blue(p4(s,1660,480))&&blue(p4(s,1460,560))&&blue(p4(s,1660,560))?'date':null}
const toggle=s=>blue(p4(s,1508,248));

/* ---- 画面の種類。s は 1920×1080 を4分の1にした480×270 */
function scene(s){const at=(x,y)=>{const i=((y>>2)*480+(x>>2))*4;return[s[i],s[i+1],s[i+2]]};let lum=0,n=0,cream=0,teal=0,k=0,arrow=0,phone=0,pn=0,zl=0,zn=0;
 for(let y=0;y<740;y+=20)for(let x=0;x<1920;x+=20){const c=at(x,y);lum+=(c[0]+c[1]+c[2])/3;n++}
 for(let y=700;y<960;y+=8)for(let x=560;x<1360;x+=8){const[r,g,b]=at(x,y);k++;if(near(r,g,b,254,253,226,14))cream++;if(b-r>35&&r<60&&b<130&&g<95)teal++}
 for(let y=950;y<1015;y+=4)for(let x=920;x<1000;x+=4){const[r,g,b]=at(x,y);if(near(r,g,b,255,183,0,44))arrow++}
 for(let y=340;y<930;y+=12)for(let x=350;x<850;x+=12){const[r,g,b]=at(x,y);pn++;if(near(r,g,b,249,248,229,12))phone++}
 for(let y=40;y<78;y+=4)for(let x=90;x<130;x+=4){const[r,g,b]=at(x,y);zn++;if(near(r,g,b,254,252,228,18))zl++}
 let x0=1e9,x1=0,y0=1e9,y1=0,c=0,hy=0,hn=0;for(let y=120;y<760;y+=4)for(let x=900;x<1916;x+=4){const[r,g,b]=at(x,y);if(near(r,g,b,255,239,150,14)){c++;x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y)}else if(near(r,g,b,255,205,0,24)){hy+=y;hn++}}
 lum/=n;const talk=cream/k>.6,sys=teal/k>.6,box=c>2600&&x1-x0>200?{box:[x0,y0,x1-x0,y1-y0],pick:hn>40?Math.round(hy/hn):null}:null;
 const what=lum<14?'読み込み':box?'選択肢':talk||sys?(arrow>=20?'文の終わり':'文の途中'):phone/pn>.45?'スマホ':'ふつう';
 const cr=(x,y)=>near(...at(x,y),253,250,226,26),side=x0=>{let n=0;for(let y=92;y<164;y+=4){let o=0;for(let x=x0;x<x0+24;x+=4)o|=cr(x,y);n+=o}return n>=14};let ck=0;for(let x=1824;x<1868;x+=4)for(let y=44;y<92;y+=4)ck+=near(...at(x,y),136,127,99,20);const wk=side(1712)&&side(1844)&&ck>=30;      // 右上の工事の印。ゆれるので、左右のふちを幅をもって見て、茶色い丸の＋も数える（草地の印は白い）
 return{what,craft:wk,talk:talk||sys,arrow:arrow>=20,choice:box,idle:zl/zn>.5,lum:Math.round(lum)}}
/* 2枚の画面が、どれだけちがうか（0〜100）。崖や穴が変わったかを見る */
function diff(a,b,box){let s=0,n=0;const[x0,y0,x1,y1]=box||[0,0,480,270];for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){const i=(y*480+x)*4;const d=Math.max(Math.abs(a[i]-b[i]),Math.abs(a[i+1]-b[i+1]),Math.abs(a[i+2]-b[i+2]));if(d>26)s++;n++}return+(s/n*100).toFixed(1)}
return{MX,MY,MW,MH,GW,GH,framed,pin,kind,cells,signs,route,legs,narrow,ahead,scene,flat,setup,toggle,diff}})();
export default VISION;
