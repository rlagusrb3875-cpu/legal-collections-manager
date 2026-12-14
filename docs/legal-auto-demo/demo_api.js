// 시연판: 서버 대신 미리 기록해 둔 예시 결과(demo_data.json)로 응답한다. 실행 · 저장 · 고치기는 하지 않는다.
'use strict';
(() => {
  if (window === top && new URLSearchParams(location.search).get('mode') !== 'browser') {
    location.replace(location.pathname + '?mode=browser&demo=1'); return;
  }
  const base = new URL('.', document.currentScript.src);
  const MSG = '시연판이라 실제로 실행하거나 바꾸지 않습니다 — 지어낸 예시 결과로 화면만 보여 줍니다';
  const READ = /^(hub\.(home|info|about|set_last)|(sz|po)\.(info|poll|state|browser_status|history|results_view|fixes|fix_log|stats_data|vault_view))$/;
  let DATA = null;
  const load = () => DATA || (DATA = fetch(new URL('demo_data.json', base)).then(r => r.json()));
  const canon = v => Array.isArray(v) ? '[' + v.map(canon).join(',') + ']'
    : (v && typeof v === 'object') ? '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',') + '}' : JSON.stringify(v);
  const real = window.fetch.bind(window);
  window.fetch = async (path, opt = {}) => {
    if (String(path) !== '/api') return real(path, opt);
    const {name, args} = JSON.parse(opt.body || '{}');
    const list = (await load())[name] || [], a = canon(args || {});
    let hit = list.find(([x]) => canon(x) === a);
    if (!hit && READ.test(name)) hit = list[list.length - 1] || (name === 'hub.set_last' ? [null, {ok: true, data: null}] : null);
    return new Response(JSON.stringify(hit ? hit[1] : {ok: false, error: MSG}), {headers: {'Content-Type': 'application/json'}});
  };
})();
