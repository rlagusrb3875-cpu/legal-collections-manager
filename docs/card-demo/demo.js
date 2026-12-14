// 시연판: 서버 대신 미리 받아 둔 예시 결과(data/)를 읽는다. 파일 넣기 · 저장 · 지우기는 막는다.
'use strict';
window.DEMO_MSG = "시연판이라 파일을 넣거나 바꿀 수 없습니다 — 지어낸 예시 자료로 화면만 보여 줍니다";
(() => {
  const real = window.fetch.bind(window);
  const MAP = { "/api/state": "data/state.json", "/api/result": "data/result.json", "/api/names": "data/names.json" };
  window.fetch = (path, opt = {}) => {
    const p = String(path), m = (opt.method || "GET").toUpperCase();
    let f = m === "GET" ? MAP[p] : null;
    if (m === "GET" && p.startsWith("/api/pdftext?name=")) f = "data/pdftext_" + decodeURIComponent(p.split("=")[1]).replace(/\.pdf$/i, "") + ".txt";
    if (f) return real(f);
    return Promise.reject(new Error(window.DEMO_MSG));
  };
})();
