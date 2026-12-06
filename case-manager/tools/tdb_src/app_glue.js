/* ======================= 종합관리 안에서 쓰기 (업무.db) · 밖에서 열면 예시 자료 ======================= */
const EMBED=/embed=1/.test(location.search);
const API=(()=>{try{return EMBED&&typeof parent.api==='function'?(n,a)=>parent.api(n,a||{}):null}catch(e){return null}})();
let INFO={},STORAGE=null;
async function srv(name,args){
  if(!API)throw new Error('종합관리 안에서만 저장돼요');
  try{return await API(name,args||{})}catch(e){toast('저장하지 못했어요: '+esc(e.message||e));throw e}
}
/* 종합관리 화면으로 가기 (업무 도구 · 챙길 일 「다음 단계」) */
const APP_SCREEN={'m-case':'pick','m-legal':'fm','m-div':'dv_ledger','m-rehab':'lg_rehab','m-auc':'auction','m-imp':'rc_data','m-dlv':'lg_dlv'};
MODS['m-set'].n='통합 DB 설정';
const BACK_TO_APP={home:'tdb_home',today:'tdb_today',an:'tdb_an',data:'tdb_link','m-set':'tdb_set'};
function bootMsg(t){const m=$('#main');if(m)m.innerHTML=`<div style="padding:60px;text-align:center;color:var(--sub)">${t}</div>`}
async function loadData(){
  DEB=[];EV=[];WORK=[];DEC=[];PAY=[];COST=[];CLOSE=[];SRV_TRASH=[];
  if(API){
    try{INFO=await API('tdb_info')}catch(e){INFO={}}
    if(!INFO.demo){
      bootMsg('업무.db 불러오는 중…');
      const j=await API('tdb_load');
      if((j.D||[]).length){fromServer(j);EXT=INFO.ext||EXT;try{STORAGE=await API('tdb_storage')}catch(e){}prepare();return 'real'}
      return 'empty';
    }
  }
  genDemo(+((/n=(\d+)/.exec(location.hash)||[])[1])||420);prepare();buildMods();return 'demo';
}
async function reload(){const v=VIEW;await loadData();QC=null;AGG=null;VIEW=v;draw()}
let MODE='demo';
async function boot(){
  const t0=performance.now();
  /* 화면 모양: 종합관리 안이면 종합관리 메뉴·테마를 씀 */
  if(EMBED){document.documentElement.classList.add('embed');
    const th=()=>{try{const p=parent.document.documentElement.dataset.theme||parent.document.body.dataset.theme;setTheme(p==='dark'?'dark':'light')}catch(e){setTheme('light')}};th();
    try{new MutationObserver(th).observe(parent.document.documentElement,{attributes:true,attributeFilter:['data-theme']})}catch(e){}}
  else{let t='light';try{t=localStorage.getItem('tdb4-theme')||'light'}catch(e){}if(/dark/.test(location.hash))t='dark';setTheme(t)}
  try{MODE=await loadData()}catch(e){MODE='error';bootMsg('업무.db를 열지 못했어요: '+esc(e.message||e));return}
  {const h=location.hash.slice(1).replace(/[,&]?(light|dark|down|n=\d+)/g,'').split('-');if(h[0]==='m'&&MODS['m-'+h[1]])VIEW='m-'+h[1];else if(VIEWS[h[0]])VIEW=h[0];if(h[1]&&h[0]==='an')ATAB=h[1]}
  if(MODE==='empty'&&VIEW!=='m-set')VIEW='empty';
  if(MODE==='real'){ME=INFO.me&&STAFF.includes(INFO.me)?INFO.me:'팀 전체';MODS['m-set'].v=realSet}
  draw(true);window.__t={first:Math.round(performance.now()-t0)};setTimeout(()=>window.__done=true,1500);
}
/* 메시지: 종합관리 메뉴에서 화면 고르기 · 다시 불러오기 */
window.addEventListener('message',e=>{const m=e.data||{};if(m.tdbGo){const v=m.tdbGo;if(v===VIEW&&!m.force)return;if(MODE==='empty'&&v!=='m-set'){VIEW='empty';draw();return}go(v)}if(m.tdbReload)reload()});
/* 화면 이동: 업무 도구는 종합관리 화면으로 */
const _go=go;
go=function(v){if(EMBED&&APP_SCREEN[v]){try{parent.go(APP_SCREEN[v])}catch(e){}return}if(EMBED&&BACK_TO_APP[v]){try{parent.tdbMark&&parent.tdbMark(BACK_TO_APP[v])}catch(e){}}return _go(v)};
/* 자료가 아직 없을 때 */
VIEWS.empty=()=>`<div class="an fade" style="max-width:760px;margin:40px auto"><div class="card"><div class="bd" style="padding:28px">
 <h2 style="font-size:22px;font-weight:800;margin-bottom:8px">통합 대시보드를 채울 자료가 아직 없어요</h2>
 <p class="sub" style="line-height:1.8">통합 대시보드는 <b>회수 분석에 넣은 원자료</b>(채무자 · 계좌 · 법조치 · 입금)로 채무자 상태와 성과를 채우고,<br>여기서 남기는 <b>결정 · 업무 시간</b>을 더해 엔진이 「오늘 할 일」을 골라요.</p>
 <div class="row" style="margin-top:18px"><button class="btn pri" onclick="try{parent.go('rc_data')}catch(e){}">회수 자료 넣으러 가기 →</button><button class="btn" onclick="DEB=[];genDemo(420);prepare();buildMods();MODE='demo';REAL=false;go('home')">예시 자료로 둘러보기</button></div>
 <p class="dl" style="margin-top:14px">자료는 채권 폴더의 tdb/업무.db 한 파일에 쌓여요. 하루 한 번 저절로 백업하고, 켤 때 점검해요.</p></div></div></div>`;

/* ---------- 설정 (실제): 기준값 고치기 · 저장 공간 · 휴지통 ---------- */
function realSet(){
  const S=SETTINGS,C=S.costs||{};
  const f=(k,l,u,n)=>`<tr><td><b>${l}</b><div class="dl">${n}</div></td><td class="n"><input class="setin" data-k="${k}" type="number" min="0" value="${S[k]}"> ${u}</td></tr>`;
  return mhead('통합 DB 설정','엔진이 계산에 쓰는 값이에요. 바꾸면 그날부터 새 엔진 버전으로 계산하고, 지난 결정은 그때 버전 그대로 남아요.',['엔진 기준 버전 v'+(META.engine_ver||1)])+`<div class="sec"><div class="grid2">
  <div class="card"><h3>엔진 기준값</h3><div class="tw" style="margin-top:12px;max-height:none"><table class="t"><tbody>
  ${f('wage','인건비','원 / 1분','업무 이력 시간 × 이 값')}${f('window','결과를 볼 기간','일','결정 뒤 이 기간 입금을 그 결정 덕분으로 셈')}${f('window_auction','경매 결과 기간','일','부동산 경매는 배당까지 오래 걸려서 따로')}
  ${f('keep_days','휴지통 보관','일','지난 것은 저절로 완전히 지움')}${f('warn_mb','용량 경고선','MB','본 파일이 이보다 커지면 알림')}</tbody></table></div></div>
  <div class="card"><h3>조치별 1건 법 비용 <small>인지대 · 송달료 · 처리 원가</small></h3><div class="tw" style="margin-top:12px;max-height:none"><table class="t"><tbody>
  ${ACTS.map(a=>`<tr><td><b>${a.k}</b></td><td class="n"><input class="setin" data-c="${a.k}" type="number" min="0" step="1000" value="${C[a.k]??a.c}"> 원</td></tr>`).join('')}</tbody></table></div>
  <div class="bd row"><button class="btn pri" onclick="saveSettings()">기준값 저장</button><span class="dl">저장하면 다시 계산해요</span></div></div></div>
  ${realStorage()}${trashCard()}</div>`;
}
async function saveSettings(){const u={costs:{}};document.querySelectorAll('.setin').forEach(i=>{if(i.dataset.k)u[i.dataset.k]=+i.value;if(i.dataset.c)u.costs[i.dataset.c]=+i.value});
  try{await srv('tdb_settings_save',{upd:u})}catch(e){return}await reload();toast('기준값을 저장했어요. 새 엔진 버전으로 다시 계산했어요.')}
const mb=b=>b==null?'-':(b/1048576).toFixed(b>1e8?0:1)+'MB';
function realStorage(){const s=STORAGE;if(!s)return '';const main=s.main,warn=(s.warn_mb||300)*1048576,arch=s.archives.reduce((a,x)=>a+x[1],0);
  const lb=s.last_backup||{},lc=s.last_check||{},lf=s.last_check_full||{};
  const chk=[[lb.at?'good':'warn','백업',lb.at?`${lb.at} · ${lb.sec}초 · 7일치 + 4주치 + 12달치 보관 (${s.backups}개 · ${mb(s.backup_size)})`:'아직 없음 — 지금 백업을 눌러 주세요'],
    [lc.ok===false?'bad':'good','켤 때 빠른 점검',lc.at?`${lc.ok?'이상 없음':lc.msg} (${lc.sec}초)`:'-'],[lf.ok===false?'bad':'good','전체 점검 (주 1회)',lf.at?`${lf.at} · ${lf.ok?'이상 없음':lf.msg} (${lf.sec}초)`:'아직 없음'],
    ['good','쓰기 방식','WAL — 쓰는 도중 꺼져도 마지막 저장까지 지켜짐'],[s.free!=null&&s.free<5e9?'warn':'good','디스크 남은 공간',s.free!=null?(s.free/1e9).toFixed(0)+'GB':'-']];
  return `<div class="card"><h3>저장 공간 · 안정성 <small>${esc(s.path)}</small></h3><div class="bd"><div class="grid2" style="gap:18px"><div>
   <div style="display:flex;gap:22px;flex-wrap:wrap"><div><div class="dl">본 파일</div><div class="big">${mb(main)}</div></div><div><div class="dl">보관 파일 ${s.archives.length}개</div><div class="big">${mb(arch)}</div></div><div><div class="dl">백업 ${s.backups}개</div><div class="big">${mb(s.backup_size)}</div></div></div>
   <div style="margin-top:16px"><div style="display:flex;justify-content:space-between" class="dl"><span>본 파일 ${mb(main)}</span><span>경고선 ${s.warn_mb}MB</span></div>
    <div style="position:relative;height:12px;border-radius:7px;background:rgba(var(--wt),.06);margin-top:6px;overflow:hidden"><i style="position:absolute;left:0;top:0;bottom:0;width:${Math.max(1,Math.min(100,main/warn*100))}%;background:linear-gradient(90deg,#3d6fb8,#6f9be0);border-radius:7px"></i></div>
    <div class="dl" style="margin-top:6px">줄 수: 채무자 ${s.rows.debtor.toLocaleString()} · 바뀐 기록 ${s.rows.state_event.toLocaleString()} · 결정 ${s.rows.decision.toLocaleString()} · 업무 ${s.rows.work.toLocaleString()} · 입금 ${s.rows.payment.toLocaleString()}</div>
    <div class="dl" style="margin-top:4px">4만 명 · 10년 부하 시험에서 본 파일 약 100MB (tools/tdb_bench.py)</div></div>
  </div><div>${chk.map(([st,a,b])=>`<div class="fix"><span><span class="dot" style="background:var(--${st});margin-right:8px"></span><b>${a}</b> <span class="dl">— ${b}</span></span><span></span></div>`).join('')}
   <div class="row" style="margin-top:10px"><button class="btn sm pri" onclick="doBackup()">지금 백업</button><button class="btn sm" onclick="doCheck()">전체 점검</button></div></div></div></div></div>`}
async function doBackup(){try{const r=await srv('tdb_backup');STORAGE=await API('tdb_storage');draw();toast(`백업했어요 · ${r.file} (${r.sec}초)`)}catch(e){}}
async function doCheck(){try{const r=await srv('tdb_check',{full:true});STORAGE=await API('tdb_storage');draw();toast(r.ok?`이상 없어요 (${r.sec}초)`:'문제가 있어요: '+esc(r.msg))}catch(e){}}
