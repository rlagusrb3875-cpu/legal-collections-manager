/* 통합 대시보드 — tdb.html 을 본문 자리에 띄워 종합관리 메뉴·테마·화면 이동과 이어 줌.
   자료는 채권 폴더 tdb/업무.db (bridge_tdb.py). 회수 분석에 넣은 원자료로 채우고, 여기서 남긴 결정·업무 시간을 더함.
   시연 판(--demo)이면 예시 자료. 화면 원본은 tools/tdb_src → tools/build_tdb_ui.py 로 묶음. */
'use strict';
(function () {
  const MAP = {tdb_home: 'home', tdb_today: 'today', tdb_an: 'an', tdb_link: 'data', tdb_set: 'm-set'};

  // 메뉴 묶음: 맨 위 「자주 쓰는 것」 다음에 펼친 채로
  MENU_DEFAULT.splice(1, 0, {name: '통합 대시보드', items: Object.keys(MAP)});
  MENU_FOLD_DEFAULT['통합 대시보드'] = false;

  const st = document.createElement('style');
  st.textContent = `.tdb-frame{position:fixed;border:0;z-index:3;display:none;background:var(--bg)}`;
  document.head.appendChild(st);

  const VER = ((document.currentScript && document.currentScript.src) || '').split('v=')[1] || String(Date.now());
  let fr = null, ready = false, want = null, dirty = false;  // dirty: 회수 자료 넣기에 다녀옴 → 다시 불러오기
  function frame() {
    if (fr) return fr;
    fr = document.createElement('iframe');
    fr.className = 'tdb-frame'; fr.title = '통합 대시보드';
    fr.src = 'tdb.html?embed=1&v=' + encodeURIComponent(VER) + '#' + (want || 'home');
    fr.addEventListener('load', () => { ready = true; });
    document.body.appendChild(fr);
    return fr;
  }
  function place() {
    if (!fr) return;
    const m = $('main').getBoundingClientRect();
    Object.assign(fr.style, {left: m.left + 'px', top: m.top + 'px', width: m.width + 'px', height: m.height + 'px'});
  }
  function send(v) { want = v; if (ready && fr) fr.contentWindow.postMessage({tdbGo: v}, '*'); }
  function hide() { if (fr) fr.style.display = 'none'; }

  for (const [id, view] of Object.entries(MAP)) {
    SCREENS[id] = async v => { v.innerHTML = ''; want = view; frame(); place(); fr.style.display = 'block'; if (dirty && ready) { dirty = false; fr.contentWindow.postMessage({tdbReload: 1}, '*'); } send(view); };
  }
  // 대시보드 안에서 화면을 옮기면 종합관리 메뉴 불도 옮김 (다시 그리지 않고)
  window.tdbMark = id => {
    if (!MAP[id]) return;
    CUR = id;
    $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.s === id));
    if (typeof markNav === 'function') markNav();
  };
  const goApp = go;
  go = async function (id, ...rest) { if (!MAP[id]) hide(); if (id === 'rc_data') dirty = true; return goApp.call(this, id, ...rest); };  // eslint-disable-line no-global-assign
  // 채권을 바꾸면 틀을 버려서 그 채권의 업무.db 를 새로 불러오게 함
  if (typeof afterBook === 'function') {
    const abApp = afterBook;
    afterBook = async function (...a) { if (fr) { fr.remove(); fr = null; ready = false; } return abApp.apply(this, a); };  // eslint-disable-line no-global-assign
  }
  // 회수 자료를 새로 넣으면 다음에 열 때 다시 맞추도록 알림
  window.tdbReload = () => { if (fr && ready) fr.contentWindow.postMessage({tdbReload: 1}, '*'); };
  window.addEventListener('resize', place);
  if (window.ResizeObserver) new ResizeObserver(place).observe($('main'));
})();
