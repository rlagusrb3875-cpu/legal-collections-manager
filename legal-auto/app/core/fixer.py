"""전산 바로 고치기 — 검수에서 고칠 값이 하나로 정해진 칸을 관리 사이트 화면에 고쳐 넣고 저장한 뒤,
화면을 다시 열어 정말 바뀌었는지 읽어 확인한다.

- 제3채무자 표 칸(이름·소관·송달주소·압류구분·안분금액) → 「제3채무자 저장」 (고친 줄의 「선택」 칸을 켬)
- 사건기본정보 칸(위변조바코드·관할법원·법조치세부) → 「압류및추심 수정」 (현업 확인: 이걸 눌러야 위의 수정본이 저장됨)
- 사용자 허락(12-09): 승인요청 건을 고쳐 저장해도 됨. 고친 기록은 이전 값·새 값·항목·법조치키·채무자키.
- 지금 칸 값이 검수 때 읽은 값(old)과 다르면 고치지 않고 건너뜀 (그 사이 사람이 고쳤을 수 있음).
- 칸 모양은 글자 칸 · <select> · MUI 드롭다운(진짜 마우스로 열고 고름) 모두 다룸.

고칠 값(fix) 모양: {what, why, sig:[이름,소관,주소], nth, changes:[{col, pick, old, new, (label), (sig, nth, row)}]}
  col: name(이름 칸) · addr(송달주소 칸) · kind(압류구분) · amt(안분금액) — 표 / field — 사건기본정보 칸(label 글자로 찾음)
"""
import json
import re
import threading
import time
import datetime as dt
from pathlib import Path

import engine as E   # noqa: E402  (app/core 가 sys.path 에 있음 — bridge_sz 와 같은 모듈을 써야 함)
import portal as H   # noqa: E402

JS_CTRL = r"""
const SKIP = ['hidden','checkbox','radio','button','submit','file','image'];
const editable = el => [...el.querySelectorAll('input, textarea')].filter(c =>
  !SKIP.includes((c.type || 'text').toLowerCase()) && !c.readOnly && !c.disabled && vis(c)
  && c.getAttribute('aria-hidden') !== 'true' && !/nativeInput/i.test(c.className || ''));
const curOf = (kind, el) => kind === 'select' ? (el.selectedIndex >= 0 ? el.options[el.selectedIndex].text.trim() : '')
  : kind === 'input' ? (el.value || '').trim() : T(el);
// 칸 안의 고칠 곳: order 순서로 select · 글자 칸 · 드롭다운
const ctrlIn = (root, order, pick) => {
  if (!root) return null;
  for (const k of order) {
    if (k === 'select') { const s = [...root.querySelectorAll('select')].filter(vis); if (s.length) return ['select', pick === 'first' ? s[0] : s[s.length - 1]]; }
    if (k === 'input') { const i = editable(root); if (i.length) return ['input', pick === 'first' ? i[0] : i[i.length - 1]]; }
    if (k === 'trig') { const t = trigsIn(root); if (t.length) return ['trig', pick === 'first' ? t[0] : t[t.length - 1]]; }
  }
  return null;
};
const markCtrl = (c) => { mark(c[1], {select: 'fixsel', input: 'fixin', trig: 'fixtrig'}[c[0]]); return {ok: true, type: c[0], cur: curOf(c[0], c[1])}; };
"""

# 표에서 줄 찾기: engine.extract_third_table 과 같은 방식으로 이름·소관·주소를 읽어 sig·nth 로 그 줄을 고른다.
JS_FIXIN = H._js(JS_CTRL + r"""
const heads = args.heads.map(N);
const valuesOf = el => {
  const vals = [];
  el.querySelectorAll('input, textarea, select, [role="combobox"]').forEach(c => {
    if (c.tagName === 'SELECT') vals.push(c.selectedIndex >= 0 ? c.options[c.selectedIndex].text.trim() : '');
    else if (c.tagName === 'INPUT' || c.tagName === 'TEXTAREA') { if (!SKIP.includes((c.type || '').toLowerCase())) vals.push((c.value || '').trim()); }
    else vals.push((c.innerText || '').trim());
  });
  return vals.length ? vals : [(el.innerText || '').trim()];
};
const tables = [...document.querySelectorAll('table')];
for (const cell of document.querySelectorAll('th,td')) {
  if (!heads.includes(N(cell.innerText))) continue;
  const table = cell.closest('table'), tr = cell.parentElement;
  const hs = [...tr.cells].map(c => N(c.innerText));
  const nameCol = hs.indexOf(N(cell.innerText));
  let ac = hs.findIndex(h => h.includes('송달주소'));
  if (ac < 0) ac = hs.findIndex(h => h.includes('주소'));
  const col = {name: nameCol, addr: ac, kind: hs.findIndex(h => h.includes('압류구분')), amt: hs.findIndex(h => h.includes('안분금액'))}[args.col];
  let rows = [...table.rows].slice([...table.rows].indexOf(tr) + 1);
  if (!rows.length && tables[tables.indexOf(table) + 1]) rows = [...tables[tables.indexOf(table) + 1].rows];
  rows = rows.filter(r => ![...r.cells].every(c => c.tagName === 'TH'));
  const want = args.sig.map(s => N(s));
  const list = [];
  for (const r of rows) {
    const cells = [...r.cells];
    const nv = (cells[nameCol] ? valuesOf(cells[nameCol]) : []).filter(v => v);
    if (!nv.length || /^[\d\s,.\-]*$/.test(nv[0])) continue;
    const av = (ac >= 0 && cells[ac] ? valuesOf(cells[ac]) : []).filter(v => v);
    list.push({r, cells, sig: [nv[0], nv.length > 1 ? nv[nv.length - 1] : '', av.length ? av[av.length - 1] : '']});
  }
  // 이름·소관·주소가 검수 때와 같은 줄 → 없으면 이름·소관만 같은 줄 (주소를 그 사이 누가 고친 경우: 「지금 값 다름」으로 건너뜀)
  let hits = list.filter(x => x.sig.map(N).join('|') === want.join('|'));
  if (!hits.length) hits = list.filter(x => N(x.sig[0]) === want[0] && N(x.sig[1]) === want[1]);
  const seen = list.map(x => x.sig.join(' | '));
  const h = hits[args.nth];
  if (!h) return {ok: false, why: '표에서 그 줄을 찾지 못함', seen: seen.slice(0, 20)};
  if (col === undefined || col < 0) return {ok: false, why: '표에 그 칸(' + args.col + ')이 없음'};
  const box = h.cells[col];
  if (!box) return {ok: false, why: '그 줄에 칸이 없음'};
  const order = (args.col === 'kind') ? ['select', 'trig', 'input'] : ['input', 'select', 'trig'];
  const c = ctrlIn(box, order, args.pick || 'last');
  if (!c) return {ok: false, why: '고칠 수 있는 칸이 없음 (글자로만 보이는 칸)'};
  const chk = [...h.r.querySelectorAll('input[type=checkbox]')].filter(vis)[0];
  if (chk) mark(chk, 'fixchk_' + args.slot);
  return markCtrl(c);
}
return {ok: false, why: '제3채무자 표를 찾지 못함'};""")

# 사건기본정보 칸: 이름표(위변조바코드 · 관할법원 · 법조치세부) 바로 옆 칸
JS_FIELD = H._js(JS_CTRL + r"""
const want = N(args.label);
const labs = [...document.querySelectorAll('th,td,label,span,div,dt,p,b,strong')].filter(e => vis(e) && N(T(e)) === want
  && ![...e.children].some(c => N(T(c)) === want));
for (const lab of labs) {
  if (lab.closest('table') && lab.tagName === 'TH' && lab.closest('tr') && lab.closest('tr').cells.length > 2
      && [...lab.closest('tr').cells].every(c => c.tagName === 'TH')) continue;   // 표 머리글(법조치내역 표 등)은 건너뜀
  const nx = lab.nextElementSibling;
  const tries = [nx, nx && nx.nextElementSibling, lab.closest('.MuiFormControl-root,.MuiTextField-root'),
                 lab.parentElement && lab.parentElement.nextElementSibling];
  for (const r of tries) {
    const c = ctrlIn(r, ['input', 'select', 'trig'], 'first');
    if (c) return markCtrl(c);
  }
}
return {ok: false, why: '「' + args.label + '」 칸을 찾지 못함'};""")

# <select> 에서 고르기: 글자가 같은 것 → (+ 로 이은 값이면) 낱말 모음이 같은 것 → 끝이 같은 것(○○지원)
JS_SELECT_OPT = H._js(r"""
const el = document.querySelector('[data-po="fixsel"]');
if (!el) return null;
const want = N(args), parts = s => N(s).split(/[+,/]/).filter(x => x).sort().join('+');
const opts = [...el.options];
let o = opts.find(x => N(x.text) === want) || opts.find(x => want.includes('+') && parts(x.text) === parts(args));
if (!o) { const ends = opts.filter(x => N(x.text).length >= 4 && want.endsWith(N(x.text))); if (ends.length === 1) o = ends[0]; }
if (!o) return {ok: false, opts: opts.map(x => x.text.trim()).slice(0, 40)};
el.value = o.value; el.selectedIndex = opts.indexOf(o);
fire(el, 'input', 'change');
return {ok: true, text: o.text.trim()};""")

# 글자 칸에 값 넣기 (진짜 입력이 안 들어갔을 때만): React·MUI 도 알아듣게 원래 setter + input/change
JS_SETVAL = H._js(r"""
const el = document.querySelector('[data-po="fixin"]');
if (!el) return null;
const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, args);
fire(el, 'input', 'change');
el.blur && el.blur();
return (el.value || '').trim();""")

JS_SELECT = H._js(r"""
const el = document.querySelector('[data-po="fixin"]');
if (!el) return false;
el.focus(); el.select && el.select();
return true;""")

JS_VAL = H._js(r"""
const el = document.querySelector('[data-po="fixin"]');
if (!el) return null;
if (args) { fire(el, 'change'); el.blur && el.blur(); }
return (el.value || '').trim();""")

JS_CHECK = H._js(r"""
const el = document.querySelector('[data-po="'+args+'"]');
if (!el) return null;
if (!el.checked) el.click();
return el.checked;""")

# 저장 단추 (글자로 찾음, 띄어쓰기 무시)
JS_SAVEBTN = H._js(r"""
const b = btnAny(args)[0];
mark(b, 'fixsave');
return !!b;""")

# 저장 뒤 화면 안에 뜬 확인 창(MUI 등)의 [확인]·[예] — 알림창(alert/confirm)은 cdp 가 자동으로 누름
JS_MODAL = H._js(r"""
const dlg = [...document.querySelectorAll('[role=dialog],[role=alertdialog],.modal,[class*="Dialog"],[class*="dialog"]')].filter(vis).pop();
if (!dlg) return null;
const said = T(dlg).slice(0, 200);
const ok = ['확인','예','저장','수정','네','OK'].map(w => findBtns(w, dlg)[0]).find(b => b);
if (ok) { mark(ok, 'fixok'); return {said, ok: true}; }
return {said, ok: false};""")

BAD = r"실패|오류|에러|error|권한|할 수 없|불가|선택하|입력하"
SAVE_TABLE, SAVE_FIELD = "제3채무자 저장", "압류및추심 수정"


class FixError(Exception):
    pass


class _Picker(H.Worker):
    """관리 사이트 MUI 드롭다운 고르기(H.Worker.pick)를 지금 탭에 그대로 쓰기 위한 껍데기"""
    def __init__(self, page, t):
        self.page, self.t = page, t


def _press(page, frame, mark):
    return H._press(page, frame, mark)


def _same(label, a, b):
    """다시 읽은 값이 새 값과 같은지 (띄어쓰기 무시 · 관할법원 표기 · 법조치세부 순서 · 금액 쉼표)"""
    a, b = E.norm_space(a or ""), E.norm_space(b or "")
    if a == b or a.replace(" ", "") == b.replace(" ", ""):
        return True
    if label == "관할법원":
        return E.court_match(a, b)
    if label in ("법조치세부", "kind") and "+" in (a + b):
        return sorted(x for x in re.split(r"[+,/]", a) if x) == sorted(x for x in re.split(r"[+,/]", b) if x)
    if label == "amt":
        return E.to_int(a) is not None and E.to_int(a) == E.to_int(b)
    return False


def _put(page, frame, r, new, what, cfg):
    """표시해 둔 칸(r['type'])에 새 값 넣기 → 칸에 보이는 글자"""
    if r["type"] == "select":
        o = frame.evaluate(JS_SELECT_OPT, new) or {}
        if not o.get("ok"):
            raise FixError("목록에 「" + new + "」이 없음" + (f" (있는 값: {', '.join(o.get('opts') or [])[:200]})" if o.get("opts") else ""))
        return o.get("text") or ""
    if r["type"] == "trig":
        _Picker(page, float(cfg.get("timeout") or 20)).pick(frame, "fixtrig", new, what)
        return new
    _press(page, frame, "fixin")
    time.sleep(0.15)
    frame.evaluate(JS_SELECT, None)
    try:
        page.send("Input.insertText", {"text": new})
    except Exception:
        pass
    time.sleep(0.1)
    got = frame.evaluate(JS_VAL, True)
    if E.norm_space(got or "") != E.norm_space(new):
        got = frame.evaluate(JS_SETVAL, new)
    return got


def _expect_sig(sig, ch):
    sig = list(sig)
    if ch["col"] == "addr":
        sig[2] = ch["new"]
    elif ch["col"] == "name":
        if ch["pick"] == "last" and sig[1]:
            sig[1] = ch["new"]
        else:
            sig[0] = ch["new"]
    return sig


def _open(page, url, key, cfg):
    page.goto(url, wait_until="domcontentloaded", timeout=cfg["batch_page_timeout"] * 1000)
    screen, frame, shown = E.wait_case_page(page, key, cfg)
    if H.is_login(page):
        raise FixError("관리 사이트 로그인이 필요합니다")
    if shown and key and str(shown) != str(key):
        raise FixError(f"다른 건 화면이 열림 ({shown})")
    return screen, frame


def _save(page, frame, button, cfg, log):
    """저장 단추 누르고 알림·화면 안 확인창 처리 → (알림 글, 오류 같음)"""
    if not frame.evaluate(JS_SAVEBTN, button):
        raise FixError(f"「{button}」 단추를 찾지 못함 — 저장 안 됨")
    n0 = len(page.dialogs)
    page._load.clear()
    _press(page, frame, "fixsave")
    said = []
    end = time.time() + float(cfg.get("timeout") or 20)
    while time.time() < end:
        time.sleep(0.4)
        if len(page.dialogs) > n0 or page._load.is_set():
            break
        m = frame.evaluate(JS_MODAL, None)
        if m:
            said.append(m.get("said") or "")
            if m.get("ok") and not re.search(BAD, m.get("said") or "", re.I):
                _press(page, frame, "fixok")
                time.sleep(0.6)
                continue
            break
        if frame.evaluate(H.JS_SAVED, None):
            break
    time.sleep(0.8)
    said += [m for _, m in page.dialogs[n0:]]
    said_s = "; ".join(s for s in said if s)
    if said_s:
        log(f"    「{button}」 알림: {said_s[:150]}")
    bad = bool(re.search(BAD, said_s, re.I)) and not re.search(r"(저장|수정).{0,6}(되었|됐|완료)", said_s)
    return said_s, bad


def _apply(page, frame, items, cfg, log, out):
    """items = [(fx, ch)] 한 저장 단추로 저장할 칸들 → 넣은 것 [(fx, ch)] (못 넣은 것은 out 에 바로 적음)"""
    heads = cfg["third_debtor_headers"]
    typed, cur_sig = [], {}
    for n, (fx, ch) in enumerate(items):
        if ch["col"] == "field":
            r = frame.evaluate(JS_FIELD, {"label": ch["label"]}) or {}
        else:
            base = tuple(ch.get("sig") or fx["sig"]), int(ch.get("nth", fx.get("nth") or 0))
            sig = cur_sig.get(base, list(base[0]))
            r = frame.evaluate(JS_FIXIN, {"heads": heads, "sig": sig, "nth": base[1], "col": ch["col"],
                                          "pick": ch.get("pick") or "last", "slot": n}) or {}
        if not r.get("ok"):
            out.append({"fx": fx, "ch": ch, "result": "실패", "note": r.get("why") or "칸을 찾지 못함"})
            continue
        lab = ch.get("label") if ch["col"] == "field" else ch["col"]
        if not _same(lab, r.get("cur"), ch["old"]) and not (not (r.get("cur") or "").strip() and not (ch["old"] or "").strip()):
            out.append({"fx": fx, "ch": ch, "result": "건너뜀", "note": f"지금 값이 검수 때와 다름 (지금 「{r.get('cur')}」)"})
            continue
        try:
            got = _put(page, frame, r, ch["new"], fx["what"], cfg)
        except Exception as e:
            out.append({"fx": fx, "ch": ch, "result": "실패", "note": str(e).splitlines()[0][:200]})
            continue
        if not _same(lab, got, ch["new"]):
            out.append({"fx": fx, "ch": ch, "result": "실패", "note": f"칸에 새 값이 들어가지 않음 (칸 글자 「{got}」)"})
            continue
        log(f"    {fx['what']}: 「{ch['old'] or '(빈칸)'}」 → 「{ch['new']}」 입력")
        typed.append((n, fx, ch))
        if ch["col"] in ("name", "addr"):
            cur_sig[base] = _expect_sig(sig, ch)
        if ch["col"] != "field":
            try:
                frame.evaluate(JS_CHECK, f"fixchk_{n}")   # 고친 줄의 「선택」 칸 (선택한 줄만 저장하는 화면 대비)
            except Exception:
                pass
    return [(fx, ch) for _, fx, ch in typed]


def fix_case(page, key, url, fixes, cfg, log=print):
    """한 건 고치기. fixes = 검수 줄의 fix 들(고를 것만). → [{'fx', 'ch', 'result', 'note'}] (바꾼 칸마다)
    result: 고침 / 건너뜀 / 실패. 표 칸 먼저 「제3채무자 저장」, 다시 열어 사건기본정보 칸 「압류및추심 수정」."""
    out = []
    table = [(fx, ch) for fx in fixes for ch in fx["changes"] if ch["col"] != "field"]
    field = [(fx, ch) for fx in fixes for ch in fx["changes"] if ch["col"] == "field"]
    saved = []   # (fx, ch, 알림, 오류같음)
    for items, button in ((table, SAVE_TABLE), (field, SAVE_FIELD)):
        if not items:
            continue
        _, frame = _open(page, url, key, cfg)
        typed = _apply(page, frame, items, cfg, log, out)
        if not typed:
            continue
        try:
            said, bad = _save(page, frame, button, cfg, log)
        except FixError as e:
            out += [{"fx": fx, "ch": ch, "result": "실패", "note": str(e)} for fx, ch in typed]
            continue
        saved += [(fx, ch, said, bad) for fx, ch in typed]
    if not saved:
        return out
    # 다시 열어 읽어 확인
    try:
        screen, frame2 = _open(page, url, key, cfg)
        thirds = E.extract_third_table(frame2, cfg) or []
    except Exception as e:
        screen, thirds = None, None
        out += [{"fx": fx, "ch": ch, "result": "실패", "note": f"저장 뒤 다시 열기 실패: {e}"} for fx, ch, _, _ in saved]
        return out
    # 줄마다 고친 뒤 [이름, 소관, 주소]
    final = {}
    for fx, ch, _, _ in saved:
        if ch["col"] in ("name", "addr"):
            base = (tuple(ch.get("sig") or fx["sig"]), int(ch.get("nth", fx.get("nth") or 0)))
            final[base] = _expect_sig(final.get(base, list(base[0])), ch)
    nsig = lambda t: [E.norm_space(x) for x in (t["name"], t.get("sogwan") or "", t.get("address") or "")]
    for fx, ch, said, bad in saved:
        ok = False
        if ch["col"] == "field":
            ok = _same(ch["label"], (screen or {}).get(ch["label"]), ch["new"])
        else:
            base = (tuple(ch.get("sig") or fx["sig"]), int(ch.get("nth", fx.get("nth") or 0)))
            want = [E.norm_space(x) for x in final.get(base, list(base[0]))]
            rows = [t for t in thirds if nsig(t) == want]
            if not rows:   # 그 사이 사람이 같은 줄의 다른 칸을 고친 경우 — 이름·소관(주소를 고쳤으면 주소도)으로 찾음
                rows = [t for t in thirds if nsig(t)[:2] == want[:2] and (ch["col"] != "addr" or nsig(t)[2] == want[2])]
            t = rows[base[1]] if len(rows) > base[1] else (rows[0] if rows else None)
            if t is not None:
                ok = True if ch["col"] in ("name", "addr") else \
                    _same("kind", t.get("kind"), ch["new"]) if ch["col"] == "kind" else _same("amt", t.get("amount"), ch["new"])
        if ok:
            out.append({"fx": fx, "ch": ch, "result": "고침", "note": "다시 열어 확인"})
        else:
            out.append({"fx": fx, "ch": ch, "result": "실패",
                        "note": "저장 뒤 다시 열어 보니 바뀌지 않음" + (f" (알림: {said[:120]})" if said else "")})
    return out


# ------------------------------------------------------------------ 고친 기록
LOG_PATH = E.BASE_DIR / "고친기록.json"
_LOG_LOCK = threading.Lock()


def item_name(fx, ch):
    """기록의 「항목」: 무엇을 고쳤는지 (관할세무서 — 소관 · 법조치세부·압류구분 — 압류구분(우리은행) 처럼)"""
    row = f"({ch['row']})" if ch.get("row") else ""
    if ch["col"] == "field":
        return f"{fx['what']} — {ch['label']}"
    if ch["col"] == "addr":
        return f"{fx['what']} — 송달주소{row}"
    if ch["col"] == "kind":
        return f"{fx['what']} — 압류구분{row}"
    if ch["col"] == "amt":
        return f"{fx['what']} — 안분금액{row}"
    sig = ch.get("sig") or fx["sig"]
    return f"{fx['what']} — " + ("소관" if ch["pick"] == "last" and sig[1] else "제3채무자명") + row


def load_log():
    try:
        return json.loads(LOG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def add_log(entries):
    with _LOG_LOCK:
        cur = load_log()
        cur.extend(entries)
        LOG_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    return cur


def log_entries(key, debtor_key, results):
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return [{"시각": now, "법조치키": str(key), "채무자키": str(debtor_key or ""), "항목": item_name(r["fx"], r["ch"]),
             "이전 값": r["ch"]["old"] or "", "새 값": r["ch"]["new"], "결과": r["result"], "비고": r.get("note") or ""}
            for r in results]


LOG_COLS = ["시각", "법조치키", "채무자키", "항목", "이전 값", "새 값", "결과", "비고"]


def write_log_xlsx(path=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    path = Path(path or (E.BASE_DIR / "고친기록.xlsx"))
    wb = Workbook()
    ws = wb.active
    ws.title = "고친 기록"
    ws.append(LOG_COLS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A68")
        c.alignment = Alignment(vertical="center")
    for e in reversed(load_log()):
        ws.append([e.get(k, "") for k in LOG_COLS])
    widths = [19, 12, 12, 26, 48, 48, 8, 40]
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)
    return path
