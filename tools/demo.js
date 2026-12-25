/* Picoなしで触れるデモ用のニセ自販機 */
window.demoApi=(()=>{
const w=ms=>new Promise(r=>setTimeout(r,ms)),err=(m,s=409)=>{throw Object.assign(new Error(m),{status:s})},now=()=>Math.floor(Date.now()/1000);
const P=(name,price,liquid,label,cap,size='L',temp='cold')=>({name,price,size,temp,liquid,label,cap});
const D={products:{1:P('ONICHA コーン茶',150,'#d79a2b','#f2c230','#3a2a1c'),2:P('お～いお茶',150,'#a9b83e','#1f7a45','#f4f6f2'),3:P('むぎ茶',130,'#9a4f1c','#c8372d','#f4f6f2'),4:P('Qoo りんご',130,'#f0dc8c','#d9343f','#2f6fd0','S')},
lanes:[['1',5,10],['2',4,170],['3',5,10],['1',1,170],['4',3,10],[null,0,170]].map(([p,stock,angle])=>({p,stock,angle,on:true,guest:true})),servos:['L','L','S'].map(size=>({home:90,hold:600,size})),
settings:{name:'おうち自販機',reg_open:true,sensor:false,welcome:0,guest_on:false,guest_pass:'',guest_points:300,guest_limit:2,guest_total:10,guest_net:true},
users:[{id:'100',name:'てんちょう',balance:2000,admin:true},{id:'101',name:'おかあさん',balance:450,admin:false}],rows:[],days:{}};
for(let i=9;i>0;i--){const d=new Date(Date.now()-i*864e5),n=[2,3,1,5,2,4,6,3,2][i-1];D.days[`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`]=[n,n*140]}
let me='100',next=102,busy='';const u=i=>D.users.find(x=>x.id===i),info=x=>x&&{...x,guest:false};
const R={state:()=>({name:D.settings.name,busy,lanes:D.lanes.map((l,i)=>({i,p:D.products[l.p]||null,stock:l.stock,on:l.on,ok:!!(l.p&&l.on&&l.stock)})),me:info(u(me))||null,version:'デモ',token:'demo',reg:true,guest:false,limit:2,first:false}),
login:b=>{const x=D.users.find(x=>x.name===b.name);if(!x)err('デモにいるのは「てんちょう」と「おかあさん」です。パスワードは何でも入れます',403);me=x.id;return{}},
register:b=>{if(D.users.some(x=>x.name===b.name))err('その名前はもう使われています');me=String(next++);D.users.push({id:me,name:b.name,balance:500,admin:false});return{}},logout:()=>{me=null;return{}},password:()=>({}),devices:()=>({rows:[{id:'x',d:'この端末',ip:'',t:0,me:true}]}),
async buy(b){const l=D.lanes[b.lane],p=D.products[l.p],x=u(me);if(!l.stock)err('売り切れです');if(x.balance<p.price)err('ポイントが足りません');busy='sell';await w(1200);busy='';l.stock--;x.balance-=p.price;D.rows.unshift({t:now(),n:p.name,p:p.price,r:'ok',u:me,who:x.name});const d=new Date(),k=`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`,v=D.days[k]=D.days[k]||[0,0];v[0]++;v[1]+=p.price;return{ok:true,balance:x.balance}},
history:()=>({rows:D.rows.filter(r=>r.u===me).map(({who,...r})=>r)}),
admin:()=>({products:D.products,lanes:D.lanes,servos:D.servos,settings:D.settings,pending:null,users:D.users.map(info),guest:{up:D.settings.guest_on,error:'',ssid:'JIHANKI',relay:false,total:0,traffic:null},sys:{mem_free:301000,disk_free:2310000,uptime:Math.floor(performance.now()/1000)+7300,rssi:-52,ip:'192.168.1.23',temp:31.4,note:'これはデモです',tasks:{'見張り':{state:'動作中',restarts:0},'Wi-Fi':{state:'動作中',restarts:0},'時計':{state:'動作中',restarts:0}},clock:now()},alerts:[],notices:[],blocked:[],blocks:0,wifi:{ssid:'ie-no-wifi',spare:'',now:''},events:[{t:now()-60,l:'info',m:'起動確認OK'}],version:{version:'デモ',build:0},update:{state:'',progress:0,found:null},repo:'',can_update:false}),
'admin/sales':()=>({days:D.days,rows:D.rows}),
'admin/product':b=>{const k=b.id||String(next++);delete b.id;D.products[k]=b;return{}},'admin/product_delete':b=>{if(D.lanes.some(l=>l.p===b.id))err('列で使っています。先に列から外してください');delete D.products[b.id];return{}},
'admin/lane':b=>{const l=D.lanes[b.i];if('p'in b&&b.p!==l.p){l.p=b.p;l.stock=0}for(const k of['stock','on','guest','angle'])if(k in b)l[k]=b[k];return{}},
'admin/servo':b=>{const s=D.servos[b.n];if(b.size&&b.size!==s.size)for(const i of[0,1])Object.assign(D.lanes[b.n*2+i],{p:null,stock:0});for(const k of['home','hold','size'])if(k in b)s[k]=b[k];return{}},
'admin/test':async()=>{await w(1000);return{msg:'動かしました（デモ）'}},'admin/user':b=>{const x=u(b.id);if(b.action==='points')x.balance=Math.max(0,x.balance+b.n);if(b.action==='admin'){if(x.admin&&D.users.filter(y=>y.admin).length<2)err('最後の管理者は外せません');x.admin=!x.admin}if(b.action==='delete'){if(x.admin&&D.users.filter(y=>y.admin).length<2)err('最後の管理者は消せません');D.users=D.users.filter(y=>y!==x)}return{}},
'admin/settings':b=>{Object.assign(D.settings,b);return{}},'admin/guest':b=>{const{new_pass,...r}=b;Object.assign(D.settings,r);if(new_pass||!D.settings.guest_pass)D.settings.guest_pass=[...crypto.getRandomValues(new Uint8Array(12))].map(x=>'abcdefghjkmnpqrstuvwxyz23456789'[x%31]).join('');return{}},
'admin/reboot':()=>({msg:'デモでは再起動しません'}),'admin/wifi':()=>({msg:'デモではWi-Fiを変えません'}),'admin/notices':()=>({}),'admin/wifi_spare':()=>({}),'admin/update_source':()=>({key:'デモなので鍵はありません'})};
return async(p,b)=>{await w(60);return structuredClone(await(R[p.split('?')[0]]||(()=>err('デモにはない機能です')))(b||{}))}})();
