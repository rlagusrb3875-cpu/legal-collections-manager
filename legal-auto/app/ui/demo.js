/* 시안 보기용 (주소에 ?demo=1 일 때만 읽음): 오른쪽 아래 작은 판에서 「평소 · 도는 중 · 로그인 풀림」 상태를 바꿔 본다.
   실제 프로그램 상태는 건드리지 않고, 첫 화면·메뉴 표시·안내 띠가 받는 값만 덮어쓴다. */
'use strict';
(() => {
  const SCENES = [
    ['평소', null],
    ['처음 돌릴 때 (기록 없음)', d => { Object.assign(d.sz.list, {rough: true, avg: 35, eta: 35 * (d.sz.list.todo || 7)}); Object.assign(d.po, {todo: 10, rough: true, avg: 30, eta: 300, c_chk: 0}); }],
    ['압류추심 도는 중', d => { d.running = 'sz'; Object.assign(d.sz, {running: true, rough: false, done: 3, of: 7, n: 3, ok: 2, chk: 1, elapsed: 104, avg: 35, eta: 140,
      tabs: 3, cur: [{key: '168557', i: 4, stage: '정본', sec: 12}, {key: '168558', i: 5, stage: '초본', sec: 7}, {key: '168559', i: 6, stage: '화면', sec: 2}],
      recent: [{key: '168556', status: '불일치', sec: 41, issue: '10. 제3채무자 기재 오류'}, {key: '168555', status: '정상', sec: 33, issue: ''}, {key: '168554', status: '정상', sec: 30, issue: ''}],
      stage_avg: {'화면': 3.1, '초본': 6.4, '정본': 14.2, '제3채무자·등기부': 8.8}}); }],
    ['지급명령 도는 중', d => { d.running = 'po'; Object.assign(d.po, {running: true, rough: false, n: 120, left: 73, elapsed: 1690, avg: 36, eta: 2630, tabs: 2, ran: true, cnt: {done: 44, rev: 2, fail: 1}}); }],
    ['로그인 풀림', d => { d.running = 'sz'; d.login = {app: 'sz', since: '14:02'}; Object.assign(d.sz, {running: true, rough: false, done: 3, of: 7, n: 3, ok: 2, chk: 1, elapsed: 104, avg: 35, eta: 140}); }],
    ['끝까지 다 함', d => { Object.assign(d.sz, {n: 7, ok: 5, ng: 1, chk: 1, total_sec: 251, avg: 35.9, at: '2026-12-05 14:20'}); Object.assign(d.po, {ran: true, n: 12, left: 0, avg: 34, c_chk: 0, cnt: {done: 9, rev: 1, na: 2}}); d.browser = true; }],
  ];
  let cur = 0;
  const raw = window.hubRaw;
  window.hubRaw = async (n, a) => {
    const r = await raw(n, a);
    if (n === 'hub.home' && r && r.ok && SCENES[cur][1]) SCENES[cur][1](r.data);
    return r;
  };
  const box = document.createElement('div');
  box.className = 'demo-box';
  box.innerHTML = `<b>시안 보기</b>${SCENES.map(([t], i) => `<button type="button" data-i="${i}" class="${i ? '' : 'on'}">${t}</button>`).join('')}<small>지어낸 자료 · 실제 관리 사이트에 연결 안 함</small>`;
  document.body.appendChild(box);
  box.addEventListener('click', e => {
    if (e.target.closest('b')) return box.classList.toggle('min');   // 제목을 누르면 접기 · 펴기
    const b = e.target.closest('button'); if (!b) return;
    cur = +b.dataset.i;
    box.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
    window.hubTick && window.hubTick();
  });
  const st = document.createElement('style');
  st.textContent = `.demo-box{position:fixed;right:18px;bottom:18px;z-index:99;display:flex;flex-direction:column;gap:4px;background:#17223b;color:#dfe5f1;padding:12px;border-radius:12px;box-shadow:0 12px 32px rgba(20,29,51,.35);font-size:12.5px;min-width:170px}
  .demo-box b{color:#fff;font-size:12px;letter-spacing:.02em;margin-bottom:2px;cursor:pointer}
  .demo-box b::after{content:' ▾';color:#93a0ba}
  .demo-box.min b::after{content:' ▸'}
  .demo-box.min button,.demo-box.min small{display:none}
  .demo-box.min{min-width:0;padding:8px 12px}
  .demo-box button{all:unset;cursor:pointer;padding:6px 10px;border-radius:7px;color:#dfe5f1}
  .demo-box button:hover{background:#22304f}
  .demo-box button.on{background:#365abd;color:#fff;font-weight:700}
  .demo-box small{color:#93a0ba;font-size:11px;margin-top:4px}`;
  document.head.appendChild(st);
})();
