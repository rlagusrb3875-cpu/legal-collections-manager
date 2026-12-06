/* ======================= 목록 기능: 고르기 · 지우기(휴지통) · 되돌리기 · 엑셀 · 담당 바꾸기 ======================= */
/* 원칙: 지우면 바로 없어지지 않고 휴지통(30일)으로. 이어진 기록은 끊기만 하고 남김. 채무자는 지우지 않고 「종결 처리」. */
const SELS={},TRASH=[];
const sel=id=>SELS[id]||(SELS[id]=new Set());
function selToggle(id,k,on){const s=sel(id);on?s.add(k):s.delete(k);paintSel(id)}
function selAll(id,keys,on){const s=sel(id);keys.forEach(k=>on?s.add(k):s.delete(k));draw()}
function selKeep(id,vis){const s=sel(id);[...s].forEach(k=>{if(!vis.includes(k))s.delete(k)});draw()}
function paintSel(id){const n=sel(id).size,bar=document.querySelector(`.selbar[data-id="${id}"]`);if(bar){bar.classList.toggle('on',n>0);bar.querySelector('b').textContent=n}}
const ck=(id,k)=>`<td class="ckc" onclick="event.stopPropagation()"><input type="checkbox" ${sel(id).has(k)?'checked':''} onchange="selToggle('${id}','${k}',this.checked)"></td>`;
const ckAll=(id,keys)=>`<th class="ckc"><input type="checkbox" title="보이는 줄 모두 고르기" ${keys.length&&keys.every(k=>sel(id).has(k))?'checked':''} onchange='selAll("${id}",${JSON.stringify(keys)},this.checked)'></th>`;
function selbar(id,acts,vis){const n=sel(id).size;const hid=vis?[...sel(id)].filter(k=>!vis.includes(k)).length:0;return `<div class="selbar ${n?'on':''}" data-id="${id}"><span><b>${n}</b>개 고름${hid?` <em class="hidw">· 지금 목록에 안 보이는 ${hid}개 포함</em> <button class="lnkb" onclick="selKeep('${id}',${JSON.stringify(vis).replace(/"/g,'&quot;')})">보이는 것만 남기기</button>`:''}</span>${acts.map(([l,fn,danger])=>`<button class="btn sm ${danger?'dng':''}" onclick="${fn}">${l}</button>`).join('')}<button class="btn sm" onclick="sel('${id}').clear();draw()">고르기 풀기</button></div>`}
const rowDel=(fn,tip)=>`<td class="rdc" onclick="event.stopPropagation()"><button class="rdel" data-tip="${tip}" onclick="${fn}">${ico('trash')}</button></td>`;
ICON.trash='<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>';
ICON.undo='<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>';

/* 확인 창 — 지우기 전에 「이어진 기록이 어떻게 되는지」를 보여 줌 */
function confirmBox({title,body,ok='지우기',danger=true,onOk}){
  let el=$('#cfm');if(!el){el=document.createElement('div');el.id='cfm';document.body.appendChild(el)}
  el.innerHTML=`<div class="cfm-dim" onclick="closeCfm()"></div><div class="cfm-box" role="dialog"><h3>${title}</h3><div class="cfm-body">${body}</div><div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" onclick="closeCfm()">그만두기</button><button class="btn ${danger?'dng-s':'pri'}" id="cfmOk">${ok}</button></div></div>`;
  el.style.display='block';$('#cfmOk').onclick=()=>{closeCfm();onOk()};$('#cfmOk').focus();
}
function closeCfm(){const el=$('#cfm');if(el)el.style.display='none'}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeCfm()});
function toastUndo(h,undo){toast(h);const t=document.querySelector('.toast');if(t&&undo){const b=document.createElement('button');b.className='btn sm';b.innerHTML=ico('undo')+'되돌리기';b.onclick=()=>{undo();t.remove();toast('되돌렸어요.')};t.appendChild(b)}}
function afterChange(){QC=null;AGG=null;for(const d of ACTIVE){d.eng=engine(d);d.best=d.eng[0]}draw()}
function trashPush(kind,label,links,restore,srvId){const it={id:srvId||('T'+Date.now()+Math.random().toString(36).slice(2,6)),t:new Date(),at:new Date().toLocaleString('sv').slice(0,16),by:ME==='팀 전체'?'팀장':ME,kind,label,links,restore,srv:!!srvId};(srvId?SRV_TRASH:TRASH).unshift(it);return it}
async function restoreTrash(id){if(REAL){const it=SRV_TRASH.find(x=>x.id===id);try{await srv('tdb_restore',{tid:id})}catch(e){return}await reload();toast(`「${it?it.label:'지운 것'}」를 되돌렸어요.`);return}
 const i=TRASH.findIndex(x=>x.id===id);if(i<0)return;const it=TRASH.splice(i,1)[0];it.restore();afterChange();toast(`「${it.label}」를 되돌렸어요.`)}
function purgeTrash(id){const L=REAL?SRV_TRASH:TRASH;const it=L.find(x=>x.id===id);confirmBox({title:'완전히 지울까요?',body:`<p>「${esc(it.label)}」는 휴지통에서도 없어지고 <b>되돌릴 수 없어요.</b></p><p class="dl">기록은 지운 사람·시각과 함께 감사 기록에 한 줄 남아요.</p>`,ok:'완전히 지우기',onOk:async()=>{if(REAL){try{await srv('tdb_purge',{tid:id})}catch(e){return}}L.splice(L.indexOf(it),1);draw();toast('완전히 지웠어요.')}})}

/* --- 결정 지우기: 업무·입금은 남기고 연결만 끊음, 법 비용은 같이 휴지통 --- */
function delDecisions(ids){
  const ds=ids.map(i=>DECBY.get(+i)).filter(Boolean);if(!ds.length)return;
  const idset=new Set(ds.map(d=>d.id));
  const ws=WORK.filter(w=>idset.has(w.dec)),ps=PAY.filter(p=>idset.has(p.dec)),cs=COST.filter(c=>idset.has(c.dec)&&!c.labor);
  confirmBox({title:`결정 ${ds.length}건을 지울까요?`,body:`<p>휴지통으로 옮겨지고 <b>30일 안에 되돌릴 수 있어요.</b></p>
   <div class="cfm-links"><div><b>업무 ${ws.length}건</b> 남겨요 — 「이어진 결정」만 비워요 (걸린 시간은 그대로 셈)</div>
   <div><b>입금 ${ps.length}건</b> 남겨요 — 「결정과 이어지지 않은 입금」으로 옮겨져 <u>자료 연결</u>에서 다시 이을 수 있어요</div>
   <div><b>법 비용 ${cs.length}건</b> 같이 휴지통으로 — 접수 전이면 비용이 생기지 않으니까요</div></div>
   ${ds.some(d=>d.done)?'<p class="warnline">결과가 이미 나온 결정이 있어요. 지우면 전략별 성과·추천 정확도 숫자가 바뀌어요.</p>':''}`,
   onOk:async()=>{
    const label=ds.length===1?`${DK[ds[0].key].name} · ${ds[0].pick} (${iso(ds[0].t)})`:`결정 ${ds.length}건`;
    let r=null;if(REAL){try{r=await srv('tdb_delete',{kind:'결정',ids:ds.map(d=>d.id),label})}catch(e){return}}
    for(const d of ds){DEC.splice(DEC.indexOf(d),1);DECBY.delete(d.id)}
    ws.forEach(w=>{w._dec=w.dec;w.dec=null});ps.forEach(p=>{p._dec=p.dec;p.dec=null});
    cs.forEach(c=>COST.splice(COST.indexOf(c),1));
    const it=trashPush('결정',label,`업무 ${ws.length} · 입금 ${ps.length} 연결 끊음 · 비용 ${cs.length}`,()=>{ds.forEach(d=>{DEC.push(d);DECBY.set(d.id,d)});DEC.sort((a,b)=>b.t-a.t);ws.forEach(w=>w.dec=w._dec);ps.forEach(p=>p.dec=p._dec);cs.forEach(c=>COST.push(c))},r&&r.id);
    sel('dec').clear();afterChange();toastUndo(`<b>${label}</b> 지웠어요 · 휴지통에 30일 보관`,REAL?()=>restoreTrash(it.id):()=>{TRASH.splice(TRASH.indexOf(it),1);it.restore();afterChange()});
   }});
}
/* --- 업무 지우기 (잘못 잰 시간): 이어진 결정의 인건비에서 뺌 --- */
function delWork(ids){
  const set=new Set(ids.map(Number));const ws=WORK.filter(w=>set.has(w.id));if(!ws.length)return;
  const mins=ws.reduce((s,w)=>s+w.min,0),decs=new Set(ws.filter(w=>w.dec).map(w=>w.dec));
  confirmBox({title:`업무 ${ws.length}건을 지울까요?`,body:`<p>모두 ${hm(mins)}이에요. 휴지통으로 옮겨지고 30일 안에 되돌릴 수 있어요.</p>
   <div class="cfm-links"><div><b>이어진 결정 ${decs.size}건</b>의 인건비에서 ${won(mins*WAGE)}를 빼요</div><div><b>생산성(1시간에 회수)</b>과 시간을 쓴 곳 숫자가 바뀌어요</div></div>
   <p class="dl">시간만 틀렸다면 지우지 말고 줄 끝의 「시간 고치기」를 쓰세요.</p>`,
   onOk:async()=>{const label=ws.length===1?`${DK[ws[0].key].name} · ${ws[0].kind} ${ws[0].min}분`:`업무 ${ws.length}건 (${hm(mins)})`;
    let r=null;if(REAL){try{r=await srv('tdb_delete',{kind:'업무',ids:ws.map(w=>w.id),label})}catch(e){return}}
    ws.forEach(w=>{WORK.splice(WORK.indexOf(w),1);const d=w.dec&&DECBY.get(w.dec);if(d)d.labor-=w.min*WAGE});
    const it=trashPush('업무',label,`결정 ${decs.size}건 인건비 −${won(mins*WAGE)}`,()=>{ws.forEach(w=>{WORK.push(w);const d=w.dec&&DECBY.get(w.dec);if(d)d.labor+=w.min*WAGE});WORK.sort((a,b)=>b.t-a.t)},r&&r.id);
    sel('work').clear();afterChange();toastUndo(`<b>${label}</b> 지웠어요`,REAL?()=>restoreTrash(it.id):()=>{TRASH.splice(TRASH.indexOf(it),1);it.restore();afterChange()})}});
}
function editWork(id){const w=WORK.find(x=>x.id===+id);if(!w)return;
  confirmBox({title:'걸린 시간 고치기',danger:false,ok:'고치기',body:`<p>${DK[w.key].name} · ${w.kind} · ${iso(w.t)}</p><label class="fld">걸린 시간(분) <input id="wmin" type="number" min="1" max="600" value="${w.min}"></label><p class="dl">고친 사람·시각이 남고, 측정 방법이 「직접 고침」으로 바뀌어요.</p>`,
   onOk:async()=>{const v=Math.max(1,Math.min(600,+($('#wmin')||{}).value||w.min));const old=w.min,d=w.dec&&DECBY.get(w.dec);if(REAL){try{await srv('tdb_work_edit',{wid:w.id,minutes:v})}catch(e){return}}if(d)d.labor+=(v-old)*WAGE;w.min=v;w.auto=false;w.fixed=true;afterChange();toastUndo(`${old}분 → <b>${v}분</b>으로 고쳤어요`,()=>{if(REAL)srv('tdb_work_edit',{wid:w.id,minutes:old}).catch(()=>{});if(d)d.labor-=(v-old)*WAGE;w.min=old;w.auto=true;w.fixed=false;afterChange()})}});
  setTimeout(()=>{const i=$('#wmin');if(i){i.focus();i.select()}},30)}

/* --- 엑셀로 받기 (CSV, 엑셀에서 바로 열림) --- */
function exportCSV(name,head,rows){if(API){srv('tdb_export',{name,head,rows}).then(p=>{toast(`「${String(p).split(/[\\/]/).pop()}」 ${rows.length.toLocaleString()}줄 저장 — 내보내기 폴더`);API('reveal',{path:p}).catch(()=>{})}).catch(()=>{});return}
 const q=v=>{v=String(v??'');return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
  const csv='﻿'+[head,...rows].map(r=>r.map(q).join(',')).join('\r\n');const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.download=`${name}_${iso(Date.now())}.csv`;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500);toast(`<b>${rows.length}줄</b>을 엑셀 파일(${name})로 받았어요.`)}

/* ---------------- 의사결정 (고르기·지우기) ---------------- */
function vDec(){
  const all=DEC.filter(d=>inBook(d.key)&&okStaff(d.key));
  const rows=all.filter(d=>F.dfol==='전체'||(F.dfol==='추천대로'?d.follow===true:F.dfol==='다르게'?d.follow===false:F.dfol==='옮겨 옴'?d.follow==null:!d.done));
  const done=all.filter(d=>d.done),y=done.filter(d=>d.follow===true),n=done.filter(d=>d.follow===false);
  const net=a=>a.reduce((s,d)=>s+d.got-d.cost-d.labor,0)/Math.max(1,a.length);
  const why={};for(const d of all)if(d.follow===false)why[d.why]=(why[d.why]||0)+1;
  const vis=rows.slice(0,F.lim),keys=vis.map(d=>String(d.id));
  const pick=()=>rows.filter(d=>sel('dec').has(String(d.id)));
  window._decPick=pick;
  return head('의사결정 DB','결정할 때의 숫자(근거)·엔진 추천·고른 조치·이유를 그때 모습 그대로 남깁니다. 잘못 남긴 결정은 지울 수 있고, 휴지통에서 30일 안에 되돌릴 수 있어요.')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">결정</div><div class="v">${all.length}</div><div class="s">결과 기다림 ${all.filter(d=>!d.done).length}</div></div>
  <div class="tile"><div class="l">추천대로 한 비율</div><div class="v">${pct(all.filter(d=>d.follow===true).length/Math.max(1,all.filter(d=>d.follow!=null).length),0)}</div><div class="s">다르게 ${all.filter(d=>d.follow===false).length}건 · 옮겨 옴 ${all.filter(d=>d.follow==null).length}건</div></div>
  <div class="tile"><div class="l">추천대로 — 1건 실제 이익</div><div class="v">${man(net(y))}</div><div class="s">${y.length}건</div></div>
  <div class="tile"><div class="l">다르게 — 1건 실제 이익</div><div class="v">${man(net(n))}</div><div class="s">${n.length}건</div></div></div>
  <div class="card"><h3>다르게 한 이유 <small>모이면 엔진 규칙을 고칠 단서 · 누르면 그 결정만</small></h3><div class="bd row">${Object.entries(why).sort((a,b)=>b[1]-a[1]).map(([k,v])=>`<button class="tag" style="cursor:pointer" onclick="F.dfol='다르게';draw()">${k} ${v}</button>`).join('')}</div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${['전체','추천대로','다르게','옮겨 옴','결과 기다림'].map(k=>`<button class="chip ${F.dfol===k?'on':''}" onclick="F.dfol='${k}';draw()">${k}</button>`).join('')}<span style="margin-left:auto"></span>${staffChips()}</div>
  ${selbar('dec',[['엑셀로 받기',"exportCSV('의사결정',['날짜','채무자키','이름','담당','엔진 추천','고른 조치','추천대로','이유','회수','비용+인건비','실제 이익'],_decPick().map(d=>[iso(d.t),d.key,DK[d.key].name,d.staff,d.rec,d.pick,d.follow?'예':'아니오',d.why,d.got,d.cost+d.labor,d.done?d.got-d.cost-d.labor:'기다림']))"],['지우기',"delDecisions([...sel('dec')])",1]],keys)}
  <div class="tw"><table class="t"><thead><tr>${ckAll('dec',keys)}<th>날짜</th><th>채무자</th><th>담당</th><th>그때 근거</th><th>엔진 추천</th><th class="n">그때 예상 이익</th><th>고른 조치</th><th>이유</th><th class="n">회수</th><th class="n">비용+인건비</th><th class="n">실제 이익</th><th></th></tr></thead><tbody>
  ${vis.map(d=>`<tr class="click ${sel('dec').has(String(d.id))?'sel':''}" onclick="openD('${d.key}')">${ck('dec',String(d.id))}<td class="dt">${iso(d.t)}</td><td>${DK[d.key].name} <span class="faint">${d.key}</span></td><td>${d.staff}</td><td>잔액 ${man(d.basis.bal)} · ${d.basis.stage}</td><td>${d.rec}</td><td class="n">${man(d.recEv)}</td><td><b>${d.pick}</b> ${d.follow===false?'<span class="tag ink">다르게</span>':d.follow==null?'<span class="tag dash">옮겨 옴</span>':''}</td><td>${d.why}</td><td class="n">${man(d.got)}</td><td class="n">${man(d.cost+d.labor)}</td><td class="n">${d.done?'<b>'+man(d.got-d.cost-d.labor)+'</b>':'<span class="tag dash">기다림</span>'}</td>${rowDel(`delDecisions(['${d.id}'])`,'이 결정 지우기 (휴지통)')}</tr>`).join('')}
  </tbody></table></div>${more(rows.length)}</div></div>`;
}
/* ---------------- 업무 이력 (고르기·지우기·시간 고치기) ---------------- */
function vWork(){
  const all=WORK.filter(w=>inBook(w.key)&&okStaff(w.key));
  const kinds=[...new Set(WORK.map(w=>w.kind))];
  const m30=all.filter(w=>inLast(w.t,30));
  const sum=kinds.map(k=>{const r=all.filter(w=>w.kind===k&&inLast(w.t,365));const m=r.reduce((s,w)=>s+w.min,0);return {k,n:r.length,m,avg:r.length?m/r.length:0,auto:r.filter(w=>w.auto).length}}).sort((a,b)=>b.m-a.m);
  const mxm=Math.max(1,...sum.map(x=>x.m));
  const rows=all.filter(w=>F.wk==='전체'||w.kind===F.wk),vis=rows.slice(0,F.lim),keys=vis.map(w=>String(w.id));
  window._wkPick=()=>rows.filter(w=>sel('work').has(String(w.id)));
  return head('업무 이력 DB','누가 · 언제 · 어느 채무자에 · 무슨 일을 · 몇 분. 잘못 잰 시간은 고치고, 잘못 남은 줄은 지울 수 있어요 (휴지통 30일).')+`<div class="sec">
  <div class="tiles"><div class="tile"><div class="l">최근 30일 업무</div><div class="v">${m30.length.toLocaleString()}건</div><div class="s">${hm(m30.reduce((s,w)=>s+w.min,0))}</div></div>
  <div class="tile"><div class="l">1건 평균</div><div class="v">${(m30.reduce((s,w)=>s+w.min,0)/Math.max(1,m30.length)).toFixed(1)}분</div><div class="s">최근 30일</div></div>
  <div class="tile"><div class="l">저절로 잰 것</div><div class="v">${pct(all.filter(w=>w.auto).length/Math.max(1,all.length),0)}</div><div class="s">직접 적음·고침 ${all.filter(w=>!w.auto).length.toLocaleString()}</div></div>
  <div class="tile"><div class="l">결정과 이어진 업무</div><div class="v">${pct(all.filter(w=>w.dec).length/Math.max(1,all.length),0)}</div><div class="s">이어져야 전략별 비용이 나옴</div></div></div>
  <div class="card"><h3>업무 종류별 시간 <small>최근 12개월 · 누르면 그 업무만</small></h3>
  <div class="tw" style="max-height:none"><table class="t"><thead><tr><th>업무</th><th class="n">건수</th><th class="n">1건 평균</th><th class="n">합</th><th></th><th class="n">저절로 잼</th></tr></thead><tbody>
  ${sum.map(x=>`<tr class="click" onclick="F.wk='${x.k}';draw()"><td><b>${x.k}</b></td><td class="n">${x.n.toLocaleString()}</td><td class="n">${x.avg.toFixed(1)}분</td><td class="n">${hm(x.m)}</td><td style="width:160px">${hbar(x.m,mxm)}</td><td class="n">${pct(x.auto/Math.max(1,x.n),0)}</td></tr>`).join('')}
  </tbody></table></div></div>
  <div class="card"><div class="filters" style="border-bottom:1px solid var(--line)">${['전체',...kinds].map(k=>`<button class="chip ${F.wk===k?'on':''}" onclick="F.wk='${k}';draw()">${k==='전체'?'업무 전체':k}</button>`).join('')}<span style="margin-left:auto"></span>${staffChips()}</div>
  ${selbar('work',[['엑셀로 받기',"exportCSV('업무이력',['날짜','시각','담당','업무','채무자키','이름','걸린 분','잰 방법','이어진 결정'],_wkPick().map(w=>[iso(w.t),w.time,w.staff,w.kind,w.key,DK[w.key].name,w.min,w.auto?'저절로':'직접',w.dec?(DECBY.get(w.dec)||{}).pick:'']))"],['지우기',"delWork([...sel('work')])",1]],keys)}
  <div class="tw"><table class="t"><thead><tr>${ckAll('work',keys)}<th>날짜</th><th>시각</th><th>담당</th><th>업무</th><th>채무자</th><th class="n">걸린 시간</th><th>잰 방법</th><th>이어진 결정</th><th></th><th></th></tr></thead><tbody>
  ${vis.map(w=>{const dc=w.dec&&DECBY.get(w.dec);return `<tr class="click ${sel('work').has(String(w.id))?'sel':''}" onclick="openD('${w.key}')">${ck('work',String(w.id))}<td class="dt">${iso(w.t)}</td><td>${w.time}</td><td>${w.staff}</td><td>${w.kind}</td><td>${DK[w.key].name} <span class="faint">${w.key}</span></td><td class="n">${w.min}분</td><td>${w.fixed?'<span class="src">직접 고침</span>':w.auto?'<span class="src">저절로</span>':'<span class="src">직접 적음</span>'}</td><td>${dc?dc.pick+' <span class="faint">('+iso(dc.t)+')</span>':'<span class="faint">-</span>'}</td><td onclick="event.stopPropagation()"><button class="btn sm" onclick="editWork(${w.id})">시간 고치기</button></td>${rowDel(`delWork(['${w.id}'])`,'이 업무 지우기 (휴지통)')}</tr>`}).join('')}
  </tbody></table></div>${more(rows.length)}</div></div>`;
}

/* ---------------- 채무자 목록: 지우지 않음 → 담당 바꾸기 · 종결 처리 · 엑셀 ---------------- */
function bulkStaff(){const ks=[...sel('deb')];confirmBox({title:`채무자 ${ks.length}명 담당 바꾸기`,danger:false,ok:'바꾸기',body:`<label class="fld">새 담당 <select id="nst">${STAFF.map(s=>`<option>${s}</option>`).join('')}</select></label><p class="dl">앞으로 남는 업무·결정은 새 담당 이름으로 쌓이고, 지난 기록은 그때 담당 그대로예요.</p>`,
  onOk:async()=>{const ns=$('#nst')?$('#nst').value:STAFF[0];const old=ks.map(k=>[k,DK[k].staff]);if(REAL){try{await srv('tdb_assign',{keys:ks,staff:ns})}catch(e){return}}ks.forEach(k=>DK[k].staff=ns);sel('deb').clear();afterChange();toastUndo(`<b>${ks.length}명</b> 담당을 ${ns}(으)로 바꿨어요`,()=>{if(REAL)srv('tdb_unassign',{old}).catch(()=>{});old.forEach(([k,s])=>DK[k].staff=s);afterChange()})}})}
function bulkClose(){const ks=[...sel('deb')].filter(k=>DK[k].stage<6);confirmBox({title:`${ks.length}명을 종결 처리할까요?`,ok:'종결 처리',danger:false,body:`<p>채무자는 <b>지우지 않아요</b> — 기록은 남기고 「종결」 단계로 옮겨 오늘 할 일·엔진 추천에서 빠져요.</p><label class="fld">사유 <select id="cwhy">${['완제','화해 완료','면책','시효 완성','매각','그 밖'].map(x=>`<option>${x}</option>`).join('')}</select></label>`,
  onOk:async()=>{const why=$('#cwhy')?$('#cwhy').value:'그 밖';const back=[];let sb=null;if(REAL){try{sb=await srv('tdb_close',{keys:ks,why})}catch(e){return}}ks.forEach(k=>{const d=DK[k];back.push([d,d.stage]);EV.unshift({t:BASE,key:k,item:'단계',from:STAGES[d.stage],to:'종결',src:'직접'});CLOSE.unshift({t:BASE,key:k,why,got:d.paid});d.stage=6;d.stageAt.push([BASE,6])});
   sel('deb').clear();afterChange();toastUndo(`<b>${ks.length}명</b> 종결 처리 (${why})`,()=>{if(REAL)srv('tdb_unclose',{back:sb}).catch(()=>{});back.forEach(([d,s])=>{d.stage=s;d.stageAt.pop();EV.splice(EV.findIndex(e=>e.key===d.key&&e.to==='종결'),1);CLOSE.splice(CLOSE.findIndex(c=>c.key===d.key),1)});afterChange()})}})}
const _vState=vState;
function vStateSel(){
  let html=_vState();
  if(F.sub!=='list')return html;
  const rows=DEB.filter(d=>inBook(d.key)&&okStaff(d.key)&&(F.stage==='전체'||STAGES[d.stage]===F.stage)&&(!F.q||(d.name+d.key).includes(F.q))).sort((a,b)=>b.bal-a.bal).slice(0,F.lim);
  const keys=rows.map(d=>d.key);
  html=html.replace('<div class="tw"><table class="t"><thead><tr><th>채무자</th>',selbar('deb',[['엑셀로 받기',"exportCSV('채무자',['채무자키','이름','채권','담당','단계','원금','잔액','시효 끝'],[...sel('deb')].map(k=>{const d=DK[k];return [k,d.name,d.book,d.staff,STAGES[d.stage],d.orig,d.bal,iso(d.sihyo)]}))"],['담당 바꾸기','bulkStaff()'],['종결 처리','bulkClose()']],keys)+'<div class="tw"><table class="t"><thead><tr>'+ckAll('deb',keys)+'<th>채무자</th>');
  let i=0;html=html.replace(/<tr class="click" onclick="openD\('(D\d+)'\)"><td><b>/g,(m,k)=>`<tr class="click ${sel('deb').has(k)?'sel':''}" onclick="openD('${k}')">${ck('deb',k)}<td><b>`);
  return html+'<p class="dl" style="margin-top:8px">채무자는 지우지 않아요. 잘못 들어온 채무자는 원자료를 고쳐 다시 넣으면 「바뀐 기록」과 함께 바로잡혀요.</p>';
}

/* ---------------- 지금 프로그램 화면에도 같은 기능 ---------------- */
const _mCase=MODS['m-case'].v;
MODS['m-case'].v=function(){
  const r=CASES.filter(c=>(MF.f==='전체'||(MF.f==='바뀐 것만'&&c.chg)||(MF.f==='송달 안 됨'&&c.bad)||(MF.f==='확정·인용'&&/확정|인용/.test(c.st)))&&mq(c.no+DK[c.key].name));
  const vis=r.slice(0,200),keys=vis.map(c=>c.no);window._casePick=()=>CASES.filter(c=>sel('case').has(c.no));
  return mhead('사건 조회','대법원 나의사건검색으로 사건 진행을 확인해요. 바뀐 내용은 채권 상태 DB에 저절로 남아요.',['채권 상태','업무 이력'])+`<div class="sec">
   ${mtiles([['조회할 사건',CASES.length.toLocaleString()+'건','지급명령 · 압류 · 경매'],['최근 조회에서 바뀜',CASES.filter(c=>c.chg).length+'건','단계·송달 결과'],['송달 안 됨',CASES.filter(c=>c.bad).length+'건','주소보정 필요',CASES.some(c=>c.bad)?'var(--bad)':''],['마지막 조회','오늘 08:40','다음 자동 조회 내일 08:30']])}
   <div class="card">${mfilter(['전체','바뀐 것만','송달 안 됨','확정·인용'])}
   ${selbar('case',[['고른 사건 지금 조회',"toast('<b>'+sel('case').size+'건</b>을 조회 줄에 올렸어요. 보안문자는 한 번만 입력하면 돼요.');sel('case').clear();draw()"],['엑셀로 받기',"exportCSV('사건',['사건번호','법원','종류','채무자키','이름','지금 상태','다음 할 일','마지막 조회'],_casePick().map(c=>[c.no,c.court,c.kind,c.key,DK[c.key].name,c.st,nextOf(c),iso(c.look)]))"],['조회 목록에서 빼기',"delCases([...sel('case')])",1]],keys)}
   <div class="tw"><table class="t"><thead><tr>${ckAll('case',keys)}<th>사건번호</th><th>법원</th><th>종류</th><th>채무자</th><th>지금 상태</th><th>다음 할 일</th><th>마지막 조회</th><th></th><th></th></tr></thead><tbody>
   ${vis.map(c=>`<tr class="click ${sel('case').has(c.no)?'sel':''}" onclick="openD('${c.key}')">${ck('case',c.no)}<td><b>${c.no}</b></td><td>${c.court}</td><td>${c.kind}</td><td>${dn(c.key)}</td><td>${c.bad?`<span style="color:var(--bad)">● ${c.st}</span>`:c.st}${c.chg?' <span class="tag ink">바뀜</span>':''}</td><td class="sub">${nextOf(c)}</td><td class="dt">${iso(c.look)}</td><td onclick="event.stopPropagation()">${c.bad?'<button class="btn sm pri">주소보정서 만들기</button>':''}</td>${rowDel(`delCases(['${c.no}'])`,'조회 목록에서 빼기')}</tr>`).join('')}
   </tbody></table></div><div class="more">전체 ${r.length.toLocaleString()}건${r.length>200?' · 200건까지 보임':''}</div></div></div>`};
function delCases(nos){const cs=CASES.filter(c=>nos.includes(c.no));if(!cs.length)return;
  confirmBox({title:`사건 ${cs.length}건을 조회 목록에서 뺄까요?`,ok:'목록에서 빼기',body:`<p>이제 자동 조회를 하지 않아요. <b>지금까지 남은 바뀐 기록·결정·입금은 그대로</b>예요.</p><div class="cfm-links"><div>휴지통에서 30일 안에 되돌리면 다시 조회해요</div>${cs.some(c=>!/확정|배당 끝|인용 · 송달됨/.test(c.st))?'<div class="warnline">아직 끝나지 않은 사건이 있어요 — 빼면 송달·확정 소식을 놓칠 수 있어요</div>':''}</div>`,
  onOk:()=>{cs.forEach(c=>CASES.splice(CASES.indexOf(c),1));const label=cs.length===1?cs[0].no:`사건 ${cs.length}건`;const it=trashPush('사건',label,'자동 조회 멈춤',()=>{cs.forEach(c=>CASES.push(c));CASES.sort((a,b)=>b.t-a.t)});sel('case').clear();draw();toastUndo(`<b>${label}</b> 조회 목록에서 뺐어요`,()=>{TRASH.splice(TRASH.indexOf(it),1);it.restore();draw()})}})}

MODS['m-legal'].v=function(){
  const T=['지급명령 신청서','채권압류 및 추심명령 신청서','부동산 강제경매 신청서','재산조회 신청서','재산명시 신청서','주소보정서','송달장소 변경','분할 상환 약정서'];
  const r=DOCS.filter(d=>(MF.f==='전체'||d.st===MF.f)&&mq(d.doc+DK[d.key].name));const vis=r.slice(0,200);const keys=vis.map((d,i)=>String(DOCS.indexOf(d)));
  return mhead('법조치 서류 · 송달','양식을 골라 채무자 정보를 채워 서류를 만들어요. 만든 시간과 고른 조치가 함께 남아요.',['업무 이력','의사결정','성과 (비용)'])+`<div class="sec">
   <div class="card"><h3>서류 만들기 <small>채무자 원장 값이 저절로 채워져요</small></h3><div class="bd" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px">${T.map(t=>`<button class="op" style="text-align:left"><div class="t1"><span>${t}</span><span class="faint">→</span></div><div class="t2">인지대·송달료 기준표 값 사용</div></button>`).join('')}</div></div>
   <div class="card">${mfilter(['전체','접수 기다림','접수됨'])}
   ${selbar('doc',[['엑셀로 받기',"exportCSV('서류',['만든 날','서류','채무자키','이름','담당','걸린 분','상태'],[...sel('doc')].map(i=>DOCS[+i]).filter(Boolean).map(d=>[iso(d.t),d.doc,d.key,DK[d.key].name,d.staff,d.min,d.st]))"],['지우기 (접수 전만)',"delDocs([...sel('doc')])",1]],keys)}
   <div class="tw"><table class="t"><thead><tr>${ckAll('doc',keys)}<th>만든 날</th><th>서류</th><th>채무자</th><th>담당</th><th class="n">걸린 시간</th><th>상태</th><th></th></tr></thead><tbody>
   ${vis.map(d=>{const i=String(DOCS.indexOf(d));const can=d.st!=='접수됨';return `<tr class="click ${sel('doc').has(i)?'sel':''}" onclick="openD('${d.key}')">${ck('doc',i)}<td class="dt">${iso(d.t)}</td><td><b>${d.doc}</b></td><td>${dn(d.key)}</td><td>${d.staff}</td><td class="n">${d.min}분</td><td>${d.st==='접수됨'?'<span style="color:var(--good)">● 접수됨</span>':'<span style="color:var(--warn)">● 접수 기다림</span>'}</td>${can?rowDel(`delDocs(['${i}'])`,'이 서류 지우기 (휴지통)'):`<td class="rdc"><button class="rdel off" data-tip="법원에 접수된 서류는 지울 수 없어요 — 취하는 사건 조회에서">${ico('trash')}</button></td>`}</tr>`}).join('')}</tbody></table></div><div class="more">전체 ${r.length}건 · 법원에 접수된 서류는 지울 수 없어요</div></div></div>`};
function delDocs(idx){const ds=idx.map(i=>DOCS[+i]).filter(Boolean);const ok=ds.filter(d=>d.st!=='접수됨'),no=ds.length-ok.length;
  if(!ok.length){confirmBox({title:'지울 수 없어요',danger:false,ok:'알겠어요',body:'<p>고른 서류는 모두 법원에 <b>접수됨</b> 상태예요. 접수된 서류는 지우지 않고, 필요하면 사건 조회에서 취하로 처리해요.</p>',onOk:()=>{}});return}
  confirmBox({title:`서류 ${ok.length}건을 지울까요?`,body:`<p>아직 접수 전이라 지워도 법원 사건에는 영향이 없어요. 휴지통에서 30일 안에 되돌릴 수 있어요.</p>${no?`<p class="warnline">접수된 ${no}건은 빼고 지워요.</p>`:''}<div class="cfm-links"><div>서류를 만든 <b>업무 시간</b>은 남겨요 (실제로 한 일이니까요)</div></div>`,
  onOk:()=>{ok.forEach(d=>d.gone=true);const label=ok.length===1?ok[0].doc:`서류 ${ok.length}건`;ok.forEach(d=>DOCS.splice(DOCS.indexOf(d),1));const it=trashPush('서류',label,'업무 시간은 남김',()=>{ok.forEach(d=>{delete d.gone;DOCS.push(d)});DOCS.sort((a,b)=>b.t-a.t)});sel('doc').clear();draw();toastUndo(`<b>${label}</b> 지웠어요`,()=>{TRASH.splice(TRASH.indexOf(it),1);it.restore();draw()})}})}

/* 원자료: 담아 둔 자료 빼기 */
const STAGED=[['01_채무자','2026-11-25',40000,'ok'],['02_법조치','2026-11-25',61230,'ok'],['03_입금','2026-11-25',152880,'ok'],['04_해제','2026-11-25',3120,'ok'],['05_재산','2026-10-31',28400,'old'],['06_주소','2026-11-25',40000,'ok'],['07_연락','',0,'none'],['08_채무조정','2026-11-25',2210,'ok']];
const _mImp=MODS['m-imp'].v;
MODS['m-imp'].v=function(){let h=_mImp();
  const tbl=`<table class="t"><thead><tr><th>자료</th><th>담은 날</th><th class="n">줄 수</th><th>상태</th><th></th></tr></thead><tbody>${STAGED.map(([n,d,c,s],i)=>`<tr><td><b>${n}</b></td><td>${d||'-'}</td><td class="n">${c?c.toLocaleString():'-'}</td><td>${s==='ok'?'<span style="color:var(--good)">● 최신</span>':s==='old'?'<span style="color:var(--warn)">● 지난달 자료 — 다시 담기</span>':'<span class="faint">● 안 넣음 (선택)</span>'}</td><td class="n">${c?`<button class="btn sm" onclick="unstage(${i})">빼기</button>`:''}</td></tr>`).join('')}</tbody></table>`;
  return h.replace(/<table class="t"><thead><tr><th>자료<\/th>[\s\S]*?<\/table>/,tbl).replace('8가지 중 6가지 최신',`8가지 중 ${STAGED.filter(s=>s[3]==='ok').length}가지 최신`)};
function unstage(i){const s=STAGED[i];confirmBox({title:`${s[0]}을 담아 둔 자료에서 뺄까요?`,ok:'빼기',body:`<p>아직 넣기 전 자료라 <b>DB에는 영향이 없어요.</b> 다시 담으면 지난번 맞춘 칸·값을 기억하고 있어요.</p>`,onOk:()=>{const old=s.slice();s[1]='';s[2]=0;s[3]='none';draw();toastUndo(`<b>${old[0]}</b> 뺐어요`,()=>{STAGED[i]=old;draw()})}})}

/* 설정 › 휴지통 */
const _mSet=MODS['m-set'].v;
function trashCard(){return `<div class="card" id="trash"><h3>휴지통 <small>지운 것은 30일 동안 여기 있다가 저절로 완전히 지워져요 · 완전히 지운 것도 감사 기록 한 줄은 남아요</small></h3>
 ${(REAL?SRV_TRASH:TRASH).length?`<div class="tw" style="max-height:none;margin-top:12px"><table class="t"><thead><tr><th>지운 때</th><th>누가</th><th>무엇</th><th>내용</th><th>이어진 것</th><th>남은 날</th><th></th></tr></thead><tbody>${(REAL?SRV_TRASH:TRASH).map(x=>`<tr><td class="dt">${x.at||''}</td><td>${x.by}</td><td><span class="tag">${x.kind}</span></td><td><b>${esc(x.label)}</b></td><td class="sub">${x.links}</td><td>30일</td><td class="n" style="white-space:nowrap"><button class="btn sm" onclick="restoreTrash('${x.id}')">${ico('undo')}되돌리기</button> <button class="btn sm dng" onclick="purgeTrash('${x.id}')">완전히 지우기</button></td></tr>`).join('')}</tbody></table></div>`:`<div class="bd"><div class="note">비어 있어요. 분석 › 의사결정·업무 이력, 사건 조회, 서류 목록에서 지운 것이 여기 와요.</div></div>`}</div>`}
MODS['m-set'].v=function(){return _mSet().replace(/<\/div>$/,'')+trashCard()+'</div>'};

ATABS[0][3]=vStateSel;
