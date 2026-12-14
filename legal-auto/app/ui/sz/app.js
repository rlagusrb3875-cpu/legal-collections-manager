/* 압류추심 검수 — 화면 (v2.1 시안을 실제 기능에 연결) */
'use strict';
(() => {
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const MODE = new URLSearchParams(location.search).get('mode') === 'browser' ? 'browser' : 'app';
const EMBED = new URLSearchParams(location.search).get('embed') === '1';   // 법조치 자동화(통합) 안에 들어가 있음
if (EMBED) document.body.classList.add('embed');
function rawCall(name, args) {
  if (EMBED) return parent.hubRaw('sz.' + name, args);
  if (MODE === 'browser') return fetch('/api', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name, args})}).then(r => r.json());
  return window.pywebview.api.call(name, args || {});
}
async function api(name, args) { const r = await rawCall(name, args); if (!r || !r.ok) throw new Error((r && r.error) || '알 수 없는 오류'); return r.data; }
window.api = api;
const safe = fn => Promise.resolve().then(fn).catch(e => toast(e.message));

let INFO = null, UI = {}, CFG = {}, ROWS = [], REV = -1, LOGN = 0, RUN = {running: false};
const STAGES = ['화면', '초본', '정본', '제3채무자·등기부', '판정·저장'];
const TCOL = ['var(--t1)', 'var(--t2)', 'var(--t3)', 'var(--t4)'];
const pillCls = {'정상': 'p-ok', '불일치': 'p-ng', '확인필요': 'p-chk', '오류': 'p-err'};
let st = {filter: '전체', etype: null, q: '', sort: {k: null, dir: 1}, page: 1, checked: new Set(), cell: null, cellEnd: null, open: null, view: []};

/* 공통 */
let undoFn = null;
function toast(m, undo) { $('#toastT').textContent = m; undoFn = undo || null; $('#toastU').hidden = !undo; const t = $('#toast'); t.classList.add('on'); clearTimeout(t._t); t._t = setTimeout(() => t.classList.remove('on'), undo ? 6000 : 2600); }
$('#toastU').onclick = () => { const f = undoFn; undoFn = null; $('#toast').classList.remove('on'); f && safe(f); };
let modalOk = null;
function ask(title, text, okLabel, fn, extra) { $('#mT').textContent = title; $('#mP').textContent = text; $('#mX').innerHTML = extra || ''; $('#mOk').textContent = okLabel; modalOk = fn; $('#modal').hidden = false; $('#mOk').focus(); }
$('#modal').addEventListener('click', e => { if (e.target.dataset.close) $('#modal').hidden = true; });
$('#mOk').onclick = () => { $('#modal').hidden = true; modalOk && safe(modalOk); };
function copyText(text, what) {
  const ok = () => toast(`복사됨: ${what} — 엑셀에 붙여넣으세요`);
  const fb = () => { const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) { toast('복사가 막혀 있습니다'); } ta.remove(); };
  try { navigator.clipboard.writeText(text).then(ok, fb); } catch (e) { fb(); }
}
function applyLook() { document.documentElement.dataset.theme = (EMBED && parent.hubTheme) ? parent.hubTheme() : (UI.theme || 'light'); document.body.style.fontSize = UI.font + 'px'; document.documentElement.style.setProperty('--pad-row', UI.density + 'px'); }
const mmss = s => { s = Math.round(s || 0); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };

/* 결과 표 */
const COLDEF = [{k: 'no', t: '#'}, {k: 'key', t: '법조치키', sort: 1}, {k: 'dkey', t: '채무자키', sort: 1}, {k: 'who', t: '채무자'}, {k: 'status', t: '결과', sort: 1}, {k: 'issues', t: '확인필요/불일치 항목'}, {k: 'time', t: '소요', sort: 1}, {k: 'act', t: '조치'}];
const SPLIT_HIDE = ['who', 'time'];  // 상세를 연 동안 접는 칸 (조치 칸이 화면 밖으로 밀리지 않게)
const vis = () => COLDEF.filter(c => (!(c.k in (UI.cols || {})) || UI.cols[c.k]) && !(document.body.classList.contains('split') && SPLIT_HIDE.includes(c.k)));
const sumT = r => r.sec || 0;
const isPartial = r => r.partial && (r.partial.flag || r.partial.part || r.partial.need);  // 일부금 청구 건 + 일부금 청구 대상 건
function txt(r, k, i) {
  switch (k) {
    case 'no': return String(i + 1); case 'key': return r.key; case 'dkey': return r.debtor_key || ''; case 'who': return r.name; case 'status': return r.status;
    case 'issues': return r.status === '오류' ? '[처리 오류] ' + r.error : r.summary;
    case 'time': return sumT(r) + '초'; case 'act': return r.status === '정상' ? '' : r.done ? '조치 완료' : '미조치';
  }
}
function filtered() {
  let rs = ROWS.slice();
  if (st.filter === '일부금') rs = rs.filter(isPartial);
  else if (st.filter === '스캔본') rs = rs.filter(r => r.scan);
  else if (st.filter === '미조치') rs = rs.filter(r => r.status !== '정상' && !r.done);
  else if (st.filter === '바로 고침') rs = rs.filter(r => fixTodo(r).length);
  else if (st.filter !== '전체') rs = rs.filter(r => r.status === st.filter);
  if (st.etype) rs = rs.filter(r => r.ng.concat(r.chk).includes(st.etype));
  if (st.q) { const q = st.q.toLowerCase(); rs = rs.filter(r => [r.key, r.debtor_key, r.name, r.summary, r.error, r.memo].join(' ').toLowerCase().includes(q)); }
  if (st.sort.k) {
    const k = st.sort.k, d = st.sort.dir, ord = {'오류': 0, '불일치': 1, '확인필요': 2, '정상': 3};
    const val = r => k === 'time' ? sumT(r) : k === 'status' ? ord[r.status] : k === 'dkey' ? (r.debtor_key || '') : r.key;
    rs.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * d);
  }
  return rs;
}
function renderChips() {
  const c = {'전체': 0, '정상': 0, '불일치': 0, '확인필요': 0, '오류': 0, '일부금': 0, '스캔본': 0, '미조치': 0};
  ROWS.forEach(r => { c['전체']++; c[r.status] = (c[r.status] || 0) + 1; if (isPartial(r)) c['일부금']++; if (r.scan) c['스캔본']++; if (r.status !== '정상' && !r.done) c['미조치']++; });
  const col = {'스캔본': 'var(--t3)', '전체': 'var(--ink-3)', '정상': 'var(--ok)', '불일치': 'var(--red)', '확인필요': 'var(--chk)', '오류': 'var(--err)', '일부금': 'var(--red)', '미조치': 'var(--blue)'};
  $('#chips').innerHTML = Object.keys(c).map(k => `<button type="button" class="kpi${st.filter === k ? ' on' : ''}" data-f="${k}" style="--c:${col[k]}"><span class="l" title="${k === '일부금' ? '청구내용에 「중 일부금」이 있는 건 + 차이가 기준 이상이라 일부금 청구 대상인 건' : k === '스캔본' ? '초본·정본을 OCR 로 읽은 건' : k}">${k}</span><span class="n">${c[k]}</span></button>`).join('')
    + (st.etype ? `<button type="button" class="kpi on x" data-x="1">항목: ${esc(st.etype)} ✕</button>` : '');
}
function tagsOf(r) {
  if (r.status === '오류') return `<span class="err-txt">처리 오류 · ${esc(r.error)}</span>`;
  const tag = (n, cls, extra) => `<button type="button" class="etag ${cls}" data-tag="${esc(n)}" title="「${esc(n)}」 건만 보기">${esc(n)}${extra || ''}</button>`;
  const pd = n => n.startsWith('9.') && r.partial && r.partial.diff != null ? ` (${(r.partial.diff > 0 ? '+' : '') + r.partial.diff.toLocaleString()}원)` : '';
  const t = r.ng.map(n => tag(n, '', pd(n))).concat(r.chk.map(n => tag(n, n.startsWith('9.') ? 'p' : 'c', pd(n))));
  if (!t.length) return '<span class="muted">—</span>';
  return `<div class="etags">${t.join('')}</div>`;  // 말줄임 없이 모두 (줄바꿈)
}
function renderTable() {
  const cols = vis();
  $('#thr').innerHTML = `<th style="width:34px"><input type="checkbox" class="cb" id="cbAll" aria-label="전체 선택"></th>` + cols.map(c => `<th${c.sort ? ` class="sort" data-k="${c.k}"` : ''}>${c.t}${c.sort ? `<span class="ar">${st.sort.k === c.k ? (st.sort.dir > 0 ? '↑' : '↓') : '↕'}</span>` : ''}</th>`).join('') + `<th style="width:40px"></th>`;
  const rs = filtered(), per = +UI.per || 20, pages = Math.max(1, Math.ceil(rs.length / per));
  if (st.page > pages) st.page = pages;
  const off = (st.page - 1) * per, view = rs.slice(off, off + per); st.view = view; st.off = off;
  if (!ROWS.length) $('#tb').innerHTML = `<tr><td colspan="${cols.length + 2}"><div class="empty"><b>검수 결과가 없습니다</b><span>[작업용 브라우저 열기]로 전산에 로그인 → [목록 엑셀 선택]으로 신청 리스트를 그대로 고른 뒤 [검수 시작]</span></div></td></tr>`;
  else $('#tb').innerHTML = view.map((r, ri) => {
    const tt = Object.values(r.time).reduce((a, b) => a + b, 0) || 1;
    const cell = (c, ci) => { let h; switch (c.k) {
      case 'no': h = `<span class="muted num">${off + ri + 1}</span>`; break;
      case 'key': h = `<span class="key">${esc(r.key)}</span>`; break;
      case 'dkey': h = r.debtor_key ? `<span class="key">${esc(r.debtor_key)}</span>` : '<span class="muted">—</span>'; break;
      case 'who': h = `<span class="who">${esc(r.name)}</span>`; break;
      case 'status': h = `<div class="st-cell"><span class="pill ${pillCls[r.status] || 'p-err'}">${esc(r.status)}</span>`
        + (r.checks && r.checks !== '전체' ? `<span class="part-badge" title="검수 항목: ${esc(r.checks)}">일부</span>` : '')
        + (r.scan ? `<span class="part-badge scan" title="${esc(Object.entries(r.docs).map(([k, v]) => k + ': ' + v).join('\n'))}">스캔${r.rescued ? '·보정' : ''}</span>` : '')
        + (r.prev ? `<span class="prev" title="재검수 전 결과: ${esc(r.prev)}">전: ${esc(r.prev)}</span>` : '')
        + (fixTodo(r).length ? `<span class="fix-badge" title="${esc(fixTodo(r).map(x => x.what).join(' · '))}">✎ 바로 고침 ${fixTodo(r).length}</span>` : '') + '</div>'; break;
      case 'issues': h = tagsOf(r); break;
      case 'time': h = `<div style="display:flex;align-items:center;gap:8px"><div class="timebar" title="${STAGES.slice(0, 4).map(n => n + ' ' + (r.time[n] || 0) + '초').join(' · ')}">${STAGES.slice(0, 4).map((n, i) => `<span style="width:${(r.time[n] || 0) / tt * 100}%;background:${TCOL[i]}"></span>`).join('')}</div><span class="num muted">${sumT(r)}s</span></div>`; break;
      case 'act': h = r.status === '정상' ? '<span class="muted" style="font-size:11.5px">—</span>' : `<button type="button" class="done-tg${r.done ? ' y' : ''}" data-done="${esc(r.key)}">${r.done ? '조치 완료' : '미조치'}</button>`;
    } return `<td data-c="${ci}" data-r="${ri}" class="c-${c.k}">${h}</td>`; };
    return `<tr data-k="${esc(r.key)}" class="${st.open === r.key ? 'open' : ''}"><td><input type="checkbox" class="cb rowcb" ${st.checked.has(r.key) ? 'checked' : ''}></td>${cols.map(cell).join('')}<td><button type="button" class="icon-btn" data-del="${esc(r.key)}" title="이 결과 삭제"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/></svg></button></td></tr>`;
  }).join('') || `<tr><td colspan="${cols.length + 2}"><div class="empty">조건에 맞는 건이 없습니다. 필터를 풀어 보세요.</div></td></tr>`;
  $('#pgInfo').textContent = ROWS.length ? `${rs.length}건 중 ${rs.length ? off + 1 : 0}–${Math.min(off + per, rs.length)}` : '';
  $('#pg').innerHTML = pages > 1 ? `<button type="button" data-p="${st.page - 1}" ${st.page <= 1 ? 'disabled' : ''}>‹</button>` + Array.from({length: pages}, (_, i) => `<button type="button" data-p="${i + 1}" class="${i + 1 === st.page ? 'on' : ''}">${i + 1}</button>`).join('') + `<button type="button" data-p="${st.page + 1}" ${st.page >= pages ? 'disabled' : ''}>›</button>` : '';
  $('#cbAll').checked = view.length && view.every(r => st.checked.has(r.key));
  $('#cbAll').onchange = e => { view.forEach(r => e.target.checked ? st.checked.add(r.key) : st.checked.delete(r.key)); renderTable(); };
  $$('th.sort').forEach(th => th.onclick = () => { const k = th.dataset.k; st.sort = st.sort.k === k ? {k, dir: -st.sort.dir} : {k, dir: 1}; st.cell = null; renderTable(); });
  paintCells(); $('#bulk').hidden = !st.checked.size; $('#bulkN').textContent = `${st.checked.size}건 선택`; renderChips();
}
function paintCells() {
  $$('#tb td[data-c]').forEach(td => td.classList.remove('sel', 'sel-t', 'sel-b', 'sel-l', 'sel-r'));
  if (!st.cell) return;
  const [r1, r2] = [st.cell[0], st.cellEnd[0]].sort((a, b) => a - b), [c1, c2] = [st.cell[1], st.cellEnd[1]].sort((a, b) => a - b);
  $$('#tb td[data-c]').forEach(td => { const r = +td.dataset.r, c = +td.dataset.c; if (r >= r1 && r <= r2 && c >= c1 && c <= c2) { td.classList.add('sel'); r === r1 && td.classList.add('sel-t'); r === r2 && td.classList.add('sel-b'); c === c1 && td.classList.add('sel-l'); c === c2 && td.classList.add('sel-r'); } });
}
function copyCells() {
  const cols = vis();
  if (!st.cell) { const rs = filtered(); copyText([cols.map(c => c.t).join('\t'), ...rs.map((r, i) => cols.map(c => txt(r, c.k, i)).join('\t'))].join('\n'), `표 전체 ${rs.length}행`); return; }
  const [r1, r2] = [st.cell[0], st.cellEnd[0]].sort((a, b) => a - b), [c1, c2] = [st.cell[1], st.cellEnd[1]].sort((a, b) => a - b);
  copyText(st.view.slice(r1, r2 + 1).map((r, i) => cols.slice(c1, c2 + 1).map(c => txt(r, c.k, st.off + r1 + i)).join('\t')).join('\n'), `${r2 - r1 + 1}행 × ${c2 - c1 + 1}열`);
}
let drag = false;
$('#tb').addEventListener('mousedown', e => { const td = e.target.closest('td[data-c]'); if (!td || e.target.closest('button,input')) return; const p = [+td.dataset.r, +td.dataset.c]; if (e.shiftKey && st.cell) st.cellEnd = p; else st.cell = st.cellEnd = p; drag = true; paintCells(); e.preventDefault(); });
$('#tb').addEventListener('mouseover', e => { if (!drag) return; const td = e.target.closest('td[data-c]'); if (td) { st.cellEnd = [+td.dataset.r, +td.dataset.c]; paintCells(); } });
document.addEventListener('mouseup', () => drag = false);
$('#tb').addEventListener('click', e => {
  if (e.shiftKey || e.target.closest('button,input')) return;
  const tr = e.target.closest('tr[data-k]');
  if (tr && st.cell && st.cell[0] === st.cellEnd[0] && st.cell[1] === st.cellEnd[1]) openDrawer(tr.dataset.k);
});
$('#tb').addEventListener('dblclick', e => { const tr = e.target.closest('tr[data-k]'); if (tr && !e.target.closest('button,input')) openDrawer(tr.dataset.k); });
$('#tb').addEventListener('click', e => {
  const tg = e.target.closest('[data-tag]');
  if (tg) { st.etype = tg.dataset.tag; st.page = 1; st.cell = null; renderTable(); toast(`「${tg.dataset.tag}」 건만 봅니다 — 위 숫자 칸 옆 ✕로 풀기`); return; }
  const d = e.target.closest('[data-done]'); if (d) { const r = ROWS.find(x => x.key === d.dataset.done); safe(async () => { await api('set_done', {keys: [r.key], done: !r.done}); await refresh(true); toast(!r.done ? `${r.key} 미조치로 되돌림` : `${r.key} 조치 완료`); }); }
  const x = e.target.closest('[data-del]'); if (x) delRows([x.dataset.del]);
  const cb = e.target.closest('.rowcb'); if (cb) { const k = cb.closest('tr').dataset.k; cb.checked ? st.checked.add(k) : st.checked.delete(k); $('#bulk').hidden = !st.checked.size; $('#bulkN').textContent = `${st.checked.size}건 선택`; }
});
$('#chips').addEventListener('click', e => { const b = e.target.closest('.chip, .kpi'); if (!b) return; if (b.dataset.x) st.etype = null; else st.filter = b.dataset.f; st.page = 1; st.cell = null; renderTable(); });
$('#pg').addEventListener('click', e => { const b = e.target.closest('button[data-p]'); if (b && !b.disabled) { st.page = +b.dataset.p; st.cell = null; renderTable(); } });
$('#q').addEventListener('input', e => { st.q = e.target.value.trim(); st.page = 1; st.cell = null; renderTable(); });
$('#btnCopy').onclick = copyCells;
$('#bCopy').onclick = () => { const cols = vis(), rs = ROWS.filter(r => st.checked.has(r.key)); copyText(rs.map((r, i) => cols.map(c => txt(r, c.k, i)).join('\t')).join('\n'), `선택 ${rs.length}행`); };
$('#bClear').onclick = () => { st.checked.clear(); renderTable(); };
$('#bDone').onclick = () => safe(async () => { const k = ROWS.filter(r => st.checked.has(r.key) && r.status !== '정상').map(r => r.key); await api('set_done', {keys: k, done: true}); st.checked.clear(); await refresh(true); toast(`${k.length}건 조치 완료로 표시`); });
$('#bRe').onclick = () => { const k = [...st.checked]; st.checked.clear(); start('keys', k); };
$('#bDel').onclick = () => delRows([...st.checked]);
function delRows(keys) {
  if (!keys.length) return;
  ask(`검수 결과 ${keys.length}건 삭제`, `${keys.slice(0, 3).join(', ')}${keys.length > 3 ? ' 외' : ''}의 결과를 표와 결과 엑셀에서 지웁니다.`, '삭제', async () => {
    const r = await api('delete_results', {keys}); keys.forEach(k => st.checked.delete(k)); if (keys.includes(st.open)) closeDrawer(); await refresh(true);
    toast(`${keys.length}건 삭제됨`, async () => { await api('restore_results', {removed: r.removed}); await refresh(true); });
  });
}
function resetAll() {
  if (!ROWS.length) return toast('지울 결과가 없습니다');
  ask('검수 결과 초기화', `표의 결과 ${ROWS.length}건을 비웁니다. 결과 폴더의 엑셀은 지우지 않으며 [실행 기록]에서 다시 열 수 있습니다.`, '초기화', async () => { await api('reset_results'); st.checked.clear(); st.cell = null; closeDrawer(); await refresh(true); toast('결과를 비웠습니다'); });
}
$('#btnReset').onclick = resetAll;
$$('.tab').forEach(t => t.onclick = () => { $$('.tab').forEach(x => x.classList.toggle('on', x === t)); const lg = t.dataset.tab === 'log'; $('#resPane').hidden = lg; $('#logPane').hidden = !lg; });

/* 실행 */
function setRunning(on) {
  ['#btnStart', '#btnRetry', '#btnSingle', '#btnReset', '#btnPick'].forEach(s => $(s).disabled = on); $('#btnStop').disabled = !on;
  if (on !== setRunning.last) { setRunning.last = on; renderChecks(); }
}
const noChecks = () => !Object.values(CFG.checks || {}).some(Boolean);
function start(kind, keys) { if (noChecks()) return toast('켜진 검수 항목이 없습니다 — [검수 항목]에서 하나 이상 켜세요'); safe(async () => { await api('start', {kind, keys}); RUN.running = true; setRunning(true); poll(); }); }
$('#btnStart').onclick = () => {
  if (!INFO.list) return toast('먼저 [엑셀 선택]으로 검수 목록을 고르세요');
  if (ROWS.length) ask('새로 검수 시작', `${INFO.list.name} ${INFO.list.todo ?? INFO.list.count}건을 새 실행으로 검수합니다. 지금 표의 결과는 [실행 기록]에 남습니다.`, '시작', () => start('list'));
  else start('list');
};
$('#mOk').classList.add('danger');
$('#btnRetry').onclick = () => ROWS.some(r => r.status !== '정상') ? start('problems') : toast('다시 검수할 문제 건이 없습니다');
$('#btnSingle').onclick = () => start('single');
$('#btnStop').onclick = () => safe(() => api('stop'));
$('#btnBrowser').onclick = () => safe(async () => { toast(await api('browser_open')); setTimeout(checkBrowser, 2500); });
$('#btnPick').onclick = () => safe(async () => {
  let l;
  if (MODE === 'browser') { const p = prompt('검수 목록 엑셀 파일 경로'); if (!p) return; l = await api('load_list', {path: p.replace(/^"|"$/g, '')}); }
  else l = await api('choose_list');
  if (l) { INFO.list = l; renderList(); toast(`${l.name} · 이번에 ${l.todo}건` + (l.kind === 'raw' ? ` · 「${l.book}」 주소로 엽니다` : ' · URL 목록') + (l.na ? ` · 대상 아님(결재상태) ${l.na}건` : '') + (l.skipped ? ` · 채무자키 없는 ${l.skipped}건 뺌` : '') + (l.dups ? ` · 같은 법조치키 ${l.dups}건 한 번만` : '') + (l.ok && l.skip_ok ? ` · 이미 정상 ${l.ok}건 건너뜀` : '')); $('#listPop').hidden = false; }
});
$('#btnXlsx').onclick = () => safe(async () => { const ws = INFO.ws; if (!ws || !ws.xlsx) return toast('결과 엑셀이 아직 없습니다'); await api('open_path', {path: ws.xlsx}); });
$('#btnFolder').onclick = () => safe(async () => { await api('open_path', {path: INFO.ws ? INFO.ws.path : INFO.data_dir}); });
const dur = s => { s = Math.round(s || 0); if (s < 60) return s + '초'; const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60); return h ? `${h}시간 ${m}분` : `${m}분`; };
const endAt = s => { const d = new Date(Date.now() + s * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
function renderList() {
  const l = INFO.list;
  $('#listInfo').innerHTML = l ? `<b>${esc(l.name)}</b> · ${l.todo ?? l.count}건 <span class="kind">${l.kind === 'raw' ? '신청 리스트' : 'URL 목록'}</span>` : '목록 엑셀 선택';
  $('#btnPick').classList.toggle('ok', !!l);
  if (l && l.sample) $('#btnPick').title = '다른 목록 고르기 · 첫 건 주소: ' + l.sample;
  $('#btnListInfo').hidden = !l;
  const book = (CFG.case_urls || [])[+CFG.case_url_i || 0];
  $('#btnStart').innerHTML = l ? `<span>${l.kind === 'raw' && book ? `<span class="bk-pre">${esc(book.name)} · </span>` : ''}${l.todo ?? l.count}건 검수 시작</span>` : '검수 시작';
  renderListPop(); renderBook(); idleLine();
}
// 목록 자세히: 몇 건이 왜 빠졌는지 · 이번에 볼 건 · 예상 시간 · 처음 몇 줄
function renderListPop() {
  const l = INFO.list; if (!l) return;
  const row = (k, n, note) => `<div class="lp-row"><span>${k}</span><b>${n}건</b>${note ? `<em>${note}</em>` : ''}</div>`;
  $('#listPop').innerHTML = `<div class="ck-head"><b>${esc(l.name)}</b><span class="ck-sum">${l.kind === 'raw' ? '원래 신청 리스트 → 「' + esc(l.book) + '」 주소로 엶' : 'URL 목록 (붙은 주소 그대로)'}</span></div>
    <div class="lp-grid">${row('목록에서 읽은 건', l.count + (l.na || 0))}
      ${l.na ? row(`결재상태 「${esc(l.appr)}」 아님`, '−' + l.na, '대상 아님') : ''}
      ${l.skipped ? row('채무자키 없음', '−' + l.skipped, '주소를 못 만듦') : ''}
      ${l.dups ? row('같은 법조치키', '−' + l.dups, '한 번만') : ''}
      ${l.ok ? row('검수원장에 이미 정상', (l.skip_ok ? '−' : '') + l.ok, l.skip_ok ? '건너뜀' : '다시 봄') : ''}
      <div class="lp-row tot"><span>이번에 검수</span><b>${l.todo}건</b><em>${l.eta ? `예상 약 ${dur(l.eta)} (${endAt(l.eta)}쯤 끝 · 건당 ${l.avg}초)${l.rough ? ' — 처음이라 대략, 한 번 돌리면 정확해집니다' : ''}` : ''}</em></div></div>
    ${l.ok ? `<label class="lp-sw"><input type="checkbox" id="skipOk" ${l.skip_ok ? 'checked' : ''}> 검수원장에 이미 「정상」인 건 빼기 <span class="muted">(그때 켠 검수 항목이 지금 항목을 모두 포함할 때만)</span></label>` : ''}
    <table class="lp-tbl"><thead><tr><th>법조치키</th><th>채무자키</th><th>열 주소</th></tr></thead><tbody>${(l.preview || []).map(p => `<tr><td>${esc(p.key)}</td><td>${esc(p.dkey)}</td><td class="u">${esc(p.url)}</td></tr>`).join('')}</tbody></table>
    ${l.todo > (l.preview || []).length ? `<div class="muted">… 외 ${l.todo - l.preview.length}건</div>` : ''}
    ${l.na ? `<details><summary>대상 아님 ${l.na}건 보기</summary><div class="lp-na">${(l.na_rows || []).map(([k, d, a]) => `<span>${esc(k)} · ${esc(a)}</span>`).join('')}</div></details>` : ''}`;
  const sk = $('#skipOk'); if (sk) sk.onchange = () => safe(async () => { INFO.list = await api('set_skip_ok', {on: sk.checked}); renderList(); });
}
function idleLine() {
  const l = INFO.list;
  if (RUN.running || !l) return;
  if (!ROWS.length || RUN.n === undefined || !RUN.n) $('#pNow').textContent = `대상 ${l.todo ?? l.count}건` + (l.eta ? ` · 예상 약 ${dur(l.eta)} (지금 시작하면 ${endAt(l.eta)}쯤 끝)${l.rough ? ' (처음이라 대략)' : ''}` : '');
}
$('#btnListInfo').onclick = e => { e.stopPropagation(); const p = $('#listPop'); p.hidden = !p.hidden; $('#btnListInfo').setAttribute('aria-expanded', !p.hidden); };
document.addEventListener('click', e => { const p = $('#listPop'); if (!p.hidden && !e.target.closest('#listPop') && !e.target.closest('#btnListInfo')) p.hidden = true; });
// 채권(1101/1102): 원래 신청 리스트의 법조치 화면 주소 틀
function renderBook() {
  const urls = CFG.case_urls || [], i = +CFG.case_url_i || 0, sel = $('#selBook');
  sel.innerHTML = urls.map((u, k) => `<option value="${k}" ${k === i ? 'selected' : ''}>${esc(u.name || ('주소 ' + (k + 1)))}</option>`).join('')
    + (INFO.merged ? '<option value="__add">＋ 채권 추가·관리…</option>' : '');
  const url = INFO.list && INFO.list.kind === 'url';
  $('#bookWrap').classList.toggle('dim', !!url);
  $('#bookWrap').title = url ? 'URL 목록은 목록에 붙은 주소를 그대로 씁니다 (채권 선택은 원래 신청 리스트에만 쓰임)' : '원래 신청 리스트는 이 채권의 법조치 화면 주소로 엽니다';
}
$('#selBook').onchange = e => safe(async () => {
  if (e.target.value === '__add') { renderBook(); parent.hubOpenBooks && parent.hubOpenBooks(); return; }
  const r = await api('set_case_url', {i: +e.target.value}); CFG = r.cfg; if (r.list) INFO.list = r.list;
  renderList(); renderUrls(); toast(`채권 「${(CFG.case_urls[+CFG.case_url_i] || {}).name}」` + (INFO.list && INFO.list.kind === 'raw' ? ` 주소로 ${INFO.list.count}건을 엽니다` : ''));
});
/* 채권별 검수 양식 — {세무서}·{공소청} 자리에 이름, 「 / 」로 여러 모양, 비우면 「기본」 */
const FORM_F = [['tax_name', '세무서 — 제3채무자명 칸', 'dl-tax', '수성세무서'], ['tax_sogwan', '세무서 — 소관 칸', 'dl-sogwan', '수성세무서'], ['pros_name', '우체국·공소청 — 제3채무자명 칸', 'dl-pros', '대구광역공소청']];
/* 정해진 양식 (engine.FORM_PRESETS · form_preset_key 와 같은 규칙): 가온 / crm 번호 채권 */
const fSets = () => (CFG.form_sets && typeof CFG.form_sets === 'object') ? CFG.form_sets : (INFO.form_presets || {});
const presetKey = n => { const S = fSets(); for (const k of Object.keys(S)) if (k && k !== 'crm' && (n || '').includes(k)) return k;
  return 'crm' in S && /crm|\b\d{4}\b|^\d{4}/i.test(n || '') ? 'crm' : null; };
const setOf = book => { const s = ((CFG.book_forms || {})[book] || {}).set; if (s === '-') return null; return s && s in fSets() ? s : presetKey(book); };
const formAlts = t => String(t || '').split(/\s+\/\s+|\n/).map(x => x.trim()).filter(Boolean);
const formEx = (t, nm) => formAlts(t).map(x => x.replaceAll('{세무서}', nm).replaceAll('{공소청}', nm));
function formOf(book) {
  const forms = CFG.book_forms || {}, d = INFO.form_default || {}, base = Object.assign({}, d), own = Object.assign({}, forms[book] || {});
  if (book !== '기본') Object.entries(forms['기본'] || {}).forEach(([k, v]) => { if (v) base[k] = v; });
  const pk = book !== '기본' && setOf(book);
  if (pk) Object.entries(fSets()[pk] || {}).forEach(([k, v]) => { if (v) base[k] = v; });
  delete own.set;
  const eff = Object.assign({}, base); Object.entries(own).forEach(([k, v]) => { if (v) eff[k] = v; });
  if (eff.tax_sogwan === '-') eff.tax_sogwan = '';
  return {base, own, eff};
}
function renderForms() {
  if (!$('#formRows')) return;
  const urls = CFG.case_urls || [], cur = urls[CFG.case_url_i || 0];
  renderFormSets();
  const S = fSets(), sel = b => { const cur = ((CFG.book_forms || {})[b] || {}).set || '', auto = presetKey(b);
    return `<label class="fs-pick"><i>쓸 양식 묶음</i><select data-fset-book="${esc(b)}"><option value=""${!cur ? ' selected' : ''}>자동${auto ? ` (${esc(auto)})` : ' (없음 — 기본)'}</option>`
      + Object.keys(S).map(k => `<option value="${esc(k)}"${cur === k ? ' selected' : ''}>${esc(k)}</option>`).join('') + `<option value="-"${cur === '-' ? ' selected' : ''}>묶음 안 씀 (기본만)</option></select></label>`; };
  const books = [{name: '기본', label: '기본', sub: '따로 정하지 않은 채권'}].concat(urls.map(u => ({name: u.name, label: u.name, sub: '', pick: sel(u.name)})));
  $('#formRows').innerHTML = books.map(b => {
    const {base, own, eff} = formOf(b.name), hasOwn = Object.values(own).some(Boolean);
    return `<div class="formrow"><div class="who"><b>${esc(b.label)}</b>${b.sub ? `<span>${esc(b.sub)}</span>` : ''}${cur && cur.name === b.name ? '<span class="now">지금 채권</span>' : ''}${b.pick || ''}
      ${hasOwn && b.name !== '기본' ? `<div><button type="button" class="btn sm" data-form-clear="${esc(b.name)}">기본으로</button></div>` : ''}</div>` +
      FORM_F.map(([f, lab, dl, nm]) => {
        const ex = f === 'tax_sogwan' && !eff[f] ? '소관 칸은 보지 않음' : '예: ' + formEx(eff[f], nm).map(x => `<b>${esc(x)}</b>`).join(' 또는 ');
        const lines = v => formAlts(v).join('\n'), rows = Math.max(1, formAlts(own[f] || base[f]).length);
        return `<label><i>${lab}</i><textarea rows="${rows}" class="${own[f] ? 'own' : ''}" data-form-book="${esc(b.name)}" data-form-f="${f}" placeholder="${esc(lines(base[f]) || (f === 'tax_sogwan' ? '- (보지 않음)' : ''))}">${esc(lines(own[f]))}</textarea><span class="ex">${ex}${f === 'tax_sogwan' ? ' · 「-」 = 보지 않음' : ''}</span></label>`;
      }).join('') + '</div>';
  }).join('');
}
function renderFormSets() {
  const S = fSets();
  $('#formSets').innerHTML = Object.keys(S).length ? Object.entries(S).map(([k, s]) => `<div class="formrow fset"><div class="who"><input type="text" class="fs-name" data-fs-name="${esc(k)}" value="${esc(k)}" title="묶음 이름 — 채권 이름에 이 글자가 들어 있으면 저절로 이 묶음을 씀">
      <span>쓰는 채권: ${esc((CFG.case_urls || []).filter(u => setOf(u.name) === k).map(u => u.name).join(' · ') || '없음')}</span><div><button type="button" class="btn sm" data-fs-del="${esc(k)}">묶음 지우기</button></div></div>`
    + FORM_F.map(([f, lab, , nm]) => `<label><i>${lab}</i><textarea rows="${Math.max(1, formAlts(s[f]).length)}" data-fs="${esc(k)}" data-fs-f="${f}" placeholder="${f === 'tax_sogwan' ? '- (보지 않음)' : ''}">${esc(formAlts(s[f]).join('\n'))}</textarea><span class="ex">${s[f] ? '예: ' + formEx(s[f], nm).map(x => `<b>${esc(x)}</b>`).join(' 또는 ') : (f === 'tax_sogwan' ? '소관 칸은 보지 않음' : '비우면 「기본」을 따름')}</span></label>`).join('') + '</div>').join('')
    : '<div class="fs-empty">양식 묶음이 없습니다 — 모든 채권이 「기본」과 채권 줄에 적은 양식을 씁니다</div>';
}
const saveSets = S => saveSet(null, {form_sets: S});
document.addEventListener('change', e => {
  const t = e.target, S = JSON.parse(JSON.stringify(fSets()));
  if (t.dataset.fs !== undefined) { const v = formAlts(t.value).join(' / '); S[t.dataset.fs] = Object.assign({}, S[t.dataset.fs]); if (v) S[t.dataset.fs][t.dataset.fsF] = v; else delete S[t.dataset.fs][t.dataset.fsF];
    safe(async () => { await saveSets(S); toast(`양식 묶음 「${t.dataset.fs}」 저장 — 다음 검수부터`); }); }
  else if (t.dataset.fsName !== undefined) { const old = t.dataset.fsName, nw = t.value.trim();
    if (!nw || (nw !== old && S[nw])) { t.value = old; return toast(nw ? `「${nw}」 묶음이 이미 있습니다` : '묶음 이름을 적어 주세요'); }
    const N = {}; Object.entries(S).forEach(([k, v]) => { N[k === old ? nw : k] = v; });
    const forms = JSON.parse(JSON.stringify(CFG.book_forms || {})); Object.values(forms).forEach(o => { if (o.set === old) o.set = nw; });
    safe(async () => { await saveSet(null, {form_sets: N, book_forms: forms}); toast(`묶음 이름 「${old}」 → 「${nw}」`); }); }
  else if (t.dataset.fsetBook !== undefined) safe(async () => { await saveForm(t.dataset.fsetBook, 'set', t.value); toast(`「${t.dataset.fsetBook}」 → ${t.value === '-' ? '묶음 안 씀' : t.value || '자동'}`); });
});
document.addEventListener('click', e => {
  const d = e.target.closest('[data-fs-del]');
  if (d) { const k = d.dataset.fsDel; if (!confirm(`양식 묶음 「${k}」을 지울까요? 이 묶음을 쓰던 채권은 「기본」을 따릅니다.`)) return;
    const S = JSON.parse(JSON.stringify(fSets())); delete S[k]; safe(async () => { await saveSets(S); toast(`「${k}」 묶음을 지웠습니다`); }); }
});
$('#fsAdd') && ($('#fsAdd').onclick = () => { const S = JSON.parse(JSON.stringify(fSets())); let n = 1; while (S['새 양식 ' + n]) n++;
  S['새 양식 ' + n] = {tax_name: '대한민국(소관:{세무서})', tax_sogwan: '{세무서}', pros_name: '대한민국({공소청})'};
  safe(async () => { await saveSets(S); toast(`「새 양식 ${n}」을 만들었습니다 — 이름과 칸을 고치세요`); }); });
$('#fsReset') && ($('#fsReset').onclick = () => { if (!confirm('양식 묶음을 처음 값(가온 · crm)으로 되돌릴까요? 직접 만든 묶음은 지워집니다.')) return;
  safe(async () => { await saveSets(JSON.parse(JSON.stringify(INFO.form_presets || {}))); toast('가온 · crm 처음 값으로 되돌렸습니다'); }); });
function saveForm(book, f, v) {
  const forms = JSON.parse(JSON.stringify(CFG.book_forms || {}));
  const one = forms[book] || {};
  if (f === null) delete forms[book];
  else { if (v) one[f] = v; else delete one[f]; if (Object.keys(one).length) forms[book] = one; else delete forms[book]; }
  return saveSet(null, {book_forms: forms});
}
document.addEventListener('change', e => {
  const t = e.target; if (!t.dataset.formF) return;
  safe(async () => { await saveForm(t.dataset.formBook, t.dataset.formF, formAlts(t.value).join(' / ')); toast(`「${t.dataset.formBook}」 검수 양식 저장 — 다음 검수부터`); });
});
document.addEventListener('click', e => {
  const b = e.target.closest('[data-form-clear]'); if (!b) return;
  safe(async () => { await saveForm(b.dataset.formClear, null); toast(`「${b.dataset.formClear}」은 기본 양식을 따릅니다`); });
});
function renderUrls() {
  const urls = CFG.case_urls || [];
  if (INFO.merged) { $('#urlRows').innerHTML = `<div class="merged-note">채권 주소는 두 일(압류추심·지급명령)이 같이 씁니다 — <a href="#" onclick="parent.hubGoView('settings');return false">공통 설정 › 채권</a>에서 더하고 고치세요. 지금: ${urls.map(u => esc(u.name)).join(' · ')}</div>`; return; }
  $('#urlRows').innerHTML = urls.map((u, k) => `<div class="urlrow"><input type="text" data-url="${k}" data-f="name" value="${esc(u.name || '')}" placeholder="이름">
    <input class="wide" type="text" data-url="${k}" data-f="tpl" value="${esc(u.tpl || '')}" placeholder="https://…{채무자키}…{법조치키}">
    <div class="ex">예) ${esc((u.tpl || '').replace('{법조치키}', '168561').replace('{채무자키}', '14047099'))}${k === (+CFG.case_url_i || 0) ? ' · <b>지금 쓰는 주소</b>' : ''}</div></div>`).join('');
}
document.addEventListener('change', e => {
  const t = e.target; if (t.dataset.url === undefined) return;
  const urls = JSON.parse(JSON.stringify(CFG.case_urls || []));
  urls[+t.dataset.url][t.dataset.f] = t.value.trim();
  if (t.dataset.f === 'tpl' && !/\{법조치키\}/.test(t.value)) return toast('주소 틀에 {법조치키} 가 있어야 합니다');
  safe(async () => { await saveSet(null, {case_urls: urls}); renderList(); toast('전산 주소를 저장했습니다'); });
});
async function checkBrowser() { try { const b = await api('browser_status'); $('#dot').classList.toggle('off', !b.ready); $('#connTxt').innerHTML = '작업용 브라우저<span class="st-w"> ' + (b.ready ? '연결됨' : '열기') + '</span>'; $('#btnBrowser').classList.toggle('ok', b.ready); $('#btnBrowser').title = b.ready ? `작업용 브라우저 연결됨 (포트 ${b.port}) · 누르면 새로 열기` : '작업용 브라우저 열기 — 연 창에서 관리 사이트에 로그인'; } catch (e) {} }
let pollT = null;
async function poll() {
  clearTimeout(pollT);
  try {
    const p = await api('poll', {log_from: LOGN});
    p.log.forEach(([t, s, k]) => { const el = $('#logPane'); el.insertAdjacentHTML('beforeend', `<span class="t">${t}</span> <span class="${k}">${esc(s)}</span>\n`); el.scrollTop = 1e9; });
    LOGN = p.log_n;
    if (p.rev !== REV) await refresh();
    const was = RUN.running; RUN = p;
    if (p.running || was) {
      $('#pTot').textContent = p.n; $('#pDone').textContent = p.done; $('#pBar').style.width = (p.n ? Math.min(100, p.done / p.n * 100) : 0) + '%';
      $('#pEl').textContent = mmss(p.elapsed); $('#pAvg').textContent = p.done ? (p.elapsed / p.done).toFixed(1) + '초' : '—';
      const avg = p.done ? p.elapsed / p.done : (INFO.list && INFO.list.avg) || 0, left = Math.max(0, p.n - p.done);
      $('#pNow').textContent = p.login ? '⏸ 관리 사이트 로그인이 풀려 기다리는 중 — 작업용 브라우저에서 다시 로그인하면 이 건부터 이어서 합니다' : p.running ? ((p.tabs || []).length > 1 ? `탭 ${p.tabs.length}개 · ` + p.tabs.map(t => `${t.key} ${t.stage}`).join(' · ') : `${p.i}/${p.n} · ${p.key || '…'} · ${p.stage || '준비'} 중`) + (avg && left ? ` · 남은 예상 ${dur(avg * left)} (${endAt(avg * left)}쯤 끝)` + (!p.done && INFO.list && INFO.list.rough ? ' (처음이라 대략)' : '') : '') : (p.error ? '멈춤: ' + p.error : p.stopped ? '중지됨 — 지금까지 결과 저장됨' : '완료 — 행을 누르면 상세가 열립니다');
      $$('#stages .stg').forEach(s => s.classList.toggle('on', p.running && s.textContent === p.stage));
    }
    setRunning(p.running);
    if (was && !p.running) { safe(async () => { const i2 = await api('info'); INFO.list = i2.list; renderList(); }); toast(p.error ? '검수가 멈췄습니다: ' + p.error : p.stopped ? '중지했습니다' : '검수 완료'); loadHist(); }
  } catch (e) {}
  pollT = setTimeout(poll, RUN.running ? 700 : 3000);
}
async function refresh(force) {
  const r = await api('results_view');
  REV = r.rev; ROWS = r.rows; INFO.ws = r.ws;
  $('#wsSub').textContent = r.ws ? `${(r.ws.meta['실행시각'] || r.ws.id).slice(5, 16)} 실행 · ${r.ws.meta['목록'] || ''}` : '신청 리스트(법조치키·채무자키)를 그대로 고르고 [검수 시작]';
  renderTable(); renderAnalysis(); renderFixBtn();
  if (location.hash === '#fixlog') loadFixLog();
  if (!RUN.running && !RUN.n) { const n = ROWS.length; $('#pTot').textContent = n; $('#pDone').textContent = n; $('#pBar').style.width = n ? '100%' : '0'; $('#pNow').textContent = n ? '지난 결과 — 행을 누르면 상세가 열립니다' : ''; if (!n) idleLine(); }
  if (st.open) { if (ROWS.some(x => x.key === st.open)) openDrawer(st.open, true); else closeDrawer(); }
}

/* 전산 바로 고치기 */
const fixTodo = r => (r.fixes || []).filter(x => x.done !== '고침');
function renderFixBtn() {
  const rs = ROWS.filter(r => fixTodo(r).length), m = rs.reduce((a, r) => a + fixTodo(r).length, 0);
  const b = $('#btnFix'); b.hidden = !rs.length;
  b.innerHTML = rs.length ? `전산 바로 고치기 · <b>${rs.length}건 ${m}항목</b>` : '';
  const done = ROWS.reduce((a, r) => a + (r.fixes || []).filter(x => x.done === '고침').length, 0);
  const ban = $('#fixBan'); ban.hidden = !rs.length && !done;
  ban.classList.toggle('done', !rs.length);
  ban.innerHTML = rs.length
    ? `<span class="ic">✎</span><div class="tx"><b>전산에 바로 고칠 수 있는 건 ${rs.length}건 · ${m}항목</b><span>고칠 값이 하나로 정해진 칸입니다 — 확인하고 누르면 프로그램이 관리 사이트에 새 값으로 저장하고 다시 검수합니다${done ? ` · 오늘 고친 항목 ${done}개` : ''}</span></div>`
      + `<button type="button" class="btn sm" data-banf="1">${st.filter === '바로 고침' ? '모든 건 보기' : '고칠 건만 보기'}</button><button type="button" class="btn pri" data-banfix="1">고칠 값 확인하고 고치기 ▶</button>`
    : `<span class="ic">✓</span><div class="tx"><b>바로 고칠 수 있는 항목을 모두 고쳤습니다 · ${done}항목</b><span>남은 문제는 사람이 확인할 것만 남았습니다</span></div><button type="button" class="btn sm" data-banlog="1">고친 기록 보기</button>`;
}
$('#fixBan').addEventListener('click', e => {
  if (e.target.closest('[data-banfix]')) safe(() => openFix());
  else if (e.target.closest('[data-banf]')) { st.filter = st.filter === '바로 고침' ? '전체' : '바로 고침'; renderChips(); renderTable(); renderFixBtn(); }
  else if (e.target.closest('[data-banlog]')) location.hash = '#fixlog';
});
// 「압류구분(대한민국(수성세무서))」 → 칸 이름 + 아랫줄에 어느 줄인지
const labHtml = l => { const i = (l || '').indexOf('('); return i > 0 && l.endsWith(')') ? `${esc(l.slice(0, i))}<small>${esc(l.slice(i + 1, -1))}</small>` : esc(l); };
const chgHtml = c => `<span class="lab">${labHtml(c.label)}</span><span class="old">${esc(c.old) || '(빈칸)'}</span><span>→</span><span class="new">${esc(c.new)}</span>`;
function fixBlock(r) {
  const xs = fixTodo(r); if (!xs.length) return '';
  return `<div class="dfix"><div class="h"><span class="ic">✎</span><b>이 건은 전산에 바로 고칠 수 있습니다</b><span class="muted">${xs.length}항목 · 고칠 값이 하나로 정해짐 · 아래 항목마다 「고칠 값」 표시</span><span class="grow"></span><button class="btn sm pri" type="button" data-fixkey="${esc(r.key)}">이 건 고치기</button></div>`
    + xs.map(x => x.changes.map(c => `<div class="row"><span>${esc(x.what)} · ${esc(c.label)}</span><span><span class="old">${esc(c.old) || '(빈칸)'}</span> → <span class="new">${esc(c.new)}</span></span></div>`).join('')).join('') + '</div>';
}
let FIXES = [];
async function openFix(key) {
  FIXES = await api('fixes');
  const list = key ? FIXES.filter(c => c.key === key) : FIXES;
  const m = list.reduce((a, c) => a + c.items.length, 0);
  $('#fxSub').textContent = list.length ? `${list.length}건 · ${m}항목` : '';
  $('#fxList').innerHTML = list.length ? list.map(c => `<div class="fx-case"><div class="fx-ch"><b>${esc(c.key)}</b><span>채무자키 ${esc(c.debtor_key || '—')}</span><span>${esc(c.name || '')}</span>${c.url ? '' : '<span class="st bad">전산 주소 없음</span>'}</div>`
    + c.items.map(x => `<label class="fx-it"><input type="checkbox" data-fid="${esc(x.id)}"${c.url ? ' checked' : ' disabled'}><span class="what">${esc(x.what)}</span><span class="fx-chg">${x.changes.map(chgHtml).join('')}</span><span class="why">근거: ${esc(x.why)}</span>${x.done ? `<span class="st bad">지난번: ${esc(x.done)} — 고친 기록 비고 참고</span>` : ''}</label>`).join('') + '</div>').join('')
    : '<div class="fx-empty">고칠 값이 정해진 항목이 없습니다</div>';
  $('#fxAll').checked = true; fxCount();
  $('#fixSheet').hidden = false;
}
function fxCount() { const n = $$('#fxList input[data-fid]:checked').length; $('#fxGo').textContent = n ? `${n}항목 고치기` : '고치기'; $('#fxGo').disabled = !n || RUN.running; }
$('#btnFix').onclick = () => safe(() => openFix());
$('#fxList').addEventListener('change', fxCount);
$('#fxAll').onchange = e => { $$('#fxList input[data-fid]:not(:disabled)').forEach(c => c.checked = e.target.checked); fxCount(); };
$$('[data-fclose]').forEach(b => b.onclick = () => { $('#fixSheet').hidden = true; });
$('#fxGo').onclick = () => safe(async () => {
  const ids = $$('#fxList input[data-fid]:checked').map(c => c.dataset.fid); if (!ids.length) return;
  await api('start_fix', {ids}); $('#fixSheet').hidden = true; RUN.running = true; setRunning(true); toast(`${ids.length}항목 고치는 중 — 끝나면 고친 건을 다시 검수합니다`); poll();
});
document.addEventListener('click', e => { const b = e.target.closest('[data-fixkey]'); if (b) safe(() => openFix(b.dataset.fixkey)); });
async function loadFixLog() {
  let L = []; try { L = await api('fix_log'); } catch (e) {}
  const rc = v => v === '고침' ? 'r-ok' : v === '실패' ? 'r-bad' : '';
  $('#flTb').innerHTML = L.length ? L.map(e => `<tr><td>${esc(e['시각'])}</td><td>${esc(e['법조치키'])}</td><td>${esc(e['채무자키'] || '—')}</td><td>${esc(e['항목'])}</td><td class="old">${esc(e['이전 값']) || '(빈칸)'}</td><td class="new">${esc(e['새 값'])}</td><td class="${rc(e['결과'])}">${esc(e['결과'])}</td><td>${esc(e['비고'] || '')}</td></tr>`).join('')
    : '<tr class="fl-empty"><td colspan="8">아직 고친 기록이 없습니다 — 검수 화면 [전산 바로 고치기]로 고치면 여기 남습니다</td></tr>';
}
$('#flXlsx').onclick = () => safe(async () => { await api('open_fix_log'); toast('고친기록.xlsx 를 열었습니다'); });

/* 분석 */
function etypeCounts() { const m = {}; ROWS.forEach(r => r.ng.concat(r.chk).forEach(n => { m[n] = m[n] || {n: 0, ng: r.ng.includes(n)}; m[n].n++; })); return Object.entries(m).sort((a, b) => b[1].n - a[1].n); }
function goConsole(f) { Object.assign(st, {filter: '전체', etype: null, q: '', page: 1, cell: null}, f); $('#q').value = st.q; location.hash = 'console'; renderTable(); }
function renderAnalysis() {
  const e = etypeCounts(), mx = Math.max(1, ...e.map(x => x[1].n));
  $('#etTot').textContent = `${e.reduce((a, x) => a + x[1].n, 0)}건`;
  $('#etype').innerHTML = e.map(([k, v]) => `<button type="button" data-et="${esc(k)}"><span>${esc(k)}</span><span class="g">${v.ng ? '불일치' : '확인필요'}</span><span class="v">${v.n}건</span><span class="tr"><i style="width:${v.n / mx * 100}%"></i></span></button>`).join('') || '<span class="muted">문제 항목이 없습니다</span>';
  $$('#etype [data-et]').forEach(b => b.onclick = () => goConsole({etype: b.dataset.et}));
  const g = {}; ROWS.forEach(r => r.groups.forEach(gr => gr.items.forEach(i => { if (i.res !== '일치') g[gr.name] = (g[gr.name] || 0) + 1; })));
  $('#grpStat').innerHTML = ['대상자', '사건·문서', '제3채무자', '금액', '이자', '기타'].map(k => `<div><span>${k}</span><span class="num">${g[k] || 0}건</span></div>`).join('');
  const ok = ROWS.filter(r => r.status !== '오류'), avg = n => ok.reduce((a, r) => a + (r.time[n] || 0), 0) / Math.max(ok.length, 1);
  const w = 320, h = 170, pl = 28, pb = 24, pt = 14, vals = STAGES.slice(0, 4).map(avg), mx2 = Math.max(2, Math.ceil(Math.max(...vals) / 2) * 2 + 2), bw = 46, gap = (w - pl - 4 * bw) / 4; let s = '';
  for (let v = 0; v <= mx2; v += mx2 / 4) { const y = pt + (h - pt - pb) * (1 - v / mx2); s += `<line x1="${pl}" x2="${w}" y1="${y}" y2="${y}" stroke="var(--line)" ${v ? 'stroke-dasharray="3 3"' : ''}/><text x="${pl - 6}" y="${y + 3}" text-anchor="end">${v.toFixed(0)}</text>`; }
  vals.forEach((v, i) => { const x = pl + gap / 2 + i * (bw + gap), y = pt + (h - pt - pb) * (1 - v / mx2); s += `<rect x="${x}" y="${y}" width="${bw}" height="${h - pb - y}" rx="6" fill="${TCOL[i]}"><title>${STAGES[i]} ${v.toFixed(1)}초</title></rect><text x="${x + bw / 2}" y="${y - 5}" text-anchor="middle" style="fill:var(--ink)">${v.toFixed(1)}</text><text x="${x + bw / 2}" y="${h - 7}" text-anchor="middle">${['화면', '초본', '정본', '등기부'][i]}</text>`; });
  $('#tchart').innerHTML = s; $('#tleg').innerHTML = STAGES.slice(0, 4).map((n, i) => `<span><i style="background:${TCOL[i]}"></i>${n}</span>`).join('');
  $('#slow').innerHTML = ROWS.slice().sort((a, b) => sumT(b) - sumT(a)).slice(0, 6).map(r => { const big = STAGES.slice(0, 4).reduce((a, n) => (r.time[n] || 0) > (r.time[a] || 0) ? n : a, '화면'); return `<div><span><b class="num">${esc(r.key)}</b> <span class="muted">${big} 구간이 가장 김</span></span><span class="num">${sumT(r)}초</span></div>`; }).join('') || '<span class="muted">결과가 없습니다</span>';
  const L = [];
  e.slice(0, 4).forEach(([k, v]) => { if (v.n >= 2) L.push([`<strong>${esc(k)}</strong> ${v.n}건 반복 — 공통 원인(입력 기본값·서류 형식) 확인`, {etype: k}]); });
  const err = ROWS.filter(r => r.status === '오류').length, part = ROWS.filter(isPartial).length, pend = ROWS.filter(r => r.status !== '정상' && !r.done).length;
  if (err) L.push([`처리 오류 <strong>${err}건</strong> — 로그인 만료·화면 지연이면 [문제 건만 재검수]`, {filter: '오류'}]);
  const won = v => (+v || 0).toLocaleString();
  if (part) L.push([`일부금 청구·대상 <strong>${part}건</strong> (기준 ${won(CFG.partial_gap)}원 · 채권잔액 ${won(CFG.partial_small_balance)}원 이하면 ${won(CFG.partial_small_gap)}원)`, {filter: '일부금'}]);
  if (pend) L.push([`조치가 남은 건 <strong>${pend}건</strong>`, {filter: '미조치'}]);
  const regN = ROWS.filter(r => r.ng.concat(r.chk).includes('3. 등기부 재발급 필요')).length, exN = (CFG.registry_exclude || []).length;
  if (regN || exN) L.push([`등기부 문제 <strong>${regN}건</strong> · 등기부 검수 제외 <strong>${exN}곳</strong> 설정 — 늘 따로 처리하는 제3채무자는 제외에 넣어 두세요`,
    () => { location.hash = 'settings'; setTimeout(() => { const el = $('#s-checks'); el && el.scrollIntoView({block: 'start'}); }, 50); }]);
  $('#ins').innerHTML = L.map(([t], i) => `<button type="button" data-i="${i}"><span class="no">${String(i + 1).padStart(2, '0')}</span><span>${t}</span><span class="go">보기 →</span></button>`).join('') || '<span class="muted">눈에 띄는 반복 원인이 없습니다</span>';
  $$('#ins button').forEach((b, i) => b.onclick = () => typeof L[i][1] === 'function' ? L[i][1]() : goConsole(L[i][1]));
}

/* 상세 */
/* 연계: 상세 등기부 항목 → 등기부 검수 제외 */
function regExclButtons(i) {
  if (i.item !== '등기부' || !i.docv) return '';
  const norm = x => String(x || '').normalize('NFKC').replace(/\(\s*주\s*\)|\(\s*유\s*\)|㈜|주식회사|유한회사/g, '').replace(/[\s.,\-·()\[\]]/g, '').toUpperCase();
  const ex = (CFG.registry_exclude || []).map(norm).filter(x => x.length >= 2);
  const isEx = n => { const a = norm(n); return !!a && ex.some(e => e === a || a.includes(e) || e.includes(a)); };  // 엔진 registry_excluded 와 같은 규칙
  const names = [...new Set(i.docv.split(/,\s*/).filter(Boolean))];
  return `<span class="excl-acts">${names.map(n => isEx(n)
    ? `<span class="excl-on">제외 설정됨: ${esc(n)}</span>`
    : `<button type="button" class="btn sm ghost" data-excl="${esc(n)}" title="이 제3채무자의 등기부는 다음 검수부터 검사하지 않음">＋ 등기부 검수 제외: ${esc(n)}</button>`).join('')}</span>`;
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-excl]'); if (!b) return;
  const name = b.dataset.excl, key = st.open;
  safe(async () => {
    const before = (CFG.registry_exclude || []).slice();
    await saveSet(null, {registry_exclude: [...new Set(before.concat(name))]});
    if (key) openDrawer(key, true);
    toast(`등기부 검수 제외에 추가: ${name} — 이 건은 [재검수]하면 반영돼요`, async () => { await saveSet(null, {registry_exclude: before}); if (st.open) openDrawer(st.open, true); });
  });
});
// OCR 로 읽은 값의 근거 — 엔진·신뢰도·다시 읽은 값·원문 조각 (일치 행은 짧게 한 줄)
const scoreTxt = v => v == null ? '' : Number(v).toFixed(2);
function ocrBox(i) {
  const o = i.ocr; if (!o) return '';
  const min = +(CFG.ocr_min_score ?? 0.9);
  const low = o.score != null && o.score < min;
  const head = `<span class="ocr-k">OCR</span>${esc(o.eng)}${o.score != null ? ` · 신뢰도 <b class="${low ? 'low' : ''}">${scoreTxt(o.score)}</b>` : ' · 신뢰도 없음'}${o.page ? ` · ${o.page}쪽` : ''}${o.variant && o.variant !== '원본' && o.variant !== '기본' ? ` · ${esc(o.variant)} 처리` : ''}${o.verdict ? ` · <span class="ocr-v">${esc(o.verdict)}</span>` : ''}${o.label ? ` · ${esc(o.label)}` : ''}${o.win === false ? ' <span class="ocr-warn" title="이 PC에 한국어 Windows OCR이 없어 RapidOCR 혼자 읽었습니다 (Windows 설정 › 시간 및 언어 › 언어 › 한국어 › 언어 옵션 › 광학 문자 인식)">Windows OCR 대조 못 함</span>' : ''}`;
  if (!o.crop && !(o.reads || []).length) return `<div class="ocr-line">${head}</div>`;
  const reads = (o.reads || []).map(r => `<div class="ocr-read"><span>${esc(r.eng)}</span><code>${esc(r.text) || '(못 읽음)'}</code>${r.score != null ? `<i>${scoreTxt(r.score)}</i>` : '<i></i>'}</div>`).join('');
  return `<div class="ocr-box"><div class="ocr-line">${head}</div>${o.crop ? `<figure class="ocr-crop"><img src="${o.crop}" alt="원문 조각"><figcaption>원문 조각 · 파란 테두리 = 읽은 자리 · 주민번호 뒷자리는 가림</figcaption></figure>` : ''}${reads ? `<div class="ocr-reads"><div class="ocr-rh">다시 읽은 값</div>${reads}</div>` : ''}</div>`;
}
function openDrawer(k, keepScroll) {
  const r = ROWS.find(x => x.key === k); if (!r) return; st.open = k;
  $('#dKey').textContent = r.key; $('#dPill').innerHTML = `<span class="pill ${pillCls[r.status] || 'p-err'}">${esc(r.status)}</span>`;
  const P = r.partial || {}, n = v => (v || 0).toLocaleString();
  $('#dPartial').textContent = isPartial(r) ? `${P.part ? '일부금 청구' : '일부금 청구 대상'} · 계산 ${n(P.calc)} − 채권잔액 ${n(P.sum)} = ${(P.diff > 0 ? '+' : '') + n(P.diff)}원 · 총청구 ${n(P.total)}` : '';
  $('#dWho').innerHTML = [['채무자키', r.debtor_key || '—'], ['채무자', r.name || '—'], ['검수 항목', r.checks], ['소요', `${sumT(r)}초`], ['검수 시각', (r.at || '').slice(5, 16)]]
    .map(([k, v]) => `<span class="meta"><i>${k}</i>${esc(v)}</span>`).join('');
  $('#dDone').textContent = r.done ? '미조치로 되돌리기' : '조치 완료'; $('#dDone').disabled = r.status === '정상';
  const rc = {'일치': 'p-ok', '불일치': 'p-ng', '확인필요': 'p-chk'};
  const memoOld = $('#memo') && document.activeElement === $('#memo');
  if (memoOld && keepScroll) return;
  // 항목 줄에 붙일 고칠 값 (그 검수 줄에서 나온 것)
  const todo = fixTodo(r), fixOf = i => (i.fid && todo.find(f => f.id === i.fid)) || null;
  const fixLine = i => { const x = fixOf(i); return x ? `<div class="it-fix"><span class="t">✎ 고칠 값</span>${x.changes.map(c => `<span class="c">${labHtml(c.label)} <s>${esc(c.old) || '(빈칸)'}</s> → <b>${esc(c.new)}</b></span>`).join('')}</div>` : ''; };
  $('#dBody').innerHTML = fixBlock(r) + (r.error ? `<div class="card" style="padding:12px;color:var(--red)">${esc(r.error)}</div>` : '') + (r.summary ? `<div class="banner">${esc(r.summary)}</div>` : '') +
    (Object.keys(r.docs || {}).length ? `<div class="docsrc">${Object.entries(r.docs).map(([k, v]) => `<div><b>${esc(k)}</b><span>${esc(v)}</span></div>`).join('')}</div>` : '') +
    (r.prev ? `<div class="banner info">재검수 전 결과: ${esc(r.prev)} → 지금 ${esc(r.status)}</div>` : '') +
    r.groups.slice().sort((a, b) => (b.items.some(i => i.res !== '일치')) - (a.items.some(i => i.res !== '일치'))).map(g => {
      const row = i => `<div class="it ${i.res === '불일치' ? 'ng' : i.res === '확인필요' ? 'chk' : ''}${fixOf(i) ? ' hasfix' : ''}"><span class="nm">${esc(i.item)}${i.doc ? `<br><span class="muted" style="font-size:11px">${esc(i.doc)}</span>` : ''}</span><span class="vv">${esc(i.screen) || '—'}</span><span class="vv">${esc(i.docv) || '—'}</span><span><span class="pill ${rc[i.res] || 'p-err'}">${esc(i.res)}</span></span>${i.note ? `<span class="note">${esc(i.note)}</span>` : ''}${fixLine(i)}${ocrBox(i)}${regExclButtons(i)}</div>`;
      const bad = g.items.filter(i => i.res !== '일치'), ok = g.items.filter(i => i.res === '일치');
      return `<div class="grp"><h4>${esc(g.name)} <span class="muted" style="font-weight:400">· ${g.items.length}항목${bad.length ? ` · <span style="color:var(--red)">문제 ${bad.length}</span>` : ' · 모두 일치'}</span></h4>`
        + (bad.length ? `<div class="it-h"><span>항목</span><span>전산값</span><span>문서값</span><span>결과</span></div><div class="items">${bad.map(row).join('')}</div>` : '')
        + (ok.length ? `<details class="okfold"${bad.length ? '' : ''}><summary>일치 ${ok.length}개 ${bad.length ? '보기' : '펼치기'}</summary><div class="items">${ok.map(row).join('')}</div></details>` : '') + '</div>'; }).join('') +
    '';
  if (document.activeElement !== $('#memo')) $('#memo').value = r.memo || '';
  let mt = null; $('#memo').oninput = e => { r.memo = e.target.value; clearTimeout(mt); $('#memoSaved').textContent = '저장 중…'; mt = setTimeout(async () => { await api('set_memo', {key: r.key, memo: r.memo}); $('#memoSaved').textContent = '저장됨 ' + new Date().toTimeString().slice(0, 5); }, 500); };
  $('#memoSaved').textContent = r.memo ? '저장됨' : '';
  const wasSplit = document.body.classList.contains('split');
  document.documentElement.style.setProperty('--paneTop', ($('.topbar').offsetHeight + $('.strip').offsetHeight) + 'px');
  $('#drawer').classList.add('on'); $('#scrim').classList.add('on'); document.body.classList.add('split');
  if (!wasSplit) renderTable();
  $$('#tb tr[data-k]').forEach(tr => tr.classList.toggle('open', tr.dataset.k === k));
  updateNav();
}
function closeDrawer() { const was = document.body.classList.contains('split'); st.open = null; document.body.classList.remove('split'); if (was) setTimeout(renderTable, 0); $('#drawer').classList.remove('on'); $('#scrim').classList.remove('on'); $$('#tb tr.open').forEach(tr => tr.classList.remove('open')); }
$('#dClose').onclick = closeDrawer; $('#scrim').onclick = closeDrawer;
const navList = () => filtered();
function updateNav() {
  const L = navList(), i = L.findIndex(r => r.key === st.open);
  $('#dPos').textContent = i >= 0 ? `${i + 1} / ${L.length}건` : '';
  $('#dPrev').disabled = i <= 0; $('#dNext').disabled = i < 0 || i >= L.length - 1;
  const r = ROWS.find(x => x.key === st.open);
  $('#dDoneNext').disabled = !r || r.status === '정상';
  $('#dDoneNext').innerHTML = (r && r.done ? '다음 문제 건 ▶' : '조치 완료하고 다음 문제 건 ▶') + '<kbd>D</kbd>';
  $('#dDone').hidden = !(r && r.done);
  const nf = r ? fixTodo(r).length : 0;
  $('#dFixGo').hidden = !nf; $('#dFixGo').innerHTML = nf ? `✎ 이 건 바로 고치기 · ${nf}항목` : '';
}
$('#dFixGo').onclick = () => safe(() => openFix(st.open));
$('#dPrev').onclick = () => { const L = navList(), i = L.findIndex(r => r.key === st.open); if (i > 0) openDrawer(L[i - 1].key); };
$('#dNext').onclick = () => { const L = navList(), i = L.findIndex(r => r.key === st.open); if (i >= 0 && i < L.length - 1) openDrawer(L[i + 1].key); };
$('#dDoneNext').onclick = () => safe(async () => {
  const cur = st.open, L = navList(), i = L.findIndex(r => r.key === cur);
  const r = ROWS.find(x => x.key === cur);
  if (r && !r.done) await api('set_done', {keys: [cur], done: true});
  await refresh(true);
  const rest = navList().filter(x => x.status !== '정상' && !x.done && x.key !== cur);
  const next = rest.find(x => navList().findIndex(y => y.key === x.key) > i) || rest[0];
  if (next) { openDrawer(next.key); toast(`${cur} 조치 완료 → ${next.key}`); } else { closeDrawer(); toast('남은 미조치 건이 없습니다'); }
});
$('#dDone').onclick = () => safe(async () => { const r = ROWS.find(x => x.key === st.open); await api('set_done', {keys: [r.key], done: !r.done}); await refresh(true); });
$('#dRe').onclick = () => { const k = st.open; closeDrawer(); start('keys', [k]); };
$('#dDel').onclick = () => delRows([st.open]);
$('#dOpen').onclick = () => safe(async () => { await api('open_case', {key: st.open}); toast('작업용 브라우저에 전산 화면을 열었습니다'); });
$$('[data-text]').forEach(b => b.onclick = () => safe(() => api('open_text', {key: st.open, doc: b.dataset.text})));

/* 실행 기록 */
let HIST = [];
async function loadHist() { try { HIST = await api('history'); } catch (e) { HIST = []; } renderHist(); }
function renderHist() {
  $('#histCnt').textContent = HIST.length || '';
  $('#histTb').innerHTML = HIST.map((h, i) => `<tr${h.current ? ' class="open"' : ''}><td class="num">${esc(h.at)}</td><td>${esc(h.list)}</td><td class="num">${h.n}</td><td class="num" style="color:var(--ok)">${h.ok}</td><td class="num" style="color:var(--red)">${h.ng}</td><td class="num" style="color:var(--chk)">${h.chk}</td><td class="num">${h.err}</td><td class="num">${mmss(h.sec)}</td><td style="white-space:nowrap"><button class="btn sm" type="button" data-hopen="${i}">${h.current ? '보는 중' : '열기'}</button> <button class="icon-btn" type="button" data-hdel="${i}" aria-label="기록 삭제"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/></svg></button></td></tr>`).join('') || '<tr><td colspan="9"><div class="empty">실행 기록이 없습니다</div></td></tr>';
  $$('[data-hopen]').forEach(b => b.onclick = () => safe(async () => { await api('open_history', {rid: HIST[+b.dataset.hopen].id}); await refresh(true); loadHist(); location.hash = 'console'; }));
  $$('[data-hdel]').forEach(b => b.onclick = () => { const h = HIST[+b.dataset.hdel]; ask('실행 기록 삭제', `${h.at} · ${h.list} 기록과 결과 폴더(엑셀 포함)를 지웁니다. 되돌릴 수 없습니다.`, '삭제', async () => { await api('delete_history', {ids: [h.id]}); await refresh(true); await loadHist(); toast('기록 1건 삭제됨'); }); });
}
$('#hClearAll').onclick = () => HIST.length ? ask('실행 기록 전체 삭제', `기록 ${HIST.length}건과 결과 폴더를 모두 지웁니다. 되돌릴 수 없습니다.`, '전체 삭제', async () => { await api('delete_history', {ids: HIST.map(h => h.id)}); await refresh(true); await loadHist(); toast('실행 기록을 모두 지웠습니다'); }) : toast('지울 기록이 없습니다');

/* 기준표 */
function renderRefs() {
  const r = INFO.refs || {};
  $('#refBuilt').innerHTML = [['관할법원표', `${r.court}개 지역`], ['주소 → 관할세무서 (국세청 2026-12)', `${r.tax_area || 0}개 지역 · 세무서 ${r.tax_offices || 0}곳`], ['공소청 송달주소', `${r.pros}곳`], ['세무서 → 공소청', `${r.tax}곳`], ['관할법원 → 공소청', `${r.court_pros}개`]].map(([a, b]) => `<div><span>${a}</span><span class="num">${b}</span></div>`).join('');
  $('#refUser').innerHTML = [['관할법원 변경 (config · court_map)', r.court_map], ['공소청 주소 추가 (reference)', r.pros_add], ['관할세무서 변경 (reference · tax_office_map)', r.tax_map]].map(([a, b]) => `<div><span>${a}</span><span class="num">${b ? b + '건' : '없음'}</span></div>`).join('');
}
$$('[data-open-cfg]').forEach(b => b.onclick = () => safe(() => api('open_config', {which: b.dataset.openCfg})));

/* 검수 항목 켜기·끄기 */
const PRESETS = {all: null, none: [], barcode: ['barcode'], money: ['fee', 'amount', 'partial'], third: ['dup', 'detail', 'gov', 'registry', 'apportion', 'thirdinfo']};
const subOf = n => n.includes(' (') ? n.slice(n.indexOf(' (') + 2, -1) : '';
function renderChecks() {
  const defs = INFO.checks || [], on = CFG.checks || {}, n = defs.filter(c => on[c.id]).length;
  const need = ['초본', '정본'].filter(d => defs.some(c => on[c.id] && c.docs.includes(d)));
  $('#ckSum').innerHTML = n === 0 ? '<span class="ck-warn">켜진 항목이 없습니다 — 하나 이상 켜세요</span>'
    : `${n === defs.length ? '전체' : n + ' / ' + defs.length + '개'} · 받는 서류 <span class="need">${need.concat(on.registry ? ['등기부'] : []).join('·') || '없음 (전산 화면만)'}</span>`;
  let last = '', h = '';
  defs.forEach(c => {
    if (c.group !== last) { h += `<span class="gl">${esc(c.group)}</span>`; last = c.group; }
    const sub = subOf(c.name);
    h += `<button type="button" class="ckc${on[c.id] ? ' on' : ''}" data-ck="${c.id}" title="${esc(c.name)}"${RUN.running ? ' disabled' : ''}>${esc(c.name.split(' (')[0])}${sub ? `<span class="d">${esc(sub)}</span>` : ''}</button>`;
  });
  $('#ckChips').innerHTML = h;
  const pname = {barcode: '위변조바코드만', money: '금액·이자만', third: '제3채무자만'};
  const pk = Object.keys(pname).find(k => defs.every(c => !!on[c.id] === PRESETS[k].includes(c.id)));
  $('#ckBadge').textContent = n === defs.length ? '전체' : n === 0 ? '없음' : pk ? pname[pk] : `${n}개`;
  $('#ckBadge').classList.toggle('part', n !== defs.length);
  const exN = (CFG.registry_exclude || []).length;
  $('#ckExcl').hidden = !(exN && on.registry); $('#ckExcl').textContent = `등기부 제외 ${exN}`;
  $('#ckExcl').title = '등기부 검수 제외: ' + (CFG.registry_exclude || []).join(', ');
  $('#btnChecks').classList.toggle('ok', n > 0);
  $$('#ckPresets button').forEach(b => {
    const p = PRESETS[b.dataset.preset];
    const match = p === null ? n === defs.length : defs.every(c => !!on[c.id] === p.includes(c.id));
    b.classList.toggle('pri', match && b.dataset.preset !== 'none'); b.disabled = RUN.running;
  });
  $('#ckSet').className = 'ck-set';
  $('#ckSet').innerHTML = [...new Set(defs.map(c => c.group))].map(g => `<h5>${esc(g)}</h5>` + defs.filter(c => c.group === g).map(c =>
    `<div class="opt"><div class="l"><b>${esc(c.name.split(' (')[0])}</b><span>${esc([subOf(c.name), c.docs.length ? '필요 서류: ' + c.docs.join('·') : '전산 화면만'].filter(Boolean).join(' · '))}</span></div><label class="sw"><input type="checkbox" data-ckset="${c.id}" ${on[c.id] ? 'checked' : ''}><span></span></label></div>`).join('')).join('');
}
async function setChecks(next, msg) { await saveSet(null, {checks: next}); if (msg) toast(msg); }
$('#ckChips').addEventListener('click', e => {
  const b = e.target.closest('[data-ck]'); if (!b || b.disabled) return;
  safe(() => setChecks(Object.assign({}, CFG.checks, {[b.dataset.ck]: !CFG.checks[b.dataset.ck]})));
});
$('#ckPresets').addEventListener('click', e => {
  const b = e.target.closest('[data-preset]'); if (!b || b.disabled) return;
  const p = PRESETS[b.dataset.preset], next = {};
  (INFO.checks || []).forEach(c => next[c.id] = p === null ? true : p.includes(c.id));
  safe(() => setChecks(next, b.dataset.preset === 'all' ? '모든 항목을 검수합니다' : b.dataset.preset === 'none' ? '모든 항목을 껐습니다' : `「${b.textContent}」 검수로 바꿨습니다`));
});
document.addEventListener('change', e => {
  const t = e.target; if (!t.dataset.ckset) return;
  safe(() => setChecks(Object.assign({}, CFG.checks, {[t.dataset.ckset]: t.checked})));
});

/* 펼침 메뉴 */
function togglePop(btn, pop, open) {
  const on = open ?? pop.hidden; $$('.pop').forEach(p => p.hidden = true); $$('[aria-expanded]').forEach(b => b.setAttribute('aria-expanded', 'false'));
  pop.hidden = !on; btn.setAttribute('aria-expanded', String(on));
}
$('#btnChecks').onclick = e => { e.stopPropagation(); togglePop($('#btnChecks'), $('#ckPop')); };
$('#btnMore').onclick = e => { e.stopPropagation(); togglePop($('#btnMore'), $('#runMenu')); };
$('#runMenu').addEventListener('click', () => togglePop($('#btnMore'), $('#runMenu'), false));
document.addEventListener('click', e => { if (!e.target.closest('.pop')) $$('.pop').forEach(p => p.hidden = true); });
$('#btnLog').onclick = () => { const on = $('#logPane').hidden; $('#logPane').hidden = !on; $('#btnLog').setAttribute('aria-pressed', String(on)); if (on) $('#logPane').scrollTop = 1e9; };

/* 설정 */
const COLS_OPT = {dkey: '채무자키', who: '채무자', time: '소요', act: '조치'};
function renderExcl() {
  const v = (CFG.registry_exclude || []).join('\n');
  $$('[data-cfg-list]').forEach(t => { if (document.activeElement !== t) t.value = v; });
}
document.addEventListener('change', e => {
  const t = e.target; if (!t.dataset.cfgList) return;
  const list = [...new Set(t.value.split('\n').map(x => x.trim()).filter(Boolean))];
  safe(async () => { await saveSet(null, {[t.dataset.cfgList]: list}); toast(list.length ? `등기부 검수 제외 ${list.length}곳 — 다음 검수부터` : '등기부 검수 제외를 비웠습니다'); });
});
function renderSettings() {
  renderExcl();
  $$('.seg[data-ui]').forEach(seg => seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', String(UI[seg.dataset.ui]) === b.dataset.v)));
  $$('.seg[data-cfg]').forEach(seg => seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', String(CFG[seg.dataset.cfg]) === b.dataset.v)));
  $$('input[type=checkbox][data-ui]').forEach(i => i.checked = !!UI[i.dataset.ui]);
  $$('input[type=checkbox][data-cfg]').forEach(i => i.checked = !!CFG[i.dataset.cfg]);
  $$('select[data-ui]').forEach(i => i.value = UI[i.dataset.ui]);
  $$('input:not([type=checkbox])[data-cfg],select[data-cfg]').forEach(i => i.value = CFG[i.dataset.cfg] ?? '');
  $('#colToggles').innerHTML = Object.entries(COLS_OPT).map(([k, t]) => `<label><input type="checkbox" class="cb" data-col="${k}" ${UI.cols[k] ? 'checked' : ''}>${t}</label>`).join('');
  renderUrls();
  renderForms();
  $('#dataDir').textContent = INFO.data_dir; $('#outDir').textContent = '저장 위치: ' + INFO.data_dir + '\\결과';
}
async function saveSet(ui, cfg) {
  const r = await api('save_settings', {ui, cfg}); UI = r.ui; CFG = r.cfg;
  $('#setMsg').textContent = '저장됨 · ' + new Date().toTimeString().slice(0, 5); applyLook(); renderSettings(); renderChecks(); renderTable(); renderAnalysis();
}
document.addEventListener('click', e => {
  const b = e.target.closest('.seg[data-ui] button, .seg[data-cfg] button'); if (!b) return;
  const p = b.parentElement;
  if (p.dataset.ui) safe(() => saveSet({[p.dataset.ui]: b.dataset.v}));
  else safe(() => saveSet(null, {[p.dataset.cfg]: isNaN(+b.dataset.v) ? b.dataset.v : +b.dataset.v}));
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.col) { st.cell = null; safe(() => saveSet({cols: Object.assign({}, UI.cols, {[t.dataset.col]: t.checked})})); }
  else if (t.dataset.ui) { const v = t.type === 'checkbox' ? t.checked : t.value; if (t.dataset.ui === 'defFilter') st.filter = v; safe(() => saveSet({[t.dataset.ui]: v})); }
  else if (t.dataset.cfg) { const v = t.type === 'checkbox' ? t.checked : t.type === 'number' ? +t.value : t.value; safe(() => saveSet(null, {[t.dataset.cfg]: v})); }
});
$$('[data-jump]').forEach(a => a.onclick = e => { e.preventDefault(); $('#' + a.dataset.jump).scrollIntoView({behavior: 'smooth', block: 'start'}); });
$$('[data-confirm]').forEach(b => b.onclick = () => {
  const w = b.dataset.confirm;
  if (w === 'reset') return resetAll();
  if (w === 'hist') return $('#hClearAll').click();
  if (w === 'memo') return ask('조치 상태·메모 초기화', '모든 실행 기록의 조치 완료 표시와 메모를 지웁니다.', '초기화', async () => { await api('reset_memos'); await refresh(true); toast('조치 상태와 메모를 지웠습니다'); });
  if (w === 'defaults') return ask('설정 기본값으로', '화면·판정·실행·OCR·브라우저 설정을 처음 값으로 되돌립니다.', '되돌리기', async () => { const r = await api('default_settings'); UI = r.ui; CFG = r.cfg; applyLook(); renderSettings(); renderChecks(); renderTable(); toast('설정을 기본값으로 되돌렸습니다'); });
});
$('#exportCfg').onclick = () => safe(async () => copyText(await api('export_settings'), '설정 (config · reference · 화면)'));
$('#importCfg').onclick = () => ask('설정 가져오기', '다른 PC에서 [내보내기]로 복사한 내용을 붙여넣으세요.', '가져오기', async () => { await api('import_settings', {text: $('#impTxt').value}); INFO = await api('info', {mode: MODE}); UI = INFO.ui; CFG = INFO.cfg; applyLook(); renderSettings(); renderRefs(); toast('설정을 가져왔습니다'); }, '<textarea id="impTxt"></textarea>');
$('#openData').onclick = () => safe(() => api('open_data_dir'));

/* 키보드 */
document.addEventListener('keydown', e => {
  if (!$('#modal').hidden) { if (e.key === 'Escape') $('#modal').hidden = true; return; }
  if (e.target.matches('input,textarea,select')) { if (e.key === 'Escape') e.target.blur(); return; }
  if (location.hash && location.hash !== '#console') return;
  if (e.key === '/') { e.preventDefault(); $('#q').focus(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'c' && !String(window.getSelection())) { e.preventDefault(); copyCells(); return; }
  if (e.key === 'Delete' && st.checked.size) { delRows([...st.checked]); return; }
  if (e.key === 'Escape') { if (st.open) closeDrawer(); else { st.cell = null; paintCells(); } return; }
  const v = st.view || []; if (!v.length) return; const last = vis().length - 1;
  if ((e.key === 'd' || e.key === 'D') && st.open) { e.preventDefault(); $('#dDoneNext').click(); return; }
  if (e.key === 'j' || e.key === 'k') { const cur = st.open ? v.findIndex(r => r.key === st.open) : st.cell ? st.cell[0] : -1, n = Math.max(0, Math.min(v.length - 1, cur + (e.key === 'j' ? 1 : -1))); if (st.open) openDrawer(v[n].key); else { st.cell = [n, 0]; st.cellEnd = [n, last]; paintCells(); } }
  if (e.key === 'Enter' && st.cell && !st.open) openDrawer(v[st.cell[0]].key);
});

/* 화면 전환 */
const VIEWS = ['console', 'history', 'fixlog', 'analysis', 'refs', 'settings'];
const ALIAS = {insights: 'analysis', errors: 'analysis', timing: 'analysis'};
function route() { let h = (location.hash || '#' + (UI.start || 'console')).slice(1); h = ALIAS[h] || h; const v = VIEWS.includes(h) ? h : 'console'; if (EMBED) $('.bar-title b').textContent = {console: '검수', history: '실행 기록', fixlog: '고친 기록', analysis: '분석', refs: '기준표', settings: '압류추심 설정'}[v]; VIEWS.forEach(x => $('#v-' + x).hidden = x !== v); $$('.nav a').forEach(a => a.classList.toggle('on', a.dataset.view === v)); window.scrollTo(0, 0); if (v === 'history') loadHist(); if (v === 'fixlog') loadFixLog(); if (v !== 'console') closeDrawer(); }
window.addEventListener('hashchange', route);

/* 통합 화면에서 부름 */
window.hubGo = v => { location.hash = v; };
window.hubRefresh = () => safe(async () => { const i2 = await api('info'); CFG = i2.cfg; INFO.list = i2.list; INFO.merged = i2.merged; renderList(); renderUrls(); });
window.hubListLoaded = l => { if (!l) return; INFO.list = l; renderList(); toast(`${l.name} · 이번에 ${l.todo}건` + (l.na ? ` · 대상 아님 ${l.na}건 뺌` : '') + (l.ok && l.skip_ok ? ` · 이미 정상 ${l.ok}건 건너뜀` : '')); };
window.hubRoute = () => (location.hash || '#console').slice(1);

/* 시작 */
async function boot() {
  INFO = await api('info', {mode: MODE}); UI = INFO.ui; CFG = INFO.cfg;
  st.filter = UI.defFilter || '전체';
  $('#ver').textContent = `v${INFO.version}`;
  $('#stages').innerHTML = STAGES.map(s => `<span class="stg">${s}</span>`).join('');
  applyLook(); renderList(); renderSettings(); renderChecks(); renderRefs(); checkBrowser(); setInterval(checkBrowser, 10000);
  await refresh(true); loadHist(); route(); poll();
}
function waitReady() {
  if (EMBED || MODE === 'browser' || (window.pywebview && window.pywebview.api && window.pywebview.api.call)) boot().catch(e => toast(e.message));
  else setTimeout(waitReady, 80);
}
waitReady();
})();
