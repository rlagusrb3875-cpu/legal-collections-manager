/* 분석 › 4개 DB 표 화면 (1안에서 옮겨 옴) */
/* ---------------- 채권 상태 ---------------- */
function vState(){
  const deb=DEB.filter(d=>inBook(d.key)&&okStaff(d.key));
  const act=deb.filter(d=>d.stage<6);
  const y=back(365);
  const M=STAGES.map(()=>STAGES.map(()=>0));for(const d of deb)M[stageAt(d,y)][d.stage]++;
  const soon=act.filter(d=>d.stage<5&&d.sihyo-BASE<365*DAY).length;
  const tabs=`<div class="tabs"><button class="chip ${F.sub==='list'?'on':''}" onclick="F.sub='list';draw()">채무자 지금 상태</button><button class="chip ${F.sub==='ev'?'on':''}" onclick="F.sub='ev';draw()">바뀐 기록</button><button class="chip ${F.sub==='mx'?'on':''}" onclick="F.sub='mx';draw()">1년 동안 단계 이동</button></div>`;
  let body='';
  if(F.sub==='list'){
    let rows=deb.filter(d=>(F.stage==='전체'||STAGES[d.stage]===F.stage)&&(!F.q||(d.name+d.key).includes(F.q)));
    rows.sort((a,b)=>b.bal-a.bal);
    body=`<div class="filters">${['전체',...STAGES].map(s=>`<button class="chip ${F.stage===s?'on':''}" onclick="F.stage='${s}';draw()">${s==='전체'?'단계 전체':s}</button>`).join('')}<input placeholder="이름·채무자키 찾기" value="${esc(F.q)}" oninput="F.q=this.value;draw(1)"></div>
    <div class="tw"><table class="t"><thead><tr><th>채무자</th><th>채권</th><th>담당</th><th>단계</th><th class="n">원금</th><th class="n">잔액</th><th>시효 끝</th><th>재산 단서</th><th>최근 변화</th><th>엔진 다음 조치</th></tr></thead><tbody>
    ${rows.slice(0,F.lim).map(d=>{const e=LASTEV.get(d.key);return `<tr class="click" onclick="openD('${d.key}')"><td><b>${d.name}</b> <span class="faint">${d.key}</span><div class="faint" style="font-size:12px">${d.age} · ${d.sex}</div></td><td>${d.book}</td><td>${d.staff}</td><td>${STAGES[d.stage]}</td><td class="n">${man(d.orig)}</td><td class="n"><b>${man(d.bal)}</b></td><td class="dt">${d.stage<5?iso(d.sihyo):'-'}${d.stage<5&&d.sihyo-BASE<365*DAY?' <span class="tag ink">1년 안</span>':''}</td><td>${[d.job?'직장':'',d.dep?'예금':'',d.home?'부동산':''].filter(Boolean).join(' · ')||'<span class="faint">없음</span>'}</td><td class="w">${e?`${iso(e.t)} ${e.item} <span class="src">${e.src}</span>`:'<span class="faint">-</span>'}</td><td>${d.best?`${d.best.k} <span class="faint">${man(d.best.ev)}</span>`:'<span class="faint">-</span>'}</td></tr>`}).join('')}
    </tbody></table></div>${more(rows.length)}`;
  } else if(F.sub==='ev'){
    const rows=EV.filter(e=>inBook(e.key)&&okStaff(e.key)&&(!F.q||(DK[e.key].name+e.key).includes(F.q)));
    body=`<div class="filters"><span class="faint" style="font-size:12.5px">지우지 않고 쌓습니다 — 무엇이 언제 어디서 바뀌었는지</span><input placeholder="이름·채무자키 찾기" value="${esc(F.q)}" oninput="F.q=this.value;draw(1)"></div>
    <div class="tw"><table class="t"><thead><tr><th>날짜</th><th>채무자</th><th>바뀐 것</th><th>전</th><th>후</th><th>어디서 왔나</th></tr></thead><tbody>
    ${rows.slice(0,F.lim).map(e=>`<tr class="click" onclick="openD('${e.key}')"><td class="dt">${iso(e.t)}</td><td>${DK[e.key].name} <span class="faint">${e.key}</span></td><td>${e.item}</td><td>${typeof e.from==='number'?man(e.from):e.from}</td><td><b>${typeof e.to==='number'?man(e.to):e.to}</b></td><td><span class="src">${e.src}</span></td></tr>`).join('')}
    </tbody></table></div>${more(rows.length)}`;
  } else {
    body=`<div class="bd"><div style="overflow:auto"><table class="t mx"><thead><tr><th style="text-align:left!important">1년 전 ↓ / 지금 →</th>${STAGES.map(s=>`<th>${s}</th>`).join('')}<th>합</th></tr></thead><tbody>
    ${STAGES.map((s,i)=>`<tr><th style="text-align:left!important;position:static">${s}</th>${M[i].map((v,j)=>`<td class="${v?'':'z'} ${i===j&&v?'dg':''}">${v||'·'}</td>`).join('')}<td><b>${M[i].reduce((a,b)=>a+b,0)}</b></td></tr>`).join('')}
    </tbody></table></div><div class="note" style="margin-top:12px">대각선(굵게)은 1년 동안 그대로인 채무자. 오른쪽으로 갈수록 진행된 것 — 「그대로」가 많은 단계가 일이 멈춘 곳입니다. 같은 표를 월마다 남겨 두면 「변화」를 추세로 볼 수 있습니다.</div></div>`;
  }
  return head('채권 상태 DB','지금 상태와, 무엇이 언제 바뀌었는지. 원자료·사건 조회·직접 고친 것이 출처와 함께 쌓입니다.')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">관리 중 채무자</div><div class="v">${act.filter(d=>d.stage<5).length.toLocaleString()}</div><div class="s">회생·파산 ${act.filter(d=>d.stage===5).length} · 종료 ${deb.filter(d=>d.stage===6).length}</div></div>
  <div class="tile"><div class="l">잔액 합</div><div class="v">${man(act.reduce((s,d)=>s+d.bal,0))}</div><div class="s">원금 ${man(act.reduce((s,d)=>s+d.orig,0))}</div></div>
  <div class="tile"><div class="l">시효 1년 안</div><div class="v">${soon}</div><div class="s">판결 확정되면 10년 늘어남</div></div>
  <div class="tile"><div class="l">최근 30일 바뀜</div><div class="v">${EV.filter(e=>inBook(e.key)&&okStaff(e.key)&&inLast(e.t,30)).length}</div><div class="s">단계 · 잔액 · 시효</div></div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${tabs}<span style="margin-left:auto"></span>${staffChips()}</div>${body}</div></div>`;
}
function more(n){return n>F.lim?`<div class="more">${F.lim.toLocaleString()}줄까지 보임 · 전체 ${n.toLocaleString()}줄 <button class="btn sm" onclick="F.lim+=500;draw(1)">500줄 더</button></div>`:`<div class="more">전체 ${n.toLocaleString()}줄</div>`}

/* ---------------- 업무 이력 ---------------- */
function vWork(){
  const all=WORK.filter(w=>inBook(w.key)&&okStaff(w.key));
  const kinds=[...new Set(WORK.map(w=>w.kind))];
  const m30=all.filter(w=>inLast(w.t,30));
  const sum=kinds.map(k=>{const r=all.filter(w=>w.kind===k&&inLast(w.t,365));const m=r.reduce((s,w)=>s+w.min,0);return {k,n:r.length,m,avg:r.length?m/r.length:0,auto:r.filter(w=>w.auto).length}}).sort((a,b)=>b.m-a.m);
  const mxm=Math.max(1,...sum.map(x=>x.m));
  const rows=all.filter(w=>F.wk==='전체'||w.kind===F.wk);
  return head('업무 이력 DB','누가 · 언제 · 어느 채무자에 · 무슨 일을 · 몇 분. 프로그램 안에서 한 일은 저절로 재고, 전화처럼 밖에서 한 일은 직접 적습니다.')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">최근 30일 업무</div><div class="v">${m30.length.toLocaleString()}건</div><div class="s">${hm(m30.reduce((s,w)=>s+w.min,0))}</div></div>
  <div class="tile"><div class="l">1건 평균</div><div class="v">${(m30.reduce((s,w)=>s+w.min,0)/Math.max(1,m30.length)).toFixed(1)}분</div><div class="s">최근 30일</div></div>
  <div class="tile"><div class="l">저절로 잰 것</div><div class="v">${pct(all.filter(w=>w.auto).length/Math.max(1,all.length),0)}</div><div class="s">나머지는 직접 적음 (전화 등)</div></div>
  <div class="tile"><div class="l">판단과 이어진 업무</div><div class="v">${pct(all.filter(w=>w.dec).length/Math.max(1,all.length),0)}</div><div class="s">이어져야 전략별 비용이 나옴</div></div></div>
  <div class="card"><h3>업무 종류별 시간 <small>최근 12개월 · 시간 많이 든 순</small></h3>
  <div class="tw" style="max-height:none"><table class="t"><thead><tr><th>업무</th><th class="n">건수</th><th class="n">1건 평균</th><th class="n">합</th><th></th><th class="n">저절로 잼</th></tr></thead><tbody>
  ${sum.map(x=>`<tr class="click" onclick="F.wk='${x.k}';draw()"><td><b>${x.k}</b></td><td class="n">${x.n.toLocaleString()}</td><td class="n">${x.avg.toFixed(1)}분</td><td class="n">${hm(x.m)}</td><td style="width:160px">${hbar(x.m,mxm)}</td><td class="n">${pct(x.auto/Math.max(1,x.n),0)}</td></tr>`).join('')}
  </tbody></table></div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${['전체',...kinds].map(k=>`<button class="chip ${F.wk===k?'on':''}" onclick="F.wk='${k}';draw()">${k==='전체'?'업무 전체':k}</button>`).join('')}<span style="margin-left:auto"></span>${staffChips()}</div>
  <div class="tw"><table class="t"><thead><tr><th>날짜</th><th>시각</th><th>담당</th><th>업무</th><th>채무자</th><th class="n">걸린 시간</th><th>잰 방법</th><th>이어진 판단</th></tr></thead><tbody>
  ${rows.slice(0,F.lim).map(w=>{const dc=w.dec&&DECBY.get(w.dec);return `<tr class="click" onclick="openD('${w.key}')"><td class="dt">${iso(w.t)}</td><td>${w.time}</td><td>${w.staff}</td><td>${w.kind}</td><td>${DK[w.key].name} <span class="faint">${w.key}</span></td><td class="n">${w.min}분</td><td>${w.auto?'<span class="src">저절로</span>':'<span class="src">직접 적음</span>'}</td><td>${dc?dc.pick+' <span class="faint">('+iso(dc.t)+')</span>':'<span class="faint">-</span>'}</td></tr>`}).join('')}
  </tbody></table></div>${more(rows.length)}</div></div>`;
}

/* ---------------- 의사결정 ---------------- */
function vDec(){
  const all=DEC.filter(d=>inBook(d.key)&&okStaff(d.key));
  const rows=all.filter(d=>F.dfol==='전체'||(F.dfol==='추천대로'?d.follow:F.dfol==='다르게'?!d.follow:!d.done));
  const done=all.filter(d=>d.done);
  const y=done.filter(d=>d.follow),n=done.filter(d=>!d.follow);
  const net=a=>a.reduce((s,d)=>s+d.got-d.cost-d.labor,0)/Math.max(1,a.length);
  const why={};for(const d of all)if(!d.follow)why[d.why]=(why[d.why]||0)+1;
  return head('의사결정 DB','판단할 때의 숫자(근거)·엔진 추천·고른 조치·이유를 그때 모습 그대로 남깁니다. 나중에 결과와 이어 「그 판단이 맞았나」를 봅니다.')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">판단</div><div class="v">${all.length}</div><div class="s">결과 기다림 ${all.filter(d=>!d.done).length}</div></div>
  <div class="tile"><div class="l">추천대로 한 비율</div><div class="v">${pct(all.filter(d=>d.follow).length/Math.max(1,all.length),0)}</div><div class="s">다르게 ${all.filter(d=>!d.follow).length}건</div></div>
  <div class="tile"><div class="l">추천대로 — 1건 실제 이익</div><div class="v">${man(net(y))}</div><div class="s">${y.length}건</div></div>
  <div class="tile"><div class="l">다르게 — 1건 실제 이익</div><div class="v">${man(net(n))}</div><div class="s">${n.length}건</div></div></div>
  <div class="card"><h3>다르게 한 이유 <small>고르기 + 메모 — 자주 나오는 이유는 엔진 규칙을 고칠 단서</small></h3><div class="bd row">${Object.entries(why).sort((a,b)=>b[1]-a[1]).map(([k,v])=>`<span class="tag">${k} ${v}</span>`).join('')}</div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${['전체','추천대로','다르게','결과 기다림'].map(k=>`<button class="chip ${F.dfol===k?'on':''}" onclick="F.dfol='${k}';draw()">${k}</button>`).join('')}<span style="margin-left:auto"></span>${staffChips()}</div>
  <div class="tw"><table class="t"><thead><tr><th>날짜</th><th>채무자</th><th>담당</th><th>그때 근거</th><th>엔진 추천</th><th class="n">그때 예상 이익</th><th>고른 조치</th><th>이유</th><th class="n">회수</th><th class="n">비용+인건비</th><th class="n">실제 이익</th></tr></thead><tbody>
  ${rows.slice(0,F.lim).map(d=>`<tr class="click" onclick="openD('${d.key}')"><td class="dt">${iso(d.t)}</td><td>${DK[d.key].name} <span class="faint">${d.key}</span></td><td>${d.staff}</td><td class="w">잔액 ${man(d.basis.bal)} · ${d.basis.stage} · ${[d.basis.job?'직장':'',d.basis.dep?'예금':'',d.basis.home?'부동산':''].filter(Boolean).join('·')||'재산 단서 없음'}</td><td>${d.rec}</td><td class="n">${man(d.recEv)}</td><td><b>${d.pick}</b> ${d.follow?'':'<span class="tag ink">다르게</span>'}</td><td class="w">${d.why}</td><td class="n">${man(d.got)}</td><td class="n">${man(d.cost+d.labor)}</td><td class="n">${d.done?'<b>'+man(d.got-d.cost-d.labor)+'</b>':'<span class="tag dash">기다림</span>'}</td></tr>`).join('')}
  </tbody></table></div>${more(rows.length)}</div></div>`;
}

/* ---------------- 성과 ---------------- */
function vPerf(){
  const pay=PAY.filter(p=>inBook(p.key)&&okStaff(p.key)), cost=COST.filter(c=>inBook(c.key)&&okStaff(c.key)), cl=CLOSE.filter(c=>inBook(c.key)&&okStaff(c.key));
  const types=[...new Set(PAY.map(p=>p.type))];
  const y12=x=>inLast(x.t,365);
  const tabs=`<div class="tabs">${[['pay','회수 (입금)'],['cost','비용'],['close','종료']].map(([k,n])=>`<button class="chip ${F.ptab===k?'on':''}" onclick="F.ptab='${k}';draw()">${n}</button>`).join('')}</div>`;
  let body='';
  if(F.ptab==='pay'){const mx=Math.max(1,...types.map(t=>pay.filter(p=>p.type===t&&y12(p)).reduce((s,p)=>s+p.amt,0)));
    body=`<div class="bd"><table class="t"><thead><tr><th>입금 유형</th><th class="n">건수</th><th class="n">최근 12개월</th><th></th><th class="n">판단과 이어짐</th></tr></thead><tbody>${types.map(t=>{const r=pay.filter(p=>p.type===t&&y12(p));const a=r.reduce((s,p)=>s+p.amt,0);return `<tr><td><b>${t}</b></td><td class="n">${r.length}</td><td class="n">${man(a)}</td><td style="width:160px">${hbar(a,mx)}</td><td class="n">${pct(r.filter(p=>p.dec).length/Math.max(1,r.length),0)}</td></tr>`}).join('')}</tbody></table></div>
    <div class="tw"><table class="t"><thead><tr><th>입금일</th><th>채무자</th><th>담당</th><th>유형</th><th class="n">금액</th><th>이어진 판단</th></tr></thead><tbody>${pay.slice(0,F.lim).map(p=>{const dc=p.dec&&DECBY.get(p.dec);return `<tr class="click" onclick="openD('${p.key}')"><td class="dt">${iso(p.t)}</td><td>${DK[p.key].name} <span class="faint">${p.key}</span></td><td>${p.staff}</td><td>${p.type}</td><td class="n"><b>${won(p.amt)}</b></td><td>${dc?dc.pick+' <span class="faint">'+iso(dc.t)+'</span>':'<span class="faint">없음</span>'}</td></tr>`}).join('')}</tbody></table></div>${more(pay.length)}`;}
  else if(F.ptab==='cost'){const law=cost.filter(c=>!c.labor&&y12(c)),lab=cost.filter(c=>c.labor&&y12(c));
    body=`<div class="bd"><div class="note">법 비용은 사건 조회로 접수가 확인되면 <b>실제</b>, 그 전에는 기준표 값으로 <b>추정</b>. 인건비는 업무 이력의 걸린 시간 × 1분 ${WAGE}원.</div></div>
    <div class="tw"><table class="t"><thead><tr><th>날짜</th><th>채무자</th><th>항목</th><th class="n">금액</th><th>실제/추정</th></tr></thead><tbody>${cost.filter(c=>!c.labor||F.q==='인건비').slice(0,F.lim).map(c=>`<tr class="click" onclick="openD('${c.key}')"><td class="dt">${iso(c.t)}</td><td>${DK[c.key].name} <span class="faint">${c.key}</span></td><td>${c.item}</td><td class="n">${won(c.amt)}</td><td>${c.real?'<span class="src">실제</span>':'<span class="src">추정</span>'}</td></tr>`).join('')}</tbody></table></div><div class="more">최근 12개월 법 비용 ${won(law.reduce((s,c)=>s+c.amt,0))} · 인건비 ${won(lab.reduce((s,c)=>s+c.amt,0))} (${lab.length.toLocaleString()}건, 표에는 법 비용만)</div>`;}
  else {const w={};for(const c of cl)w[c.why]=(w[c.why]||0)+1;
    body=`<div class="bd row">${Object.entries(w).map(([k,v])=>`<span class="tag">${k} ${v}</span>`).join('')}</div><div class="tw"><table class="t"><thead><tr><th>종료일</th><th>채무자</th><th>사유</th><th class="n">원금</th><th class="n">모두 회수</th><th class="n">회수율</th><th class="n">든 비용</th></tr></thead><tbody>${cl.map(c=>{const d=DK[c.key];const cc=COSTBY.get(c.key)||0;return `<tr class="click" onclick="openD('${c.key}')"><td class="dt">${iso(c.t)}</td><td>${d.name} <span class="faint">${c.key}</span></td><td><b>${c.why}</b></td><td class="n">${man(d.orig)}</td><td class="n">${man(c.got)}</td><td class="n">${pct(c.got/d.orig,0)}</td><td class="n">${man(cc)}</td></tr>`}).join('')}</tbody></table></div>`;}
  return head('성과 DB','돈이 들어오고(회수) 나가고(비용) 끝난(종료) 기록. 입금마다 「어느 판단 덕분인지」를 이어 둡니다.')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">최근 12개월 회수</div><div class="v">${man(pay.filter(y12).reduce((s,p)=>s+p.amt,0))}</div><div class="s">${pay.filter(y12).length}건</div></div>
  <div class="tile"><div class="l">최근 12개월 비용</div><div class="v">${man(cost.filter(y12).reduce((s,c)=>s+c.amt,0))}</div><div class="s">법 비용 + 인건비</div></div>
  <div class="tile"><div class="l">회수 ÷ 비용</div><div class="v">${(pay.filter(y12).reduce((s,p)=>s+p.amt,0)/Math.max(1,cost.filter(y12).reduce((s,c)=>s+c.amt,0))).toFixed(1)}배</div><div class="s">1원 써서 몇 원</div></div>
  <div class="tile"><div class="l">종료</div><div class="v">${cl.length}</div><div class="s">완제 ${cl.filter(c=>c.why==='완제').length}</div></div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${tabs}<span style="margin-left:auto"></span>${staffChips()}</div>${body}</div></div>`;
}

/* ---------------- 채무자 한 사람 — 네 DB를 한 번에 ---------------- */
function openD(k){
  const d=DK[k];const ev=EV.filter(e=>e.key===k),wk=WORK.filter(w=>w.key===k),dc=DEC.filter(x=>x.key===k),py=PAY.filter(p=>p.key===k),cs=COST.filter(c=>c.key===k&&!c.labor),cl=CLOSE.find(c=>c.key===k);
  const L=(a,f,n=8)=>a.length?a.slice(0,n).map(f).join('')+(a.length>n?`<div class="faint" style="font-size:12px;padding-top:6px">그 밖 ${a.length-n}건</div>`:''):'<div class="faint" style="font-size:13px">없음</div>';
  $('#drawer').innerHTML=`<div class="dh"><div class="row"><h2>${d.name}</h2><span class="faint">${d.key} · ${d.book} · ${d.age} ${d.sex} · 담당 ${d.staff}</span><button class="btn sm" style="margin-left:auto" onclick="closeD()">닫기</button></div>
   <div class="row" style="margin-top:8px"><span class="tag ink">${STAGES[d.stage]}</span><span class="tag">원금 ${man(d.orig)}</span><span class="tag">잔액 ${man(d.bal)}</span>${d.stage<5?`<span class="tag">시효 ${iso(d.sihyo)}</span>`:''}${d.job?'<span class="tag">직장</span>':''}${d.dep?'<span class="tag">예금</span>':''}${d.home?'<span class="tag">부동산</span>':''}</div></div>
   ${d.eng?`<div class="ds"><h4>엔진 — 다음 조치 견주기</h4><table class="t"><thead><tr><th>조치</th><th class="n">확률</th><th class="n">예상 회수</th><th class="n">비용+인건비</th><th class="n">예상 이익</th></tr></thead><tbody>${d.eng.map((e,i)=>`<tr><td>${i===0?'<b>'+e.k+'</b> <span class="tag ink">추천</span>':e.k}${e.via?' <span class="faint">→ 확정 뒤 '+e.via+'</span>':''}${e.block?' <span class="tag dash">'+e.block+'</span>':''}</td><td class="n">${pct(e.p,0)} <span class="faint">(${e.n}건)</span></td><td class="n">${man(e.exp)}</td><td class="n">${man(e.cost+e.labor)}</td><td class="n">${e.block?'-':i===0?'<b>'+man(e.ev)+'</b>':man(e.ev)}</td></tr>`).join('')}</tbody></table><div class="faint" style="font-size:12px;margin-top:6px">확률 = 같은 조치·같은 재산 단서인 과거 판단 중 입금된 비율 (건수가 적으면 기준값 쪽으로 당김). 확정 전이면 압류·경매는 막고, 지급명령 값 = 확정될 확률 × 그다음 압류의 예상 이익.</div></div>`:''}
   <div class="ds"><h4><span class="tag">상태</span>채권 상태 DB — 바뀐 기록</h4>${L(ev,e=>`<div class="li"><span class="faint">${iso(e.t)}</span><span>${e.item}: ${typeof e.from==='number'?man(e.from):e.from} → <b>${typeof e.to==='number'?man(e.to):e.to}</b></span><span class="src">${e.src}</span></div>`)}</div>
   <div class="ds"><h4><span class="tag">판단</span>의사결정 DB</h4>${L(dc,x=>`<div class="li"><span class="faint">${iso(x.t)}</span><span>추천 ${x.rec} → <b>${x.pick}</b>${x.follow?'':' · '+x.why}</span><span>${x.done?man(x.got-x.cost-x.labor):'기다림'}</span></div>`)}</div>
   <div class="ds"><h4><span class="tag">업무</span>업무 이력 DB — 모두 ${hm(wk.reduce((s,w)=>s+w.min,0))}</h4>${L(wk,w=>`<div class="li"><span class="faint">${iso(w.t)}</span><span>${w.kind} · ${w.staff}</span><span>${w.min}분</span></div>`)}</div>
   <div class="ds"><h4><span class="tag">성과</span>성과 DB — 회수 ${man(py.reduce((s,p)=>s+p.amt,0))} · 비용 ${man(cs.reduce((s,c)=>s+c.amt,0)+wk.reduce((s,w)=>s+w.min,0)*WAGE)}</h4>${L(py,p=>`<div class="li"><span class="faint">${iso(p.t)}</span><span>${p.type}</span><span class="n">${won(p.amt)}</span></div>`)}${cl?`<div class="note" style="margin-top:8px">종료 ${iso(cl.t)} · ${cl.why}</div>`:''}</div>`;
  $('#drawer').classList.add('on');$('#dim').style.display='block';
}
function closeD(){$('#drawer').classList.remove('on');$('#dim').style.display='none'}
$('#dim').onclick=closeD;document.addEventListener('keydown',e=>{if(e.key==='Escape')closeD()});

