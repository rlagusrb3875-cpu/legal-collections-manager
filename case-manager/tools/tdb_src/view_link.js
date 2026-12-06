/* 자료 연결 (2안에서 옮겨 옴) */
/* ---------------- 자료 상태 ---------------- */
function vData(){
  const wd=new Set();for(const w of WORK)if(w.dec&&w.kind!=='판단 검토')wd.add(w.dec);
  const noWork=DEC.filter(dc=>dc.pick!=='보류'&&!wd.has(dc.id));
  const payNo=PAY.filter(p=>!p.dec);
  const sug=payNo.slice(0,8).map(p=>{const dc=DEC.find(x=>x.key===p.key&&x.t<p.t&&p.t-x.t<365*DAY);return {p,dc}});
  const manual=WORK.filter(w=>!w.auto);
  const estC=COST.filter(c=>!c.labor&&!c.real);
  const box=(t,d,rows,fixes)=>`<div class="card"><h3>${t} <small>${d}</small></h3><div class="bd"><div class="tiles">${rows.map(([l,v,s])=>`<div class="tile"><div class="l">${l}</div><div class="v" style="font-size:19px">${v}</div><div class="s">${s}</div></div>`).join('')}</div>${fixes?`<div style="margin-top:12px;font-size:13px;font-weight:700">손볼 것</div>${fixes}`:''}</div></div>`;
  return `<div style="display:flex;flex-direction:column;gap:16px">
  <div><h2 style="font-size:22px;font-weight:800">자료 연결</h2><p class="sub" style="font-size:13px">네 DB가 서로 잘 이어졌는지. 이어지지 않은 자료는 엔진 숫자에서 빠지거나 틀리게 들어갑니다.</p></div>
  <div class="db4">
  ${box('채권 상태 DB','현재 상태 및 변화',[['채무자',DEB.length.toLocaleString(),'관리 중 '+ACTIVE.filter(d=>d.stage<5).length],['바뀐 기록',EV.length.toLocaleString(),'원자료 '+EV.filter(e=>e.src==='원자료').length+' · 사건 조회 '+EV.filter(e=>e.src==='사건 조회').length],['마지막 원자료',REAL?String(META.synced_at||'아직').slice(0,10):'2026-11-25','회수 분석 「자료 넣기」']],`${REAL?`<div class="fix"><span>원자료를 넣을 때마다 잔액·단계가 바뀐 채무자를 「바뀐 기록」으로 남겨요 (출처: 원자료)</span><button class="btn sm" onclick="F.sub='ev';ATAB='state';go('an')">바뀐 기록</button></div>`:`<div class="fix"><span>사건 조회와 원자료의 단계가 다른 채무자 <b>3명</b> — 어느 쪽이 맞는지 고르기</span><button class="btn sm">보기</button></div>`}`)}
  ${box('업무 이력 DB','업무처리 및 소요시간',[['업무',WORK.length.toLocaleString(),hm(WORK.reduce((s,w)=>s+w.min,0))],['저절로 잰 것',pct(WORK.length?1-manual.length/WORK.length:0,0),'직접 적음 '+manual.length.toLocaleString()],['어제 끝내지 않은 시간 재기','0','켜 둔 채 퇴근하면 여기 남음']],`<div class="fix"><span>5분 넘게 아무것도 안 하면 재기를 멈추고 물어봄 (자리 비움 빼기)</span><span class="tag">규칙</span></div>`)}
  ${box('의사결정 DB','판단 근거 및 조치',[['판단',DEC.length.toLocaleString(),'추천대로 '+pct(DEC.filter(d=>d.follow===true).length/Math.max(1,DEC.filter(d=>d.follow!=null).length),0)],['결과 기다림',DEC.filter(d=>!d.done).length,'6개월 지나면 결과로 넘어감'],['엔진 기준 버전',REAL?'v'+(META.engine_ver||1):'v1 · 2026-11','결정마다 버전을 같이 저장']],`<div class="fix"><span>판단만 하고 서류·조회 업무가 없는 것 <b>${noWork.length}건</b> — 실제로 했으면 업무를 이어 주기, 안 했으면 「취소」</span><button class="btn sm">목록</button></div>`)}
  ${box('성과 DB','비용 · 회수 · 종료',[['입금',PAY.length.toLocaleString(),man(PAY.reduce((s,p)=>s+p.amt,0))],['추정 비용',estC.length,'사건 조회로 접수 확인되면 실제로'],['종료',CLOSE.length,'사유 고르기 필수']],'')}
  </div>
  <div class="card"><h3>판단과 이어지지 않은 입금 <small>${payNo.length}건 중 앞 8건 · 엔진이 이어 줄 판단을 찾아 둠</small></h3>
   <div class="tw" style="max-height:none"><table class="t"><thead><tr><th>입금일</th><th>채무자</th><th>유형</th><th class="n">금액</th><th>이어 줄 후보</th><th></th></tr></thead><tbody>
   ${sug.map(({p,dc},i)=>`<tr><td class="dt">${iso(p.t)}</td><td>${DK[p.key].name} <span class="faint">${p.key}</span></td><td>${p.type}</td><td class="n">${won(p.amt)}</td><td>${dc?`${iso(dc.t)} ${dc.pick} <span class="faint">(입금 ${Math.round((p.t-dc.t)/DAY)}일 전 판단)</span>`:'<span class="faint">후보 없음 — 본인변제로 둠</span>'}</td><td>${dc?`<button class="btn sm" onclick="this.outerHTML='<span class=&quot;tag ink&quot;>이었음</span>'">잇기</button>`:''}</td></tr>`).join('')}
   </tbody></table></div></div></div>`;
}

