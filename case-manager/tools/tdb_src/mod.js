/* ======================= 지금 프로그램 화면 (왼쪽 아이콘 줄) ======================= */
const COURTS=['서울중앙지법','수원지법','인천지법','대전지법','부산지법','대구지법','광주지법','의정부지법'];
const R2=(s=>()=>(s=(Math.imul(s,1103515245)+12345)>>>0)/4294967296)(99);
const pk2=a=>a[Math.floor(R2()*a.length)];
let CASES=[],DOCS=[],AUC=[],REH=[];
/* 시연 판에서만: 예시 결정으로 사건·서류·경매·회생 목록을 꾸밈 (실제 프로그램에서는 각 화면이 따로 있음) */
function buildMods(){
CASES=[];
for(const dc of DEC.slice().reverse()){
  const t={'지급명령':'차전','급여 압류추심':'타채','예금 압류추심':'타채','부동산 경매':'타경'}[dc.pick];if(!t)continue;
  const y=new Date(dc.t).getFullYear(),age=(BASE-dc.t)/DAY;
  const st=t==='차전'?(age>45?'확정':age>14?'송달됨':age>3?'송달 중':'접수'):t==='타채'?(age>20?'인용 · 송달됨':age>7?'인용':'접수'):(age>300?'배당 끝':age>200?'배당기일 지정':age>90?'매각기일 지정':'개시결정');
  const bad=t==='차전'&&age>14&&R2()<.22;
  CASES.push({no:`${y}${t}${10000+Math.floor(R2()*89999)}`,court:pk2(COURTS),kind:dc.pick,key:dc.key,t:dc.t,st:bad?'송달 안 됨 (폐문부재)':st,bad,chg:age<20||R2()<.06,look:BASE-Math.floor(R2()*3)*DAY,dec:dc.id});
}
CASES.sort((a,b)=>b.t-a.t);
DOCS=WORK.filter(w=>w.kind==='서류 작성').slice(0,400).map(w=>{const dc=DECBY.get(w.dec);const k=dc?dc.pick:'지급명령';return {t:w.t,key:w.key,staff:w.staff,doc:{'지급명령':'지급명령 신청서','급여 압류추심':'채권압류 및 추심명령 신청서 (급여)','예금 압류추심':'채권압류 및 추심명령 신청서 (예금)','부동산 경매':'부동산 강제경매 신청서','재산조회':'재산조회 신청서','분납 약정':'분할 상환 약정서'}[k]||'주소보정서',min:w.min,st:BASE-w.t<40*DAY?'접수 기다림':'접수됨'}});
AUC=CASES.filter(c=>c.kind==='부동산 경매').map(c=>{const ap=Math.round((2+R2()*8)*1e7/1e5)*1e5;const age=(BASE-c.t)/DAY;return Object.assign({},c,{ap,min:Math.round(ap*(age>150?.64:age>90?.8:1)/1e5)*1e5,sale:c.t+(120+Math.floor(R2()*60))*DAY,div:c.t+(220+Math.floor(R2()*40))*DAY,exp:Math.round(ap*(.25+R2()*.3)/1e5)*1e5})});
REH=DEB.filter(d=>d.stage===5).map(d=>({key:d.key,kind:R2()<.6?'개인회생':'파산',no:`${2024+Math.floor(R2()*3)}${R2()<.6?'개회':'하단'}${10000+Math.floor(R2()*89999)}`,court:pk2(COURTS),st:pk2(['개시결정','변제계획 인가','이의 기간','면책 심리']),next:BASE+Math.floor(R2()*80)*DAY}));
}

function nextOf(c){if(c.bad)return '주소보정서 내기';if(c.kind==='지급명령')return c.st==='확정'?'압류 신청 가능':'확정 기다림';if(/타채/.test(c.no))return /송달됨/.test(c.st)?'제3채무자 진술서 확인':'송달 기다림';return /배당기일/.test(c.st)?'채권계산서 내기':'매각기일 확인';}
function mhead(t,p,ins){return `<div class="top"><div><h1>${t}</h1><p>${p}</p></div><div class="r row" style="gap:6px"><span class="dl">여기서 한 일이 쌓이는 곳</span>${ins.map(x=>`<span class="tag ink">${x}</span>`).join('')}</div></div>`}
function mtiles(a){return `<div class="tiles">${a.map(([l,v,s,c])=>`<div class="tile"><div class="l">${l}</div><div class="v" ${c?`style="color:${c}"`:''}>${v}</div><div class="s">${s}</div></div>`).join('')}</div>`}
function dn(k){const d=DK[k];return `${d.name} <span class="faint">${k}</span>`}
const MF={q:'',f:'전체'};
function mfilter(opts){return `<div class="filters" style="border-bottom:1px solid var(--line)">${opts.map(o=>`<button class="chip ${MF.f===o?'on':''}" onclick="MF.f='${o}';draw()">${o}</button>`).join('')}<input placeholder="이름·사건번호 찾기" value="${esc(MF.q)}" oninput="MF.q=this.value;draw(1)"></div>`}
const mq=s=>!MF.q||s.includes(MF.q);

const MODS={
 'm-case':{n:'사건 조회',s:'사건 조회',i:'search',v(){
   const r=CASES.filter(c=>(MF.f==='전체'||(MF.f==='바뀐 것만'&&c.chg)||(MF.f==='송달 안 됨'&&c.bad)||(MF.f==='확정·인용'&&/확정|인용/.test(c.st)))&&mq(c.no+DK[c.key].name));
   return mhead('사건 조회','대법원 나의사건검색으로 사건 진행을 확인해요. 바뀐 내용은 채권 상태 DB에 저절로 남아요.',['채권 상태','업무 이력'])+`<div class="sec">
   ${mtiles([['조회할 사건',CASES.length.toLocaleString()+'건','지급명령 · 압류 · 경매'],['최근 조회에서 바뀜',CASES.filter(c=>c.chg).length+'건','단계·송달 결과'],['송달 안 됨',CASES.filter(c=>c.bad).length+'건','주소보정 필요',CASES.some(c=>c.bad)?'var(--bad)':''],['마지막 조회','오늘 08:40','다음 자동 조회 내일 08:30']])}
   <div class="card">${mfilter(['전체','바뀐 것만','송달 안 됨','확정·인용'])}
   <div class="tw"><table class="t"><thead><tr><th>사건번호</th><th>법원</th><th>종류</th><th>채무자</th><th>지금 상태</th><th>다음 할 일</th><th>마지막 조회</th><th></th></tr></thead><tbody>
   ${r.slice(0,200).map(c=>`<tr class="click" onclick="openD('${c.key}')"><td><b>${c.no}</b></td><td>${c.court}</td><td>${c.kind}</td><td>${dn(c.key)}</td><td>${c.bad?`<span style="color:var(--bad)">● ${c.st}</span>`:c.st}${c.chg?' <span class="tag ink">바뀜</span>':''}</td><td class="sub">${nextOf(c)}</td><td class="dt">${iso(c.look)}</td><td>${c.bad?'<button class="btn sm pri" onclick="event.stopPropagation()">주소보정서 만들기</button>':''}</td></tr>`).join('')}
   </tbody></table></div><div class="more">전체 ${r.length.toLocaleString()}건${r.length>200?' · 200건까지 보임':''}</div></div></div>`}},
 'm-legal':{n:'법조치 서류 · 송달',s:'서류',i:'doc',v(){
   const T=['지급명령 신청서','채권압류 및 추심명령 신청서','부동산 강제경매 신청서','재산조회 신청서','재산명시 신청서','주소보정서','송달장소 변경','분할 상환 약정서'];
   const r=DOCS.filter(d=>(MF.f==='전체'||d.st===MF.f)&&mq(d.doc+DK[d.key].name));
   return mhead('법조치 서류 · 송달','양식을 골라 채무자 정보를 채워 서류를 만들어요. 만든 시간과 고른 조치가 함께 남아요.',['업무 이력','의사결정','성과 (비용)'])+`<div class="sec">
   <div class="card"><h3>서류 만들기 <small>채무자 원장 값이 저절로 채워져요</small></h3><div class="bd" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px">${T.map(t=>`<button class="op" style="text-align:left"><div class="t1"><span>${t}</span><span class="faint">→</span></div><div class="t2">인지대·송달료 기준표 값 사용</div></button>`).join('')}</div></div>
   <div class="card">${mfilter(['전체','접수 기다림','접수됨'])}<div class="tw"><table class="t"><thead><tr><th>만든 날</th><th>서류</th><th>채무자</th><th>담당</th><th class="n">걸린 시간</th><th>상태</th></tr></thead><tbody>
   ${r.slice(0,200).map(d=>`<tr class="click" onclick="openD('${d.key}')"><td class="dt">${iso(d.t)}</td><td><b>${d.doc}</b></td><td>${dn(d.key)}</td><td>${d.staff}</td><td class="n">${d.min}분</td><td>${d.st==='접수됨'?'<span style="color:var(--good)">● 접수됨</span>':'<span style="color:var(--warn)">● 접수 기다림</span>'}</td></tr>`).join('')}</tbody></table></div><div class="more">전체 ${r.length}건</div></div></div>`}},
 'm-div':{n:'배당기일',s:'배당기일',i:'cal',v(){
   const up=AUC.filter(a=>a.div>BASE-30*DAY).sort((a,b)=>a.div-b.div);
   return mhead('배당기일','배당기일과 받을 돈을 챙겨요. 배당받은 돈은 성과 DB에 입금(배당)으로 들어가요.',['성과 (입금)','채권 상태'])+`<div class="sec">
   ${mtiles([['30일 안 배당기일',up.filter(a=>a.div>=BASE&&a.div-BASE<30*DAY).length+'건','계산서 확인 필요','var(--warn)'],['예상 배당 합',man(up.reduce((s,a)=>s+a.exp,0)),'앞으로 잡힌 기일'],['배당 끝',AUC.filter(a=>a.div<BASE).length+'건','입금과 이어짐'],['배당요구 마감 놓침','0건','지난 12개월','var(--good)']])}
   <div class="card"><h3>다가오는 배당기일</h3><div class="tw" style="margin-top:12px"><table class="t"><thead><tr><th>배당기일</th><th>남은 날</th><th>사건번호</th><th>법원</th><th>채무자</th><th class="n">감정가</th><th class="n">예상 배당</th><th>준비</th></tr></thead><tbody>
   ${up.map(a=>{const left=Math.round((a.div-BASE)/DAY);return `<tr class="click" onclick="openD('${a.key}')"><td class="dt"><b>${iso(a.div)}</b></td><td>${left<0?'<span class="faint">지남</span>':left<30?`<span style="color:var(--warn)">● ${left}일</span>`:left+'일'}</td><td>${a.no}</td><td>${a.court}</td><td>${dn(a.key)}</td><td class="n">${man(a.ap)}</td><td class="n">${man(a.exp)}</td><td>${left<0?'<span style="color:var(--good)">● 받음</span>':left<30?'계산서 확인':'채권계산서 제출함'}</td></tr>`}).join('')}</tbody></table></div></div></div>`}},
 'm-rehab':{n:'회생·파산',s:'회생·파산',i:'shield',v(){
   return mhead('회생·파산','받은 문서를 등록하면 그 채무자의 법조치를 멈추고, 폐지되면 다시 「오늘 할 일」에 올려요.',['채권 상태','오늘 할 일'])+`<div class="sec">
   ${mtiles([['진행 중',REH.length+'명','법조치 멈춤'],['개인회생',REH.filter(r=>r.kind==='개인회생').length+'명','변제계획 확인'],['파산',REH.filter(r=>r.kind==='파산').length+'명','면책 여부 확인'],['30일 안 할 일',REH.filter(r=>r.next-BASE<30*DAY).length+'건','이의 · 채권신고','var(--warn)']])}
   <div class="card"><h3>사건</h3><div class="tw" style="margin-top:12px"><table class="t"><thead><tr><th>채무자</th><th>종류</th><th>사건번호</th><th>법원</th><th>지금 상태</th><th>다음 할 일</th></tr></thead><tbody>
   ${REH.slice(0,200).map(r=>`<tr class="click" onclick="openD('${r.key}')"><td>${dn(r.key)}</td><td>${r.kind}</td><td>${r.no}</td><td>${r.court}</td><td>${r.st}</td><td class="dt">${iso(r.next)} ${r.next-BASE<30*DAY?'<span class="tag ink">곧</span>':''}</td></tr>`).join('')}</tbody></table></div><div class="more">전체 ${REH.length.toLocaleString()}건${REH.length>200?' · 200건까지 보임 (찾기로 좁히기)':''}</div></div></div>`}},
 'm-auc':{n:'경매',s:'경매',i:'bld',v(){
   return mhead('경매','부동산 경매 진행과 매각·배당 일정을 봐요.',['채권 상태','성과'])+`<div class="sec">
   ${mtiles([['진행 중',AUC.filter(a=>a.div>BASE).length+'건','개시 ~ 배당'],['감정가 합',man(AUC.reduce((s,a)=>s+a.ap,0)),'진행 중 사건'],['유찰로 최저가 내려감',AUC.filter(a=>a.min<a.ap).length+'건','감정가의 64~80%'],['1건 법 비용',man(1450000),'기준표 (예납금 포함)']])}
   <div class="card"><div class="tw"><table class="t"><thead><tr><th>사건번호</th><th>법원</th><th>채무자</th><th>상태</th><th class="n">감정가</th><th class="n">최저가</th><th>매각기일</th><th>배당기일</th></tr></thead><tbody>
   ${AUC.slice(0,200).map(a=>`<tr class="click" onclick="openD('${a.key}')"><td><b>${a.no}</b></td><td>${a.court}</td><td>${dn(a.key)}</td><td>${a.st}</td><td class="n">${man(a.ap)}</td><td class="n">${man(a.min)} <span class="faint">${pct(a.min/a.ap,0)}</span></td><td class="dt">${iso(a.sale)}</td><td class="dt">${iso(a.div)}</td></tr>`).join('')}</tbody></table></div><div class="more">전체 ${AUC.length.toLocaleString()}건${AUC.length>200?' · 200건까지 보임':''}</div></div></div>`}},
 'm-imp':{n:'원자료 넣기',s:'원자료',i:'pulse',v(){
   const S=[['01_채무자','2026-11-25',40000,'ok'],['02_법조치','2026-11-25',61230,'ok'],['03_입금','2026-11-25',152880,'ok'],['04_해제','2026-11-25',3120,'ok'],['05_재산','2026-10-31',28400,'old'],['06_주소','2026-11-25',40000,'ok'],['07_연락','',0,'none'],['08_채무조정','2026-11-25',2210,'ok']];
   return mhead('원자료 넣기','전산에서 뽑은 원자료를 그대로 넣어요. 칸 이름과 값이 달라도 프로그램이 맞춰 주고, 한 번 맞춘 건 기억해요.',['채권 상태','성과 (입금)'])+`<div class="sec">
   <div class="card"><div class="bd" style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">${[['1','파일 고르기','.xlsx · .xls · .csv 끌어다 놓기'],['2','칸 맞추기','차주번호 → 채무자키 처럼 먼저 이어 둠'],['3','값 맞추기','가상계좌 → 본인변제 · 「못 찾음」만 고름'],['4','점검하고 넣기','빠진 칸 · 못 읽은 날짜를 먼저 보여 줌']].map(([n,t,s],i)=>`<div class="op ${i===0?'on':''}"><div class="t1"><span><span class="tag ink" style="margin-right:6px">${n}</span>${t}</span></div><div class="t2">${s}</div></div>`).join('')}</div>
    <div class="bd" style="padding-top:0"><div style="border:1.5px dashed var(--line2);border-radius:14px;padding:30px;text-align:center;color:var(--sub)"><b style="color:var(--text)">원자료 파일을 여기로 끌어다 놓으세요</b><br><span class="dl">또는 <u>파일 고르기</u> · 지난번 맞춘 칸·값을 기억하고 있어요 (2024-A 매입)</span></div></div></div>
   <div class="card"><h3>담아 둔 자료 <small>8가지 중 ${S.filter(s=>s[3]==='ok').length}가지 최신 · 다 모이면 한꺼번에 넣어요</small></h3><div class="tw" style="margin-top:12px;max-height:none"><table class="t"><thead><tr><th>자료</th><th>담은 날</th><th class="n">줄 수</th><th>상태</th></tr></thead><tbody>
   ${S.map(([n,d,c,s])=>`<tr><td><b>${n}</b></td><td>${d||'-'}</td><td class="n">${c?c.toLocaleString():'-'}</td><td>${s==='ok'?'<span style="color:var(--good)">● 최신</span>':s==='old'?'<span style="color:var(--warn)">● 지난달 자료 — 다시 담기</span>':'<span class="faint">● 안 넣음 (선택)</span>'}</td></tr>`).join('')}</tbody></table></div>
   <div class="bd row"><button class="btn pri">점검표 보기</button><span class="dl">넣으면 채권 상태 DB의 잔액·단계가 바뀐 만큼 「바뀐 기록」으로 남아요</span></div></div></div>`}},
 'm-set':{n:'기준표 · 설정',i:'gear',v(){
   return mhead('기준표 · 설정','엔진이 계산에 쓰는 값이에요. 바꾸면 그날부터 새 엔진 버전으로 계산하고, 지난 결정은 그때 버전 그대로 남아요.',['엔진 기준 버전'])+`<div class="sec"><div class="grid2">
   <div class="card"><h3>엔진 기준값 <small>v1 · 2026-11-01부터</small></h3><div class="tw" style="margin-top:12px;max-height:none"><table class="t"><tbody>
   ${[['인건비','1분 '+WAGE+'원','업무 이력 시간 × 이 값'],['결과를 볼 기간','6개월 (경매 13개월)','결정 뒤 이 기간 입금을 그 결정 덕분으로 셈'],['비슷한 사례가 적을 때','30건 미만은 기준값 쪽으로','확률이 들쭉날쭉하지 않게'],['확정될 확률 (지급명령)','85%','지난 결과로 다시 배움'],['자리 비움','5분','이보다 오래 손 놓으면 시간 재기 멈춤']].map(([a,b,c])=>`<tr><td><b>${a}</b><div class="dl">${c}</div></td><td class="n"><span class="pill">${b}</span></td></tr>`).join('')}</tbody></table></div></div>
   <div class="card"><h3>조치별 1건 법 비용 <small>인지대 · 송달료 · 처리 원가</small></h3><div class="tw" style="margin-top:12px;max-height:none"><table class="t"><tbody>
   ${ACTS.map(a=>`<tr><td><b>${a.k}</b></td><td class="n">${won(a.c)}</td></tr>`).join('')}</tbody></table></div></div></div>
   ${storageCard()}</div>`}}};

/* ======================= 저장 공간 · 안정성 ======================= */
const STORE={main:80,arch:[['2021',2],['2022',17],['2023',17],['2024',15]],bk:7,disk:212};
function storageCard(){
  const yrs=[['1년',34,'추정'],['2년',67,'추정'],['3년',78,'추정'],['5년',80,'시험'],['10년',103,'시험']];
  const tot=STORE.main+STORE.arch.reduce((s,a)=>s+a[1],0);
  const chk=[['good','백업','오늘 08:58 · 0.4초 · 7일치 + 4주치 + 12달치 보관'],['good','켤 때 빠른 점검','이상 없음 (0.3초)'],['good','전체 점검','일요일 03:00 · 이상 없음 (1.7초)'],['good','쓰기 방식','WAL — 쓰는 도중 꺼져도 마지막 저장까지 지켜짐'],['warn','보관 나누기','2027-01-01에 2024년 자료를 보관 파일로 (예상 15MB)'],['good','디스크 남은 공간',STORE.disk+'GB']];
  return `<div class="card" id="t-store"><h3>저장 공간 · 안정성 <small>업무.db · 4만 명 부하 시험 값을 넣은 예시</small></h3><div class="bd">
  <div class="grid2" style="gap:18px"><div>
   <div style="display:flex;gap:22px;flex-wrap:wrap"><div><div class="dl">본 파일 (최근 24개월)</div><div class="big">${STORE.main}<small>MB</small></div></div><div><div class="dl">보관 파일 ${STORE.arch.length}개</div><div class="big">${STORE.arch.reduce((s,a)=>s+a[1],0)}<small>MB</small></div></div><div><div class="dl">모두</div><div class="big">${tot}<small>MB</small></div></div></div>
   <div style="margin-top:14px;font-size:12.5px;color:var(--sub)">본 파일은 시간이 지나도 <b style="color:var(--text)">80~100MB 안에서 거의 멈춰요</b> — 2년 지난 자료는 해마다 보관 파일로 옮기고, 업무 시간은 날마다 합계만 남기기 때문이에요.</div>
   <div style="margin-top:16px"><div style="display:flex;justify-content:space-between" class="dl"><span>본 파일 ${STORE.main}MB</span><span>경고선 300MB</span></div>
    <div style="position:relative;height:12px;border-radius:7px;background:rgba(var(--wt),.06);margin-top:6px;overflow:hidden"><i style="position:absolute;left:0;top:0;bottom:0;width:${STORE.main/300*100}%;background:linear-gradient(90deg,#3d6fb8,#6f9be0);border-radius:7px"></i></div>
    <div class="dl" style="margin-top:6px">경고선의 ${pct(STORE.main/300,0)} — 넘으면 보관 나누기를 앞당겨요</div></div>
   <div style="display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-top:14px">${yrs.map(([l,v])=>`<div style="border:1px solid var(--line);border-radius:10px;padding:8px 10px"><div class="dl">${l} 뒤 · ${yrs.find(y=>y[0]===l)[2]}</div><div style="font-weight:700;font-size:15px">${v}MB</div></div>`).join('')}</div>
   <div class="dl" style="margin-top:6px">4만 명 · 담당 10명 부하 시험(5년·10년)으로 잰 값. 보관 파일은 해마다 약 17MB씩 따로 쌓여요.</div>
  </div><div>
   ${chk.map(([s,a,b])=>`<div class="fix"><span><span class="dot" style="background:var(--${s});margin-right:8px;box-shadow:0 0 6px var(--${s})"></span><b>${a}</b> <span class="dl">— ${b}</span></span><span></span></div>`).join('')}
   <div class="row" style="margin-top:10px"><button class="btn sm pri">지금 백업</button><button class="btn sm">점검하기</button><button class="btn sm">보관 나누기 미리 보기</button></div>
  </div></div></div></div>`;
}
