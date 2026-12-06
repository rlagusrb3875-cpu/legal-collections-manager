/* ======================= 4차 — 밝은 금융 대시보드 틀 ======================= */
ICON.bell='<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>';
const NAV=[
 ['업무',[['home','한눈에','home'],['today','오늘 할 일','list']]],
 ['분석',[['an','분석 (4개 DB)','chart'],['data','자료 연결','link']]],
 ['업무 도구',[['m-case','사건 조회','search'],['m-legal','서류 · 송달','doc'],['m-div','배당기일','cal'],['m-rehab','회생·파산','shield'],['m-auc','경매','bld'],['m-imp','원자료 넣기','pulse']]]];
function badgeOf(k){
 if(k==='today'){const q=myQueue();const n=q.length-[...DONE].filter(x=>q.some(d=>d.key===x)).length;return n?`<span class="bdg">${n}</span>`:''}
 if(k==='m-case'){const n=CASES.filter(c=>c.bad).length;return n?`<span class="bdg r" data-tip="송달 안 됨 ${n}건">${n}</span>`:''}
 if(k==='m-div'){const n=AUC.filter(a=>a.div>=BASE&&a.div-BASE<30*DAY).length;return n?`<span class="bdg a" data-tip="30일 안 배당기일 ${n}건">${n}</span>`:''}
 if(k==='m-imp')return `<span class="bdg a" data-tip="05_재산이 지난달 자료예요">!</span>`;
 return '';
}
function shell(){
 $('#sb').innerHTML=`<div class="sbh"><svg width="28" height="28" viewBox="0 0 26 26"><rect x="2" y="13" width="5" height="11" rx="2" fill="url(#lg0)" opacity=".55"/><rect x="10.5" y="7" width="5" height="17" rx="2" fill="url(#lg0)" opacity=".8"/><rect x="19" y="2" width="5" height="22" rx="2" fill="url(#lg0)"/></svg><div><b>종합관리</b><span>채권 통합 플랫폼</span></div></div>
 <label class="ws"><span class="dl">채권</span><select onchange="BOOK=this.value;QC=null;HSTAGE=null;draw(true)">${['모든 채권',...BOOKS].map(b=>`<option ${b===BOOK?'selected':''}>${b}</option>`).join('')}</select></label>
 ${NAV.map(([g,items])=>`<div class="sbg">${g}</div>`+items.map(([k,n,i])=>`<button class="sbi ${VIEW===k?'on':''}" onclick="go('${k}')">${ico(i)}<span>${n}</span>${badgeOf(k)}</button>`).join('')).join('')}
 <div style="flex:1"></div>
 <button class="sbi ${VIEW==='m-set'?'on':''}" onclick="go('m-set')">${ico('gear')}<span>기준표 · 설정</span></button>
 <div class="me"><div class="avatar">${ME==='팀 전체'?'팀':ME[0]}</div><div style="min-width:0"><b>${ME==='팀 전체'?'팀 전체':ME+' 님'}</b><select id="me" title="누구의 일을 볼지" onchange="ME=this.value;SEL=null;QC=null;draw(true)">${['팀 전체',...STAFF].map(s=>`<option value="${s}" ${s===ME?'selected':''}>${s==='팀 전체'?'팀 전체 보기':s+' 님 일 보기'}</option>`).join('')}</select></div></div>`;
 $('#tm').innerHTML=RUN?`<span class="timer"><span class="dot"></span>${DK[RUN.key].name} · ${RUN.kind}<b id="tmv">${clock()}</b><button class="btn sm" onclick="stopRun()">끝내기</button></span>`:'';
 $('#themeBtn').innerHTML=THEME==='dark'?'밝게':'어둡게';
 $('#asofPill').innerHTML=`<span class="dot" style="background:var(--good)"></span>자료 기준일 ${iso(BASE)} · ${REAL?'업무.db':'예시 자료'}`;
 const X=extCounts();const tc=[X.bad>0,X.div30>0,DEB.some(d=>d.stage===3),ACTIVE.some(d=>d.stage<5&&d.sihyo-BASE<365*DAY),true].filter(Boolean).length+1;
 $('#bellBtn').innerHTML=`${ico('bell')}챙길 일 <span class="bdg r" style="margin-left:2px">${tc}</span>`;
 $('#crumb').textContent=({home:'한눈에',today:'오늘 할 일',an:'분석',data:'자료 연결'})[VIEW]||(MODS[VIEW]||{}).n||'';
}
/* 찾기: 이름 · 채무자키 · 사건번호 */
function search(v){const box=$('#qres');v=v.trim();if(!v){box.style.display='none';return}
 const d=DEB.filter(x=>(x.name+x.key).includes(v)).slice(0,6),c=CASES.filter(x=>x.no.includes(v)).slice(0,4);
 box.innerHTML=(d.length||c.length)?d.map(x=>`<button onclick="openD('${x.key}');$('#qres').style.display='none'"><b>${x.name}</b> <span class="dl">${x.key} · ${STAGES[x.stage]} · 잔액 ${man(x.bal)}</span></button>`).join('')+c.map(x=>`<button onclick="openD('${x.key}');$('#qres').style.display='none'"><b>${x.no}</b> <span class="dl">${x.kind} · ${DK[x.key].name} · ${x.st}</span></button>`).join(''):'<div class="dl" style="padding:10px 12px">찾는 채무자·사건이 없어요</div>';
 box.style.display='block'}
document.addEventListener('click',e=>{if(!e.target.closest('.srch'))$('#qres')&&($('#qres').style.display='none')});

/* 작은 추이 그림 */
function spark(vals,col){const W=120,H=34,mx=Math.max(...vals),mn=Math.min(...vals),rg=(mx-mn)||1;const p=vals.map((v,i)=>[i*(W/(vals.length-1)),H-3-(v-mn)/rg*(H-8)]);
 return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}"><path d="M${p.map(x=>x.join(',')).join(' L')} L${W},${H} L0,${H}Z" fill="${col}" opacity=".12"/><path d="M${p.map(x=>x.join(',')).join(' L')}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${p[p.length-1][0]}" cy="${p[p.length-1][1]}" r="3" fill="${col}"/></svg>`}

let PM=12,FLAT=true;
/* 한 계열로: 법조치로 받은 돈 = 파랑 명도 단계 · 스스로 갚은 돈 = 회청색 (경고 빼고 다른 색 안 씀) */
const PTYPES=['급여 압류','예금 압류','배당','본인변제','분납'],PCOL=['#1e3a6e','#3d6fb8','#8fb0de','#8a99ad','#c5cdd9'];
/* 한 번 훑어서 달·유형·업무 종류별로 모아 둠 (4만 명이어도 첫 화면이 빠르게) */
let AGG=null,AGK='';
function agg(){const k=BOOK+'|'+PAY.length+'|'+WORK.length;if(AGG&&AGK===k)return AGG;AGK=k;
 const A={pm:new Map(),lm:new Map(),wm:new Map(),k30:new Map(),t12:new Map(),p12:0,pp:0,w30:0,n30:0};
 for(const p of PAY){if(!inBook(p.key))continue;const m=ymOf(p.t);let r=A.pm.get(m);if(!r)A.pm.set(m,r=[0,0,0,0,0]);const j=PTYPES.indexOf(p.type);if(j>=0)r[j]+=p.amt;
  if(p.dec)A.lm.set(m,(A.lm.get(m)||0)+p.amt);if(inLast(p.t,365)){A.p12+=p.amt;A.t12.set(p.type,(A.t12.get(p.type)||0)+p.amt)}else if(inLast(p.t,730))A.pp+=p.amt}
 for(const w of WORK){if(!inBook(w.key))continue;const m=ymOf(w.t);A.wm.set(m,(A.wm.get(m)||0)+w.min);if(inLast(w.t,30)){A.k30.set(w.kind,(A.k30.get(w.kind)||0)+w.min);A.w30+=w.min;A.n30++}}
 return AGG=A}
function vHome(){
 HERO=stageInfo();
 const dec=DEC.filter(d=>inBook(d.key)),act=ACTIVE.filter(d=>d.stage<5&&inBook(d.key));
 const A=agg(),ms=MONTHS(12),mv=ms.map(m=>(A.pm.get(m)||[0]).reduce((a,b)=>a+b,0));
 const p12=A.p12,pp=A.pp;
 const balNow=act.reduce((s,d)=>s+d.bal,0),rate=p12/Math.max(1,balNow+p12);
 const wm=ms.map(m=>A.wm.get(m)||0),lm=ms.map(m=>A.lm.get(m)||0);
 const ph=ms.map((m,i)=>wm[i]?lm[i]/(wm[i]/60):0),m12=wm.reduce((a,b)=>a+b,0),phAll=m12?lm.reduce((a,b)=>a+b,0)/(m12/60):0;
 const done=dec.filter(d=>d.done),y=done.filter(d=>d.follow===true),n=done.filter(d=>d.follow===false);
 const net=a=>a.reduce((s,d)=>s+d.got-d.cost-d.labor,0)/Math.max(1,a.length);
 const fr=dec.filter(d=>d.follow===true).length/Math.max(1,dec.filter(d=>d.follow!=null).length);
 const q=myQueue().filter(d=>!DONE.has(d.key));
 const X=extCounts(),bad=X.bad,div30=X.div30;
 const stall=HERO.S.filter(s=>s.i<4).sort((a,b)=>b.stay-a.stay)[0];
 const st=strategy(dec),smx=Math.max(1,...st.map(x=>Math.abs(x.per)));
 const R=34,C=2*Math.PI*R;
 const delta=(v,b,inv)=>{const d=(v-b)/Math.max(1,Math.abs(b));const up=d>=0;return `<span class="dch ${up!==!!inv?'g':'r'}">${up?'▲':'▼'} ${pct(Math.abs(d),0)}</span>`};
 const tasks=[
  ['r','송달 안 됨',bad+'건','',REAL?'송달·보정 관리에 아직 끝나지 않은 것':`지급명령 송달이 폐문부재 등으로 안 됐어요`,'주소보정서 내기',"go('m-case')"],
  [REAL?'a':'a',REAL?'배당 챙길 것':'30일 안 배당기일',div30+'건',X.div30amt?man(X.div30amt):'','채권계산서를 다시 확인할 때예요','계산서 확인',"go('m-div')"],
  ['r',`${stall.s}에서 1년째 그대로`,stall.stay+'명',man(stall.bal),'사건 조회로 확정됐는지 먼저 확인','확정 여부 조회',`F.stage='${stall.s}';F.sub='list';ATAB='state';go('an')`],
  ['a','확정됐는데 압류 안 함',DEB.filter(d=>d.stage===3&&inBook(d.key)).length+'명',man(DEB.filter(d=>d.stage===3&&inBook(d.key)).reduce((s,d)=>s+d.bal,0)),'집행권원이 있으니 압류할 곳을 찾을 차례','압류할 곳 찾기',"F.stage='확정';F.sub='list';ATAB='state';go('an')"],
  ['a','시효 1년 안',act.filter(d=>d.sihyo-BASE<365*DAY).length+'명',man(act.filter(d=>d.sihyo-BASE<365*DAY).reduce((s,d)=>s+d.bal,0)),'시효가 끝나기 전에 중단 조치가 필요해요','시효 중단 조치',"F.stage='전체';F.sub='list';ATAB='state';go('an')"],
  REAL?['g','원자료 맞춘 날',META.synced_at?String(META.synced_at).slice(0,10):'아직','','회수 분석 › 회수 자료 넣기로 새 달 자료를 넣으면 저절로 다시 맞춰요','자료 넣기',"go('m-imp')"]:['g','원자료 05_재산','지난달','','다음 달 자료를 넣기 전에 다시 담아 주세요','다시 담기',"go('m-imp')"],
  ['n','결과 기다리는 결정',dec.filter(d=>!d.done).length+'건','','결정 뒤 6개월(경매 13개월)이 지나면 저절로 결과로 넘어가요','기다리기',"ATAB='dec';F.dfol='결과 기다림';go('an')"]];
 return `<div class="h4">
 <div class="hello fade"><div><h1>${ME==='팀 전체'?'팀 전체':ME+' 님'}, 좋은 아침이에요</h1><p>자료 기준일 ${iso(BASE)} (${'일월화수목금토'[new Date(BASE).getDay()]}) · ${BOOK} · 관리 중 ${act.length.toLocaleString()}명 · 잔액 ${man(balNow)}</p></div>
  <div class="qa"><button class="btn pri" onclick="go('today')">${ico('list')}오늘 할 일 시작</button><button class="btn" onclick="go('m-imp')">${ico('pulse')}원자료 넣기</button><button class="btn" onclick="go('m-case')">${ico('search')}사건 조회</button><button class="btn" onclick="go('m-legal')">${ico('doc')}서류 만들기</button></div></div>
 <div class="alert fade" style="animation-delay:.04s" id="t-alert"><span class="aic">!</span><span>${REAL?'송달·보정 남은 것':'송달 안 됨'} <b>${bad}건</b>, ${REAL?'배당 챙길 것':'30일 안 배당기일'} <b>${div30}건</b>, ${stall.s}에서 1년째 그대로인 <b>${stall.stay}명</b>이 있어요.</span><button class="lnk" onclick="document.getElementById('t-tasks').scrollIntoView({behavior:'smooth'})">챙길 일 보기 →</button></div>
 <div class="kpis" id="t-kpi">
  <div class="kp fade" style="animation-delay:.06s"><div class="kl">최근 12개월 회수 ${q2('회수율')}</div><div class="kv">${cnt(p12)}</div><div class="kf">${delta(p12,pp)}<span class="dl">그 전 12개월보다</span></div><div class="ksp">${spark(mv,'#3d6fb8')}</div></div>
  <div class="kp fade" style="animation-delay:.09s"><div class="kl">회수율</div><div class="kv">${cnt(rate,'pct')}</div><div class="kf"><span class="dl">회수 ÷ (잔액 + 회수)</span></div><div class="ksp">${spark(mv.map(v=>v/Math.max(1,balNow)),'#5b86c8')}</div></div>
  <div class="kp fade" style="animation-delay:.12s"><div class="kl">1시간에 회수 (생산성)</div><div class="kv">${cnt(phAll)}</div><div class="kf"><span class="dl">결정과 이어진 회수 ÷ 업무 ${hm(m12)}</span></div><div class="ksp">${spark(ph,'#8a99ad')}</div></div>
  <div class="kp fade" style="animation-delay:.15s"><div class="kl">추천대로 했을 때 1건 실제 이익 ${q2('실제 이익')}</div><div class="kv" style="color:var(--good)">${cnt(net(y))}</div><div class="kf"><span class="dl">결과 나온 결정 ${y.length+n.length}건 기준</span></div>
   <div class="ksp"><div class="cmpl"><span>추천대로 ${man(net(y))}</span><div class="cmp"><i style="width:100%"></i></div></div><div class="cmpl"><span>다르게 ${man(net(n))}</span><div class="cmp g"><i style="width:${Math.max(2,net(n)/Math.max(1,net(y))*100)}%"></i></div></div></div></div>
 </div>
 <div class="g2">
  <div class="card c4 fade" style="animation-delay:.18s" id="t-rec"><div class="ch"><div><h3>돈이 들어온 흐름</h3><p>달마다 입금 · 유형별</p></div><div class="segl">${[12,24].map(m=>`<button class="${PM===m?'on':''}" onclick="PM=${m};drawPay()">${m}개월</button>`).join('')}</div></div>
   <div class="lgd4">${PTYPES.map((t,i)=>(i===0?'<span class="grp">법조치로 받음</span>':i===3?'<span class="grp" style="margin-left:8px">스스로 갚음</span>':'')+`<span><i style="background:${PCOL[i]}"></i>${t}</span>`).join('')}</div><div id="payCh"></div></div>
  <div class="card c4 fade" style="animation-delay:.21s" id="t-todo"><div class="ch"><div><h3>오늘 할 일</h3><p>예상 이익이 큰 순서 ${q2('예상 이익')}</p></div><span class="pill">${q.length}명</span></div>
   <table class="t4"><thead><tr><th>채무자</th><th>다음 단계</th><th class="n">예상 이익</th></tr></thead><tbody>
   ${q.slice(0,5).map(d=>`<tr onclick="SEL='${d.key}';go('today')"><td><b>${d.name}</b><div class="dl">${STAGES[d.stage]} · ${man(d.bal)}</div></td><td>${d.best.via?'지급명령 <span class="dl">→ '+d.best.via+'</span>':d.best.k}</td><td class="n"><b>${man(d.best.ev)}</b></td></tr>`).join('')}</tbody></table>
   <button class="btn pri" style="width:100%;justify-content:center;margin-top:12px" onclick="go('today')">오늘 할 일 시작하기 →</button></div>
 </div>
 <div class="g2">
  <div class="card c4 fade" style="animation-delay:.24s" id="t-hero"><div class="ch"><div><h3>채권 흐름</h3><p>단계별 채무자 · 높이 = ${HMODE==='bal'?'잔액':'사람 수'} · 빗금 = 1년째 그대로 ${q2('멈춤')}</p></div>
    <div class="row" style="gap:6px"><div class="segl">${[['bal','잔액'],['n','사람']].map(([k,l])=>`<button class="${HMODE===k?'on':''}" onclick="HMODE='${k}';drawFlow(true)">${l}</button>`).join('')}</div><div class="segl">${[[true,'평면'],[false,'입체']].map(([k,l])=>`<button class="${FLAT===k?'on':''}" onclick="FLAT=${k};draw()">${l}</button>`).join('')}</div></div></div>
   <div id="heroMap" style="position:relative;height:${FLAT?290:330}px"></div>
   <div class="callout4" id="callout"></div></div>
  <div class="card c4 fade" style="animation-delay:.27s"><div class="ch"><div><h3>결정 성과</h3><p>결과가 나온 결정 · 6개월(경매 13개월)</p></div></div>
   <div class="ring"><svg width="92" height="92" viewBox="0 0 84 84"><circle cx="42" cy="42" r="${R}" fill="none" stroke="var(--soft)" stroke-width="8"/><circle cx="42" cy="42" r="${R}" fill="none" stroke="url(#lg0)" stroke-width="8" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C}" transform="rotate(-90 42 42)" class="ringv" data-off="${C*(1-fr)}"/><text x="42" y="44" text-anchor="middle" font-size="17" font-weight="700" fill="var(--text)">${Math.round(fr*100)}%</text><text x="42" y="58" text-anchor="middle" font-size="8.5" fill="var(--faint)">추천대로 함</text></svg>
    <div style="flex:1"><div class="dl">추천대로 · 1건 실제 이익</div><div style="font-size:20px;font-weight:700;color:var(--good)">${man(net(y))}</div><div class="dl" style="margin-top:6px">다르게 · 1건 실제 이익</div><div style="font-size:20px;font-weight:700">${man(net(n))}</div></div></div>
   <div class="dl" style="margin:14px 0 4px">조치마다 1건 실제 이익</div>
   ${st.map(x=>{const w=Math.abs(x.per)/smx*50;return `<div class="hb" data-tip="${x.k} ${x.n}건 · 입금된 비율 ${pct(x.s/x.n,0)}"><span>${x.k}</span><div class="tr"><span class="z" style="left:50%"></span><i style="${x.per>=0?`left:50%;width:${w}%;background:#3d6fb8`:`right:50%;width:${w}%;background:var(--bad)`}"></i></div><span class="v" style="color:${x.per<0?'var(--bad)':'var(--text)'}">${man(x.per)}</span></div>`}).join('')}</div>
 </div>
 <div class="card c4 fade" style="animation-delay:.3s" id="t-tasks"><div class="ch"><div><h3>챙길 일</h3><p>네 DB를 살펴 엔진이 모은 것 · 줄을 누르면 그 화면으로</p></div></div>
  <table class="t4 tk"><thead><tr><th style="width:26px"></th><th>무엇</th><th class="n">얼마나</th><th class="n">관련 잔액</th><th>왜</th><th>다음 단계</th></tr></thead><tbody>
  ${tasks.map(([c,a,b,m,why,nx,fn])=>`<tr onclick="${fn}"><td><span class="pd ${c}"></span></td><td><b>${a}</b></td><td class="n"><b>${b}</b></td><td class="n">${m||'<span class="dl">-</span>'}</td><td class="dl" style="white-space:normal">${why}</td><td><span class="nx">${nx} →</span></td></tr>`).join('')}</tbody></table></div>
 <div class="g2 g2b">
  <div class="card c4 fade" style="animation-delay:.33s"><div class="ch"><div><h3>시간을 쓴 곳</h3><p>최근 30일 · 업무 이력</p></div><span class="pill">${hm(A.w30)}</span></div>
   ${(()=>{const K=['서류 작성','사건 조회','판단 검토','송달 보정','전화','입금 확인'];const v=K.map(k=>A.k30.get(k)||0);const mx=Math.max(1,...v);return K.map((k,i)=>`<div class="hb2"><span>${k}</span><div class="tr2"><i class="grow" style="width:${v[i]/mx*100}%"></i></div><span class="v">${hm(v[i])}</span></div>`).join('')})()}</div>
  <div class="card c4 fade" style="animation-delay:.36s"><div class="ch"><div><h3>어떻게 들어왔나</h3><p>최근 12개월 입금 유형</p></div></div>
   ${(()=>{const v=PTYPES.map(t=>A.t12.get(t)||0);const tot=Math.max(1,v.reduce((a,b)=>a+b,0));return `<div class="split">${v.map((x,i)=>`<i style="flex:${x};background:${PCOL[i]}" data-tip="${PTYPES[i]} ${won(x)}"></i>`).join('')}</div>`+PTYPES.map((t,i)=>`<div class="acc"><span><i style="background:${PCOL[i]}"></i>${t}</span><b class="n">${man(v[i])}</b><span class="dl n">${pct(v[i]/tot,0)}</span></div>`).join('')})()}</div>
 </div></div>`;
}
const q2=q;
function drawPay(){
 const el=$('#payCh');if(!el)return;document.querySelectorAll('#t-rec .segl button').forEach(b=>b.classList.toggle('on',b.textContent===PM+'개월'));
 const A=agg(),ms=MONTHS(PM);
 const rows=ms.map(m=>(A.pm.get(m)||[0,0,0,0,0]).slice());
 const tot=rows.map(r=>r.reduce((a,b)=>a+b,0)),mx=Math.max(1,...tot);
 const W=720,H=Math.max(240,Math.min(420,Math.round((el.clientHeight||262)*W/Math.max(1,el.clientWidth)))),L=54,B=24,T=8,step=(W-L)/ms.length,bw=Math.min(30,step*.62);
 const nice=v=>{const p=Math.pow(10,Math.floor(Math.log10(v)));return Math.ceil(v/p)*p};const top=nice(mx);
 let s=`<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block">`;
 for(let i=0;i<=4;i++){const yy=T+(H-T-B)*(1-i/4);s+=`<line x1="${L}" x2="${W}" y1="${yy}" y2="${yy}" stroke="var(--line)"/><text x="${L-8}" y="${yy+4}" text-anchor="end" font-size="10.5" fill="var(--faint)">${man(top*i/4)}</text>`}
 rows.forEach((r,i)=>{let y0=H-B;const x=L+i*step+(step-bw)/2;const last=r.map((v,j)=>v>0?j:-1).filter(j=>j>=0).pop();
  r.forEach((v,j)=>{if(v<=0)return;const h=Math.max(1,(H-T-B)*v/top);const yTop=y0-h;s+=j===last?`<path class="pb" style="animation-delay:${i*.02}s" d="${rpath(x,yTop,bw,h-(j===r.findIndex(z=>z>0)?0:0),4)}" fill="${PCOL[j]}"/>`:`<rect class="pb" style="animation-delay:${i*.02}s" x="${x}" y="${yTop}" width="${bw}" height="${h}" fill="${PCOL[j]}"/>`;y0=yTop-1.5});
  if(PM===12||i%3===0||i===ms.length-1)s+=`<text x="${x+bw/2}" y="${H-7}" text-anchor="middle" font-size="10.5" fill="var(--faint)">${ms[i].slice(2).replace('-','.')}</text>`;
  s+=`<rect x="${L+i*step}" y="${T}" width="${step}" height="${H-T-B}" fill="transparent" data-i="${i}"/>`});
 el.innerHTML=s+'</svg>';
 el.querySelectorAll('rect[data-i]').forEach(rc=>{const i=+rc.dataset.i;rc.addEventListener('mousemove',e=>tipShow(e,`<b>${ms[i]}</b> · 합 ${won(tot[i])}<br>`+PTYPES.map((t,j)=>`<span style="color:${PCOL[j]}">■</span> ${t} ${won(rows[i][j])}`).join('<br>')));rc.addEventListener('mouseleave',tipHide)});
}
/* 평면 흐름: 단계 막대 + 1년째 그대로(빗금) + 넘어간 사람 */
function flowFlat(k){
 const {S,seg,toRe,toEnd}=HERO;const key=HMODE==='bal'?'bal':'n';const order=[0,1,2,3,4,6,5];const mx=Math.max(1,...S.map(x=>x[key]));
 const W=760,H=290,base=228,top=60,colW=W/order.length,bw=58;
 const C={ok:['#a9bedd','#3d5a85'],bad:['#a9bedd','#b8452e'],warn:['#a9bedd','#c9744f'],money:['#2f5fa7','#1e3a6e'],done:['#c5cdd9','#56647a'],rehab:['#dde3ec','#7f8da3']};
 let s=`<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet"><defs><pattern id="hat" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#f6e2db"/><line x1="0" y1="0" x2="0" y2="6" stroke="#c9744f" stroke-width="2"/></pattern></defs>`;
 s+=`<line x1="10" x2="${W-10}" y1="${base}" y2="${base}" stroke="var(--line2)"/>`;
 s+=`<line x1="${colW*6-2}" x2="${colW*6-2}" y1="${top-30}" y2="${base+40}" stroke="var(--line2)" stroke-dasharray="3 4"/>`;
 order.forEach((i,c)=>{const x=S[i];const cx=c*colW+colW/2;const h=(10+(base-top-10)*Math.sqrt(x[key]/mx))*k;const hs=h*x.rate;const col=C[x.st];const sel=HSTAGE===i;
  s+=`<g class="tile" data-i="${i}" style="cursor:pointer"><rect x="${cx-bw/2-8}" y="${top-34}" width="${bw+16}" height="${base-top+70}" rx="10" fill="${sel?'rgba(var(--gt),.10)':'transparent'}"/>`;
  s+=`<path d="${rpath(cx-bw/2,base-h,bw,h-hs,5)}" fill="${col[0]}"/>`;
  if(hs>0)s+=`<rect x="${cx-bw/2}" y="${base-hs}" width="${bw}" height="${hs}" fill="${x.i<4?'url(#hat)':col[0]}" opacity="${x.i<4?1:.85}"/>`;
  s+=`<text x="${cx}" y="${base-h-24}" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--text)">${x.s}</text><text x="${cx}" y="${base-h-9}" text-anchor="middle" font-size="11" fill="var(--sub)">${x.n}명 · ${man(x.bal)}</text>`;
  if(x.i<4)s+=`<text x="${cx}" y="${base+18}" text-anchor="middle" font-size="11" font-weight="${x.st==='bad'?700:400}" fill="${x.st==='bad'?'var(--bad)':x.st==='warn'?'var(--warn)':'var(--faint)'}">멈춤 ${pct(x.rate,0)}</text>`;
  else s+=`<text x="${cx}" y="${base+18}" text-anchor="middle" font-size="11" fill="var(--faint)">${x.i===4?'입금 단계':x.i===6?'끝남':'법적 멈춤'}</text>`;
  s+='</g>'});
 for(let c=0;c<5;c++){const n=c<4?seg[c]:toEnd;const x1=c*colW+colW/2+bw/2+4,x2=(c+1)*colW+colW/2-bw/2-4;s+=`<path d="M${x1},${base+34} L${x2-4},${base+34}" stroke="var(--faint)" stroke-width="1.2" marker-end="url(#ar)"/><text x="${(x1+x2)/2}" y="${base+50}" text-anchor="middle" font-size="10.5" fill="var(--sub)">${n}명</text>`}
 s=s.replace('</defs>','<marker id="ar" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8" fill="var(--faint)"/></marker></defs>');
 s+=`<text x="${6*colW+colW/2}" y="${base+50}" text-anchor="middle" font-size="10.5" fill="var(--sub)">들어옴 ${toRe}명</text>`;
 return s+'</svg>';
}
function drawFlow(anim){
 document.querySelectorAll('#t-hero .segl')[0]?.querySelectorAll('button').forEach((b,i)=>b.classList.toggle('on',(i===0)===(HMODE==='bal')));
 if(!FLAT){drawHero(anim);return}
 const box=$('#heroMap');if(!box)return;
 const one=k=>{box.innerHTML=flowFlat(k);box.querySelectorAll('.tile').forEach(g=>{const i=+g.dataset.i,x=HERO.S[i];
   g.addEventListener('mousemove',e=>tipShow(e,`<b>${x.s}</b> · ${x.n}명<br>잔액 ${won(x.bal)}<br>1년째 그대로 ${x.stay}명 · ${pct(x.rate,0)}`));g.addEventListener('mouseleave',tipHide);
   g.addEventListener('click',()=>{HSTAGE=HSTAGE===i?null:i;drawFlow(false);drawCallout()})})};
 if(!anim||!ANIM){one(1);return}
 const t0=performance.now();const f=n=>{const t=Math.min(1,(n-t0)/800);one(1-Math.pow(1-t,3));if(t<1)requestAnimationFrame(f)};requestAnimationFrame(f);
}
function afterHome(){
 drawPay();drawFlow(true);drawCallout();
 if(ANIM)document.querySelectorAll('.grow').forEach((g,i)=>{const w=g.style.width;g.style.width='0';g.style.transition=`width .8s cubic-bezier(.2,.7,.2,1) ${.3+i*.04}s`;requestAnimationFrame(()=>requestAnimationFrame(()=>g.style.width=w))});
 const r=$('.ringv');if(r){r.style.transition=ANIM?'stroke-dashoffset 1.1s cubic-bezier(.2,.7,.2,1) .3s':'';requestAnimationFrame(()=>requestAnimationFrame(()=>r.style.strokeDashoffset=r.dataset.off))}
}

/* 바로 볼 일 숫자 — 프로그램 안이면 송달·보정 관리 · 배당 관리에서, 시연이면 예시 목록에서 */
function extCounts(){
  if(REAL)return {bad:+(EXT.dlv||0),div30:+((EXT.dv||{}).today||0),div30amt:0};
  const a=AUC.filter(x=>x.div>=BASE&&x.div-BASE<30*DAY);return {bad:CASES.filter(c=>c.bad).length,div30:a.length,div30amt:a.reduce((s,x)=>s+x.exp,0)};
}
