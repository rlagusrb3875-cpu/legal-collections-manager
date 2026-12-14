// 카드 압류대상 추출 — 화면
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let RESULT = null, TAB = "all", SEL = "";

function toast(msg, ms = 2600) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms);
}
async function api(path, opt = {}) {
  const r = await fetch(path, opt);
  const ct = r.headers.get("content-type") || "";
  const body = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(body.error || body || r.status);
  return body;
}
function download(path) {
  path = path.replace("/api/", "data/");   // 시연판: 미리 만들어 둔 예시 엑셀
  const a = document.createElement("a"); a.href = path; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
}

// ---------------------------------------------------------------- 1. PDF
async function addPdfs(files) {
  if (window.DEMO_MSG) return toast(window.DEMO_MSG, 4000);
  files = [...files].filter((f) => /\.pdf$/i.test(f.name));
  if (!files.length) return toast("PDF 파일만 넣을 수 있습니다");
  const prog = $("#pdfProg"); prog.hidden = false;
  let i = 0;
  for (const f of files) {
    i++;
    prog.querySelector("i").style.width = (i / files.length) * 100 + "%";
    prog.querySelector("span").textContent = `읽는 중 ${i} / ${files.length} · ${f.name}`;
    try {
      await api("/api/pdf?name=" + encodeURIComponent(f.name), { method: "POST", body: f });
    } catch (e) { toast(`${f.name}: ${e.message}`); }
  }
  prog.hidden = true;
  await refresh();
  toast(`PDF ${files.length}개를 읽었습니다`);
}

function renderFiles(st) {
  const fs = st.files;
  const cards = fs.reduce((a, f) => a + f.cards, 0);
  const prob = fs.filter((f) => f.problem).length;
  const none = fs.filter((f) => !f.problem && !f.cards).length;
  const nocr = fs.filter((f) => f.ocr).length;
  $("#pdfStat").innerHTML = fs.length
    ? `<span>PDF <b>${fs.length}</b>개</span><span>카드 <b>${cards}</b>장</span>` +
      (none ? `<span>개설 내역 없음 <b>${none}</b></span>` : "") +
      (nocr ? `<span>OCR로 읽음 <b>${nocr}</b></span>` : "") +
      (prob ? `<span style="color:var(--chk)">못 읽음 <b>${prob}</b></span>` : "") +
      `<a class="hint" href="#" id="clearPdf" style="margin-left:auto">모두 지우기</a>`
    : "";
  $("#pdfList").innerHTML = fs.map((f) => `
    <div class="f ${SEL === f.key ? "sel" : ""}" data-key="${esc(f.key)}" data-name="${esc(f.name)}">
      <span class="k">${esc(f.key)}</span>
      <span class="n">${f.problem ? "" : (f.ocr ? '<span class="tag c" title="글자 없는 그림 PDF — OCR로 읽음">OCR</span> ' : "") + (f.cards ? `카드 ${f.cards}장` : "개설 내역 없음")}</span>
      ${f.problem ? `<span class="p">${esc(f.problem)}</span>` : ""}
      <span class="x">${f.name !== f.key + ".pdf" ? esc(f.name) + " · " : ""}<a data-text="${esc(f.name)}">PDF 글자 보기</a></span>
    </div>`).join("");
  const c = $("#clearPdf");
  if (c) c.onclick = async (e) => { e.preventDefault(); await api("/api/pdf/clear", { method: "POST" }); SEL = ""; refresh(); };
}

$("#pdfList").addEventListener("click", async (e) => {
  const t = e.target.closest("a[data-text]");
  if (t) {
    const txt = await api("/api/pdftext?name=" + encodeURIComponent(t.dataset.text));
    $("#tTitle").textContent = t.dataset.text; $("#tBody").textContent = txt; $("#mText").hidden = false;
    return;
  }
  const row = e.target.closest(".f"); if (!row) return;
  SEL = SEL === row.dataset.key ? "" : row.dataset.key;
  $("#q").value = SEL;
  if (SEL) setTab("all");
  document.querySelectorAll(".files .f").forEach((x) => x.classList.toggle("sel", x.dataset.key === SEL));
  renderTable();
});

// ---------------------------------------------------------------- 2. 원자료
async function addRaw(file) {
  if (window.DEMO_MSG) return toast(window.DEMO_MSG, 4000);
  if (!file) return;
  try {
    await api("/api/raw?name=" + encodeURIComponent(file.name), { method: "POST", body: file });
    toast("압류추심 원자료를 읽었습니다");
  } catch (e) { toast(e.message, 5000); }
  refresh();
}
function renderRaw(st) {
  const r = st.raw, el = $("#rawInfo");
  if (st.raw_error) { el.innerHTML = `<span class="err">못 읽음: ${esc(st.raw_error)}</span>`; return; }
  if (!r) { el.innerHTML = `<span class="hint">아직 안 넣음 — 안 넣으면 신청 이력을 알 수 없어 모든 카드가 「확인 필요」</span>`; return; }
  el.innerHTML = `<div><b>${esc(r.name)}</b> <span class="hint">(${esc(r.sheet)} 시트)</span>
      <a class="hint" href="#" id="clearRaw" style="float:right">지우기</a></div>
    <div>채무자 <b>${r.debtors}</b>명 · 신청 <b>${r.apps}</b>건 · 제3채무자 줄 <b>${r.lines}</b>개${r.none ? ` · 이력 없음 <b>${r.none}</b>명` : ""}</div>` +
    (r.problem_count ? `<details><summary class="warn">건너뛴 줄 ${r.problem_count}개</summary><ul>${r.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></details>` : "");
  $("#clearRaw").onclick = async (e) => { e.preventDefault(); await api("/api/raw/clear", { method: "POST" }); refresh(); };
}

// ---------------------------------------------------------------- 3. 결과
const cardView = (pick) => ({
  heads: ["채무자키", "제3채무자", "기관1", "기관2", "카드종류", "개설일자", "검토 구분", "기존 신청일", "비고"],
  rows: (R) => sortCards(R.cards.filter(pick)),
  cells: (r) => [
    `<td class="key">${esc(r.채무자키)}</td>`, `<td><b>${esc(r.제3채무자)}</b></td>`,
    `<td class="sub">${esc(r.기관1)}</td>`, `<td class="sub">${esc(r.기관2)}</td>`, `<td>${esc(r.카드종류)}</td>`, `<td class="date">${esc(r.개설일자)}</td>`,
    `<td><span class="tag ${TAGC[r["검토 구분"]] || "x"}">${esc(r["검토 구분"])}</span></td>`,
    `<td class="date">${esc(r["기존 신청일"])}</td>`, `<td class="memo">${r.비고 ? `<span class="note" title="${esc(r.사유)}">${esc(r.비고)}</span>` : ""}</td>`],
});
const NEW = "추가 검토 대상", HAS = "기존 신청이력 있음", CHK = "확인 필요";
const TAGC = { [NEW]: "t", [HAS]: "x", [CHK]: "c" };
const ORDER = { [NEW]: 0, [CHK]: 1, [HAS]: 2 };
const sortCards = (cs) => [...cs].sort((a, b) =>
  a.채무자키.localeCompare(b.채무자키) || ORDER[a["검토 구분"]] - ORDER[b["검토 구분"]] || a.개설일자.localeCompare(b.개설일자));
const VIEWS = {
  all: cardView(() => true),
  ok: cardView((c) => c["검토 구분"] === NEW),
  chk: cardView((c) => c["검토 구분"] === CHK),
  done: cardView((c) => c["검토 구분"] === HAS),
  checks: {
    heads: ["구분", "채무자키", "내용"],
    rows: (R) => [
      ...R.checks,
      ...R.unknown_names.map((u) => ({ 구분: "이름표", 채무자키: u["채무자키 예"],
        내용: `「${u["기관 이름"]}」 이름표에 없음 (${u.건수}명) — 신청서 제3채무자 이름과 글자가 같아야 맞춤. 다르게 쓰면 「기관 이름표」에 추가` })),
    ],
    cells: (r) => [`<td>${esc(r.구분)}</td>`, `<td class="key">${esc(r.채무자키)}</td>`, `<td>${esc(r.내용)}</td>`],
  },
};

function setTab(t) {
  TAB = t;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  renderTable();
}
$("#tabs").onclick = (e) => { const b = e.target.closest("button"); if (b) setTab(b.dataset.tab); };
$("#q").oninput = () => { SEL = ""; renderTable(); };

function renderTable() {
  const R = RESULT, v = VIEWS[TAB];
  const has = R && (R.cards.length || R.checks.length);
  $("#empty").hidden = !!has;
  $("#tbl").hidden = !has;
  if (!has) return;
  const q = $("#q").value.trim().toLowerCase();
  let rows = v.rows(R);
  if (q) rows = rows.filter((r) => Object.values(r).some((x) => String(x ?? "").toLowerCase().includes(q)));
  $("#tbl thead").innerHTML = "<tr>" + v.heads.map((h) => `<th>${h}</th>`).join("") + "</tr>";
  $("#tbl tbody").innerHTML = rows.length
    ? rows.map((r) => `<tr class="${r["검토 구분"] === CHK ? "chk" : ""}">${v.cells(r).join("")}</tr>`).join("")
    : `<tr><td colspan="${v.heads.length}" class="hint" style="text-align:center;padding:30px">${q ? "찾는 글에 맞는 줄이 없습니다" : TAB === "ok" ? "추가 검토 대상 카드가 없습니다" : "없음"}</td></tr>`;
}

function renderResult() {
  const R = RESULT, s = R.stats;
  $("#cntAll").textContent = R.cards.length;
  $("#cntOk").textContent = s.target_cards;
  $("#cntChk").textContent = s.check_cards;
  $("#cntDone").textContent = s.has_cards;
  $("#cntChecks").textContent = VIEWS.checks.rows(R).length;
  $("#chips").innerHTML = s.pdf ? [
    `채무자 <b>${new Set(R.cards.map((c) => c.채무자키)).size}</b>명`, `카드 <b>${R.cards.length}</b>장`,
    `${NEW} <b>${s.target_cards}</b>`, `${CHK} <b>${s.check_cards}</b>`, `${HAS} <b>${s.has_cards}</b>`,
  ].map((x) => `<span class="chip">${x}</span>`).join("") +
    (s.raw ? "" : `<span class="chip warn">압류 원자료를 안 넣어 모두 확인 필요</span>`) : "";
  $("#btnExcel").disabled = !s.pdf;
  renderTable();
}

async function refresh() {
  const st = await api("/api/state");
  renderFiles(st); renderRaw(st);
  RESULT = await api("/api/result");
  renderResult();
}

// ---------------------------------------------------------------- 끌어 놓기 · 단추
function dropZone(zone, input, fn) {
  input.onchange = () => { fn(input.files); input.value = ""; };
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); fn(e.dataTransfer.files); });
}
dropZone($("#dropPdf"), $("#inPdf"), addPdfs);
dropZone($("#dropRaw"), $("#inRaw"), (fs) => addRaw(fs[0]));
// 화면 밖에 떨어뜨려 PDF 가 창에서 열리는 일 막기
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

$("#btnTemplate").onclick = () => download("/api/template.xlsx");
$("#btnExcel").onclick = () => download("/api/result.xlsx");
$("#btnReset").onclick = async () => {
  if (window.DEMO_MSG) return toast(window.DEMO_MSG, 4000);
  if (!confirm("넣은 PDF와 원자료를 이 프로그램에서 모두 지우고 처음부터 할까요?")) return;
  await api("/api/clear", { method: "POST" });
  SEL = ""; $("#q").value = ""; refresh();
};

$("#btnNames").onclick = async () => {
  const r = await api("/api/names");
  $("#namesText").value = r.text; $("#namesText").dataset.def = r.default;
  $("#namesMsg").textContent = r.bad.length ? `잘못 쓴 줄: ${r.bad.join(", ")}번째 (「=」 없음)` : "";
  $("#mNames").hidden = false;
};
$("#namesClose").onclick = () => ($("#mNames").hidden = true);
$("#namesDefault").onclick = () => ($("#namesText").value = $("#namesText").dataset.def);
$("#namesSave").onclick = async () => {
  if (window.DEMO_MSG) return toast(window.DEMO_MSG, 4000);
  const r = await api("/api/names", { method: "POST", body: $("#namesText").value });
  $("#namesMsg").textContent = r.bad.length ? `저장함 · 잘못 쓴 줄: ${r.bad.join(", ")}번째 (「=」 없음) — 그 줄은 안 씀` : "저장함";
  await refresh();
  if (!r.bad.length) { $("#mNames").hidden = true; toast("이름표를 저장하고 다시 판정했습니다"); }
};
$("#tClose").onclick = () => ($("#mText").hidden = true);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") document.querySelectorAll(".modal").forEach((m) => (m.hidden = true)); });

refresh();
