/* ===== 통합 대시보드 자료 — 업무.db(종합관리) 또는 예시 자료(시연 판·밖에서 열 때). 엔진은 둘 다 같음 ===== */
const DAY=86400000;
let BASE=new Date(2026,10,25).getTime();
let WAGE=600, SETTINGS={window:180,window_auction:400,costs:{}};
let STAFF=['김민수','이서연','박준호','최유진'];
let BOOKS=['2024-A 매입','2025-B 매입'];
let DEB=[],EV=[],WORK=[],DEC=[],PAY=[],COST=[],CLOSE=[],DK={},DECBY=new Map(),LASTEV=new Map(),COSTBY=new Map(),ACTIVE=[],LEARN={},PRIOR={};
let SRV_TRASH=[], EXT={dlv:0,dv:{}}, META={};
let REAL=false;          // true = 업무.db 자료
const iso=t=>{const x=new Date(t);return x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0')};
const ymOf=t=>iso(t).slice(0,7);
const back=n=>BASE-Math.round(n)*DAY;
const STAGES=['준비','독촉','소송','확정','집행','회생·파산','종결'];
const ACTS=[
 {k:'급여 압류추심',c:62000, p:.30,m:.30,f:'job'},
 {k:'예금 압류추심',c:58000, p:.16,m:.10,f:'dep'},
 {k:'부동산 경매',  c:1450000,p:.40,m:.55,f:'home'},
 {k:'지급명령',     c:35000, p:.10,m:.05,f:''},
 {k:'재산조회',     c:31000, p:.04,m:.02,f:''},
 {k:'분납 약정',    c:8000,  p:.42,m:.16,f:'call'},
 {k:'보류',         c:0,     p:.03,m:.02,f:''}];
const AK=Object.fromEntries(ACTS.map(a=>[a.k,a]));
const PTYPE={'급여 압류추심':'급여 압류','예금 압류추심':'예금 압류','부동산 경매':'배당','분납 약정':'분납'};
const NOTFOLLOW=['통화해 보니 분납 의사 있음','직장 확인이 안 됨','비용 대비 실익이 낮다고 봄','시효가 가까워 먼저 처리','팀장 지시'];

/* ---------- 예시 자료 (가짜) ---------- */
function genDemo(N){
  const R=(s=>()=>(s=(Math.imul(s,1664525)+1013904223)>>>0)/4294967296)(20261125);
  const pick=a=>a[Math.floor(R()*a.length)];
  const SUR='김이박최정강조윤장임한오서신권황안송류홍'.split(''), GIV='민서준유지현우진수영하도은'.split('');
  const trueP=(a,d)=>{let p=a.p;if(a.f==='job')p*=d.job?1.7:.2;if(a.f==='dep')p*=d.dep?1.5:.4;if(a.f==='home')p*=d.home?1.6:.03;if(a.f==='call')p*=d.call?1.5:.6;if(d.age==='60대 이상')p*=.7;return Math.min(.92,p)};
  BASE=new Date(2026,10,25).getTime();
  let wid=0,did=0,pid=0;
  for(let i=0;i<N;i++){
    const orig=Math.round(Math.exp(Math.log(2e6)+R()*Math.log(55))/10000)*10000;
    const d={key:'D'+(10231+i*7),name:pick(SUR)+'*'+pick(GIV),book:i%3?BOOKS[0]:BOOKS[1],staff:STAFF[i%4],age:pick(['30대','40대','40대','50대','50대','60대 이상']),sex:R()<.62?'남':'여',orig,bal:orig,
      job:R()<.42,dep:R()<.62,home:R()<.12,call:R()<.35,stage:Math.floor(R()*3),sihyo:back(-(120+R()*3300)),paid:0};
    d.stageAt=[[back(760),d.stage]];DEB.push(d);
  }
  const setStage=(d,t,s,src)=>{if(s===d.stage)return;EV.push({t,key:d.key,item:'단계',from:STAGES[d.stage],to:STAGES[s],src});d.stage=s;d.stageAt.push([t,s])};
  const work=(d,t,kind,min,dec,auto)=>{const w={id:++wid,t,time:String(9+Math.floor(R()*9)).padStart(2,'0')+':'+String(Math.floor(R()*6)*10).padStart(2,'0'),kind,min,staff:d.staff,key:d.key,dec,auto};WORK.push(w);return w};
  for(const d of DEB){
    const k=Math.floor(R()*3.2);const ts=[];for(let j=0;j<k;j++)ts.push(back(20+R()*700));ts.sort((a,b)=>a-b);
    for(const t of ts){
      if(d.stage>=5)break;
      const opts=ACTS.map(a=>({a,ev:trueP(a,d)*(0.7+R()*0.6)*d.bal*a.m-a.c}));opts.sort((x,y)=>y.ev-x.ev);const rec=opts[0];
      const follow=R()<.74;const ch=follow?rec.a:pick(ACTS.filter(a=>a!==rec.a));
      const dc={id:++did,t,key:d.key,staff:d.staff,rec:rec.a.k,recEv:Math.round(rec.ev),pick:ch.k,follow,why:follow?'추천대로':pick(NOTFOLLOW),
        basis:{bal:d.bal,job:d.job,dep:d.dep,home:d.home,stage:STAGES[d.stage]},cost:ch.c,src:'결정'};
      DEC.push(dc);
      work(d,t,'판단 검토',5+Math.floor(R()*10),dc.id,true);
      if(ch.c>0){work(d,t+DAY,'서류 작성',15+Math.floor(R()*35),dc.id,true);const n=1+Math.floor(R()*3);for(let q=0;q<n;q++)work(d,t+(10+q*14)*DAY,'사건 조회',2+Math.floor(R()*6),dc.id,true);if(R()<.3)work(d,t+25*DAY,'송달 보정',10+Math.floor(R()*25),dc.id,true)}
      if(R()<.55)work(d,t+2*DAY,'전화',5+Math.floor(R()*18),dc.id,false);
      if(ch.c>0)COST.push({t:t+DAY,key:d.key,dec:dc.id,item:ch.k+' 법 비용',amt:ch.c,real:BASE-t>60*DAY});
      if(ch.k==='지급명령'){setStage(d,t+3*DAY,Math.max(d.stage,2),'사건 조회');if(BASE-t>45*DAY){setStage(d,t+40*DAY,Math.max(d.stage,3),'사건 조회');const old=d.sihyo;d.sihyo=t+40*DAY+3650*DAY;EV.push({t:t+40*DAY,key:d.key,item:'시효',from:iso(old),to:iso(d.sihyo),src:'사건 조회'})}}
      if(/압류|경매/.test(ch.k)){if(d.stage<3)setStage(d,t,3,'직접');setStage(d,t+7*DAY,4,'사건 조회')}
      if(R()<trueP(ch,d)){const amt=Math.min(d.bal,Math.round(d.bal*ch.m*(ch.f&&!d[ch.f]?.15:1)*(0.5+R())/1000)*1000);const n=ch.k==='부동산 경매'?1:1+Math.floor(R()*6);const st=t+(ch.k==='부동산 경매'?200:20+R()*40)*DAY;
        for(let q=0;q<n;q++){const pt=st+q*30*DAY;if(pt>BASE)break;const a=Math.round(amt/n/1000)*1000;if(a<=0||d.bal<=0)break;const aa=Math.min(a,d.bal);
          PAY.push({id:++pid,t:pt,key:d.key,amt:aa,type:PTYPE[ch.k]||'본인변제',dec:dc.id,staff:d.staff});EV.push({t:pt,key:d.key,item:'잔액',from:d.bal,to:d.bal-aa,src:'원자료'});d.bal-=aa;d.paid+=aa;work(d,pt+DAY,'입금 확인',2+Math.floor(R()*4),dc.id,true)}}
    }
    if(R()<.18){const n=1+Math.floor(R()*4);for(let q=0;q<n;q++){const pt=back(10+R()*700);const aa=Math.min(d.bal,Math.round(d.orig*(.005+R()*.03)/1000)*1000);if(aa<=0)continue;PAY.push({id:++pid,t:pt,key:d.key,amt:aa,type:'본인변제',dec:0,staff:d.staff});EV.push({t:pt,key:d.key,item:'잔액',from:d.bal,to:d.bal-aa,src:'원자료'});d.bal-=aa;d.paid+=aa}}
    if(R()<.05&&d.stage<5)setStage(d,back(30+R()*500),5,'사건 조회');
    const ct=back(5+R()*400);
    if(d.paid>=d.orig*.9){setStage(d,ct,6,'직접');CLOSE.push({t:ct,key:d.key,why:'완제',got:d.paid})}
    else if(R()<.07){const why=d.stage===5?'면책':pick(['화해 완료','시효 완성','매각']);setStage(d,ct,6,'직접');CLOSE.push({t:ct,key:d.key,why,got:d.paid})}
  }
}

/* ---------- 업무.db 자료 → 화면 모양 ---------- */
function fromServer(j){
  REAL=true;BASE=(j.asof||Math.floor(Date.now()/DAY))*DAY;META=j;
  SETTINGS=j.settings||SETTINGS;WAGE=SETTINGS.wage||600;
  for(const a of ACTS){if(SETTINGS.costs&&SETTINGS.costs[a.k]!=null)a.c=SETTINGS.costs[a.k]}
  const far=BASE+3650*DAY*3;
  for(const r of j.D||[]){const [key,name,staff,port,age,sex,orig,bal,stage,sihyo,job,dep,home,call]=r;
    DEB.push({key,name:name||key,book:port||'',staff:staff||'',age:age||'모름',sex:sex||'모름',orig:orig||bal||0,bal:bal||0,stage:stage||0,sihyo:sihyo!=null?sihyo*DAY:far,job:!!job,dep:!!dep,home:!!home,call:!!call,paid:0,stageAt:[]})}
  DK=Object.fromEntries(DEB.map(d=>[d.key,d]));
  for(const r of j.EV||[]){const [day,key,item,f,t,src]=r;EV.push({t:day*DAY,key,item,from:item==='잔액'?+f:f,to:item==='잔액'?+t:t,src})}
  for(const r of j.DEC||[]){const [id,day,key,staff,rec,rec_ev,pick,follow,why,memo,basis,src,cost]=r;let b={};try{b=JSON.parse(basis||'{}')}catch(e){}
    const d=DK[key]||{};DEC.push({id,t:day*DAY,key,staff:staff||d.staff||'',rec:rec||'-',recEv:rec_ev||0,pick:pick||'보류',follow:follow===null?null:!!follow,why:why||(src==='옮겨 옴'?'원자료의 지난 법조치':''),memo,
      basis:Object.assign({bal:d.bal||0,job:d.job,dep:d.dep,home:d.home,stage:STAGES[d.stage||0]},b),cost:cost||0,src})}
  for(const r of j.W||[]){const [id,at,min,staff,key,kind,auto,fixed,dec]=r;const t=at*60000,x=new Date(t);
    WORK.push({id,t,time:String(x.getHours()).padStart(2,'0')+':'+String(x.getMinutes()).padStart(2,'0'),kind,min,staff,key,dec:dec||0,auto:!!auto,fixed:!!fixed})}
  for(const r of j.P||[]){const [id,day,key,amt,type,dec,link]=r;PAY.push({id,t:day*DAY,key,amt,type,dec:dec||0,link,staff:(DK[key]||{}).staff||''})}
  for(const r of j.C||[]){const [id,day,key,dec,item,amt,real]=r;COST.push({id,t:day*DAY,key,dec:dec||0,item,amt,real:!!real})}
  for(const r of j.CL||[]){const [key,day,why,got]=r;CLOSE.push({t:day*DAY,key,why,got})}
  SRV_TRASH=(j.TR||[]).map(r=>({id:r[0],at:r[1],by:r[2],kind:r[3],label:r[4],links:r[5],srv:true}));
  const st=[...new Set(DEB.map(d=>d.staff).filter(Boolean))].sort();if(st.length)STAFF=st;
  const bk=[...new Set(DEB.map(d=>d.book).filter(Boolean))].sort();BOOKS=bk;
  /* 단계 이력: 바뀐 기록의 「단계」로 다시 세움 */
  const evs=EV.filter(e=>e.item==='단계').slice().sort((a,b)=>a.t-b.t);
  for(const e of evs){const d=DK[e.key];if(!d)continue;if(!d.stageAt.length)d.stageAt.push([0,Math.max(0,STAGES.indexOf(e.from))]);d.stageAt.push([e.t,Math.max(0,STAGES.indexOf(e.to))])}
  for(const d of DEB)if(!d.stageAt.length)d.stageAt.push([0,d.stage]);
  for(const p of PAY){const d=DK[p.key];if(d)d.paid+=p.amt}
}

/* ---------- 둘 다: 정렬 · 색인 · 결과 · 엔진 ---------- */
function prepare(){
  EV.sort((a,b)=>b.t-a.t);WORK.sort((a,b)=>b.t-a.t);DEC.sort((a,b)=>b.t-a.t);PAY.sort((a,b)=>b.t-a.t);CLOSE.sort((a,b)=>b.t-a.t);
  for(let i=COST.length-1;i>=0;i--)if(COST[i].labor)COST.splice(i,1);
  for(const w of WORK)COST.push({t:w.t,key:w.key,dec:w.dec,item:'인건비 ('+w.kind+')',amt:w.min*WAGE,real:w.auto,labor:1});
  COST.sort((a,b)=>b.t-a.t);
  DK=Object.fromEntries(DEB.map(d=>[d.key,d]));
  for(const d of DEB)d.stageAt.sort((a,b)=>a[0]-b[0]);
  DECBY=new Map(DEC.map(d=>[d.id,d]));
  LASTEV=new Map();for(const e of EV)if(!LASTEV.has(e.key))LASTEV.set(e.key,e);
  COSTBY=new Map();for(const c of COST)COSTBY.set(c.key,(COSTBY.get(c.key)||0)+c.amt);
  recompute();
}
/* 결정마다: 기간 안 회수 · 인건비 · 결과 나왔는지 → 엔진 다시 배우기 */
function recompute(){
  const win=dc=>dc.pick==='부동산 경매'?(SETTINGS.window_auction||400):(SETTINGS.window||180);
  for(const dc of DEC){dc.win=win(dc);dc.got=0;dc.labor=0;dc.done=BASE-dc.t>dc.win*DAY}
  for(const p of PAY){const dc=p.dec&&DECBY.get(p.dec);if(dc&&p.t-dc.t<=dc.win*DAY&&p.t>=dc.t-DAY)dc.got+=p.amt}
  for(const w of WORK){const dc=w.dec&&DECBY.get(w.dec);if(dc)dc.labor+=w.min*WAGE}
  LEARN={};
  for(const dc of DEC){if(!dc.done)continue;const d=DK[dc.key],a=AK[dc.pick];if(!d||!a)continue;const k=a.k+'|'+flagOf(a,d);
    const L=LEARN[k]||(LEARN[k]={n:0,s:0,rate:0});L.n++;if(dc.got>0){L.s++;L.rate+=dc.got/Math.max(1,dc.basis.bal||d.orig||1)}}
  PRIOR={};for(const a of ACTS){let n=0,s=0,r=0;for(const k in LEARN)if(k.startsWith(a.k+'|')){n+=LEARN[k].n;s+=LEARN[k].s;r+=LEARN[k].rate}PRIOR[a.k]={p:n?s/n:a.p,rate:s?r/s:a.m,n}}
  ACTIVE=DEB.filter(d=>d.stage<5);
  for(const d of ACTIVE){d.eng=engine(d);d.best=d.eng[0]}
}
const stageAt=(d,t)=>{let s=d.stageAt[0][1];for(const [x,v] of d.stageAt){if(x>t)break;s=v}return s};
const BYKEY=k=>{const m=new Map();return a=>{if(!m.size)for(const x of a){const v=m.get(x[k]);v?v.push(x):m.set(x[k],[x])}return m}};

/* ===== 엔진: 성과 DB에서 배운 확률로 예상 이익 ===== */
function flagOf(a,d){return a.f?(d[a.f]?'예':'아니오'):'-'}
function engine(d){
  const out=ACTS.map(a=>{const L=LEARN[a.k+'|'+flagOf(a,d)]||{n:0,s:0,rate:0};
    const p=(L.s+3*a.p*(a.f&&!d[a.f]?.3:1))/(L.n+3);const m0=a.m*(a.f&&!d[a.f]?.15:1);const rate=(L.rate+2*m0)/(L.s+2);const labor=(a.c?55:15)*WAGE;
    const ev=Math.round(p*d.bal*rate-a.c-labor);
    return {k:a.k,p,rate,n:L.n,exp:Math.round(d.bal*rate),cost:a.c,labor,ev,flag:a.f,flagv:flagOf(a,d)}});
  if(d.stage<3){const enf=out.filter(o=>/압류|경매/.test(o.k));enf.sort((a,b)=>b.ev-a.ev);const nx=enf[0];
    for(const o of enf)o.block='집행권원 먼저';
    const jm=out.find(o=>o.k==='지급명령');jm.nextEv=nx.ev;jm.via=nx.k;jm.pOk=.85;jm.ev=Math.round(jm.pOk*Math.max(0,nx.ev)-jm.cost-jm.labor)}
  out.sort((x,y)=>(!!x.block-!!y.block)||y.ev-x.ev);return out;
}

/* ===== 공통 표시 ===== */
const won=n=>(n<0?'−':'')+Math.abs(Math.round(n)).toLocaleString('ko-KR')+'원';
const man=n=>{const a=Math.abs(n),s=n<0?'−':'';if(a<1)return '0원';if(a>=1e8){const e=Math.floor(a/1e8),m=Math.round(a%1e8/1e4);return s+e+'억'+(m?' '+m.toLocaleString('ko-KR')+'만':'')}if(a>0&&a<1e4)return s+(Math.round(a/10)*10).toLocaleString('ko-KR')+'원';return s+Math.round(a/1e4).toLocaleString('ko-KR')+'만'};
const pct=(x,d=1)=>(isFinite(x)?x*100:0).toFixed(d)+'%';
const hm=m=>m>=60?Math.floor(m/60)+'시간 '+(m%60?m%60+'분':''):m+'분';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const MONTHS=(n)=>{const a=[];const b=new Date(BASE);for(let i=n-1;i>=0;i--){const x=new Date(b.getFullYear(),b.getMonth()-i,1);a.push(x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0'))}return a};
const inLast=(t,days)=>BASE-t<=days*DAY;
function strategy(list){
  const g={};
  for(const dc of list){if(!dc.done)continue;const x=g[dc.pick]||(g[dc.pick]={k:dc.pick,n:0,s:0,got:0,cost:0,labor:0,fol:0});x.n++;if(dc.got>0)x.s++;x.got+=dc.got;x.cost+=dc.cost;x.labor+=dc.labor;if(dc.follow)x.fol++}
  return Object.values(g).map(x=>Object.assign(x,{net:x.got-x.cost-x.labor,per:(x.got-x.cost-x.labor)/x.n})).sort((a,b)=>b.per-a.per);
}
