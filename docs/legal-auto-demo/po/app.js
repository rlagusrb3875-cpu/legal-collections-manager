/* 지급명령 업로드 — 화면 (엔진: bridge.py) */
'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ico = id => `<svg class="i"><use href="#i-${id}"/></svg>`;
const BROWSER_MODE = new URLSearchParams(location.search).get('mode') === 'browser';
const EMBED = new URLSearchParams(location.search).get('embed') === '1';   // 법조치 자동화(통합) 안
if (EMBED) document.body.classList.add('embed');

/* ---------------------------------------------------------------- 엔진 부르기 */
async function waitApi() {
  if (BROWSER_MODE || EMBED) return;
  for (let i = 0; i < 200 && !(window.pywebview && window.pywebview.api && window.pywebview.api.call); i++)
    await new Promise(r => setTimeout(r, 50));
}
async function call(name, args) {
  let res;
  try {
    if (EMBED) res = await parent.hubRaw('po.' + name, args || {});
    else if (!BROWSER_MODE && window.pywebview && window.pywebview.api) res = await window.pywebview.api.call(name, args || {});
    else res = await (await fetch('/api', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name, args: args || {}})})).json();
  } catch (e) { throw new Error('프로그램과 연결이 끊겼습니다'); }
  if (!res || !res.ok) throw new Error((res && res.error) || '알 수 없는 오류');
  return res.data;
}
async function act(name, args, okMsg) {
  try { const d = await call(name, args); if (okMsg) toast(typeof okMsg === 'function' ? okMsg(d) : okMsg); await poll(true); return d; }
  catch (e) { toast(e.message, false, true); return undefined; }
}

/* ---------------------------------------------------------------- 상태 */
let S = {rows: [], run: {}, msgs: [], list: '', missing: [], browser: false, day_dir: '', can_undo: false};
let CFG = null, VAULT = {files: [], alias: [], manual: {}, dir: ''}, INFO = {};
let rev = -1, filter = 'all', q = '', selected = null, picked = new Set(), cfgDirty = false;

const ST = {out: '중복 제외', na: '대상 아님', ready: '준비됨', wait: '대기', run: '진행 중', hold: '저장 대기', done: '저장 끝',
  fix: '확인필요', fail: '실패', dup: '이미 올라감', skip: '건너뜀', rev: '수기검수'};
const UPN = {n: '양도통지서', c: '계약서', k: '채권계산서'};
const revOf = r => (r.rev || []);
function stOf(r) {   // bridge.status_of 와 같게
  if (r.x) return r.x.kind === 'na' ? 'na' : 'out';
  if (['n', 'k', 'u'].some(s => r[s].st === 'run')) return 'run';
  const u = r.u.st;
  if (revOf(r).length && ['ok', 'dup'].includes(u)) return 'rev';
  if (r.m && r.m.length && !['ok', 'dup'].includes(u)) return 'fix';
  if (u === 'ok') return 'done';
  if (u === 'dup') return 'dup';
  if (u === 'hold') return 'hold';
  if (r.n.st === 'fail' || r.k.st === 'fail') return 'fail';
  if (r.c.st === 'chk' || r.n.st === 'chk' || r.k.st === 'chk') return 'fix';
  if (u === 'skip') return 'skip';
  return 'ready';
}
const pill = s => `<span class="p ${s === 'skip' ? 'fail' : s}">${ST[s]}</span>`;
function fchip(o, label, rev) {
  if (rev) return `<span class="f chk" title="관리 사이트에 이미 있어 올리지 않음 — 직접 확인">${label} 수기검수</span>`;
  const m = {ok: 'ok', run: 'run', chk: 'chk', fail: 'fail', dup: 'ok', hold: 'run'}[o.st] || ''; return `<span class="f ${m}">${label}</span>`;
}
// 시간: 초 → 「3분 12초」
function dur(sec) {
  sec = Math.round(sec || 0);
  if (sec < 60) return sec + '초';
  if (sec < 3600) return Math.floor(sec / 60) + '분' + (sec % 60 ? ' ' + sec % 60 + '초' : '');
  return Math.floor(sec / 3600) + '시간 ' + Math.floor(sec % 3600 / 60) + '분';
}
function avgT(rows, k) { const v = rows.map(r => r.t && r.t[k]).filter(x => x > 0); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0; }
function issues(r) {
  const o = [];
  if (r.x) { o.push(r.x.kind === 'na' ? ['mute', '결재 ·', r.x.why] : ['fail', '중복 ·', r.x.why]); return o; }
  if (r.m && r.m.length) o.push(['fix', '빈칸 ·', r.m.join(', ') + ' 없음 — 행을 눌러 직접 넣으세요']);
  if (revOf(r).length) o.push(['fix', '수기검수 ·', revOf(r).map(k => UPN[k]).join(', ') + ' — 관리 사이트에 이미 있어 건너뜀. 직접 확인하세요']);
  if (r.c.st === 'chk' && !revOf(r).includes('c')) o.push(['fix', '계약서 ·', r.c.why + ' — 행을 눌러 이 건만 고를 수도 있습니다']);
  if ((r.n.st === 'fail' || r.n.st === 'chk') && !revOf(r).includes('n')) o.push([r.n.st === 'fail' ? 'fail' : 'fix', '통지서 ·', r.n.why]);
  if (r.k.st === 'fail' || r.k.st === 'chk') o.push([r.k.st === 'fail' ? 'fail' : 'fix', '계산서 ·', r.k.why]);
  if (r.u.st === 'skip' && r.u.why) o.push(['fail', '올리기 ·', r.u.why]);
  return o;
}
function memo(r) {
  if (r.u.why && ['ok', 'dup', 'hold'].includes(r.u.st)) return r.u.why;
  if (r.u.st === 'ok') return '세 파일 저장 끝';
  if (r.c.st === 'ok' && r.c.file) return '계약서: ' + r.c.file;
  return '';
}
function counts() {
  const c = {all: S.rows.length, out: 0, na: 0, ready: 0, wait: 0, run: 0, hold: 0, done: 0, fix: 0, fail: 0, dup: 0, skip: 0, rev: 0};
  S.rows.forEach(r => c[stOf(r)]++); return c;
}
const running = () => !!(S.run && S.run.running);

/* ---------------------------------------------------------------- 알림·창 */
function toast(m, withUndo, bad) {
  const t = $('#toast'); t.innerHTML = esc(m) + (withUndo ? '<span class="undo" id="undoBtn">되돌리기</span>' : '');
  t.classList.add('on'); t.style.background = bad ? 'var(--fail)' : '';
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('on'), withUndo ? 6000 : bad ? 4500 : 2200);
  withUndo && ($('#undoBtn').onclick = () => { act('undo', {}, '되돌렸습니다'); t.classList.remove('on'); });
}
function modal(html, onOk) {
  const m = $('#modal'); m.innerHTML = html; $('#mbg').classList.add('on');
  const close = () => $('#mbg').classList.remove('on');
  $('#mCancel') && ($('#mCancel').onclick = close);
  $('#mbg').onclick = e => { if (e.target.id === 'mbg') close(); };
  $('#mOk') && ($('#mOk').onclick = () => { close(); onOk && onOk(m); });
  setTimeout(() => $('#mOk') && $('#mOk').focus(), 50);
}
function info(title, body) {
  modal(`<div class="mh"><div class="mi">${ico('doc')}</div><div><h3>${esc(title)}</h3></div></div><div class="mb">${body}</div>
    <div class="mf"><button class="btn pri" id="mOk">확인</button></div>`);
}
function go(pg) {
  $$('#nav a').forEach(x => x.classList.toggle('on', x.dataset.pg === pg));
  $$('.page').forEach(p => p.classList.toggle('on', p.id === 'pg-' + pg));
  $('.main').scrollTop = 0;
  if (pg === 'set') renderSet();
  if (pg === 'vault') loadVault();
  if (pg === 'stat') loadStats();
}

/* ---------------------------------------------------------------- 그리기 */
function renderAll() {
  const has = S.rows.length > 0;
  $('#empty').hidden = has; $('#loaded').hidden = !has;
  $('#loaded').style.display = has ? 'flex' : 'none';
  renderConn(); renderMini(); renderHome(); renderHist();
  $('#navWork').textContent = has ? S.rows.length : '';
  if (has) {
    $('#listName').textContent = S.list;
    const c = counts();
    $('#listInfo').textContent = ` · ${S.rows.length}건` + (S.missing && S.missing.length ? ` · 없는 칸: ${S.missing.join(', ')}` : '');
    renderProfSel(); renderAsk(); renderSteps(); renderSeg(c); renderRows(); renderRP();
  } else { closeDrawer(true); }
  renderVaultNav();
}
function renderConn() {
  for (const id of ['#conn', '#conn0']) {
    const el = $(id); if (!el) continue;
    el.classList.toggle('on', !!S.browser);
    el.querySelector('span').textContent = S.browser ? '작업용 브라우저 연결됨' : '작업용 브라우저 꺼짐';
  }
}
function renderMini() {
  const c = counts(), T = S.rows.filter(r => !r.x).length, done = c.done + c.dup + c.rev;
  const r = S.run || {};
  $('#miniT').textContent = r.running ? (r.paused ? '잠깐 멈춤' : '진행 중') : S.rows.length ? (done && done === T ? '모두 끝' : '대기 중') : '대기 중';
  $('#miniBar').style.width = T ? (done / T * 100) + '%' : '0';
  $('#miniS').textContent = S.rows.length ? `저장 ${done} / ${T}건` + (c.fail ? ` · 실패 ${c.fail}` : '') + (c.fix ? ` · 확인 ${c.fix}` : '') : '리스트를 넣으면 시작';
}
function msgHtml(list) {
  return list.length ? list.map(([t, m, k]) => `<div class="${k || ''}"><span>${esc(t)}</span><b style="font-weight:inherit">${esc(m)}</b></div>`).join('')
    : '<div><span></span><b class="why" style="font-weight:400">아직 알림이 없습니다</b></div>';
}
function renderHome() {
  $('#rec').innerHTML = msgHtml((S.msgs || []).slice(-6).reverse());
  $('#vN').textContent = (VAULT.files || []).length + '개';
  const no = (VAULT.files || []).filter(v => !v.co).length;
  $('#vS').textContent = no ? `꼬리표 없는 계약서 ${no}개` : '계약서를 넣고 채권사·차수 꼬리표를 확인하세요';
}
function renderHist() { $('#hist').innerHTML = msgHtml((S.msgs || []).slice().reverse()); }

function renderAsk() {
  const a = S.run && S.run.ask, el = $('#ask');
  if (!a) { el.innerHTML = ''; return; }
  el.innerHTML = `<div class="askcard"><div><h3>시험 모드 — ${esc(a.lk)} ${esc(a.name || '')} 저장 직전에 멈췄습니다</h3>
    <div class="why">작업용 브라우저의 관리 사이트 화면에서 파일 3개와 파일구분을 확인하세요. 「저장」을 누르면 프로그램이 [저장]을 누릅니다.</div></div>
    <div class="acts"><button class="btn pri" data-ans="save">저장</button><button class="btn" data-ans="skip">건너뛰기</button>
    <button class="btn" data-ans="save_all">이후 모두 저장</button><button class="btn ghost" data-ans="stop">시험 끝내기</button></div></div>`;
  $$('#ask [data-ans]').forEach(b => b.onclick = () => act('answer', {ans: b.dataset.ans}));
}

function renderSteps() {
  const all = S.rows, rows = all.filter(r => !r.x), T = rows.length;
  const dks = [...new Set(rows.map(r => r.dk))], D = dks.length;
  const nOk = dks.filter(d => rows.find(r => r.dk === d).n.st === 'ok').length, nF = dks.filter(d => ['fail', 'chk'].includes(rows.find(r => r.dk === d).n.st)).length;
  const cOk = rows.filter(r => r.c.st === 'ok').length, cChk = T - cOk;
  const kOk = rows.filter(r => r.k.st === 'ok').length, kF = rows.filter(r => ['fail', 'chk'].includes(r.k.st)).length;
  const uOk = rows.filter(r => r.u.st === 'ok').length, uH = rows.filter(r => r.u.st === 'hold').length, uD = rows.filter(r => r.u.st === 'dup').length, uS = rows.filter(r => r.u.st === 'skip').length;
  const run = S.run || {}, isRun = !!run.running, ran = !!(run.done_at || run.result);
  const bar = (parts, tot) => `<div class="bar">${parts.map(([c, n]) => n && tot ? `<i class="${c}" style="width:${n / tot * 100}%"></i>` : '').join('')}</div>`;
  const kc = (no, title, n, tot, unit, parts, sub, end, on, t) => `<div class="kc ${on ? 'on' : ''} ${end ? 'end' : ''}"><div class="l"><span class="no">${end ? '✓' : no}</span>${title}</div>
    <div class="n num">${n}<small>/ ${tot}${unit}</small></div>${bar(parts, tot)}<div class="s">${sub}</div>${t ? `<div class="s tmv">⏱ 건당 평균 <b>${dur(t)}</b></div>` : ''}</div>`;
  const revN = rows.filter(r => revOf(r).length).length;
  const w = (cls, t) => `<span class="${cls}">${t}</span>`;
  const steps = new Set((run.tabs || []).map(t => t.step || ''));
  const on = k => isRun && [...steps].some(s => s.startsWith(k));
  const k2 = `<div class="kpi">
    ${kc('1', '계약서 맞추기', cOk, T, '건', [['g', cOk], ['a', cChk]], cChk ? w('w', '확인필요 ' + cChk) : '보관함에서 모두 맞춤', T && !cChk, false)}
    ${kc('2', '양도통지서 받기', nOk, D, '명', [['g', nOk], ['x', nF]], (nF ? w('e', '실패 ' + nF) + ' ' : '') + `${T}건 → ${D}명`, ran && !isRun && !nF && nOk === D, on('②'), avgT(rows, 'n'))}
    ${kc('3', '통지서·계약서 올리기', uOk + uD, T, '건', [['g', uOk + uD], ['b', uH], ['x', uS]], [uOk && `저장 ${uOk}`, uH && `<b>저장 대기 ${uH}</b>`, revN && w('w', '수기검수 ' + revN), uS && w('e', '안 올림 ' + uS)].filter(Boolean).join(' · ') || '통지서 → 계약서 순서로 올리고 [저장]', ran && !isRun && !uH && !uS && uOk + uD === T, on('③'), avgT(rows, 'u'))}
    ${kc('4', '계산서 (마지막)', kOk, T, '건', [['g', kOk], ['x', kF]], kF ? w('e', '실패 ' + kF) : '미적용 → 생성 → 저장', ran && !isRun && !kF && kOk === cOk, on('④'), avgT(rows, 'k'))}
  </div>`;
  const left = rows.filter(r => !['ok', 'dup'].includes(r.u.st) && r.c.st === 'ok').length;
  const outN = all.filter(r => r.x && r.x.kind === 'dup').length, naN = all.filter(r => r.x && r.x.kind === 'na').length;
  let head;
  if (isRun) {
    head = `<div class="msg"><b>${run.paused ? '잠깐 멈춤' : '진행 중'} · 탭 ${(run.tabs || []).length}개</b>
      <div class="tabs3">${(run.tabs || []).map(t => `<div><em>탭${t.no}</em>${t.lk ? `<span class="mono">${esc(t.lk)}</span><span class="st">${esc(t.step)}</span>` : `<span class="idle" style="grid-column:2/4">${esc(t.step)}</span>`}</div>`).join('')}</div>
      <span class="why">다른 일 하셔도 됩니다 · 작업용 브라우저 창만 건드리지 마세요</span></div>
      <div class="row"><button class="btn ${run.paused ? 'pri' : ''}" id="pause">${run.paused ? '이어서 하기' : '잠깐 멈춤'}</button><button class="btn ghost" id="stopRun">멈추기</button></div>`;
  } else if (!ran) {
    const t = [cChk && `확인필요 ${cChk}건`, outN && `중복 제외 ${outN}건`, naN && `대상 아님 ${naN}건`].filter(Boolean);
    head = `<div class="msg"><b>${T - cChk}건 준비됨</b><br>${t.length ? t.join(' · ') + '은 빼고 진행합니다' : '시작하면 끝까지 알아서 진행합니다'}</div>
      <div class="row"><button class="btn pri" id="runAll" style="padding:8px 16px" ${T - cChk ? '' : 'disabled'}>${ico('play')}업로드 시작</button>
      <label class="why" style="display:flex;gap:7px;align-items:center;cursor:pointer;margin-left:4px"><input type="checkbox" class="tg" id="optTest2" ${CFG && CFG.test_mode ? 'checked' : ''}>시험 모드</label></div>`;
  } else {
    head = `<div class="msg"><b>${left ? `남은 ${left}건` : '모두 끝났습니다'}</b><br>${left ? '실패·건너뜀을 다시 돌릴 수 있습니다' : '결과 엑셀이 작업 폴더에 있습니다'}</div>
      <div class="row">${left ? `<button class="btn pri" id="retry">${ico('redo')}남은 ${left}건 다시</button>` : ''}
      <label class="why" style="display:flex;gap:7px;align-items:center;cursor:pointer;margin-left:4px"><input type="checkbox" class="tg" id="optTest2" ${CFG && CFG.test_mode ? 'checked' : ''}>시험 모드</label></div>`;
  }
  const fill = rows.filter(r => r.m && r.m.length).length;
  const fix = rows.filter(r => r.c.st === 'chk').length, nf = rows.filter(r => ['fail', 'chk'].includes(r.n.st)).length, kf = kF;
  const tb = (n, t, col, attr) => n ? `<button ${attr}><b class="num" style="color:var(--${col})">${n}</b>${t} →</button>` : '';
  const todo = tb(revN, '수기검수', 'chk', 'data-f="rev"') + tb(outN, '중복 제외', 'fail', 'data-f="out"') + tb(fill, '빈칸 직접 넣기', 'chk', 'data-f="fix"') + tb(fix, '계약서 못 맞춤', 'chk', 'data-go="vault"') + tb(nf, '통지서 문제', 'fail', 'data-f="fail"') + tb(kf, '계산서 문제', 'fail', 'data-f="fix"');
  const doneN = uOk + uD;
  $('#steps').innerHTML = `<div class="card">${k2}<div class="kc actc">${head}</div></div>
    <div class="kfoot"><span class="num"><b style="color:var(--ink)">${doneN}</b> 저장 · ${uH} 대기 · ${T - doneN - uH} 남음</span>
      <div class="big"><i style="width:${T ? doneN / T * 100 : 0}%;background:var(--bar-done)"></i><i style="width:${T ? uH / T * 100 : 0}%;background:var(--bar-hold)"></i></div>
      <span class="num">${T ? Math.round(doneN / T * 100) : 0}%</span>
      <div class="tmline" id="tmline"></div>
      <div class="todo2">${todo ? '<span class="lab">지금 할 일</span>' + todo : `<span class="lab" style="color:var(--ok)">✓ 사람이 할 일이 없습니다</span>`}</div></div>`;
  renderTime();
  $('#runAll') && ($('#runAll').onclick = () => startRun());
  $('#retry') && ($('#retry').onclick = () => startRun(null, true));
  $('#optTest2') && ($('#optTest2').onchange = async e => { await saveCfg({test_mode: e.target.checked}); toast(e.target.checked ? '시험 모드 켬 — 저장 전에 물어봅니다' : '시험 모드 끔'); });
  $('#pause') && ($('#pause').onclick = () => act('pause', {on: !S.run.paused}));
  $('#stopRun') && ($('#stopRun').onclick = () => act('stop', {}, '지금 건을 마치고 멈춥니다'));
  $$('#steps [data-go]').forEach(b => b.onclick = () => go(b.dataset.go));
  $$('#steps [data-f]').forEach(b => b.onclick = () => { filter = b.dataset.f; renderAll(); });
}
// 걸린 시간 · 남은 예상 (진행 중엔 1초마다 갱신)
const ROUGH_SEC = 30;   // 올린 기록이 없을 때 건당 초 (대략)
function renderTime() {
  const el = $('#tmline'); if (!el) return;
  const run = S.run || {}, rows = S.rows.filter(r => !r.x), st = run.started || 0;
  const fin = rows.filter(r => r.t && r.t.at && st && r.t.at >= st);
  const per = avgT(fin.length ? fin : rows, 'all');
  const now = Date.now() / 1000, el2 = run.running ? now - st : (run.done_at && st ? run.done_at - st : 0);
  const b = t => `<b class="num">${t}</b>`;
  let h = '';
  if (run.running && st) {
    const left = Math.max(0, (run.total || 0) - fin.length);
    const rough = !fin.length && !per;   // 끝난 건도, 지난 기록도 없으면 건당 30초로 대략
    const eta = left * (fin.length ? el2 / fin.length : (per || ROUGH_SEC));
    const end = eta ? new Date((now + eta) * 1000) : null;
    h = `⏱ 경과 ${b(dur(el2))} · 끝난 ${b(fin.length + '건')}` + (per ? ` · 건당 평균 ${b(dur(per))}` : '') +
      (left ? ` · 남은 ${b(left + '건')} ` + (eta ? `예상 ${b(dur(eta))} (${String(end.getHours()).padStart(2, '0')}:${String(end.getMinutes()).padStart(2, '0')}쯤 끝)` + (rough ? ' (처음이라 대략)' : '') : '') : '');
  } else if (el2 && fin.length) {
    h = `⏱ 지난 실행 ${b(dur(el2))} · ${b(fin.length + '건')} · 건당 평균 ${b(dur(per))}`;
  } else if (per) {
    h = `⏱ 건당 평균 ${b(dur(per))}`;
  }
  if (!run.running) {   // 아직 안 올린 건이 있으면 지금 시작할 때 예상 시간
    const todo = rows.filter(r => stOf(r) === 'ready').length;
    if (todo) {
      const eta = todo * (per || ROUGH_SEC), end = new Date((now + eta) * 1000);
      h = `⏱ 이번에 ${b(todo + '건')} · 예상 약 ${b(dur(eta))} (지금 시작하면 ${String(end.getHours()).padStart(2, '0')}:${String(end.getMinutes()).padStart(2, '0')}쯤 끝)` + (per ? '' : ' (처음이라 대략)') + (h ? ' · ' + h.replace(/^⏱ /, '') : '');
    }
  }
  el.innerHTML = h;
}
setInterval(() => {
  if (!(S.run && S.run.running)) return;
  renderTime();
  $$('#rows tr[data-lk]').forEach(tr => { const r = S.rows.find(x => x.lk === tr.dataset.lk); if (r && stOf(r) === 'run') { const c = tr.querySelector('.tm'); if (c) c.textContent = rowTime(r, 'run'); } });
}, 1000);
async function startRun(lks, retry) {
  if (!S.browser) {
    modal(`<div class="mh"><div class="mi">${ico('link')}</div><div><h3>작업용 브라우저가 꺼져 있습니다</h3></div></div>
      <div class="mb"><div>「작업용 브라우저 열기」를 누르면 크롬(또는 엣지) 창이 뜹니다. 그 창에서 관리 사이트에 로그인한 뒤 다시 「업로드 시작」을 누르세요.</div></div>
      <div class="mf"><button class="btn" id="mCancel">닫기</button><button class="btn pri" id="mOk">작업용 브라우저 열기</button></div>`, () => openBrowser());
    return;
  }
  await act('start', {lks: lks || null, retry: !!retry}, d => `${d.n}건 시작합니다`);
}
async function openBrowser() {
  const m = await act('browser_open', {});
  if (m) toast(m);
}

function renderSeg(c) {
  const fs = [['all', '전체', c.all], ...(c.out ? [['out', '중복 제외', c.out]] : []), ...(c.na ? [['na', '대상 아님', c.na]] : []),
    ['fix', '확인필요', c.fix], ['fail', '실패', c.fail + c.skip], ['hold', '저장 대기', c.hold], ['done', '저장 끝', c.done + c.dup], ...(c.rev ? [['rev', '수기검수', c.rev]] : [])];
  $('#seg').innerHTML = fs.map(([k, t, n]) => `<button data-k="${k}" class="${filter === k ? 'on' : ''}">${t} <i class="num">${n}</i></button>`).join('');
  $$('#seg button').forEach(b => b.onclick = () => { filter = b.dataset.k; renderAll(); });
}
function visible() {
  return S.rows.filter(r => {
    const s = stOf(r);
    const okF = filter === 'all' || s === filter || (filter === 'done' && s === 'dup') || (filter === 'fail' && s === 'skip');
    return okF && (!q || [r.lk, r.dk, r.name, r.info].join(' ').includes(q));
  });
}
function renderRows() {
  const list = visible(), isRun = running();
  const dup = {}; S.rows.forEach(r => dup[r.dk] = (dup[r.dk] || 0) + 1);
  for (const lk of [...picked]) if (!S.rows.find(r => r.lk === lk)) picked.delete(lk);
  $('#rows').innerHTML = list.map(r => {
    const s = stOf(r), iss = issues(r);
    return `<tr data-lk="${esc(r.lk)}" class="${selected === r.lk ? 'sel' : ''} ${picked.has(r.lk) ? 'picked' : ''} ${iss.length ? 'hasSub' : ''} ${r.x ? (r.x.kind === 'na' ? 'na' : 'out') : ''}">
    <td><input type="checkbox" class="cb rs" data-lk="${esc(r.lk)}" ${picked.has(r.lk) ? 'checked' : ''} ${isRun ? 'disabled' : ''}></td>
    <td>${pill(s)}${r.tab && s === 'run' ? ` <span class="why">탭${r.tab}</span>` : ''}</td><td class="k mono">${esc(r.lk)}</td>
    <td class="k mono">${esc(r.dk)}${dup[r.dk] > 1 ? ` <b style="color:var(--fail)">×${dup[r.dk]}</b>` : ''}</td><td class="k">${esc(r.name)}</td>
    <td class="k">${esc(r.info || '')}</td>
    <td class="k"><span class="f3" ${r.x ? 'style="opacity:.35"' : ''}>${fchip(r.n, '통지서', revOf(r).includes('n'))}${fchip(r.c, '계약서', revOf(r).includes('c'))}${fchip(r.k, '계산서', revOf(r).includes('k'))}</span></td>
    <td class="num tm">${rowTime(r, s)}</td>
    <td class="memo">${iss.length ? '' : esc(memo(r))}</td></tr>
    ${iss.length ? `<tr class="sub" data-lk="${esc(r.lk)}"><td colspan="9">${iss.map(([c, t, w]) => `<div class="issue ${c}"><b>${t}</b><span>${esc(w)}</span></div>`).join('')}</td></tr>` : ''}`;
  }).join('') || `<tr><td colspan="9" class="why" style="padding:28px;text-align:center">해당하는 건이 없습니다</td></tr>`;
  $$('#rows tr[data-lk]').forEach(tr => tr.onclick = e => { if (e.target.classList.contains('cb')) return; selected === tr.dataset.lk ? closeDrawer() : openDrawer(tr.dataset.lk); });
  $$('.rs').forEach(c => c.onchange = () => { c.checked ? picked.add(c.dataset.lk) : picked.delete(c.dataset.lk); renderRows(); });
  const all = $('#all');
  all.disabled = isRun || !list.length; all.checked = list.length && list.every(r => picked.has(r.lk));
  all.indeterminate = !all.checked && list.some(r => picked.has(r.lk));
  $('#shown').textContent = `${list.length}건 보는 중 / 전체 ${S.rows.length}건`;
  renderSel();
}
// 표의 「걸린 시간」: 끝난 건은 그 건 시간, 진행 중인 건은 지금까지 (1초마다 올라감)
function rowTime(r, s) {
  if (s === 'run' && r.t && r.t.t0) return dur(Date.now() / 1000 - r.t.t0) + ' …';
  return r.t && r.t.all ? dur(r.t.all) : '';
}
function renderSel() {
  const s = S.rows.filter(r => picked.has(r.lk));
  $('#selbar').hidden = !s.length; if (!s.length) return;
  const rt = s.filter(r => !r.x && !['ok', 'dup'].includes(r.u.st));
  $('#selbar').innerHTML = `<b class="num">${s.length}건 선택</b><span class="sep"></span>
    <button class="btn sm" id="selRun" ${rt.length && !running() ? '' : 'disabled'}>${ico('play')}이 건만 실행${rt.length ? ` ${rt.length}` : ''}</button>
    <button class="btn sm danger" id="selDel" ${running() ? 'disabled' : ''}>${ico('trash')}삭제</button><span class="sep"></span>
    <button class="btn sm ghost" id="selX">선택 해제</button>`;
  $('#selX').onclick = () => { picked.clear(); renderRows(); };
  $('#selRun').onclick = () => { startRun(rt.map(r => r.lk)); picked.clear(); };
  $('#selDel').onclick = askDelete;
}
function askDelete() {
  const s = S.rows.filter(r => picked.has(r.lk)); if (!s.length) return;
  const saved = s.filter(r => r.u.st === 'ok').length;
  modal(`<div class="mh"><div class="mi">${ico('trash')}</div><div><h3>선택한 ${s.length}건을 오늘 작업에서 삭제할까요?</h3><div class="why">${s.slice(0, 4).map(r => esc(r.lk)).join(', ')}${s.length > 4 ? ` 외 ${s.length - 4}건` : ''}</div></div></div>
    <div class="mb"><div>목록과 진행 상태에서 빠집니다. 신청 리스트 엑셀 원본과 계약서 보관함은 그대로입니다.</div>
    ${saved ? `<div style="color:var(--chk)">이미 관리 사이트에 저장한 ${saved}건은 전산에서 지워지지 않습니다 — 여기 목록에서만 빠집니다.</div>` : ''}
    <label class="opt"><input type="checkbox" class="cb" id="mFiles"><span>이 법조치키 폴더의 파일도 지우기<br><span class="why">받은 양도통지서·복사한 계약서 (휴지통으로)</span></span></label></div>
    <div class="mf"><button class="btn" id="mCancel">취소</button><button class="btn danger fill" id="mOk">${s.length}건 삭제</button></div>`,
    async m => {
      const files = m.querySelector('#mFiles').checked;
      const d = await act('delete_rows', {lks: s.map(r => r.lk), files});
      if (d) { picked.clear(); if (selected && s.find(r => r.lk === selected)) closeDrawer(); toast(`${d.n}건을 삭제했습니다${files ? ' · 폴더 파일은 휴지통으로' : ''}`, true); }
    });
}
function askReset() {
  if (!S.rows.length) return;
  modal(`<div class="mh"><div class="mi">${ico('reset')}</div><div><h3>오늘 작업을 초기화할까요?</h3><div class="why">${esc(S.list)} · ${S.rows.length}건</div></div></div>
    <div class="mb"><div>목록과 진행 상태를 비우고 처음 화면으로 돌아갑니다.${running() ? ' <b>돌아가는 작업은 멈춥니다.</b>' : ''} 계약서 보관함과 설정은 그대로입니다.</div>
    <label class="opt"><input type="checkbox" class="cb" id="mFiles"><span>오늘 날짜 작업 폴더도 지우기<br><span class="why">받은 통지서·계약서 복사본·결과 엑셀 (휴지통으로)</span></span></label></div>
    <div class="mf"><button class="btn" id="mCancel">취소</button><button class="btn danger fill" id="mOk">초기화</button></div>`,
    async m => { const files = m.querySelector('#mFiles').checked; picked.clear(); closeDrawer(true); filter = 'all'; await act('reset', {files}, '초기화했습니다'); });
}

/* 상세 */
function openDrawer(lk) { selected = lk; renderRows(); renderRP(); }
function closeDrawer(quiet) { selected = null; if (!quiet) renderRows(); renderRP(); }
function fill(t, r) { return String(t || '').replace(/\{법조치키\}/g, r.lk).replace(/\{채무자키\}/g, r.dk).replace(/\{채무자명\}/g, r.name || ''); }
function prof() { const ps = (CFG && CFG.profiles) || []; return ps[Math.min(Math.max(+CFG.prof_i || 0, 0), ps.length - 1)] || {img: '', tpl: '', name: ''}; }
function edRow(k, lab, v, r, hint) {
  const miss = (r.m || []).includes(lab);
  return `<dt>${lab}</dt><dd><input class="inp" data-ed="${k}" value="${esc(v ?? '')}" ${running() ? 'disabled' : ''} placeholder="${miss ? '비어 있음 — 직접 넣기' : ''}" style="padding:3px 8px;font-size:12.5px;${miss ? 'border-color:var(--chk)' : ''}">${hint ? `<span class="why" style="font-size:11.5px">${esc(hint)}</span>` : ''}</dd>`;
}
function renderRP() {
  const r = S.rows.find(x => x.lk === selected), rp = $('#rp');
  $('#scrim').classList.toggle('on', !!r); rp.classList.toggle('on', !!r); document.body.classList.toggle('dr', !!r);
  if (!r) return;
  const s = stOf(r), up = (CFG && CFG.up) || {}, gub = (CFG && CFG.gub) || {};
  const lab = {ok: '있음', run: '진행 중', chk: '확인필요', fail: '실패', wait: '대기', dup: '이미 있음', hold: '대기', skip: '안 함'};
  const slot = (o, name, g, from, step, key) => revOf(r).includes(key) ? `<div class="slot"><div class="thumb"><i class="t"></i><i></i><i></i><i style="width:70%"></i><i></i><i style="width:50%"></i></div>
    <div class="c"><div class="t"><b>${esc(name)}</b>${fchip(o, '', true)}</div><div class="from" style="color:var(--chk)">관리 사이트에 이미 있어 올리지 않음 — 직접 확인하세요</div></div></div>` : `<div class="slot ${o.st === 'ok' || o.st === 'dup' ? '' : 'miss'}"><div class="thumb ${o.st === 'ok' ? '' : 'no'}"><i class="t"></i><i></i><i></i><i style="width:70%"></i><i></i><i style="width:50%"></i></div>
    <div class="c"><div class="t"><b>${esc(name)}</b>${fchip(o, lab[o.st] || '대기')}</div>
    <div class="from">${step} · ${esc(from)} · 구분 「${esc(g)}」</div>${o.why && o.st !== 'ok' ? `<div class="from" style="color:var(--${o.st === 'fail' ? 'fail' : 'chk'})">${esc(o.why)}</div>` : ''}</div></div>`;
  const vis = visible(), idx = vis.findIndex(x => x.lk === r.lk);
  const p = prof();
  rp.innerHTML = `<div class="hd"><div><h2 class="mono">${esc(r.lk)}</h2><span class="why">${esc(r.name)} · ${esc(r.info || '')}</span></div><div class="r">${pill(s)}<button class="btn sm ghost" id="dx" title="닫기 (Esc)">✕</button></div></div>
    <div class="bd">
    <dl class="kv"><dt>채무자키</dt><dd class="mono">${esc(r.dk)}</dd>
    ${edRow('name', '채무자명', r.name, r)}${edRow('info', '매입정보', r.info, r)}${edRow('appr', '결재상태', r.appr == null ? '' : r.appr, r, r.appr == null ? '리스트에 칸 없음 → 진행' : '')}${edRow('amt', '청구금액', r.amt == null ? '' : Number(r.amt).toLocaleString(), r, '결과 엑셀에만 씀')}
    <dt>이미지 화면</dt><dd class="mono" style="font-size:11.5px;word-break:break-all">${esc(fill(p.img, r))}</dd>
    <dt>법조치 화면</dt><dd class="mono" style="font-size:11.5px;word-break:break-all">${esc(fill(p.tpl, r))}<br><span class="why" style="font-family:var(--f)">설정 「${esc(p.name)}」 주소로 만듦</span></dd></dl>
    ${r.x ? `<div class="issue ${r.x.kind === 'na' ? 'mute' : 'fail'}"><b>${r.x.kind === 'na' ? '대상 아님 ·' : '중복 제외 ·'}</b><span>${esc(r.x.why)}</span></div>` : ''}
    <div class="why" style="font-weight:700;color:var(--ink-2)">올리는 순서: 양도통지서 → 계약서 → 채권계산서${r.t && r.t.all ? ` <span style="font-weight:400">· ⏱ 지난번 ${dur(r.t.all)}</span>` : ''}</div>
    ${slot(r.n, up.n, gub.n, '이미지 화면 · ' + fill((CFG && CFG.notice_pat) || '', r), '② 받음', 'n')}
    ${slot(r.c, up.c, gub.c, r.c.file || '보관함에서 정해야 함', '① 보관함', 'c')}
    <div class="fld" style="grid-template-columns:120px minmax(0,1fr);padding:0"><label style="font-size:12px">이 건 계약서<small>자동 매칭 대신</small></label>
      <select class="inp" id="cfix" ${running() ? 'disabled' : ''}><option value="">자동 (채권사·차수로)</option>${(VAULT.files || []).map(v => `<option value="${esc(v.f)}" ${r.c_fix === v.f ? 'selected' : ''}>${esc(v.f)}</option>`).join('')}</select></div>
    ${slot(r.k, up.k, gub.k, '관리 사이트에서 생성 → 팝업 저장 (마지막)', '④ 생성', 'k')}
    <div><div class="why" style="font-weight:700;color:var(--ink-2);margin-bottom:6px">한 일</div>
    <div class="log" style="max-height:260px">${r.log.length ? r.log.map(([t, m]) => `<div><span>${esc(t)}</span>${esc(m)}</div>`).join('') : '<div class="why">아직 실행 전</div>'}</div></div>
    </div>
    <div class="ft">
      ${s === 'fix' && r.c.st === 'chk' && !(r.m || []).length ? '<button class="btn" data-go="vault">보관함에서 해결</button>' : ''}
      ${!r.x && !['done', 'dup', 'rev', 'run'].includes(s) ? `<button class="btn ${['fail', 'skip', 'fix'].includes(s) ? 'pri' : ''}" id="oneRun" ${running() ? 'disabled' : ''}>${ico('play')}이 건만 실행</button>` : ''}
      <button class="btn" id="oneDir">${ico('folder')}폴더</button>
      <span class="why num">${idx + 1} / ${vis.length} · <span class="kbd">↑</span><span class="kbd">↓</span></span>
    </div>`;
  $('#dx').onclick = () => closeDrawer();
  $$('#rp [data-go]').forEach(b => b.onclick = () => { closeDrawer(); go(b.dataset.go); });
  $('#oneRun') && ($('#oneRun').onclick = () => startRun([r.lk]));
  $('#oneDir').onclick = () => act('open_folder', {lk: r.lk});
  $$('#rp [data-ed]').forEach(i => i.onchange = () => act('edit_row', {lk: r.lk, field: i.dataset.ed, value: i.value}, '고쳤습니다'));
  $('#cfix').onchange = e => act('set_contract', {lk: r.lk, f: e.target.value || null}, e.target.value ? '이 건 계약서를 정했습니다' : '자동 매칭으로 돌렸습니다');
}
function moveSel(d) {
  const v = visible(); if (!v.length) return;
  const i = v.findIndex(r => r.lk === selected);
  openDrawer(v[Math.min(v.length - 1, Math.max(0, i < 0 ? 0 : i + d))].lk);
  const tr = $(`#rows tr[data-lk="${CSS.escape(selected)}"]`); tr && tr.scrollIntoView({block: 'nearest'});
}

/* ---------------------------------------------------------------- 보관함 */
async function loadVault() { try { VAULT = await call('vault_view'); } catch (e) { } renderVault(); }
function renderVaultNav() {
  const fixN = S.rows.filter(r => !r.x && r.c.st === 'chk').length;
  $('#navVault').textContent = fixN || (VAULT.files || []).length || '';
  $('#navVault').classList.toggle('warn', !!fixN);
}
function renderVault() {
  const use = {}; S.rows.forEach(r => { if (!r.x && r.c.st === 'ok') use[r.c.file] = (use[r.c.file] || 0) + 1; });
  const files = VAULT.files || [];
  $('#vaultCnt').textContent = files.length + '개';
  $('#vault').innerHTML = files.map(v => `<tr style="cursor:default"><td class="mono" style="font-size:12px"><a class="lnk" data-open="${esc(v.f)}">${esc(v.f)}</a></td>
    <td><input class="inp tagin" data-f="${esc(v.f)}" data-k="co" value="${esc(v.co)}" placeholder="채권사"></td>
    <td><input class="inp tagin r" data-f="${esc(v.f)}" data-k="rd" value="${esc(v.rd)}" placeholder="없음"></td>
    <td class="num">${use[v.f] ? use[v.f] + '건' : '<span class="why">—</span>'}</td>
    <td>${v.co ? '<span class="f ok">✓ 붙음</span>' : '<span class="f chk">채권사 비어 있음</span>'}</td>
    <td style="text-align:right"><button class="btn sm ghost" data-del="${esc(v.f)}">빼기</button></td></tr>`).join('')
    || '<tr><td colspan="6" class="why" style="padding:20px;text-align:center">아직 계약서가 없습니다 — PDF를 끌어다 놓으세요</td></tr>';
  $$('#vault input').forEach(x => x.onchange = async () => {
    const tr = x.closest('tr'), f = x.dataset.f;
    const co = tr.querySelector('[data-k="co"]').value.trim(), rd = tr.querySelector('[data-k="rd"]').value.trim();
    await act('vault_tags', {f, co, rd}, '꼬리표를 고쳤습니다 — 리스트와 다시 맞췄어요'); loadVault();
  });
  $$('#vault [data-del]').forEach(b => b.onclick = () => modal(`<div class="mh"><div class="mi">${ico('trash')}</div><div><h3>보관함에서 뺄까요?</h3><div class="why mono">${esc(b.dataset.del)}</div></div></div>
    <div class="mb"><div>보관함 폴더의 복사본만 지웁니다. 처음 넣은 원본 파일은 그대로입니다.</div></div>
    <div class="mf"><button class="btn" id="mCancel">취소</button><button class="btn danger fill" id="mOk">빼기</button></div>`,
    async () => { await act('vault_remove', {f: b.dataset.del}, '뺐습니다'); loadVault(); }));
  $$('#vault [data-open]').forEach(a => a.onclick = () => act('vault_open', {f: a.dataset.open}));
  // 못 맞춘 값
  const g = {};
  S.rows.filter(r => !r.x && r.c.st === 'chk').forEach(r => { const k = r.co + '|' + r.rd; (g[k] = g[k] || {c: r.c, rows: [], co: r.co, rd: r.rd}).rows.push(r); });
  const items = Object.values(g);
  $('#fixCard').hidden = !S.rows.length;
  $('#fix').innerHTML = items.length ? items.map(({c, rows, co, rd}, i) => `<div class="fixrow">
     <div><b>${esc(co || '(채권사 빈칸)')}${rd ? ' · ' + esc(rd) + '차' : ''}</b><div class="why num">${rows.length}건 · ${rows.slice(0, 6).map(r => esc(r.lk)).join(', ')}${rows.length > 6 ? ' …' : ''}</div></div>
     <div class="why" style="color:var(--ink-2)">${esc(c.why)}</div>
     <div class="acts">
       ${(c.cand || []).slice(0, 2).map(f => `<button class="btn sm pri" data-pick="${i}" data-file="${esc(f)}">${esc(f)}</button>`).join('')}
       <select class="inp" data-sel="${i}" style="width:auto;max-width:260px;padding:4px 8px"><option value="">계약서 고르기…</option>${files.map(v => `<option value="${esc(v.f)}">${esc(v.f)}</option>`).join('')}</select>
     </div></div>`).join('')
    : `<div class="why" style="color:var(--ok)">✓ 이번 리스트는 모두 맞췄습니다</div>`;
  const pick = async (i, f) => { const it = items[i]; if (!f) return; await act('pick_contract', {lk: it.rows[0].lk, f}, `${it.co} ${it.rd}차 → ${f} 로 정했습니다`); loadVault(); };
  $$('#fix [data-pick]').forEach(b => b.onclick = () => pick(+b.dataset.pick, b.dataset.file));
  $$('#fix [data-sel]').forEach(s => s.onchange = () => pick(+s.dataset.sel, s.value));
  // 다른 이름
  $('#alias').innerHTML = (VAULT.alias || []).map(([a, b], i) => `<div class="fixrow" style="grid-template-columns:minmax(0,1fr) auto"><div><b>${esc(a)}</b> = <b>${esc(b)}</b></div><div class="acts"><button class="btn sm ghost" data-ad="${i}">빼기</button></div></div>`).join('')
    || '<div class="why">없음</div>';
  $$('#alias [data-ad]').forEach(b => b.onclick = async () => { await act('alias_remove', {i: +b.dataset.ad}); loadVault(); });
  renderVaultNav(); renderHome();
}
$('#alAdd').onclick = async () => {
  const a = $('#alA').value.trim(), b = $('#alB').value.trim();
  if (!a || !b) { toast('두 이름을 모두 넣으세요', false, true); return; }
  await act('alias_add', {a, b}, '같은 회사로 묶었습니다'); $('#alA').value = $('#alB').value = ''; loadVault();
};

/* ---------------------------------------------------------------- 설정 */
const TOK = ['{법조치키}', '{채무자키}', '{채무자명}'];
const PF = [['img', '② 통지서 이미지 화면', '{채무자키}'], ['tpl', '③④ 법조치 화면', '{법조치키}']];
const SAMPLE = {lk: '164812', dk: '1234567', name: '김민수'};
function tplCheck(t, k) {
  if (!/^https?:\/\//.test(t || '')) return 'http:// 또는 https:// 로 시작해야 합니다';
  if (!t.includes('{채무자키}')) return '{채무자키} 자리가 없습니다';
  if (k === 'tpl' && !t.includes('{법조치키}')) return '{법조치키} 자리가 없습니다';
  return '';
}
function markTpl(t, r) {
  return esc(t).replace(/\{법조치키\}/g, `<u>${esc(r.lk)}</u>`).replace(/\{채무자키\}/g, `<u>${esc(r.dk)}</u>`).replace(/\{채무자명\}/g, `<u>${esc(r.name)}</u>`);
}
let EDIT = null;
function renderSet() {
  if (!CFG) return;
  if (INFO.merged) {
    $('#profs').closest('.card').hidden = true;
    $('#s_cdp_port').closest('.card').querySelectorAll('.fld').forEach((f, i) => { if (i < 3) f.hidden = true; });
    if (!$('#mergedNote')) $('#profs').closest('.card').insertAdjacentHTML('afterend', `<div class="card" id="mergedNote"><div class="bd why" style="line-height:1.7">채권 주소(1101·1102 …)와 작업용 브라우저(처음 열 주소·경로·연결 번호)는 압류추심과 같이 씁니다 — <a href="#" onclick="parent.hubGoView('settings');return false"><b>공통 설정</b></a>에서 바꾸세요.</div></div>`);
  }
  if (!cfgDirty || !EDIT) EDIT = JSON.parse(JSON.stringify(CFG));
  const c = EDIT, ex = S.rows[0] || SAMPLE;
  // 주소
  $('#profs').innerHTML = c.profiles.map((p, i) => `<div class="prof">
    <div class="nm"><input class="inp" data-pn="${i}" value="${esc(p.name)}"><small>${i === (+c.prof_i || 0) ? '● 지금 쓰는 채권' : ''}</small></div>
    <div class="tpl">${PF.map(([k, lab]) => { const bad = tplCheck(p[k], k); return `<div class="why" style="font-weight:700;color:var(--ink-2)">${lab}</div>
      <input class="inp mono" data-pt="${i}:${k}" value="${esc(p[k])}">
      <div class="urlprev ${bad ? 'bad' : ''}">${bad ? '⚠ ' + esc(bad) : markTpl(p[k], ex)}</div>`; }).join('')}
      <div class="tok">끼워 넣기 ${TOK.map(t => `<button data-t="${t}">${t}</button>`).join('')}</div></div>
    <div style="display:flex;gap:6px">${c.profiles.length > 1 ? `<button class="btn sm ghost" data-pd="${i}">빼기</button>` : ''}</div></div>`).join('')
    + `<div class="why" style="padding-top:10px">밑줄 = 건마다 바뀌는 자리 (예시 법조치키 ${esc(ex.lk)} · 채무자키 ${esc(ex.dk)}). 새 채권은 「+ 채권 추가」 후 주소 숫자(예: crm1101)만 바꾸면 됩니다.</div>`;
  let last = null;
  $$('[data-pn]').forEach(e => e.oninput = () => { c.profiles[e.dataset.pn].name = e.value; cfgDirty = true; });
  $$('[data-pt]').forEach(e => {
    e.onfocus = () => last = e;
    e.oninput = () => { const [i, k] = e.dataset.pt.split(':'); c.profiles[i][k] = e.value; cfgDirty = true; const pv = e.nextElementSibling, b = tplCheck(e.value, k); pv.className = 'urlprev' + (b ? ' bad' : ''); pv.innerHTML = b ? '⚠ ' + esc(b) : markTpl(e.value, ex); };
  });
  $$('.tok button').forEach(b => { b.onmousedown = e => e.preventDefault(); b.onclick = () => { const inp = last || b.closest('.tpl').querySelector('[data-pt]'); const a = inp.selectionStart ?? inp.value.length, z = inp.selectionEnd ?? a; inp.value = inp.value.slice(0, a) + b.dataset.t + inp.value.slice(z); inp.dispatchEvent(new Event('input')); inp.focus(); }; });
  $$('[data-pd]').forEach(b => b.onclick = () => { c.profiles.splice(+b.dataset.pd, 1); c.prof_i = Math.min(+c.prof_i || 0, c.profiles.length - 1); cfgDirty = true; renderSet(); });
  // 단순 칸
  for (const k of ['work_dir', 'folder_fmt', 'notice_pat', 'appr', 'login_url', 'browser_path', 'cdp_port', 'gap', 'timeout']) {
    const el = $('#s_' + k); el.value = c[k] ?? ''; el.oninput = () => { c[k] = el.value; cfgDirty = true; if (k === 'folder_fmt') fmtPrev(); };
  }
  for (const k of ['test_mode', 'auto_down', 'skip_dup', 'verify']) { const el = $('#s_' + k); el.checked = !!c[k]; el.onchange = () => { c[k] = el.checked; cfgDirty = true; }; }
  fmtPrev();
  // 올라갈 이름·구분
  const rowsU = [['c', '양수도계약서', '폴더 → 파일추가'], ['n', '양도통지서', '폴더 → 파일추가'], ['k', '채권계산서', '팝업 「파일명」 칸']];
  const opts = c.gub_opts || [];
  $('#upg').innerHTML = rowsU.map(([k, lab, sm]) => `<div class="fld"><label>${lab}<small>${sm}</small></label><input class="inp mono" data-up="${k}" value="${esc(c.up[k])}">
    <select class="inp" data-gub="${k}" title="파일구분">${[...new Set([...opts, c.gub[k]])].map(o => `<option ${o === c.gub[k] ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select></div>`).join('')
    + `<div class="fld"><label>파일구분 목록<small>쉼표로 구분</small></label><input class="inp" id="gubOpts" value="${esc(opts.join(', '))}"><span></span></div>
    <div class="why" style="padding-top:8px">계약서·통지서는 원본을 두고 폴더 안 복사본만 이 이름으로 바꿔 올립니다. 세 파일 모두 파일구분을 고른 뒤 [저장]해야 끝납니다.</div>`;
  $$('[data-up]').forEach(e => e.oninput = () => { c.up[e.dataset.up] = e.value; cfgDirty = true; });
  $$('[data-gub]').forEach(e => e.onchange = () => { c.gub[e.dataset.gub] = e.value; cfgDirty = true; });
  $('#gubOpts').onchange = e => { c.gub_opts = e.target.value.split(',').map(s => s.trim()).filter(Boolean); cfgDirty = true; renderSet(); };
  // 탭 수
  renderConc();
  // 칸 이름
  const CL = [['lk', '법조치키'], ['dk', '채무자키'], ['name', '채무자명'], ['info', '매입정보 (채권사+차수)'], ['appr', '결재상태'], ['amt', '청구금액 (결과 엑셀에만)']];
  const cv = v => Array.isArray(v) ? v.join(', ') : (v || '');
  $('#cols').innerHTML = CL.map(([k, lab]) => `<div class="fld"><label>${lab}</label><input class="inp" data-col="${k}" value="${esc(cv(c.cols[k]))}"><span></span></div>`).join('')
    + '<div class="why" style="padding-top:8px">리스트마다 머리글이 다르면 쉼표로 여러 이름을 적습니다. 못 찾으면 리스트를 넣을 때 칸을 직접 고르는 창이 뜨고, 고른 이름은 여기에 더해집니다.</div>';
  $$('[data-col]').forEach(e => e.oninput = () => { const a = e.value.split(',').map(x => x.trim()).filter(Boolean); c.cols[e.dataset.col] = a.length > 1 ? a : (a[0] || ''); cfgDirty = true; });
}
function renderConc() {
  const c = EDIT, n = +c.conc || 1;
  $('#concSeg').innerHTML = [1, 2, 3].map(k => `<button data-n="${k}" class="${n === k ? 'on' : ''}">${k}</button>`).join('');
  $$('#concSeg button').forEach(b => b.onclick = () => { c.conc = +b.dataset.n; cfgDirty = true; renderConc(); });
  $('#concNote').textContent = (c.test_mode ? '시험 모드에서는 1개로 돌아갑니다. ' : '') + (n > 1 ? '같은 아이디로 탭 여러 개가 되는지 전산에서 먼저 확인하세요' : '');
}
function fmtPrev() { const f = $('#s_folder_fmt').value; $('#fmtPrev').textContent = fill(f, S.rows[0] || SAMPLE); }
async function saveCfg(part) {
  try { CFG = await call('save_settings', {cfg: part}); await poll(true); return true; }
  catch (e) { toast(e.message, false, true); return false; }
}
$('#setSave').onclick = async () => {
  const c = EDIT;
  for (const p of c.profiles) { const b = tplCheck(p.img, 'img') || tplCheck(p.tpl, 'tpl'); if (b) { toast(`「${p.name}」 주소: ${b}`, false, true); return; } }
  c.cdp_port = parseInt(c.cdp_port) || 9262; c.gap = parseFloat(c.gap) || 0; c.timeout = parseFloat(c.timeout) || 20;
  if (await saveCfg(c)) { cfgDirty = false; EDIT = null; renderSet(); toast('저장했습니다'); }
};
$('#setReset').onclick = () => modal(`<div class="mh"><div class="mi">${ico('reset')}</div><div><h3>설정을 기본값으로 돌릴까요?</h3></div></div>
  <div class="mb"><div>주소·폴더·파일 이름이 처음 값으로 돌아갑니다. 계약서 보관함은 그대로입니다.</div></div>
  <div class="mf"><button class="btn" id="mCancel">취소</button><button class="btn danger fill" id="mOk">기본값으로</button></div>`,
  async () => { CFG = await call('reset_settings'); cfgDirty = false; EDIT = null; renderSet(); toast('기본값으로 돌렸습니다'); });
$('#addProf').onclick = () => { const c = EDIT, src = c.profiles[c.profiles.length - 1]; c.profiles.push({name: '새 채권', img: src.img, tpl: src.tpl}); cfgDirty = true; renderSet(); };
$('#diag').onclick = async () => {
  toast('진단 중… 작업용 브라우저에서 화면을 엽니다');
  const d = await act('diagnose', {});
  if (d) { info('진단을 저장했습니다', `<div class="mono" style="word-break:break-all">${esc(d.dir)}</div><div class="why">이 폴더를 압축하지 말고 캡처(png)와 구조(json)를 그대로 전달해 주시면 화면 맞춤을 고칠 수 있습니다.</div>`); act('open_path', {path: d.dir}); }
};
function renderProfSel() {
  if (!CFG) return;
  $('#profSel').innerHTML = CFG.profiles.map((p, i) => `<option value="${i}" ${i === (+CFG.prof_i || 0) ? 'selected' : ''}>${esc(p.name)}</option>`).join('')
    + (INFO.merged ? '<option value="__add">＋ 채권 추가·관리…</option>' : '');
  $('#profSel').disabled = running();
}
$('#profSel').onchange = async e => {
  if (e.target.value === '__add') { renderProfSel(); parent.hubOpenBooks && parent.hubOpenBooks(); return; }
  if (INFO.merged) { try { await parent.hubSetBook(+e.target.value); } catch (x) { toast(x.message, false, true); renderProfSel(); } return; } if (await saveCfg({prof_i: +e.target.value})) toast(CFG.profiles[CFG.prof_i].name + ' 주소로 바꿨습니다'); };

/* ---------------------------------------------------------------- 파일 넣기 */
async function loadList(path) {
  const d = await act('load_list', {path});
  if (d) afterList(d);
}
const FHELP = {lk: '꼭 필요', dk: '꼭 필요', name: '양도통지서 파일 찾기에 씀 · 없으면 건마다 직접', info: '계약서 맞추기에 씀 · 없으면 건마다 계약서 고르기',
  appr: '없으면 모든 건 진행 (승인요청인지 직접 확인)', amt: '결과 엑셀에만 씀'};
function mapModal(d) {
  const T = d.table || [];
  let hr = d.header_row || 0;
  const guess = (k, lab, head) => {
    if (d.idx && d.idx[k] != null && hr === d.header_row) return d.idx[k];
    const n = head.map(h => String(h || '').replace(/\s+/g, ''));
    let i = n.findIndex(h => h === lab); if (i >= 0) return i;
    const key = {lk: '법조치', dk: '채무자키', name: '채무자명', info: '매입', appr: '결재', amt: '청구'}[k];
    return n.findIndex(h => h.includes(key));
  };
  const draw = () => {
    const head = T[hr] || [], body = T.slice(hr + 1, hr + 4);
    const ncol = Math.max(head.length, ...body.map(r => r.length), 1);
    const letter = i => (i >= 26 ? String.fromCharCode(64 + Math.floor(i / 26)) : '') + String.fromCharCode(65 + (i % 26));
    const colName = i => `${letter(i)} · ${head[i] || '(머리글 없음)'}`;
    const ex = i => i >= 0 ? body.map(r => r[i] || '').filter(Boolean).slice(0, 2).join(' / ') : '';
    $('#mapBody').innerHTML = (d.fields || []).map(([k, lab]) => {
      const g = guess(k, lab, head), must = k === 'lk' || k === 'dk';
      return `<div class="fld" style="grid-template-columns:130px minmax(0,1fr) minmax(0,1fr)"><label>${lab}${must ? ' *' : ''}<small>${FHELP[k]}</small></label>
        <select class="inp" data-map="${k}">${must ? `<option value="-2" ${g < 0 ? 'selected' : ''}>골라 주세요</option>` : `<option value="-1" ${g < 0 ? 'selected' : ''}>없음 — 직접 넣기</option>`}${Array.from({length: ncol}, (_, i) => `<option value="${i}" ${i === g ? 'selected' : ''}>${esc(colName(i))}</option>`).join('')}</select>
        <span class="why mono" data-ex="${k}" style="font-size:11.5px;word-break:break-all">${esc(ex(g))}</span></div>`;
    }).join('');
    $$('#mapBody [data-map]').forEach(sel => sel.onchange = () => { $(`#mapBody [data-ex="${sel.dataset.map}"]`).textContent = ex(+sel.value); });
  };
  modal(`<div class="mh"><div class="mi">${ico('xls')}</div><div><h3>신청 리스트 칸을 직접 골라 주세요</h3><div class="why">${esc(d.name)} — 머리글 이름이 설정과 달라 자동으로 못 찾은 칸이 있습니다. 고른 이름은 기억해서 다음부터는 바로 엽니다.</div></div></div>
    <div class="mb"><div class="fld" style="grid-template-columns:130px minmax(0,1fr)"><label>머리글 줄<small>칸 이름이 적힌 줄</small></label>
      <select class="inp" id="mapHr">${T.slice(0, 20).map((r, i) => `<option value="${i}" ${i === hr ? 'selected' : ''}>${i + 1}번째 줄: ${esc(r.filter(Boolean).slice(0, 6).join(' | '))}</option>`).join('')}</select></div>
      <div id="mapBody"></div></div>
    <div class="mf"><button class="btn" id="mCancel">취소</button><button class="btn pri" id="mOk">이 칸으로 읽기</button></div>`,
    async () => {
      const idx = {}; $$('#mapBody [data-map]').forEach(sel => idx[sel.dataset.map] = +sel.value);
      if (idx.lk < 0 || idx.dk < 0) { toast('법조치키·채무자키 칸은 꼭 골라 주세요', false, true); setTimeout(() => mapModal(d), 50); return; }
      if (idx.lk === idx.dk) { toast('법조치키와 채무자키는 다른 칸이어야 합니다', false, true); setTimeout(() => mapModal(d), 50); return; }
      const r = await act('load_list', {path: d.path, header_row: hr, idx});
      if (r) afterList(r);
    });
  $('#modal').style.width = 'min(780px, calc(100vw - 32px))';
  $('#mapHr').onchange = e => { hr = +e.target.value; draw(); };
  draw();
}
function afterList(d) {
  if (d.need_map) { mapModal(d); return; }
  $('#modal').style.width = '';
  filter = 'all'; picked.clear(); selected = null;
  toast(`${d.n}건을 읽었습니다`);
  if (d.dup && d.dup.length) {
    info(`중복 법조치 ${d.dup.length}건은 빼 두었습니다`, `<div>한 채무자키에 법조치키가 2건 이상이면 실행·업로드하지 않습니다. 신청 리스트를 고친 뒤 다시 넣어 주세요.</div>
      <div class="tw2" style="max-height:260px;overflow:auto"><table><thead><tr><th>채무자키</th><th>법조치키</th><th>채무자</th></tr></thead><tbody>
      ${d.dup.map(x => `<tr><td class="mono">${esc(x.dk)}</td><td class="mono">${esc(x.lk)}</td><td>${esc(x.name)}</td></tr>`).join('')}</tbody></table></div>`);
  } else if (d.need_fill) {
    info(`빈칸이 있는 ${d.need_fill}건은 직접 넣어 주세요`, `<div>채무자명이 비어 있으면 양도통지서를 찾을 수 없어 그 건은 「확인필요」로 둡니다. 행을 누르면 오른쪽 상세 창에서 바로 넣을 수 있습니다.</div>`);
  }
}
window.onDropped = res => {
  $$('.drop,.vdrop').forEach(d => d.classList.remove('over'));
  if (res.list) { if (res.list.ok) afterList(res.list.data); else toast(res.list.error, false, true); }
  if (res.vault) { if (res.vault.ok) { const a = res.vault.data.added.length; toast(`계약서 ${a}개를 보관함에 넣었습니다` + (res.vault.data.skipped.length ? ` · PDF 아님 ${res.vault.data.skipped.length}개 뺌` : '')); loadVault(); } else toast(res.vault.error, false, true); }
  poll(true);
};
// 끌어다 놓기: 앱 창에서는 프로그램이 경로를 받아 처리(onDropped). 여기서는 기본 동작(파일 열림)만 막는다.
['dragover', 'drop'].forEach(ev => document.addEventListener(ev, e => { e.preventDefault(); }));
['#dropList', '#vaultDrop'].forEach(id => {
  const el = $(id);
  el.addEventListener('dragenter', () => el.classList.add('over'));
  el.addEventListener('dragleave', e => { if (!el.contains(e.relatedTarget)) el.classList.remove('over'); });
  el.addEventListener('drop', () => { if (BROWSER_MODE) { el.classList.remove('over'); toast('이 화면에서는 끌어다 놓기가 안 됩니다 — 경로를 붙여넣어 주세요', false, true); } });
});
$('#pickList').onclick = async () => {
  if (BROWSER_MODE) { $('#pathList').hidden = false; $('#pathList input').focus(); return; }
  const d = await act('pick_list', {}); if (d) afterList(d);
};
$('#pathList button').onclick = () => { const p = $('#pathList input').value.trim().replace(/^"|"$/g, ''); if (p) loadList(p); };
$('#vaultPick').onclick = async () => {
  if (BROWSER_MODE) { $('#pathVault').hidden = false; $('#pathVault input').focus(); return; }
  const d = await act('vault_pick', {}); if (d) { toast(`계약서 ${d.added.length}개를 넣었습니다`); loadVault(); }
};
$('#pathVault button').onclick = async () => {
  const ps = $('#pathVault input').value.split(/\n|;/).map(s => s.trim().replace(/^"|"$/g, '')).filter(Boolean);
  if (!ps.length) return;
  const d = await act('vault_add', {paths: ps}); if (d) { toast(`계약서 ${d.added.length}개를 넣었습니다`); loadVault(); }
};

/* ---------------------------------------------------------------- 작업량 분석 (작업 원장 → 일·주·월 · 칸별) */
const SG = {done: '저장 끝', rev: '수기검수', dup: '이미 올라감', fail: '실패', skip: '실패', fix: '확인필요', hold: '확인필요', out: '제외', na: '제외'};
const SG_ORDER = ['저장 끝', '수기검수', '이미 올라감', '확인필요', '실패', '제외'];
const ST_UNIT = [['day', '일'], ['week', '주'], ['month', '월']];
const ST_RANGE = {day: [[14, '최근 14일'], [31, '최근 31일'], [90, '최근 90일']], week: [[8, '최근 8주'], [13, '최근 13주'], [26, '최근 26주']],
  month: [[6, '최근 6개월'], [12, '최근 12개월'], [24, '최근 24개월']]};
const ST_METRIC = [['done', '처리 건수', '건', '저장까지 끝난 건 (저장 끝 · 수기검수 · 이미 올라감)'], ['all', '전체 건수', '건', '리스트에서 다룬 모든 건 (제외 포함)'],
  ['bad', '실패·확인필요', '건', '사람이 다시 봐야 했던 건'], ['docs', '올린 서류', '개', '관리 사이트에 올린 서류 수'],
  ['amt', '청구금액', '원', '처리한 건의 청구금액 합'], ['sec', '걸린 시간', '시간', '프로그램이 건마다 쓴 시간 합']];
const ST_FIX = [['', '결과별'], ['staff', '담당자'], ['co', '채권사 (매입정보)'], ['info', '매입정보 (차수까지)'], ['book', '채권'], ['appr', '결재상태'], ['who', '작업한 PC 사용자']];
const ST_COL = ['#1f3a8a', '#365abd', '#5f82d8', '#8fa9e6', '#bccdf2', '#7d8597', '#a9afbd', '#d3d7df'];
let STD = null, stUnit = 'week', stRange = '13', stMetric = 'done', stGroup = '', stPick = null;
const pad2 = n => String(n).padStart(2, '0');
const ymd = d => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
const dOf = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
function bucketOf(day, unit) {
  if (unit === 'day') return day;
  if (unit === 'month') return day.slice(0, 7);
  const d = dOf(day); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return ymd(d);   // 그 주 월요일
}
const bStart = (k, unit) => unit === 'month' ? k + '-01' : k;   // 단위 묶음 → 그 첫날
function bucketsBetween(from, to, unit) {
  const out = []; let d = dOf(bStart(bucketOf(from, unit), unit)); const end = bucketOf(to, unit);
  for (let i = 0; i < 1200; i++) {
    const k = bucketOf(ymd(d), unit); if (k > end) break; if (!out.includes(k)) out.push(k);
    if (unit === 'day') d.setDate(d.getDate() + 1); else if (unit === 'week') d.setDate(d.getDate() + 7); else d.setMonth(d.getMonth() + 1, 1);
  }
  return out;
}
function bLabel(k, unit, long) {
  if (unit === 'month') { const [y, m] = k.split('-'); return long ? `${y}년 ${+m}월` : `${y.slice(2)}.${m}`; }
  const d = dOf(k), md = `${d.getMonth() + 1}/${d.getDate()}`;
  if (unit === 'week') { const e = new Date(d); e.setDate(e.getDate() + 6); return long ? `${md}~${e.getMonth() + 1}/${e.getDate()} 주` : `${md}주`; }
  return long ? `${md} (${'일월화수목금토'[d.getDay()]})` : md;
}
function valOf(r, m) {
  const done = STD.done.includes(r.st);
  return m === 'done' ? +done : m === 'all' ? 1 : m === 'bad' ? +['fail', 'skip', 'fix', 'hold'].includes(r.st)
    : m === 'docs' ? (r.docs || 0) : m === 'amt' ? (done ? r.amt || 0 : 0) : m === 'sec' ? (r.sec || 0) / 3600 : 0;
}
// 담당자 칸: 사람이 고른 칸(설정 staff_col) → 「담당자」 → 「계좌담당자」 등 「담당」이 든 칸. 리스트마다 칸 이름이 달라도 건마다 있는 칸을 씀
function staffCands() {
  const all = (STD && STD.all_cols) || [], auto = all.filter(c => /담당/.test(c)).sort((a, b) => (a === '담당자' ? -1 : b === '담당자' ? 1 : a.length - b.length));
  return [...new Set([...(CFG && CFG.staff_col ? [CFG.staff_col] : []), ...auto])];
}
function staffOf(r) {
  const raw = r.raw || {};
  if (!Object.keys(raw).length) return '(예전 기록 — 리스트 칸 없음)';
  for (const c of staffCands()) if (raw[c]) return String(raw[c]);
  return '(빈 칸)';
}
function renderStaffPick() {
  const box = $('#stStaff'), all = (STD && STD.all_cols) || [], cs = staffCands(), used = cs.find(c => all.includes(c));
  box.hidden = stGroup !== 'staff';
  if (box.hidden) return;
  const how = CFG.staff_col && CFG.staff_col === used ? '직접 고름' : '자동으로 찾음';
  box.innerHTML = (used ? `<span class="why">담당자 칸: <b>「${esc(used)}」</b> (${how})</span>` : `<span class="why bad">리스트에서 담당자 칸을 찾지 못했습니다 — 어느 칸인지 골라 주세요</span>`)
    + `<select class="inp" id="stStaffSel"><option value="">${used ? '자동 (「담당」이 든 칸)' : '칸 고르기…'}</option>${all.map(c => `<option value="${esc(c)}"${CFG.staff_col === c ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select>`;
  $('#stStaffSel').onchange = async e => { if (await saveCfg({staff_col: e.target.value})) { toast(e.target.value ? `담당자 칸을 「${e.target.value}」로 정했습니다` : '담당자 칸을 자동으로 찾습니다'); renderStats(); } };
}
function groupOf(r, g) {
  if (!g) return SG[r.st] || '기타';
  if (g === 'staff') return staffOf(r);
  if (g === 'co') return r.co || r.info || '(빈 칸)';
  if (['info', 'book', 'appr', 'who'].includes(g)) return r[g] || '(빈 칸)';
  const v = (r.raw || {})[g.slice(4)]; return v === undefined || v === '' ? '(빈 칸)' : String(v);
}
const fmtV = (v, m) => m === 'amt' ? (v >= 1e8 ? (v / 1e8).toFixed(1).replace(/\.0$/, '') + '억' : v >= 1e4 ? Math.round(v / 1e4).toLocaleString() + '만' : Math.round(v).toLocaleString())
  : m === 'sec' ? (v < 10 ? v.toFixed(1) : Math.round(v).toLocaleString()) : Math.round(v).toLocaleString();
const pct = (a, b) => !b ? (a ? '새로' : '—') : `${a >= b ? '+' : ''}${Math.round((a - b) / b * 100)}%`;
const dCls = (a, b) => a > b ? 'up' : a < b ? 'down' : '';
async function loadStats() {
  try { STD = await call('stats_data', {}); } catch (e) { toast(e.message, false, true); return; }
  renderStats();
}
function stRangeDays() {
  const to = new Date(); let from;
  if (stRange === 'all') from = STD.first ? dOf(STD.first) : to;
  else if (stRange === 'custom') return [$('#stFrom').value || ymd(to), $('#stTo').value || ymd(to)];
  else { from = new Date(to); const n = +stRange;
    if (stUnit === 'day') from.setDate(from.getDate() - n + 1); else if (stUnit === 'week') from.setDate(from.getDate() - 7 * (n - 1)); else from.setMonth(from.getMonth() - n + 1, 1); }
  return [bStart(bucketOf(ymd(from), stUnit), stUnit), ymd(to)];   // 첫 주·첫 달은 그 첫날부터 (중간부터 세면 작게 보임)
}
function niceMax(v) { const e = Math.pow(10, Math.floor(Math.log10(v))), f = v / e; return ([1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(x => f <= x) || 10) * e; }
function renderStats() {
  if (!STD) return;
  // 조작 줄
  $('#stUnit').innerHTML = ST_UNIT.map(([k, t]) => `<button data-k="${k}" class="${stUnit === k ? 'on' : ''}">${t}</button>`).join('');
  $('#stMetric').innerHTML = ST_METRIC.map(([k, t, , h]) => `<button data-k="${k}" class="${stMetric === k ? 'on' : ''}" title="${esc(h)}">${t}</button>`).join('');
  const rg = ST_RANGE[stUnit];
  if (!['all', 'custom'].includes(stRange) && !rg.some(x => String(x[0]) === stRange)) stRange = String(rg[1][0]);
  $('#stRange').innerHTML = rg.map(([n, t]) => `<option value="${n}">${t}</option>`).join('') + '<option value="all">처음부터 전부</option><option value="custom">날짜 직접</option>';
  $('#stRange').value = stRange; $('#stDates').hidden = stRange !== 'custom';
  const gs = [...ST_FIX, ...STD.cols.filter(c => !['매입정보', '결재상태', '청구금액'].includes(c)).map(c => ['raw:' + c, c + ' (리스트 칸)'])];
  if (!gs.some(g => g[0] === stGroup)) stGroup = '';
  $('#stGroup').innerHTML = gs.map(([k, t]) => `<option value="${esc(k)}">${esc(t)}</option>`).join(''); $('#stGroup').value = stGroup;
  renderStaffPick();
  $$('#stUnit button').forEach(b => b.onclick = () => { stUnit = b.dataset.k; stPick = null; renderStats(); });
  $$('#stMetric button').forEach(b => b.onclick = () => { stMetric = b.dataset.k; renderStats(); });
  const all = STD.rows;
  $('#stSub').textContent = all.length ? `작업 원장 ${all.length.toLocaleString()}줄 · ${STD.first} ~ ${STD.last} · 리스트를 돌릴 때마다 쌓입니다` : '';
  $('#stEmpty').hidden = !!all.length; $('#stBody').style.display = all.length ? 'flex' : 'none';
  if (!all.length) { $('#stEmpty .bd').innerHTML = '<b>아직 쌓인 기록이 없습니다</b><span class="why">지급명령을 한 번 돌리면 그날부터 건마다 쌓입니다. 지난 작업 폴더에 결과 엑셀이 있으면 처음 켤 때 그것으로 채웁니다.</span>'; return; }
  const [from, to] = stRangeDays();
  if (stRange === 'custom') { $('#stFrom').value = from; $('#stTo').value = to; }
  const rows = all.filter(r => r.day >= from && r.day <= to);
  const bks = bucketsBetween(from, to, stUnit), M = ST_METRIC.find(x => x[0] === stMetric), unitW = {day: '일', week: '주', month: '달'}[stUnit];
  // 모으기: 무리 × 기간
  const tab = new Map(), tot = Object.fromEntries(bks.map(b => [b, 0]));
  rows.forEach(r => {
    const v = valOf(r, stMetric); if (!v && stMetric !== 'all') return;
    const g = groupOf(r, stGroup), b = bucketOf(r.day, stUnit);
    if (!tab.has(g)) tab.set(g, Object.fromEntries(bks.map(x => [x, 0])));
    if (b in tot) { tab.get(g)[b] += v; tot[b] += v; }
  });
  const sum = o => Object.values(o).reduce((a, b) => a + b, 0);
  let groups = [...tab.keys()].sort((a, b) => !stGroup ? SG_ORDER.indexOf(a) - SG_ORDER.indexOf(b) : sum(tab.get(b)) - sum(tab.get(a)));
  const shown = groups.length > 7 ? groups.slice(0, 7) : groups, rest = groups.slice(shown.length);
  const series = shown.map((g, i) => ({g, v: tab.get(g), c: ST_COL[i]}));
  if (rest.length) { const v = Object.fromEntries(bks.map(b => [b, rest.reduce((a, g) => a + tab.get(g)[b], 0)])); series.push({g: `그 밖 ${rest.length}가지`, v, c: ST_COL[7], rest}); }
  // 숫자 카드: 이번 단위 vs 직전 · 기간 합계 · 평균 · 가장 많았던 단위
  const cur = bks[bks.length - 1], prev = bks[bks.length - 2], T = sum(tot), work = bks.filter(b => tot[b] > 0);
  const best = bks.reduce((a, b) => tot[b] > (tot[a] || 0) ? b : a, bks[0]);
  // 이번 주·달이 아직 안 끝났으면 직전 주·달의 「같은 날까지」와 견줌 (한 달 전체와 견주면 늘 줄어 보임)
  const today = ymd(new Date()), open = cur === bucketOf(today, stUnit) && stUnit !== 'day';
  let prevSame = null;
  if (open && prev) {
    const off = (dOf(today) - dOf(bStart(cur, stUnit))) / 864e5, p0 = dOf(bStart(prev, stUnit));
    prevSame = rows.filter(r => bucketOf(r.day, stUnit) === prev && (dOf(r.day) - p0) / 864e5 <= off).reduce((a, r) => a + valOf(r, stMetric), 0);
  }
  const curLab = stUnit === 'day' ? '오늘' : stUnit === 'week' ? '이번 주' : '이번 달', prevLab = stUnit === 'day' ? '어제' : stUnit === 'week' ? '지난주' : '지난달';
  $('#stKpi').innerHTML = [
    [curLab + ` (${bLabel(cur, stUnit, true)})`, fmtV(tot[cur], stMetric) + ' ' + M[2], !prev ? '' : prevSame !== null ? `${prevLab} 같은 날까지 ${fmtV(prevSame, stMetric)} → <b class="${dCls(tot[cur], prevSame)}">${pct(tot[cur], prevSame)}</b> · ${prevLab} 전체 ${fmtV(tot[prev], stMetric)}`
      : `${prevLab} ${fmtV(tot[prev], stMetric)} → <b class="${dCls(tot[cur], tot[prev])}">${pct(tot[cur], tot[prev])}</b>`],
    ['기간 합계', fmtV(T, stMetric) + ' ' + M[2], `${bLabel(bks[0], stUnit, true)} ~ ${bLabel(cur, stUnit, true)} · ${bks.length}${unitW === '달' ? '개월' : unitW}`],
    [`${unitW === '달' ? '한 달' : unitW === '주' ? '한 주' : '하루'} 평균`, fmtV(work.length ? T / work.length : 0, stMetric) + ' ' + M[2], `작업한 ${unitW === '달' ? '달' : unitW} ${work.length}개 기준 (안 한 ${unitW} 빼고)`],
    [`가장 많았던 ${unitW}`, fmtV(tot[best] || 0, stMetric) + ' ' + M[2], best ? bLabel(best, stUnit, true) : '—'],
  ].map(([t, v, s]) => `<div class="card kp"><span class="lab">${t}</span><b class="num">${v}</b><span class="why">${s}</span></div>`).join('');
  // 그래프 (쌓은 막대) — 줄을 고르면 그 값만
  const vis = stPick ? series.filter(s => s.g === stPick) : series;
  const colT = Object.fromEntries(bks.map(b => [b, vis.reduce((a, s) => a + s.v[b], 0)]));
  const mx = niceMax(Math.max(1, ...Object.values(colT)) * 1.08), W = Math.max(640, ($('#stChart').clientWidth || 0) - 4, bks.length * 34), H = 230, P = {l: 52, r: 10, t: 14, b: 30};
  const bw = (W - P.l - P.r) / bks.length, step = Math.ceil(bks.length / Math.floor((W - P.l) / 64));
  const ticks = [0, .25, .5, .75, 1].map(f => mx * f);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">` +
    ticks.map(t => { const y = P.t + (H - P.t - P.b) * (1 - t / mx); return `<line x1="${P.l}" x2="${W - P.r}" y1="${y}" y2="${y}" class="gl"/><text x="${P.l - 6}" y="${y + 4}" class="ax" text-anchor="end">${fmtV(t, stMetric)}</text>`; }).join('');
  bks.forEach((b, i) => {
    let y = H - P.b; const x = P.l + i * bw + bw * .14, w = bw * .72;
    vis.forEach(s => { const h = (H - P.t - P.b) * s.v[b] / mx; if (h > 0) { y -= h; svg += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${s.c}"><title>${esc(bLabel(b, stUnit, true))} · ${esc(s.g)} ${fmtV(s.v[b], stMetric)}${M[2]}</title></rect>`; } });
    if (colT[b] > 0 && bw > 26) svg += `<text x="${x + w / 2}" y="${y - 4}" class="vl" text-anchor="middle">${fmtV(colT[b], stMetric)}</text>`;
    if (i % step === 0 || i === bks.length - 1) svg += `<text x="${x + w / 2}" y="${H - 10}" class="ax" text-anchor="middle">${esc(bLabel(b, stUnit))}</text>`;
  });
  $('#stChart').innerHTML = svg + '</svg>';
  $('#stChartT').textContent = `${unitW === '달' ? '월' : unitW}별 ${M[1]}`;
  $('#stChartH').textContent = (stPick ? `「${stPick}」만 보는 중` : M[3]);
  $('#stLeg').innerHTML = series.map(s => `<span class="${stPick && stPick !== s.g ? 'off' : ''}" data-g="${esc(s.g)}"><i style="background:${s.c}"></i>${esc(s.g)}</span>`).join('');
  $$('#stLeg span').forEach(e => e.onclick = () => { stPick = stPick === e.dataset.g ? null : e.dataset.g; renderStats(); });
  // 표: 무리 × 기간 (최근이 오른쪽) + 합계 · 비중 · 직전 대비
  const gName = (gs.find(g => g[0] === stGroup) || ['', '결과별'])[1];
  $('#stTableT').textContent = `${gName.replace(/ \(.*\)$/, '')} × ${unitW === '달' ? '월' : unitW} — ${M[1]} (${M[2]})`;
  $('#stHead').innerHTML = `<tr><th class="g">${esc(gName.replace(/ \(.*\)$/, ''))}</th>${bks.map(b => `<th class="num">${esc(bLabel(b, stUnit))}</th>`).join('')}<th class="num s">합계</th><th class="num s">비중</th><th class="num s">${prev ? esc(bLabel(prev, stUnit)) + '→' + esc(bLabel(cur, stUnit)) + (open ? ' (진행 중)' : '') : '직전 대비'}</th></tr>`;
  const line = (name, v, c, cls) => { const s = sum(v); return `<tr class="${cls || ''}${stPick === name ? ' on' : ''}" data-g="${esc(name)}"><td class="g">${c ? `<i class="dot" style="background:${c}"></i>` : ''}${esc(name)}</td>${bks.map(b => `<td class="num${v[b] ? '' : ' z'}">${v[b] ? fmtV(v[b], stMetric) : '·'}</td>`).join('')}<td class="num s"><b>${fmtV(s, stMetric)}</b></td><td class="num s">${T ? Math.round(s / T * 100) : 0}%</td><td class="num s ${prev ? dCls(v[cur], v[prev]) : ''}">${prev ? pct(v[cur], v[prev]) : '—'}</td></tr>`; };
  $('#stRows').innerHTML = groups.map(g => { const s = series.find(x => x.g === g); return line(g, tab.get(g), s ? s.c : ST_COL[7], s ? '' : 'rest'); }).join('');
  $('#stFoot').innerHTML = line('합계', tot, '', 'tot');
  $$('#stRows tr').forEach(tr => tr.onclick = () => { const g = tr.dataset.g, s = series.find(x => x.g === g || (x.rest || []).includes(g)); stPick = stPick === s.g ? null : s.g; renderStats(); });
  window._stExport = () => ({title: `${M[1]} · ${$('#stTableT').textContent} · ${from} ~ ${to}`,
    head: [gName, ...bks.map(b => bLabel(b, stUnit, true)), '합계', '비중(%)'],
    body: [...groups.map(g => [g, ...bks.map(b => Math.round(tab.get(g)[b] * 100) / 100), Math.round(sum(tab.get(g)) * 100) / 100, T ? Math.round(sum(tab.get(g)) / T * 100) : 0]),
      ['합계', ...bks.map(b => Math.round(tot[b] * 100) / 100), Math.round(T * 100) / 100, 100]]});
}
window.addEventListener('resize', () => { if ($('#pg-stat').classList.contains('on')) renderStats(); });
$('#stRange').onchange = e => { stRange = e.target.value; renderStats(); };
$('#stFrom').onchange = $('#stTo').onchange = () => renderStats();
$('#stGroup').onchange = e => { stGroup = e.target.value; stPick = null; renderStats(); };
$('#stXls').onclick = () => window._stExport && act('stats_export', window._stExport(), p => '엑셀로 저장했습니다: ' + p.split(/[\\/]/).pop());

/* ---------------------------------------------------------------- 버튼·키 */
$$('#nav a').forEach(a => a.onclick = () => go(a.dataset.pg));
$$('[data-go3]').forEach(b => b.onclick = () => go(b.dataset.go3));
$('#theme').onclick = async () => { const dark = document.documentElement.dataset.theme !== 'dark'; document.documentElement.dataset.theme = dark ? 'dark' : ''; saveCfg({theme: dark ? 'dark' : 'light'}); };
$('#dataDir').onclick = () => act('open_data_dir');
$('#vaultDir').onclick = () => act('vault_open', {});
$('#resetBtn').onclick = askReset;
$('#openDay').onclick = $('#openDay2').onclick = () => act('open_folder', {});
$('#excel').onclick = () => act('save_results', {}, p => '결과 엑셀을 저장했습니다: ' + p.split(/[\\/]/).pop());
$('#brOpen').onclick = $('#brOpen0').onclick = openBrowser;
$('#q').oninput = e => { q = e.target.value.trim(); renderRows(); };
$('#all').onchange = e => { visible().forEach(r => e.target.checked ? picked.add(r.lk) : picked.delete(r.lk)); renderRows(); };
$('#scrim').onclick = () => closeDrawer();
document.addEventListener('keydown', e => {
  if (e.target.matches('input,select,textarea')) return;
  if ($('#mbg').classList.contains('on')) { if (e.key === 'Escape') $('#mbg').classList.remove('on'); return; }
  if (!$('#pg-work').classList.contains('on') || !S.rows.length) return;
  if (e.key === 'Escape') closeDrawer();
  else if (e.key === 'ArrowDown') { e.preventDefault(); moveSel(1); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); moveSel(-1); }
  else if (e.key === 'Enter' && !selected) { const v = visible(); v.length && openDrawer(v[0].lk); }
});

/* ---------------------------------------------------------------- 주기적으로 상태 받기 */
let polling = false;
async function poll(force) {
  if (polling && !force) return;
  polling = true;
  try {
    const st = await call('state', {since: force ? -1 : rev});
    if (st.rows) {
      const wasRun = running();
      S = st; rev = st.rev;
      // 고친 설정을 다른 화면에서 쓰도록 최신 설정도 받는다 (편집 중이면 건드리지 않음)
      renderAll();
      if (wasRun && !running() && S.run.result) toast('끝났습니다 — 결과 엑셀을 작업 폴더에 저장했습니다');
      if ($('#pg-vault').classList.contains('on') && !document.activeElement.closest('#pg-vault input,#pg-vault select')) renderVault();
    }
  } catch (e) { $('#miniT').textContent = '연결 끊김'; }
  finally { polling = false; }
}
/* 통합 화면에서 부름 */
window.hubGo = pg => go(['work', 'hist', 'stat', 'vault', 'set'].includes(pg) ? pg : 'work');
window.hubRefresh = async () => { try { INFO = await call('info', {}); CFG = INFO.cfg; renderAll(); if ($('#pg-set').classList.contains('on')) renderSet(); } catch (e) {} };
window.hubListLoaded = res => window.onDropped(res);
window.hubRoute = () => (($$('#nav a.on')[0] || {}).dataset || {}).pg || 'work';
async function boot() {
  await waitApi();
  try {
    INFO = await call('info', {mode: BROWSER_MODE ? 'browser' : 'app'});
    CFG = INFO.cfg; VAULT = INFO.vault; S = INFO.state; rev = S.rev;
    document.documentElement.dataset.theme = ((EMBED && parent.hubTheme) ? parent.hubTheme() : CFG.theme) === 'dark' ? 'dark' : '';
    $('#ver').textContent = 'v' + INFO.version + (BROWSER_MODE ? ' · 브라우저 화면' : '');
  } catch (e) { toast(e.message, false, true); }
  const d = new Date(); $('#today').textContent = `${d.getMonth() + 1}월 ${d.getDate()}일 (${'일월화수목금토'[d.getDay()]})`;
  renderAll(); renderVault();
  setInterval(poll, 700);
}
boot();
