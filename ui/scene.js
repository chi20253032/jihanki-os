/* 3Dステージ（WebGL2、ライブラリなし）。画質は端末によらず常に同じ */
function makeStage(cv){
const gl=cv.getContext('webgl2',{antialias:true,alpha:false,powerPreference:'high-performance'});if(!gl)return null;
const ENV=`
vec3 env(vec3 d,vec3 a,vec3 b){float h=d.y*.5+.5;vec3 c=mix(vec3(.012,.016,.05),mix(a,b,.5)*.30+vec3(.02,.03,.08),h);
 c+=a*1.1*smoothstep(.55,1.,dot(d,normalize(vec3(-.8,.25,.35))));c+=b*1.1*smoothstep(.55,1.,dot(d,normalize(vec3(.85,.2,.3))));
 float x=atan(d.x,d.z);c+=vec3(1.7,1.85,2.1)*smoothstep(.10,.06,abs(x+.72))*smoothstep(-.35,-.1,d.y)*smoothstep(.86,.6,d.y);
 c+=vec3(1.1,1.2,1.45)*smoothstep(.055,.03,abs(x-.86))*smoothstep(-.3,-.05,d.y)*smoothstep(.8,.55,d.y);
 c+=vec3(1.5)*smoothstep(.9,.97,d.y);return c;}`;
const prog=(v,f)=>{const p=gl.createProgram();for(const [t,s] of [[gl.VERTEX_SHADER,v],[gl.FRAGMENT_SHADER,f]]){const o=gl.createShader(t);gl.shaderSource(o,'#version 300 es\nprecision highp float;\n'+s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(o));gl.attachShader(p,o)}gl.linkProgram(p);const u={};for(let i=0,n=gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i<n;i++){const k=gl.getActiveUniform(p,i).name;u[k]=gl.getUniformLocation(p,k)}return {p,u}};
/* 背景と床 */
const BG=prog(`out vec2 q;void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);q=p*2.-1.;gl_Position=vec4(q,0,1);}`,`
in vec2 q;out vec4 o;uniform vec2 S;uniform float T,F,G,Y,R;uniform vec3 A,B,E,Q;uniform vec4 K;${ENV}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+1.),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
vec3 sky(vec2 p){vec2 w=vec2(fbm(p*1.1+T*.05),fbm(p*1.3-T*.04+7.));float f=fbm(p*1.5+w*2.2+vec2(T*.03,0.));
 vec3 c=vec3(.016,.020,.060);c+=A*.75*pow(smoothstep(.28,.85,f),1.6)*smoothstep(1.5,-.2,length(p-vec2(-.35,.25)));
 c+=B*.75*pow(smoothstep(.3,.9,fbm(p*1.2-w*1.8+3.)),1.6)*smoothstep(1.6,-.1,length(p-vec2(.45,.45)));
 c+=Q*(.25+.75*f)*smoothstep(-.6,1.1,p.y);vec2 g=p*34.;float s=h(floor(g));c+=vec3(.8,.9,1.)*step(.985,s)*smoothstep(.3,.0,length(fract(g)-.5))*(.5+.5*sin(T*1.7+s*90.));return c;}
void main(){float as=S.x/S.y;vec3 d=normalize(vec3(q.x*as*F,q.y*F-Y,-1.));vec3 c;
 if(d.y<-.0005){float t=E.y/-d.y;vec3 p=E+d*t;vec2 r=p.xz;float w=0.,L=length(r-K.xz);float a=K.w;if(a<3.){w=sin(L*15.-a*17.)*exp(-a*1.5)*exp(-L*.55)*smoothstep(a*2.6,a*2.6-1.2,L)*.34;}
  vec3 N=normalize(vec3(w*(r.x-K.x)/max(L,.02)+(n(r*3.+T*.1)-.5)*.03,1.,w*(r.y-K.z)/max(L,.02)));vec3 v=reflect(d,N);
  vec2 k=vec2(v.x,v.y)/max(-v.z,.15)/F;c=sky(k*vec2(.8,1.)+vec2(0.,-.1))*.52;
  float z=exp(-length(r)*.62);c+=(A+B)*.20*z*(1.+G*2.4);c+=mix(A,B,.5)*abs(w)*3.;c+=vec3(.9,.95,1.)*pow(max(w,0.)*3.,2.)*.6;
  float gx=min(abs(fract(r.x*1.25)-.5),abs(fract(r.y*1.25)-.5));c+=mix(A,B,.5)*.10*smoothstep(.012+t*.0016,.0,gx)*exp(-t*.16);c=mix(c,sky(vec2(q.x*as,2.*Y/F-q.y)),smoothstep(5.,17.,t));
 }else c=sky(vec2(q.x*as,q.y));
 float b=exp(-abs(q.x*as)*(5.-G*3.))*smoothstep(-1.,.6,q.y);c+=mix(A,B,q.y*.5+.5)*b*(.10+G*.55);
 c*=1.-.35*dot(q*.62,q*.62);c*=R;c=c/(1.+c*.35);o=vec4(pow(c,vec3(1./1.75))+(h(q*917.+T)-.5)/160.,1);}`);
/* ボトル */
const BT=prog(`layout(location=0)in vec3 p;layout(location=1)in vec3 n;layout(location=2)in vec2 t;uniform mat4 M,V;uniform float mir;out vec3 w,N;out vec2 uv;
void main(){vec4 a=M*vec4(p,1);w=a.xyz;N=mat3(M)*n;if(mir>.5){a.y=-a.y;}uv=t;gl_Position=V*a;}`,`
in vec3 w,N;in vec2 uv;out vec4 o;uniform int k;uniform float mir,dim,glow,T;uniform vec3 E,A,B,C;uniform vec4 L;uniform sampler2D X;${ENV}
void main(){vec3 e=E;if(mir>.5)e.y=-e.y;vec3 v=normalize(w-e),n=normalize(N);bool back=dot(n,v)>0.;vec3 m=back?-n:n;float c=max(dot(m,-v),0.),f=.04+.96*pow(1.-c,5.);vec3 r=reflect(v,m),R=env(r,A,B);float a=1.;vec3 s;
 float key=max(dot(m,normalize(vec3(-.5,.7,.75))),0.),rim=pow(1.-c,3.);
 if(k==1){float h=dot(w,L.xyz)-L.w;if(h>0.)discard;if(back){s=C*1.28+vec3(.10);s+=vec3(.5)*smoothstep(-.03,0.,h);a=1.;}
  else{float th=pow(c,.55);vec3 deep=C*C*.62;s=mix(C*1.45+.06,deep,th*.72);s+=C*.95*pow(max(dot(v,normalize(vec3(.35,.1,-1.))),0.),5.)*(1.-th*.35);s*=.62+.5*key;s+=R*f*.7;s+=vec3(.7)*smoothstep(-.035,-.004,h)*.6;float bb=fract(sin(dot(floor(vec2(uv.x*46.,uv.y*34.-T*.55)),vec2(12.98,78.2)))*43758.5);vec2 bu=fract(vec2(uv.x*46.,uv.y*34.-T*.55))-.5;s+=vec3(.7)*step(.975,bb)*smoothstep(.26,.12,length(bu))*(.35+glow);a=.96;}}
 else if(k==2){vec4 t=texture(X,vec2(uv.x*2.,1.-uv.y));s=t.rgb*t.rgb*(.34+.86*key+.24*rim)+R*(f*.9+.035);}
 else if(k==3){s=C*C*(.30+.85*key)+R*(f*.8+.05)+C*rim*.25;}
 else{float sp=pow(max(dot(r,normalize(vec3(-.5,.7,.75))),0.),90.);s=R*(f*1.5+.10)+vec3(1.4)*sp;a=clamp(f*1.15+.055+sp,0.,1.);s/=max(a,.08);s=min(s,vec3(3.5));if(back){a*=.45;}}
 s+=mix(A,B,uv.x)*rim*(.35+glow*1.6);s*=dim;s=s/(1.+s*.32);s=pow(s,vec3(1./1.9));if(mir>.5){a*=.34*exp(-w.y*1.05);}o=vec4(s*a,a);}`);
/* 光の粒 */
const PT=prog(`layout(location=0)in vec4 p;layout(location=1)in vec4 c;uniform mat4 V;uniform float H,T;out vec4 k;out vec3 z;void main(){gl_Position=V*vec4(p.xyz,1);gl_PointSize=abs(p.w)*H/gl_Position.w;k=c;float a=T*1.3+p.x*3.+p.z*5.+p.y*1.7;z=vec3(cos(a),sin(a),p.w<0.?.35+.65*abs(cos(T*1.9+p.z*9.+p.y*2.)):0.);}`,`in vec4 k;in vec3 z;out vec4 o;void main(){vec2 g=gl_PointCoord-.5;if(z.z>0.){g=vec2(g.x*z.x-g.y*z.y,g.x*z.y+g.y*z.x)*2.;g.x/=z.z*.62;g.x*=1.+g.y*.35;float e=1.-smoothstep(.82,1.,length(g));e*=k.a*(.62+.38*g.y);o=vec4(k.rgb*e,e*.85);return;}float d=length(g)*2.;float a=pow(max(1.-d,0.),2.2)*k.a;o=vec4(k.rgb*a*1.4,0.);}`);
/* 形 */
const SEGN=112;function lathe(pf,ridge){const v=[],ix=[],n=pf.length;for(let i=0;i<n;i++){const a=pf[Math.max(0,i-1)],b=pf[Math.min(n-1,i+1)],tx=b[0]-a[0],ty=b[1]-a[1],l=Math.hypot(tx,ty)||1;for(let j=0;j<=SEGN;j++){const g=j/SEGN*Math.PI*2,k=ridge?1+Math.cos(g*28)*.018:1,s=Math.sin(g),c=Math.cos(g);v.push(pf[i][0]*k*s,pf[i][1],pf[i][0]*k*c,ty/l*s,-tx/l,ty/l*c,j/SEGN,(pf[i][1]-pf[0][1])/((pf[n-1][1]-pf[0][1])||1))}}
 for(let i=0;i<n-1;i++)for(let j=0;j<SEGN;j++){const a=i*(SEGN+1)+j,b=a+SEGN+1;ix.push(a,a+1,b,b,a+1,b+1)}
 const o=gl.createVertexArray();gl.bindVertexArray(o);gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(v),gl.STATIC_DRAW);for(const [i,s,f] of [[0,3,0],[1,3,12],[2,2,24]]){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,s,gl.FLOAT,false,32,f)}gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(ix),gl.STATIC_DRAW);gl.bindVertexArray(null);return {o,n:ix.length}}
const smooth=(pts,m=7)=>{const o=[];for(let i=0;i<pts.length-1;i++){const p=[pts[i-1]||pts[i],pts[i],pts[i+1],pts[i+2]||pts[i+1]];for(let t=0;t<m;t++){const u=t/m;o.push([0,1].map(k=>.5*(2*p[1][k]+(p[2][k]-p[0][k])*u+(2*p[0][k]-5*p[1][k]+4*p[2][k]-p[3][k])*u*u+(3*p[1][k]-p[0][k]-3*p[2][k]+p[3][k])*u*u*u)))}}o.push(pts[pts.length-1]);return o.map(([r,y])=>[Math.max(r,0),y])};
function kit(big){const H=big?2.3:1.62,R=big?.375:.36,sh=H-.62,pf=[[.0,.05],[.2,.035],[R-.07,.0],[R-.01,.05],[R,.12]];const gl0=big?.2:.16;for(let i=0;i<4;i++){const y=gl0+i*.085;pf.push([R,y],[R-.016,y+.026],[R,y+.052])}pf.push([R,gl0+.4],[R,sh-.12],[R-.012,sh-.02],[R-.075,sh+.12],[R-.17,sh+.27],[.145,sh+.39],[.132,sh+.46],[.132,sh+.56]);
 const b=smooth(pf,6),cut=sh+.2,lq=b.filter(p=>p[1]<cut).map(([r,y])=>[r*.955,y+.012]),y0=gl0+.43,y1=sh-.1,cy=sh+.47;
 return {H,shell:lathe(b),liq:lathe(lq),lab:lathe([[R*1.012,y0],[R*1.016,y0+.01],[R*1.016,y1-.01],[R*1.012,y1]]),cap:lathe([[.150,cy],[.158,cy+.01],[.158,cy+.035],[.150,cy+.045]]),top:lathe([[.155,cy+.05],[.160,cy+.06],[.160,cy+.17],[.150,cy+.19],[.12,cy+.196],[0,cy+.197]],1),fill:sh+.10}}
const K={L:kit(true),S:kit(false)};
/* ラベル */
const hex=s=>[1,3,5].map(i=>parseInt(s.slice(i,i+2),16)/255);
const lum=c=>c[0]*.3+c[1]*.59+c[2]*.11;const tex=new Map();
function label(p){const key=p.name+p.label+p.size;if(tex.has(key))return tex.get(key);const c=document.createElement('canvas');c.width=1024;c.height=p.size==='L'?1024:760;const x=c.getContext('2d'),W=c.width,H=c.height,k=hex(p.label),dark=lum(k)>.55;
 const g=x.createLinearGradient(0,0,0,H);const m=(f,t)=>`rgb(${k.map(v=>Math.round((v*(1-t)+f*t)*255))})`;g.addColorStop(0,m(1,.16));g.addColorStop(.5,p.label);g.addColorStop(1,m(0,.3));x.fillStyle=g;x.fillRect(0,0,W,H);
 x.globalAlpha=.16;x.strokeStyle=dark?'#000':'#fff';x.lineWidth=5;for(let i=-3;i<16;i++){x.beginPath();for(let a=0;a<=W;a+=12)x.lineTo(a,H*.52+i*34+Math.sin(a/W*Math.PI*4+i*.42)*46);x.stroke()}x.globalAlpha=1;
 const n=[...p.name.replace(/\s/g,'')].slice(0,12),fs=Math.min(172,(H-130)/n.length*1.0),ink=dark?'#10142c':'#fff';x.fillStyle=ink;x.textAlign='center';x.textBaseline='middle';x.font=`900 ${fs}px "Hiragino Sans","Noto Sans JP",sans-serif`;const y0=H/2-(n.length-1)*fs*.5;n.forEach((s,i)=>{x.save();x.translate(W/2,y0+i*fs);if(/[ー～〜\-A-Za-z0-9]/.test(s))x.rotate(Math.PI/2);x.fillText(s,0,0);x.restore()});
 x.fillRect(0,26,W,9);x.fillRect(0,H-35,W,9);const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,c);gl.generateMipmap(gl.TEXTURE_2D);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);const an=gl.getExtension('EXT_texture_filter_anisotropic');if(an)gl.texParameterf(gl.TEXTURE_2D,an.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(8,gl.getParameter(an.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
 if(tex.size>40){const f=tex.keys().next().value;gl.deleteTexture(tex.get(f));tex.delete(f)}tex.set(key,t);return t}
/* 粒 */
const PN=700,pd=new Float32Array(PN*8),ps=Array.from({length:PN},()=>({l:0,m:1,p:[0,0,0],v:[0,0,0],c:[1,1,1],s:.05}));let pi=0;const pv=gl.createVertexArray(),pb=gl.createBuffer();gl.bindVertexArray(pv);gl.bindBuffer(gl.ARRAY_BUFFER,pb);gl.bufferData(gl.ARRAY_BUFFER,pd.byteLength,gl.DYNAMIC_DRAW);for(const i of [0,1]){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,4,gl.FLOAT,false,32,i*16)}gl.bindVertexArray(null);
const spawn=(p,v,c,l,s)=>{const q=ps[pi=(pi+1)%PN];q.p=p;q.v=v;q.c=c;q.l=q.m=l;q.s=s};
/* 季節。q=空の色 n=1秒の数 c=色 s=大きさ w=風 leaf=花びらや葉の形 up=下から */
const SEASON={spring:{q:[.10,.02,.07],n:9,c:[[1,.72,.84],[1,.84,.92],[.98,.6,.78]],s:.075,w:.16,leaf:1},summer:{q:[0,.07,.12],n:16,c:[[.5,.95,1],[.75,1,.95],[1,1,1]],s:.03,w:0,up:1},autumn:{q:[.10,.035,0],n:7,c:[[.95,.42,.1],[.85,.22,.1],[.98,.72,.18]],s:.095,w:.12,leaf:1},halloween:{q:[.10,.03,.14],n:10,c:[[1,.5,.08],[.66,.25,1]],s:.06,w:.05},winter:{q:[.02,.05,.12],n:22,c:[[.85,.93,1],[1,1,1]],s:.05,w:.05},xmas:{q:[.08,.045,.03],n:22,c:[[1,1,1],[1,1,1],[1,.3,.3],[.35,1,.5],[1,.85,.4]],s:.052,w:.04},newyear:{q:[.12,.07,0],n:12,c:[[1,.82,.35],[1,.9,.6],[1,.3,.25]],s:.07,w:.05,leaf:1}};
/* 状態 */
const st={items:[],pos:0,to:0,vel:0,spin:.0,sv:0,charge:0,cT:0,show:1,sT:1,A:[.1,.4,1],B:[.5,.1,1],hit:9,hx:0,sl:[0,0],sw:[0,0],busy:0,jump:null,boot:0,th:'off',Q:[0,0,0]};let W=0,Hh=0,last=0,time=0,px=0;
const mul=(a,b)=>{const o=new Float32Array(16);for(let i=0;i<4;i++)for(let j=0;j<4;j++)o[i*4+j]=a[j]*b[i*4]+a[4+j]*b[i*4+1]+a[8+j]*b[i*4+2]+a[12+j]*b[i*4+3];return o};
const model=(x,y,z,ry,rz,s)=>{const c=Math.cos(ry)*s,n=Math.sin(ry)*s,C=Math.cos(rz),S=Math.sin(rz);return new Float32Array([C*c,S*c,-n,0,-S*s,C*s,0,0,C*n,S*n,c,0,x,y,z,1])};
function accent(p){const f=c=>{const m=Math.max(...c),k=Math.min(...c),r=c.map(v=>(v-k)/(m-k||1));return m-k<.12?[.35,.5,1]:r.map((v,i)=>v*.86+c[i]*.14)};const a=f(hex(p.label)),M=Math.max(...a),m=Math.min(...a),d=M-m||1;let H=M===a[0]?((a[1]-a[2])/d+6)%6:M===a[1]?(a[2]-a[0])/d+2:(a[0]-a[1])/d+4;H=(H+(H>1.5&&H<4.6?.95:5.05))%6;/* 相棒の色は、色の輪で隣のネオン */const b=[5,3,1].map(n=>{const k=(n+H)%6;return .08+.92*(1-Math.max(0,Math.min(k,4-k,1)))});return [a,b]}
function draw(now){requestAnimationFrame(draw);if(document.hidden){last=now;return}let dt=Math.min(.05,(now-last)/1000||.016);last=now;time+=dt;
 const d=devicePixelRatio||1,w=Math.round(cv.clientWidth*d),h=Math.round(cv.clientHeight*d);if(w!==W||h!==Hh){cv.width=W=w;cv.height=Hh=h}
 st.boot=Math.min(1,st.boot+dt/1.4);
 const f=(st.to-st.pos)*95-st.vel*15;st.vel+=f*dt;st.pos+=st.vel*dt;st.show+=(st.sT-st.show)*(1-Math.exp(-dt*7));st.charge+=(st.cT-st.charge)*(1-Math.exp(-dt*9));st.hit+=dt;
 st.sv*=Math.exp(-dt*2.2);st.spin+=st.sv*dt+dt*(.28+st.charge*9)*(st.busy===1?2.2:1);
 const ax=[-st.vel*1.1-st.sv*.05+Math.sin(time*1.2)*.05,Math.cos(time*.9)*.05+st.charge*Math.sin(time*31)*.5];for(let i=0;i<2;i++){st.sw[i]+=((ax[i]-st.sl[i])*70-st.sw[i]*3.4)*dt;st.sl[i]+=st.sw[i]*dt}
 const n=st.items.length,ci=Math.max(0,Math.min(n-1,Math.round(st.pos))),cur=st.items[ci];if(cur){const [a,b]=accent(cur.p);for(let i=0;i<3;i++){st.A[i]+=(a[i]-st.A[i])*(1-Math.exp(-dt*4));st.B[i]+=(b[i]-st.B[i])*(1-Math.exp(-dt*4))}}
 let jy=0,jz=0,jr=0,js=1;if(st.jump){const j=st.jump;j.t+=dt;const t=j.t;if(t<.5){const u=t/.5;jy=1.05*(1-(1-u)**3);jz=.55*u;jr=u*u*Math.PI*2}else if(t<.86){const u=(t-.5)/.36;jy=1.05*(1-u*u);jz=.55;jr=Math.PI*2+u*Math.PI*2}else{if(!j.hit){j.hit=1;st.hit=0;st.sw[0]+=7;st.sw[1]+=9;for(let i=0;i<260;i++){const g=Math.random()*6.283,v=1+Math.random()*3.4;spawn([0,.06,.55],[Math.cos(g)*v,1+Math.random()*4.2,Math.sin(g)*v],Math.random()<.5?[...st.A]:Math.random()<.5?[...st.B]:[1,1,1],.7+Math.random()*1.1,.03+Math.random()*.07)}j.done&&j.done()}
   const u=t-.86;jz=.55*Math.exp(-u*1.6);jy=Math.abs(Math.sin(u*9))*.26*Math.exp(-u*5.5);js=1+Math.sin(u*26)*.045*Math.exp(-u*7);if(u>2.2)st.jump=null}}
 if(st.charge>.05&&st.show>.5)for(let i=0;i<4;i++){const g=Math.random()*6.283,r=.9+Math.random()*.5;spawn([Math.cos(g)*r,.05+Math.random()*1.6,Math.sin(g)*r+.1],[-Math.cos(g)*1.9,.9,-Math.sin(g)*1.9],Math.random()<.5?[...st.A]:[...st.B],.5,.04*st.charge+.015)}
 const TH=SEASON[st.th];for(let i=0;i<3;i++)st.Q[i]+=((TH?TH.q[i]:0)-st.Q[i])*(1-Math.exp(-dt*2));
 if(TH&&Math.random()<dt*TH.n){const c=TH.c[Math.random()*TH.c.length|0],s=TH.s*(.6+Math.random()*.8),x=(Math.random()-.5)*6,z=(Math.random()-.75)*4.5;if(TH.up)spawn([x,.02,z],[(Math.random()-.5)*.12,.45+Math.random()*.4,0],[...c],6,Math.min(.029,s));else spawn([x,3.7,z],[(Math.random()-.5)*.35+TH.w,-.36-Math.random()*.22,(Math.random()-.5)*.1],[...c],8,TH.leaf?-s:s)}
 if(Math.random()<dt*14)spawn([(Math.random()-.5)*5,.02,(Math.random()-.7)*3.5],[(Math.random()-.5)*.1,.18+Math.random()*.25,0],Math.random()<.5?[...st.A]:[...st.B],3.5,.022+Math.random()*.03);
 const asp=W/Hh,F=Math.tan(.30)*(asp<.75?1:.86),pitch=.085,eye=[0,1.28,asp<.75?6.7-(asp-.46)*1.6:6.6],V=mul(new Float32Array([1/(F*asp),0,0,0,0,1/F,0,0,0,-pitch/F,-1.004,-1,0,0,-.2,0]),new Float32Array([1,0,0,0,0,1,0,0,0,0,1,0,-eye[0],-eye[1],-eye[2],1]));
 gl.viewport(0,0,W,Hh);gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);gl.disable(gl.CULL_FACE);gl.useProgram(BG.p);let u=BG.u;gl.uniform2f(u.S,W,Hh);gl.uniform1f(u.T,time);gl.uniform1f(u.F,F);gl.uniform1f(u.Y,pitch);gl.uniform1f(u.G,st.charge*st.show);gl.uniform1f(u.R,Math.min(1,st.boot*1.6)*(.62+.38*st.show));gl.uniform3fv(u.A,st.A);gl.uniform3fv(u.B,st.B);gl.uniform3fv(u.Q,st.Q);gl.uniform3fv(u.E,eye);gl.uniform4f(u.K,0,0,.5,st.hit);gl.bindVertexArray(null);gl.drawArrays(gl.TRIANGLES,0,3);
 gl.clear(gl.DEPTH_BUFFER_BIT);gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);gl.enable(gl.CULL_FACE);gl.useProgram(BT.p);u=BT.u;gl.uniform3fv(u.E,eye);gl.uniform3fv(u.A,st.A);gl.uniform3fv(u.B,st.B);gl.uniformMatrix4fv(u.V,false,V);gl.uniform1f(u.T,time);gl.uniform1i(u.X,0);gl.activeTexture(gl.TEXTURE0);
 const list=st.items.map((it,i)=>({it,o:i-st.pos,i})).filter(x=>Math.abs(x.o)<2.6).sort((a,b)=>Math.abs(b.o)-Math.abs(a.o));
 for(const {it,o,i} of list){const k=K[it.p.size]||K.L,a=Math.abs(o),me=i===ci,x=Math.sign(o)*(1-Math.exp(-a*1.25))*1.95,z=-a*1.05+(me?jz:0),in0=1-Math.pow(1-Math.max(0,Math.min(1,st.boot*2.1-a*.35-.35)),3);let y=(1-in0)*3.2+(1-st.show)*-6+(me?jy:0);const sh=me?st.charge*.012:0,M=model(x+Math.sin(time*77)*sh,y,z+Math.cos(time*69)*sh,st.spin*(me?1:.35)+o*.9+(me?jr:0),me?-st.sl[0]*.018:0,(1-a*.05)*(me?js:1));
  const lx=st.sl[0]*(me?.20:.08),lz=st.sl[1]*(me?.16:.05),l=Math.hypot(lx,1,lz),N=[lx/l,1/l,lz/l],lp=N[0]*x+N[1]*(y+k.fill*(it.empty?.0:1))+N[2]*z,liq=hex(it.p.liquid).map(v=>v**1.75*1.12+.01),cap=hex(it.p.cap);
  const dim=(it.ok?1:.42)*(1-Math.min(.5,a*.22));gl.uniform1f(u.dim,dim);gl.uniform1f(u.glow,me?st.charge:0);gl.uniformMatrix4fv(u.M,false,M);gl.uniform4f(u.L,...N,lp);gl.bindTexture(gl.TEXTURE_2D,label(it.p));
  for(const mr of [1,0]){if(mr&&y<-.2)continue;gl.uniform1f(u.mir,mr);const F0=mr?gl.CW:gl.CCW;gl.frontFace(F0);const D=(q,kk,face)=>{gl.uniform1i(u.k,kk);gl.cullFace(face);gl.bindVertexArray(q.o);gl.drawElements(gl.TRIANGLES,q.n,gl.UNSIGNED_SHORT,0)};
   gl.enable(gl.DEPTH_TEST);gl.depthMask(false);D(k.shell,0,gl.FRONT);gl.depthMask(true);gl.uniform3fv(u.C,liq);D(k.liq,1,gl.FRONT);D(k.liq,1,gl.BACK);D(k.lab,2,gl.BACK);gl.uniform3fv(u.C,cap);D(k.cap,3,gl.BACK);D(k.top,3,gl.BACK);gl.depthMask(false);D(k.shell,0,gl.BACK);gl.depthMask(true);if(mr)gl.clear(gl.DEPTH_BUFFER_BIT)}}
 gl.frontFace(gl.CCW);gl.disable(gl.CULL_FACE);let c=0;for(const q of ps){if(q.l<=0)continue;q.l-=dt;for(let i=0;i<3;i++)q.p[i]+=q.v[i]*dt;if(q.m<3&&q.s>.03&&q.m!==.5){q.v[1]-=7*dt;if(q.p[1]<.03&&q.v[1]<0){q.p[1]=.03;q.v[1]*=-.42}}const a=Math.max(0,q.l/q.m);pd.set([...q.p,q.s*1.7,...q.c,a*(q.m>3?Math.sin(a*3.14)*.8:1)*st.show],c*8);c++}
 if(c){gl.useProgram(PT.p);gl.uniformMatrix4fv(PT.u.V,false,V);gl.uniform1f(PT.u.H,Hh/F*.5);gl.uniform1f(PT.u.T,time);gl.depthMask(false);gl.bindVertexArray(pv);gl.bindBuffer(gl.ARRAY_BUFFER,pb);gl.bufferSubData(gl.ARRAY_BUFFER,0,pd,0,c*8);gl.drawArrays(gl.POINTS,0,c);gl.depthMask(true)}gl.bindVertexArray(null)}
requestAnimationFrame(draw);
cv.addEventListener('webglcontextlost',e=>{e.preventDefault();setTimeout(()=>location.reload(),600)});
return {st,set(items){st.items=items;st.to=Math.max(0,Math.min(items.length-1,st.to))},go(i){st.to=Math.max(0,Math.min(st.items.length-1,i))},drag(v){st.spin+=v*.011},flick(v){st.sv=Math.max(-14,Math.min(14,v*9));st.sw[0]+=v*1.6},charge(v){st.cT=v},busy(v){st.busy=v},show(v){st.sT=v?1:0},theme(v){st.th=v},drop(done){st.jump={t:0,done}},accent}}
