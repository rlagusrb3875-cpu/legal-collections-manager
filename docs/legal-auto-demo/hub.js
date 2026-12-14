/* 법조치 자동화 — 통합 틀: 통합 메뉴 · 첫 화면 · 공통 설정(채권) · 한쪽이 도는 중/로그인 풀림 안내 */
'use strict';
(() => {
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const MODE = new URLSearchParams(location.search).get('mode') === 'browser' ? 'browser' : 'app';
const LABEL = {sz: '압류추심 검수', po: '지급명령 업로드'};

/* ---------------------------------------------------------------- 프로그램 부르기 (두 일의 화면도 여기로) */
const ready = new Promise(res => {
  if (MODE === 'browser') return res();
  const t = () => (window.pywebview && window.pywebview.api && window.pywebview.api.call) ? res() : setTimeout(t, 60);
  t();
});
window.hubRaw = async (name, args) => {
  await ready;
  if (MODE === 'browser') return (await fetch('/api', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name, args: args || {}})})).json();
  return window.pywebview.api.call(name, args || {});
};
async function api(name, args) { const r = await window.hubRaw(name, args); if (!r || !r.ok) throw new Error((r && r.error) || '알 수 없는 오류'); return r.data; }
const safe = fn => Promise.resolve().then(fn).catch(e => toast(e.message, true));
function toast(m, bad) { const t = $('#toast'); t.textContent = m; t.classList.toggle('bad', !!bad); t.classList.add('on'); clearTimeout(t._t); t._t = setTimeout(() => t.classList.remove('on'), bad ? 5200 : 2800); }
const dur = s => { s = Math.round(s || 0); if (s < 60) return s + '초'; const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}시간 ${m}분` : `${m}분` + (s % 60 && m < 10 ? ` ${s % 60}초` : ''); };
const endAt = s => { const d = new Date(Date.now() + s * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };

let HUB = null, H = null, ABOUT = {}, VIEW = '', lockOpen = false;

/* ---------------------------------------------------------------- 화면 옮기기 */
const frames = {sz: $('#f-sz'), po: $('#f-po')};
const fwin = app => frames[app].contentWindow;
function loadFrames() {
  const q = (MODE === 'browser' ? 'mode=browser&' : '') + 'embed=1';
  frames.sz.src = 'sz/index.html?' + q;
  frames.po.src = 'po/index.html?' + q;
}
function goView(v, save = true) {
  const [app, sub] = v.includes(':') ? v.split(':') : [null, null];
  $('#v-home').hidden = v !== 'home';
  $('#v-settings').hidden = v !== 'settings';
  frames.sz.hidden = app !== 'sz';
  frames.po.hidden = app !== 'po';
  if (app) { const w = fwin(app); try { w.hubGo ? w.hubGo(sub) : frames[app].addEventListener('load', () => setTimeout(() => fwin(app).hubGo && fwin(app).hubGo(sub), 400), {once: true}); } catch (e) {} }
  $$('#nav a').forEach(a => a.classList.toggle('on', a.dataset.view === v));
  VIEW = v;
  if (v === 'home') renderHome();
  if (v === 'settings') renderSettings();
  renderBanner();
  if (save) api('hub.set_last', {view: v}).catch(() => {});
}
window.hubGoView = v => goView(v);
window.hubCurrentApp = () => (VIEW.includes(':') ? VIEW.split(':')[0] : 'po');
$$('[data-view]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); goView(a.dataset.view); }));
document.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g && !e.target.closest('button:not([data-go])')) goView(g.dataset.go); });

/* ---------------------------------------------------------------- 메뉴 접기 · 좁히기 (공통 설정에 기억) */
$$('#nav a').forEach(a => { a.title = a.textContent.trim(); });
/* 화면 색: 통합 틀 · 압류추심 · 지급명령 한꺼번에 (각 일의 따로 설정은 통합 안에선 안 씀) */
const themeOf = () => (HUB && HUB.cfg && HUB.cfg.theme === 'dark') ? 'dark' : 'light';
window.hubTheme = themeOf;
function applyTheme() {
  const t = themeOf();
  document.documentElement.dataset.theme = t;
  Object.values(frames).forEach(f => { try { f.contentDocument.documentElement.dataset.theme = t; } catch (e) {} });
}
Object.values(frames).forEach(f => f.addEventListener('load', applyTheme));
function applyFold() {
  const fold = new Set(HUB.cfg.nav_fold || []);
  $$('#nav .grp').forEach(g => {
    const on = fold.has(g.dataset.g);
    g.setAttribute('aria-expanded', String(!on));
    g.title = on ? '펼치기' : '접기';
    $(`#nav .gl[data-g="${g.dataset.g}"]`).classList.toggle('fold', on);
  });
  const nar = !!HUB.cfg.side_narrow;
  $('.hub').classList.toggle('narrow', nar);
  const fb = $('#foldSide'); fb.title = nar ? '메뉴 펴기' : '메뉴 좁히기 (아이콘만)'; fb.setAttribute('aria-label', fb.title);
}
function saveHub(cfg) { return api('hub.save', {cfg}).catch(() => {}); }
$$('#nav .grp').forEach(g => g.addEventListener('click', () => {
  if (HUB.cfg.side_narrow) return;
  const fold = new Set(HUB.cfg.nav_fold || []);
  fold.has(g.dataset.g) ? fold.delete(g.dataset.g) : fold.add(g.dataset.g);
  HUB.cfg.nav_fold = [...fold]; applyFold(); saveHub({nav_fold: HUB.cfg.nav_fold});
}));
$('#foldSide').addEventListener('click', () => {
  HUB.cfg.side_narrow = !HUB.cfg.side_narrow; applyFold(); saveHub({side_narrow: HUB.cfg.side_narrow});
});

/* ---------------------------------------------------------------- 채권 */
function refreshFrames() { ['sz', 'po'].forEach(a => { try { fwin(a).hubRefresh && fwin(a).hubRefresh(); } catch (e) {} }); }
async function setBook(i) {
  const r = await api('hub.set_book', {i});
  HUB.cfg.books = r.books; HUB.cfg.book_i = r.book_i;
  renderBooks(); refreshFrames();
  const b = r.books[r.book_i];
  toast(HUB.cfg.book_open !== false ? `채권 「${b.name}」 — 작업용 브라우저에 ${homeOf(b)} 을 열고 로그인 단추를 누릅니다` : `채권 「${b.name}」 — 두 일 모두 이 주소로 엽니다`);
  setTimeout(tick, 1500);
}
window.hubSetBook = i => setBook(i);
window.hubOpenBooks = () => { goView('settings'); setTimeout(() => { const c = $('#addCode'); c && c.focus(); $('#setBooks').scrollIntoView({block: 'start'}); }, 60); };
function renderSideBook() {
  const c = HUB.cfg, sel = $('#sideBook');
  sel.innerHTML = c.books.map((b, i) => `<option value="${i}" ${i === c.book_i ? 'selected' : ''}>${esc(b.name)}</option>`).join('') + '<option value="__add">＋ 채권 추가·관리…</option>';
  sel.disabled = !!(H && H.running);
}
$('#sideBook').onchange = e => { if (e.target.value === '__add') { renderSideBook(); window.hubOpenBooks(); return; } safe(() => setBook(+e.target.value)).finally(renderSideBook); };
function renderBooks() { renderSideBook(); if (VIEW === 'home') renderBookCard(); if (VIEW === 'settings') renderBookSet(); }
async function addBook(code, name, tpl, img) {
  const r = await api('hub.add_book', {code, name, tpl, img});
  HUB.cfg.books = r.books; HUB.cfg.book_i = r.book_i; renderBooks(); refreshFrames();
  toast(`「${r.books[r.books.length - 1].name}」을 더했습니다`);
}
function renderBookCard() {
  const c = HUB.cfg, busy = !!(H && H.running);
  $('#cBooks').innerHTML = `<span class="hb-l" title="두 일이 같이 씀 · 시작할 때 첫 건이 이 채권에서 안 열리면 맞는 채권으로 바꿔 줍니다">채권${busy ? ' <small>(도는 중엔 못 바꿈)</small>' : ''}</span>
    <div class="hb-chips" role="group" aria-label="채권 고르기">${c.books.map((b, i) => `<button type="button" class="hb-chip ${i === c.book_i ? 'on' : ''}" data-book="${i}" ${busy ? 'disabled' : ''} title="${esc(hostOf(b.tpl))}">${esc(b.name)}</button>`).join('')}</div>
    <span class="hb-add"><input class="inp" id="homeCode" placeholder="전산 번호 (예: 1103)" inputmode="numeric" title="번호만 넣으면 crm번호.example.com 주소를 알아서 만듭니다"><button type="button" class="btn" id="homeAdd">＋ 추가</button></span>
    <button type="button" class="btn ghost" data-go="settings">주소 보기·고치기 ›</button>`;
  $$('[data-book]').forEach(b => b.onclick = () => safe(() => setBook(+b.dataset.book)));
  $('#homeAdd').onclick = () => safe(async () => { const v = $('#homeCode').value.trim(); if (!v) return toast('전산 번호를 넣어 주세요', true); await addBook(v); });
  $('#homeCode').onkeydown = e => { if (e.key === 'Enter') $('#homeAdd').click(); };
}
const hostOf = u => { try { return new URL(u.replace(/\{[^}]+\}/g, 'x')).host; } catch (e) { return u; } };
const homeOf = b => (b.login || '').trim() || (() => { try { const u = new URL(b.tpl.replace(/\{[^}]+\}/g, 'x')); return `${u.protocol}//${u.host}/`; } catch (e) { return ''; } })();
const LOCK_SVG = '<svg viewBox="0 0 12 12"><rect x="2" y="5.5" width="8" height="5.5" rx="1"/><path d="M4 5.5V4a2 2 0 0 1 4 0v1.5"/></svg>';
function renderBookSet() {
  const c = HUB.cfg, ro = lockOpen ? '' : 'readonly';
  const ex = t => esc((t || '').replace('{법조치키}', '168561').replace('{채무자키}', '14047099'));
  $('#setBooks').innerHTML = `<h2>채권 <span class="muted">원래 신청 리스트의 법조치키·채무자키를 이 주소에 넣어 엽니다 · 두 일이 같이 씀</span>
      <span style="margin-left:auto" class="row"><span class="lock ${lockOpen ? 'open' : ''}">${LOCK_SVG}${lockOpen ? '주소 고치는 중' : '주소 잠김'}</span>
      <button type="button" class="btn sm" id="lockBtn">${lockOpen ? '다 고침 (잠그기)' : '주소 고치기'}</button></span></h2>
    <div style="overflow:auto"><table class="btbl"><thead><tr><th style="width:150px">이름</th><th style="width:230px">처음 주소 <span class="muted">(로그인 화면 · 비우면 법조치 주소 앞부분)</span></th><th>법조치 화면 주소 <span class="muted">(압류추심·지급명령)</span></th><th>이미지 화면 주소 <span class="muted">(지급명령 통지서)</span></th><th style="width:150px"></th></tr></thead><tbody>
    ${c.books.map((b, i) => `<tr class="${i === c.book_i ? 'cur' : ''}">
      <td><input class="inp" data-bi="${i}" data-bf="name" value="${esc(b.name)}" ${ro}></td>
      <td class="u"><input class="inp mono" data-bi="${i}" data-bf="login" value="${esc(b.login || '')}" placeholder="${esc(homeOf(Object.assign({}, b, {login: ''})))}" ${ro} spellcheck="false"></td>
      <td class="u"><textarea class="inp" rows="2" data-bi="${i}" data-bf="tpl" ${ro} spellcheck="false">${esc(b.tpl)}</textarea></td>
      <td class="u"><textarea class="inp" rows="2" data-bi="${i}" data-bf="img" ${ro} spellcheck="false" placeholder="(지급명령 통지서 받을 때만 씀)">${esc(b.img || '')}</textarea></td>
      <td><div class="row">${i === c.book_i ? '<b style="color:var(--blue)">● 지금 채권</b>' : `<button type="button" class="btn sm" data-use="${i}">이 채권 쓰기</button>`}
        ${lockOpen && c.books.length > 1 ? `<button type="button" class="btn sm ghost danger" data-del="${i}">지우기</button>` : ''}</div></td></tr>`).join('')}
    </tbody></table></div>
    <div class="addrow" style="margin-top:12px"><b>채권 더하기</b>
      <input class="inp" id="addCode" placeholder="전산 번호 (예: 1103)" style="width:160px" inputmode="numeric">
      <input class="inp" id="addName" placeholder="이름 (비우면 「1103 채권」)" style="width:190px">
      <button type="button" class="btn pri" id="addBtn">추가</button>
      <span class="muted">주소 모양이 다른 채권은 추가한 뒤 「주소 고치기」로 바꾸세요</span></div>
    ${lockOpen ? `<div class="row" style="margin-top:10px"><button type="button" class="btn sm ghost" id="resetBooks">처음 채권(1101·1102)으로 되돌리기</button></div>` : ''}`;
  $('#lockBtn').onclick = () => { lockOpen = !lockOpen; renderBookSet(); };
  $$('[data-use]').forEach(b => b.onclick = () => safe(() => setBook(+b.dataset.use)));
  $$('[data-del]').forEach(b => b.onclick = () => { const i = +b.dataset.del; if (!confirm(`「${c.books[i].name}」 채권을 지울까요? (신청 리스트·결과는 그대로)`)) return; safe(async () => { const r = await api('hub.del_book', {i}); HUB.cfg.books = r.books; HUB.cfg.book_i = r.book_i; renderBooks(); refreshFrames(); }); });
  $$('[data-bi]').forEach(inp => inp.onchange = () => safe(async () => {
    const i = +inp.dataset.bi, f = inp.dataset.bf, v = inp.value.trim();
    if (f === 'tpl' && !/\{법조치키\}/.test(v)) { inp.value = c.books[i].tpl; throw new Error('법조치 화면 주소에는 {법조치키} 자리가 있어야 합니다'); }
    const r = await api('hub.edit_book', {i, [f]: v}); HUB.cfg.books = r.books; renderBookSet(); renderSideBook(); refreshFrames(); toast('저장했습니다');
  }));
  $('#addBtn').onclick = () => safe(async () => { const v = $('#addCode').value.trim(); if (!v) return toast('전산 번호를 넣어 주세요', true); await addBook(v, $('#addName').value.trim()); });
  $('#addCode').onkeydown = e => { if (e.key === 'Enter') $('#addBtn').click(); };
  const rb = $('#resetBooks'); if (rb) rb.onclick = () => { if (confirm('채권 목록을 처음(1101·1102)으로 되돌릴까요?')) safe(async () => { const r = await api('hub.reset_books'); HUB.cfg.books = r.books; HUB.cfg.book_i = r.book_i; renderBooks(); refreshFrames(); }); };
}

/* ---------------------------------------------------------------- 공통 설정 */
function renderSettings() {
  const c = HUB.cfg;
  renderBookSet();
  $$('[data-h]').forEach(el => { const k = el.dataset.h; if (el.type === 'checkbox') el.checked = !!c[k]; else el.value = c[k] ?? ''; });
  $$('#segStart button').forEach(b => b.classList.toggle('on', b.dataset.v === (c.start || 'home')));
  $$('#segTheme button').forEach(b => b.classList.toggle('on', b.dataset.v === themeOf()));
  $('#setVer').textContent = `v${ABOUT.version} (압류추심 검수 ${ABOUT.versions.sz} + 지급명령 업로드 ${ABOUT.versions.po})`;
}
$$('[data-h]').forEach(el => el.addEventListener('change', () => safe(async () => {
  const k = el.dataset.h, v = el.type === 'checkbox' ? el.checked : (k === 'cdp_port' ? parseInt(el.value) || 9262 : el.value.trim());
  const r = await api('hub.save', {cfg: {[k]: v}}); HUB = r; refreshFrames(); toast('저장했습니다');
})));
$$('#segTheme button').forEach(b => b.onclick = () => safe(async () => { HUB.cfg.theme = b.dataset.v; applyTheme(); HUB = await api('hub.save', {cfg: {theme: b.dataset.v}}); applyTheme(); renderSettings(); }));
$$('#segStart button').forEach(b => b.onclick = () => safe(async () => { HUB = await api('hub.save', {cfg: {start: b.dataset.v}}); renderSettings(); toast('저장했습니다'); }));
$$('[data-open]').forEach(b => b.onclick = () => safe(() => api(b.dataset.open + '.open_data_dir')));
$('#setBr').onclick = $('#sideConn').onclick = () => safe(async () => { toast(await api('hub.browser_open')); setTimeout(tick, 2500); });

/* ---------------------------------------------------------------- 첫 화면 */
// 순서표 한 줄: [상태, 제목, 설명, 누르면 갈 곳]  상태 = ok(끝) · now(지금 할 차례) · run(도는 중) · '' (아직)
const nextList = items => {
  let cur = false;
  return `<ol class="next">${items.map(([st, t, d, go]) => {
    const now = !st && !cur ? (cur = true) : false;
    const c = st || (now ? 'now' : '');
    return `<li class="${c}"${go ? ` data-go="${go}"` : ''}><i>${st === 'ok' ? '✓' : ''}</i><div><b>${t}</b><span>${d}</span></div>${go ? '<em>›</em>' : ''}</li>`;
  }).join('')}</ol>`;
};
const rough = o => o && o.rough ? ' <small class="rough">(처음이라 대략)</small>' : '';
// 압류추심 진행 현황: 지금 건(단계·몇 초째) · 방금 끝난 건 · 단계별 평균 — 검수 화면에 가지 않아도 보이게
const ST_CLS = {'정상': 'ok', '불일치': 'ng', '확인필요': 'chk', '오류': 'ng'};
function szLive(s) {
  const cur = Array.isArray(s.cur) ? s.cur : (s.cur ? [s.cur] : []), rec = s.recent || [], avg = s.stage_avg || {};
  if (!cur.length && !rec.length) return '';
  const order = ['화면', '초본', '정본', 'OCR 다시 보기', '제3채무자·등기부'];
  const parts = order.filter(k => avg[k] != null).map(k => `${k} ${avg[k]}초`);
  return `<div class="live">
    ${cur.map((c, k) => `<div class="now"><i class="dot"></i>${cur.length > 1 ? `<small class="tab">탭${k + 1}</small>` : ''}<b>${esc(c.key)}</b> <span>${c.i} / ${s.of}번째 · ${esc(c.stage || '여는 중')} · ${dur(c.sec)}째</span></div>`).join('')}
    ${rec.length ? `<ul class="rec">${rec.map(x => `<li><b>${esc(x.key)}</b><span class="st ${ST_CLS[x.status] || ''}">${esc(x.status)}</span><em>${esc(x.issue || '')}</em><small>${dur(x.sec)}</small></li>`).join('')}</ul>` : ''}
    ${parts.length ? `<div class="stg">단계별 평균 · ${parts.join(' · ')}</div>` : ''}
  </div>`;
}
function renderHome() {
  if (!H) return;
  const d = new Date(); $('#today').textContent = `${d.getMonth() + 1}월 ${d.getDate()}일 (${'일월화수목금토'[d.getDay()]})`;
  const s = H.sz || {}, p = H.po || {}, sl = s.list || {};
  const stz = H.login.app === 'sz' ? ['wait', '로그인 기다림'] : s.running ? ['run', s.kind === 'fix' ? '전산 고치는 중' : '검수 중' + (s.tabs > 1 ? ` · 탭 ${s.tabs}개` : '')] : H.queued && H.queued.app === 'sz' ? ['wait', '대기 (이어서 시작)'] : s.n ? ['', '끝남' + (s.at ? ' · ' + s.at.slice(11, 16) : '')] : ['', '준비'];
  const sLine = s.running ? `${s.done} / ${s.of}건 · 경과 <b>${dur(s.elapsed)}</b>` + (s.avg ? ` · 건당 <b>${dur(s.avg)}</b>` : '') + (s.eta ? ` · 남은 예상 <b>${dur(s.eta)}</b> (${endAt(s.eta)}쯤 끝)${rough(s)}` : '')
    : s.n ? `⏱ 걸린 시간 <b>${dur(s.total_sec)}</b> · 건당 <b>${dur(s.avg)}</b>` : (sl.todo ? `목록 ${sl.todo}건 준비됨` + (sl.eta ? ` · 예상 약 <b>${dur(sl.eta)}</b>${rough(sl)}` : '') : '신청 리스트를 넣으면 시작');
  $('#cSz').innerHTML = `<div class="jh"><b>압류추심 검수</b><span class="st ${stz[0]}">${stz[1]}</span></div>
    <div class="desc">결정문·정본·등기부를 전산값과 대조</div>
    <div class="nums"><div><span>검수</span><b>${s.n || 0}</b></div><div class="ok"><span>일치</span><b>${s.ok || 0}</b></div><div class="ng"><span>불일치</span><b>${s.ng || 0}</b></div><div class="chk"><span>확인필요</span><b>${s.chk || 0}</b></div></div>
    ${s.running ? `<div class="bar"><i style="width:${s.of ? Math.min(100, s.done / s.of * 100) : 0}%"></i></div>` : ''}
    <div class="tline">${sLine}</div>
    ${szLive(s)}
    ${sl.name ? `<div class="lst">목록: ${esc(sl.name)} · 이번에 ${sl.todo}건${sl.na ? ` · 대상 아님 ${sl.na}` : ''}${sl.ok && sl.skip_ok ? ` · 이미 정상 ${sl.ok} 건너뜀` : ''}</div>` : ''}
    ${nextList([
      [H.browser ? 'ok' : '', '작업용 브라우저', H.browser ? '연결됨 — 관리 사이트에 로그인돼 있어야 합니다' : '왼쪽 아래 [작업용 브라우저 열기] → 관리 사이트 로그인', ''],
      [sl.todo ? 'ok' : '', '신청 리스트', sl.todo ? `${esc(sl.name)} · 이번에 ${sl.todo}건` + (sl.na ? ` · 대상 아님 ${sl.na}` : '') + (sl.ok && sl.skip_ok ? ` · 이미 정상 ${sl.ok} 건너뜀` : '') + (sl.eta ? ` · 예상 약 ${dur(sl.eta)}${rough(sl)}` : '') : '원래 신청 리스트 엑셀을 검수 화면에 끌어다 놓기', 'sz:console'],
      [s.running ? 'run' : s.n ? 'ok' : '', '검수', s.running ? `${s.done} / ${s.of}건 검수 중` : s.n ? `${s.n}건 끝` : `[${esc(H.book || '')} · ${sl.todo || 0}건 검수 시작]`, 'sz:console'],
      [s.n && !s.running && !(s.ng + s.chk) ? 'ok' : '', '불일치 · 확인필요 보기', s.n ? `${(s.ng || 0) + (s.chk || 0)}건 — 서류로 확인하고 조치 완료` : '검수가 끝나면', 'sz:console'],
    ])}
    <div class="foot"><button class="btn pri" type="button" data-go="sz:console">검수 열기</button><button class="btn" type="button" data-go="sz:history">실행 기록</button><span class="muted" style="align-self:center">검수원장 ${Object.values(s.ledger || {}).reduce((a, b) => a + b, 0)}건</span></div>`;
  const c = p.cnt || {}, done = c.done || 0, rev = c.rev || 0, fail = (c.fail || 0) + (c.fix || 0);
  const stp = H.login.app === 'po' ? ['wait', '로그인 기다림'] : p.running ? ['run', p.paused ? '잠깐 멈춤' : `업로드 중 · 탭 ${p.tabs || 1}개`] : H.queued && H.queued.app === 'po' ? ['wait', '대기 (이어서 시작)'] : p.ran ? ['', p.stopped ? '멈춤' : '끝남'] : ['', '준비'];
  const pLine = p.running ? `경과 <b>${dur(p.elapsed)}</b>` + (p.avg ? ` · 건당 <b>${dur(p.avg)}</b>` : '') + (p.left ? ` · 남은 ${p.left}건` + (p.eta ? ` 예상 <b>${dur(p.eta)}</b> (${endAt(p.eta)}쯤 끝)${rough(p)}` : '') : '')
    : p.todo ? `${p.todo}건 남음 · 예상 약 <b>${dur(p.eta)}</b> (지금 시작하면 ${endAt(p.eta)}쯤 끝)${rough(p)}`
    : p.ran && !p.rough ? `⏱ 건당 평균 <b>${dur(p.avg)}</b>` : (p.n ? `${p.n}건 준비됨` : '신청 리스트를 넣으면 시작');
  $('#cPo').innerHTML = `<div class="jh"><b>지급명령 업로드</b><span class="st ${stp[0]}">${stp[1]}</span></div>
    <div class="desc">양도통지서 → 계약서 → 채권계산서를 관리 사이트에 올림</div>
    <div class="nums"><div class="ok"><span>저장 끝</span><b>${done}</b></div><div class="chk"><span>수기검수</span><b>${rev}</b></div><div class="ng"><span>실패·확인필요</span><b>${fail}</b></div><div><span>남음</span><b>${p.left || (c.wait || 0) + (c.ready || 0)}</b></div></div>
    ${p.running && p.n ? `<div class="bar"><i style="width:${Math.min(100, (p.n - p.left) / p.n * 100)}%"></i></div>` : ''}
    <div class="tline">${pLine}</div>
    ${p.list ? `<div class="lst">목록: ${esc(p.list)} · ${p.n}건${c.na ? ` · 대상 아님 ${c.na}` : ''}</div>` : ''}
    ${nextList([
      [H.browser ? 'ok' : '', '작업용 브라우저', H.browser ? '연결됨 (압류추심과 같은 창)' : '왼쪽 아래 [작업용 브라우저 열기] → 관리 사이트 로그인', ''],
      [p.n ? 'ok' : '', '신청 리스트', p.n ? `${esc(p.list || '')} · ${p.n}건` + ((p.cnt || {}).na ? ` · 대상 아님 ${p.cnt.na}` : '') : '오늘 작업 화면에 끌어다 놓기', 'po:work'],
      [p.n && !p.c_chk ? 'ok' : '', '계약서 맞추기', p.n ? (p.c_chk ? `못 맞춘 ${p.c_chk}건 — 보관함에서 꼬리표 정하기` : '모두 맞춤') : '리스트를 넣으면 보관함과 자동으로', p.c_chk ? 'po:vault' : 'po:work'],
      [p.running ? 'run' : p.ran && !p.left && !fail ? 'ok' : '', '업로드', p.running ? `남은 ${p.left}건 올리는 중` : p.ran ? `저장 ${done} · 실패·확인필요 ${fail}` : `[업로드 시작] — 통지서 → 계약서 → 계산서${p.todo ? ` · ${p.todo}건 예상 약 ${dur(p.eta)}${rough(p)}` : ''}`, 'po:work'],
    ])}
    <div class="foot"><button class="btn pri" type="button" data-go="po:work">오늘 작업 보기</button><button class="btn" type="button" data-go="po:vault">계약서 보관함</button></div>`;
  renderBookCard();
  const TAG = {sz: '압류추심', po: '지급명령', '': '공통'};
  $('#cFeed').innerHTML = `<h2>최근 알림 <span class="muted">두 일 함께</span></h2><div class="feed">${(H.feed || []).map(([t, m, k, a]) => `<div><span>${esc(t)}</span><em class="${a}">${TAG[a] || '공통'}</em><b class="${k}" style="font-weight:400">${esc(m)}</b></div>`).join('') || '<p class="muted">아직 없습니다</p>'}</div>`;
}

/* ---------------------------------------------------------------- 안내줄 · 메뉴 표시 */
function renderBanner() {
  const b = $('#banner'); if (!H) return;
  const cur = VIEW.includes(':') ? VIEW.split(':')[0] : '';
  const r = H.running, other = r && r !== cur ? r : '';
  let html = '', red = false;
  if (H.login && H.login.app) {
    red = true;
    html = `<span>⏸ <b>관리 사이트 로그인이 풀려 ${LABEL[H.login.app]}가 멈춰 있습니다</b> (${esc(H.login.since)}부터) — 작업용 브라우저에서 다시 로그인하면 그 건부터 이어서 합니다.</span>
      <span class="acts"><button class="btn sm" type="button" id="bnBr">작업용 브라우저 열기</button></span>`;
  } else if (cur && other) {
    const s = other === 'sz' ? H.sz : H.po, prog = other === 'sz' ? `${s.done} / ${s.of}건` : `${s.n - s.left} / ${s.n}건`;
    const q = H.queued && H.queued.app === cur;
    html = `<span><b>지금 ${LABEL[other]}가 돌고 있습니다</b> — ${prog}${s.eta ? ` · ${endAt(s.eta)}쯤 끝` : ''}. 작업용 브라우저 하나를 같이 써서 그동안 ${LABEL[cur]} 시작은 잠깁니다 (목록 고르기·설정·지난 결과 보기는 됨).</span>
      <span class="acts"><button class="btn sm" type="button" data-go="${other === 'sz' ? 'sz:console' : 'po:work'}">${LABEL[other]} 보기</button>
      ${q ? `<button class="btn sm" type="button" id="bnUnq">예약 취소 (끝나면 ${LABEL[cur]} 자동 시작 예정)</button>` : `<button class="btn sm pri" type="button" id="bnQ">끝나면 바로 시작</button>`}</span>`;
  } else if (H.queued && H.queued.app) {
    html = `<span>${LABEL[r] || ''}가 끝나면 <b>${LABEL[H.queued.app]}</b>를 이어서 자동 시작합니다 (${esc(H.queued.at)} 예약).</span><span class="acts"><button class="btn sm" type="button" id="bnUnq">예약 취소</button></span>`;
  }
  b.hidden = !html; b.classList.toggle('red', red);
  if (html && b._h !== html) {
    b.innerHTML = html; b._h = html;
    const q = $('#bnQ'); if (q) q.onclick = () => safe(async () => { await api('hub.queue', {app: cur, args: cur === 'sz' ? {kind: 'list'} : {}}); toast(`${LABEL[other]}가 끝나면 ${LABEL[cur]}를 이어서 시작합니다`); tick(); });
    const u = $('#bnUnq'); if (u) u.onclick = () => safe(async () => { await api('hub.unqueue'); toast('예약을 취소했습니다'); tick(); });
    const br = $('#bnBr'); if (br) br.onclick = () => safe(async () => toast(await api('hub.browser_open')));
  }
  if (!html) b._h = '';
}
function renderSide() {
  const st = app => H.login.app === app ? ['wait', '로그인 기다림'] : H.running === app ? ['run', app === 'sz' ? '● 검수 중' : '● 업로드 중'] : H.queued && H.queued.app === app ? ['wait', '대기'] : ['', ''];
  [['sz', '#bSz'], ['po', '#bPo']].forEach(([a, id]) => { const [c, t] = st(a); $(id).className = 'badge ' + c; $(id).textContent = t; });
  const conn = $('#sideConn'); conn.classList.toggle('on', !!H.browser);
  conn.querySelector('span').textContent = H.browser ? '작업용 브라우저 연결됨' : '작업용 브라우저 열기';
  if (H.book && HUB.cfg.books[HUB.cfg.book_i] && H.book !== HUB.cfg.books[HUB.cfg.book_i].name) {   // 자동 판별로 바뀜
    api('hub.books').then(r => { HUB.cfg.books = r.books; HUB.cfg.book_i = r.book_i; renderBooks(); refreshFrames(); });
  }
  renderSideBook();
}

/* ---------------------------------------------------------------- 끌어다 놓기 (앱 창) */
window.hubDropped = res => {
  const app = res.app === 'sz' ? 'sz' : 'po';
  try {
    if (app === 'sz' && res.list) { if (res.list.ok) fwin('sz').hubListLoaded(res.list.data); else toast(res.list.error, true); }
    if (app === 'po' && res.list) fwin('po').hubListLoaded({list: res.list});
    if (res.vault) fwin('po').hubListLoaded({vault: res.vault});
  } catch (e) {}
};
['dragover', 'drop'].forEach(ev => document.addEventListener(ev, e => e.preventDefault()));

/* ---------------------------------------------------------------- 주기적으로 */
let tickT = null;
async function tick() {
  clearTimeout(tickT);
  try {
    H = await api('hub.home');
    renderSide(); renderBanner();
    if (VIEW === 'home' && !document.activeElement.matches('#homeCode')) renderHome();
  } catch (e) {}
  tickT = setTimeout(tick, H && H.running ? 1200 : 2500);
}
window.hubTick = () => tick();
if (new URLSearchParams(location.search).get('demo') === '1') { const sc = document.createElement('script'); sc.src = 'demo.js'; document.body.appendChild(sc); }   // 시안 보기용
async function boot() {
  [HUB, ABOUT] = await Promise.all([api('hub.info'), api('hub.about')]);
  $('#ver').textContent = `v${ABOUT.version}`;
  document.title = `${ABOUT.app} ${ABOUT.version}`;
  applyFold(); applyTheme();
  loadFrames();
  await tick();
  const v = HUB.cfg.start === 'last' && HUB.cfg.last ? HUB.cfg.last : 'home';
  goView(v, false);
}
boot().catch(e => toast(e.message, true));
})();
