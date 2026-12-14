# -*- coding: utf-8 -*-
"""관리 사이트 화면 자동화 (크롬/엣지 원격 조종, 마우스·키보드를 쓰지 않음)

한 건 = 법조치키 하나
  ② 통지서  : 이미지 화면(채무자키) → 「{채무자명}_1차 양도통지서.pdf」 줄의 다운로드 → 법조치키 폴더
  ③ 계산서  : 법조치 화면 맨 아래 법비용구분 「미적용」 → 생성 → 팝업 합계 = 청구금액 확인 → 파일명 입력 → 저장
  ④ 올리기  : 「파일추가」 → 계약서·통지서 → 세 줄 파일구분 고르기 → 파일추가 옆 [저장]

관리 사이트 화면 코드를 미리 보지 못해서, 버튼은 「보이는 글자」로 찾는다 (파일추가·생성·저장·다운로드·파일명).
화면이 달라 못 찾으면 그 건만 실패로 남기고, 화면 그림과 구조를 기록 폴더에 저장한다 → 고칠 때 씀.
"""
import json
import re
import threading
import time
from pathlib import Path

import cdp

DL_LOCK = threading.Lock()  # 다운로드 위치 설정은 브라우저 전체에 걸리므로 한 번에 하나씩


class StepError(Exception):
    """이 건을 더 진행할 수 없음 (이유는 사람이 읽는 글)"""

    def __init__(self, msg, kind="fail"):
        super().__init__(msg)
        self.kind = kind  # fail | chk | login


def norm(s):
    return re.sub(r"\s+", "", str(s or ""))


def stem(name):
    return re.sub(r"\.[A-Za-z0-9]{2,4}$", "", str(name or ""))


# ------------------------------------------------------------------ 화면 안에서 쓰는 JS
JS_LIB = r"""
const N = s => String(s||'').replace(/\s+/g,'');
const vis = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
const T = el => (el.innerText || el.value || el.textContent || el.getAttribute('title') || el.getAttribute('alt') || '').trim();
const CL = 'button,a,input[type=button],input[type=submit],input[type=image],[onclick],[role=button],img[alt],span[class*=btn],div[class*=btn]';
const clickables = (root) => [...(root||document).querySelectorAll(CL)].filter(vis);
const btnText = el => N(T(el) || el.getAttribute('value') || '');
const findBtns = (txt, root, exact=true) => clickables(root).filter(e => exact ? btnText(e) === N(txt) : btnText(e).includes(N(txt)));
const mark = (el, m) => { document.querySelectorAll('[data-po="'+m+'"]').forEach(x => x.removeAttribute('data-po')); if (el) el.setAttribute('data-po', m); return !!el; };
const up = (el, test, max=8) => { let e = el; for (let i=0; e && i<max; i++, e = e.parentElement) { if (test(e)) return e; } return null; };
const fire = (el, ...evs) => evs.forEach(t => el.dispatchEvent(new Event(t, {bubbles:true})));
const isLogin = () => [...document.querySelectorAll('input[type=password]')].some(vis);
const TRIG = '[role=combobox],[aria-haspopup],[class*="Select-select"],[class*="select"],[class*="Select"],[class*="dropdown"],[class*="Dropdown"],[class*="combo"]';
const isTrig = e => !!(e && e.matches && e.matches(TRIG) && e.tagName !== 'SELECT' && e.tagName !== 'OPTION');
// 글자가 꼭 맞는 가장 안쪽 요소 (버튼 모양이 아닌 div·span 버튼까지)
const leafOf = (txt, root) => [...(root||document).querySelectorAll('*')].filter(e => vis(e) && N(T(e)) === N(txt) && ![...e.children].some(c => N(T(c)) === N(txt)));
const btnAny = (txt, root) => { const a = findBtns(txt, root); return a.length ? a : leafOf(txt, root); };
// 드롭다운 칸: 아이콘(svg)·숨은 칸이 아니라 글자가 보이는 그 칸
const trigsIn = root => {
  const all = [...root.querySelectorAll(TRIG)].filter(e => vis(e) && isTrig(e) && !(e instanceof SVGElement)
    && !e.matches('button,a,input,svg,path,fieldset,legend') && N(T(e)));
  const best = all.filter(e => e.matches('[role=combobox],[aria-haspopup],[class*="Select-select"]'));
  const pool = best.length ? best : all;
  return pool.filter(e => !pool.some(o => o !== e && e.contains(o)));   // 가장 안쪽
};
const center = el => {
  el.scrollIntoView({block: 'center'});
  const r = el.getBoundingClientRect();
  let x = r.left + Math.min(r.width / 2, 60), y = r.top + r.height / 2, w = window;
  try { while (w.frameElement) { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top; w = w.parent; } } catch (e) {}
  return {x, y, w: r.width, h: r.height};
};
"""


def _js(body):
    return "(args) => {" + JS_LIB + body + "}"


JS_CLICK = _js("""
const el = document.querySelector('[data-po="'+args+'"]');
if (!el) return false;
el.scrollIntoView({block:'center'});
el.click();
return true;""")

JS_STATE = _js("""
return {login: isLogin(), title: document.title, url: location.href,
        text: (document.body ? document.body.innerText : '').slice(0, 20000)};""")

# 이미지 화면: 원하는 파일 줄 찾기 → 그 줄의 다운로드 표시
JS_NOTICE = _js(r"""
const want = N(args.want), name = N(args.name);
const leafs = [...document.querySelectorAll('td,li,a,span,div,p,label,th')].filter(e => vis(e) && T(e).length < 300);
const deepest = (pred) => leafs.filter(e => pred(N(T(e))) && ![...e.children].some(c => pred(N(T(c)))));
let hits = deepest(t => t.includes(want)), how = 'exact';
if (!hits.length) { hits = deepest(t => t.includes('1차') && t.includes('양도통지서') && (!name || t.includes(name))); how = 'loose'; }
const pdfs = [...new Set(leafs.map(e => T(e)).filter(t => /\.pdf\s*$/i.test(t)))].slice(0, 40);
if (!hits.length) return {count: 0, pdfs};
const rowOf = h => up(h, e => /^(TR|LI)$/.test(e.tagName) || clickables(e).some(c => /다운|down/i.test(btnText(c) + (c.className||'') + (c.getAttribute('title')||'')) ), 6) || h.parentElement;
const rows = [...new Set(hits.map(rowOf))];
const row = rows[0];
let dl = clickables(row).find(c => /다운|down/i.test(btnText(c) + (c.className||'') + (c.getAttribute('title')||'') + (c.getAttribute('alt')||'')));
if (!dl) dl = (hits[0].closest('a') || hits[0].querySelector('a') || (hits[0].onclick ? hits[0] : null));
mark(dl, 'dl');
return {count: rows.length, how, found: T(hits[0]).slice(0, 120), dl: !!dl, href: dl && dl.href || '', pdfs};""")

# 법조치 화면: 파일 목록 읽기
JS_FILES = _js(r"""
const add = findBtns('파일추가')[0];
if (!add) return {found: false, login: isLogin()};
let box = up(add, e => e.querySelector('table'), 10);
const tables = box ? [...box.querySelectorAll('table')] : [];
const rows = [];
for (const tb of tables) for (const tr of tb.querySelectorAll('tr')) {
  const sel = tr.querySelector('select');
  const trig = sel ? null : trigsIn(tr).pop();   // 글자가 보이는 드롭다운 칸 (아이콘·숨은 칸 말고)
  const tds = [...tr.querySelectorAll('td')];
  let nameTd = tds.find(td => /\.[A-Za-z0-9]{2,4}$/.test(T(td)));
  if (!sel && !trig && !nameTd) continue;
  nameTd = nameTd || tds.find(td => T(td) && !td.querySelector('input,select,button') && !/미리보기|다운로드/.test(T(td)));
  rows.push({name: nameTd ? T(nameTd) : '', gub: sel ? (sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text.trim() : '') : (trig ? T(trig) : ''),
             opts: sel ? [...sel.options].map(o => o.text.trim()) : []});
}
return {found: true, rows};""")

# 계산서: 미적용 고르고 생성 버튼 표시
JS_CALC = _js(r"""
const ctx = s => N((up(s, e => /채권계산서|법비용/.test(e.innerText||''), 4) || {}).innerText || '');
const sels = [...document.querySelectorAll('select')].filter(s => [...s.options].some(o => N(o.text) === '미적용'));
let anchor, custom = false, cur = '';
if (sels.length) {
  const sel = sels.find(s => /채권계산서|법비용/.test(ctx(s))) || sels[sels.length - 1];
  const opt = [...sel.options].find(o => N(o.text) === '미적용');
  sel.value = opt.value; opt.selected = true; fire(sel, 'input', 'change');
  anchor = sel; cur = opt.text;
} else {
  // 끌어올리는 드롭다운(예: MUI Select): 「법비용구분」 글자가 보이는 칸
  const words = /법비용구분|미적용|적용|매입당시/;
  let trig = trigsIn(document).filter(e => words.test(N(T(e))) && N(T(e)).length < 20)
    .sort((a, b) => (/채권계산서/.test(ctx(b)) ? 1 : 0) - (/채권계산서/.test(ctx(a)) ? 1 : 0))[0];
  if (!trig) {
    const leaf = [...document.querySelectorAll('body *')].filter(e => vis(e) && N(T(e)) === '법비용구분' && ![...e.children].some(c => N(T(c)) === '법비용구분')).pop();
    trig = leaf && (up(leaf, isTrig, 4) || leaf);
  }
  if (!trig) return {ok: false, why: '「법비용구분」 칸을 찾지 못함 (일반 선택 칸도, 끌어올리는 칸도 없음)'};
  mark(trig, 'lcsel'); anchor = trig; custom = true; cur = T(trig);
}
const box = up(anchor, e => findBtns('생성', e).length, 6);
const gen = box && findBtns('생성', box)[0];
if (!gen) return {ok: false, why: '「생성」 버튼을 찾지 못함'};
mark(gen, 'gen');
return {ok: true, custom, cur};""")

# 끌어올리는 드롭다운: 열기 전에 화면에 이미 있던 같은 글자 표시(목록 항목과 헷갈리지 않게)
JS_PREMARK = _js(r"""
const want = N(args);
document.querySelectorAll('[data-po-pre]').forEach(e => e.removeAttribute('data-po-pre'));
[...document.querySelectorAll('body *')].filter(e => N(T(e)) === want).forEach(e => e.setAttribute('data-po-pre', '1'));
return true;""")

JS_POS = _js("""
const el = document.querySelector('[data-po="'+args+'"]');
return el ? center(el) : null;""")

# 열린 목록에서 글자가 같은 항목 표시
JS_OPT = _js(r"""
const want = N(args.text), trig = document.querySelector('[data-po="'+args.trig+'"]');
const inTrig = e => trig && (trig === e || trig.contains(e));
const fading = l => { for (let e = l, i = 0; e && i < 6; e = e.parentElement, i++) {   // 닫히는 중인 목록(흐려짐·숨김·닫힘 표시)
  const cs = getComputedStyle(e); if (+cs.opacity < 0.5 || cs.visibility === 'hidden' || cs.pointerEvents === 'none' || e.getAttribute('aria-hidden') === 'true') return true; } return false; };
const all = [...document.querySelectorAll('[role=listbox],[role=menu],[role=presentation] ul,[class*=Popover] ul,[class*=Menu-list],[class*=menu],[class*=options],[class*=dropdown] ul')].filter(vis);
const lists = all.filter(l => !fading(l));
// 여러 목록이 떠 있으면 이 칸의 목록을 먼저: aria-controls 로 이어진 것 → 칸에 가장 가까운 것 → 가장 나중에 뜬 것
// (앞 줄에서 고른 목록이 닫히는 동안 남아 있다가 거기서 눌려, 통지서가 「양수도계약서」로 저장되던 일 — 2026-12-08)
const ctl = trig && (trig.getAttribute('aria-controls') || trig.getAttribute('aria-owns'));
const own = ctl && document.getElementById(ctl);
const tb = trig ? trig.getBoundingClientRect() : null;
const dist = l => { if (!tb) return 0; const r = l.getBoundingClientRect(), cx = tb.left + tb.width / 2, cy = tb.top + tb.height / 2;
  return Math.max(r.left - cx, 0, cx - r.right) + Math.max(r.top - cy, 0, cy - r.bottom); };
const order = new Map(lists.map((l, i) => [l, i]));
lists.sort((a, b) => ((own && own.contains(b)) ? 1 : 0) - ((own && own.contains(a)) ? 1 : 0) || dist(a) - dist(b) || order.get(b) - order.get(a));
let el = null;
for (const l of lists) {
  const hit = [...l.querySelectorAll('*')].filter(e => vis(e) && N(T(e)) === want && ![...e.children].some(c => N(T(c)) === want) && !inTrig(e));
  if (hit.length) { el = up(hit[0], e => e.matches('[role=option],[role=menuitem],li'), 3) || hit[0]; break; }
}
if (!el) {   // 목록 상자를 못 알아본 경우: 열기 전에는 없던 같은 글자
  const fresh = [...document.querySelectorAll('body *')].filter(e => vis(e) && !e.hasAttribute('data-po-pre') && N(T(e)) === want
    && ![...e.children].some(c => N(T(c)) === want) && !inTrig(e) && e.tagName !== 'OPTION');
  const near = fresh.filter(e => !fading(e)).sort((a, b) => dist(a) - dist(b));
  el = near.length ? (up(near[0], e => e.matches('[role=option],[role=menuitem],li'), 3) || near[0]) : null;
}
const seen = [...new Set(lists.flatMap(l => [...l.querySelectorAll('[role=option],[role=menuitem],li')].filter(vis).map(e => T(e))))].slice(0, 30);
if (!el) return {found: false, open: lists.length > 0, seen};
mark(el, 'opt');
return {found: true, open: lists.length > 0, seen};""")

# 지금 떠 있는 끌어올림 목록 수 (앞 칸 목록이 다 닫힌 뒤에 다음 칸을 열려고)
JS_OPENLISTS = _js(r"""
return [...document.querySelectorAll('[role=listbox],[role=menu],[class*=Popover-root],[class*=MuiPopover]')].filter(vis).length;""")

JS_TRIGVAL = _js("""
const el = document.querySelector('[data-po="'+args.trig+'"]');
if (!el) return {gone: true};
const box = el.parentElement || el;
const hid = [...box.querySelectorAll('input')].map(i => i.value);
const txt = T(el) || T(box);
return {text: txt, ok: N(txt) === N(args.text) || N(T(el)).includes(N(args.text)) || hid.some(v => N(v) === N(args.text))};""")

# 키보드로 고를 때: 지금 초점이 간 항목 글자
JS_ACTIVE = _js("""
const a = document.activeElement;
const lists = [...document.querySelectorAll('[role=listbox],[role=menu]')].filter(vis);
const cur = lists.map(l => l.querySelector('[aria-selected=true].Mui-focusVisible,[class*=focused],[class*=Focused],.Mui-focusVisible,[aria-activedescendant]')).find(Boolean);
const ad = a && a.getAttribute('aria-activedescendant');
const adEl = ad && document.getElementById(ad);
return {text: T(adEl || (a && a !== document.body ? a : null) || cur || document.body).slice(0, 40), open: lists.length > 0};""")

# 계산서 팝업(또는 겹친 창): 파일명 칸·저장·닫기 표시
JS_PFORM = _js(r"""
const isLab = e => /^파일명:?$/.test(N(T(e)));
const labs = [...document.querySelectorAll('body *')].filter(e => vis(e) && isLab(e) && ![...e.children].some(isLab));
const INP = 'input[type=text],input:not([type]),textarea';
const rc = e => e.getBoundingClientRect();
for (const lab of labs) {
  const lr = rc(lab);
  // 같은 줄 오른쪽의 글자 칸 (파일 목록 머리글 「파일명」과 헷갈리지 않게)
  const box = up(lab, e => [...e.querySelectorAll(INP)].some(vis), 6);
  const inp = box && [...box.querySelectorAll(INP)].filter(vis).find(i => { const r = rc(i);
    return Math.abs((r.top + r.bottom) / 2 - (lr.top + lr.bottom) / 2) < 30 && r.left >= lr.left; });
  if (!inp) continue;
  const sbox = up(inp, e => btnAny('저장', e).length, 8);
  const sv = sbox && btnAny('저장', sbox).sort((a, b) => Math.hypot(rc(a).left - rc(inp).right, rc(a).top - rc(inp).top) - Math.hypot(rc(b).left - rc(inp).right, rc(b).top - rc(inp).top))[0];
  if (!sv) continue;
  mark(inp, 'fname'); mark(sv, 'psave');
  const cbox = up(sv, e => btnAny('닫기', e).length, 8);
  mark(cbox && btnAny('닫기', cbox)[0], 'pclose');
  return {ok: true, input: true, save: true, value: inp.value};
}
return {ok: false, labs: labs.length};""")

JS_FILL = _js("""
const el = document.querySelector('[data-po="fname"]'); if (!el) return false;
el.focus();
const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value');
if (set && set.set) set.set.call(el, args); else el.value = args;
fire(el, 'input', 'change', 'keyup', 'blur'); return el.value;""")

# 파일추가·저장 버튼, 숨은 파일 칸 표시
JS_UPPREP = _js(r"""
const add = findBtns('파일추가')[0];
if (!add) return {add: false};
mark(add, 'add');
const box = up(add, e => findBtns('저장', e).length, 6);
const sv = box && findBtns('저장', box)[0];
mark(sv, 'fsave');
const area = up(add, e => e.querySelector('table'), 10) || document;
const fi = area.querySelector('input[type=file]') || document.querySelector('input[type=file]');
mark(fi, 'file');
return {add: true, save: !!sv, input: !!fi, multiple: !!(fi && fi.multiple)};""")

# 파일 줄의 파일구분 고르기
JS_GUB = _js(r"""
const want = N(args.name), gub = N(args.gub);
const add = findBtns('파일추가')[0];
const area = (add && up(add, e => e.querySelector('table'), 10)) || document;
let matched = 0, done = 0, opts = [];
for (const tr of area.querySelectorAll('tr')) {
  const names = [...tr.querySelectorAll('td')].map(td => N(T(td)).replace(/\.[A-Za-z0-9]{2,4}$/, ''));
  if (!names.some(n => n === want)) continue;
  const sel = tr.querySelector('select');
  if (!sel) {
    const trig = trigsIn(tr).pop();
    if (!trig) continue;
    matched++;
    if (N(T(trig)) === gub) { done++; continue; }
    mark(trig, 'gsel');
    return {matched, done, custom: true, pending: true, cur: T(trig)};
  }
  matched++;
  opts = [...sel.options].map(o => o.text.trim());
  const o = [...sel.options].find(o => N(o.text) === gub);
  if (!o) continue;
  sel.value = o.value; o.selected = true; fire(sel, 'input', 'change'); done++;
}
return {matched, done, opts};""")

# [저장] 뒤 화면에 뜨는 짧은 안내(알림창이 아닌 토스트)
JS_SAVED = _js(r"""
return [...document.querySelectorAll('body *')].some(e => vis(e) && e.children.length < 3 && T(e).length < 60
  && /(저장|등록|업로드).{0,6}(되었|됐|완료|성공|하였)/.test(T(e)));""")

# 진단용: 화면 구조 요약
JS_DIAG = _js(r"""
const pick = el => ({tag: el.tagName, text: T(el).slice(0, 60), id: el.id || '', name: el.getAttribute('name') || '',
                     cls: (el.className && el.className.baseVal === undefined ? el.className : '').slice(0, 60),
                     onclick: (el.getAttribute('onclick') || '').slice(0, 120), href: (el.getAttribute('href') || '').slice(0, 160)});
return {url: location.href, title: document.title,
  buttons: clickables().slice(0, 300).map(pick),
  selects: [...document.querySelectorAll('select')].map(s => ({...pick(s), opts: [...s.options].map(o => o.text.trim()).slice(0, 40)})),
  inputs: [...document.querySelectorAll('input,textarea')].slice(0, 300).map(i => ({...pick(i), type: i.type, value: (i.value||'').slice(0, 40)})),
  iframes: [...document.querySelectorAll('iframe,frame')].map(f => f.src)};""")


# ------------------------------------------------------------------ 도움 함수
def until(fn, timeout, step=0.25):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except cdp.CDPError:
            pass
        time.sleep(step)
    return last


def each_frame(page, js, arg=None, want=lambda r: r):
    """모든 프레임에서 js 실행 → 조건에 맞는 첫 (프레임, 결과)"""
    for fr in page.frames:
        try:
            r = fr.evaluate(js, arg, timeout=20)
        except Exception:
            continue
        if want(r):
            return fr, r
    return None, None


def page_text(page):
    out = []
    for fr in page.frames:
        try:
            r = fr.evaluate(JS_STATE, None, timeout=15)
            out.append(r.get("text") or "")
        except Exception:
            pass
    return "\n".join(out)


def is_login(page):
    for fr in page.frames:
        try:
            if (fr.evaluate(JS_STATE, None, timeout=10) or {}).get("login"):
                return True
        except Exception:
            pass
    return False


def fill(template, row):
    return (template.replace("{법조치키}", row["lk"]).replace("{채무자키}", row["dk"])
            .replace("{채무자명}", row.get("name") or ""))


def amount_in(text, amt):
    """계산서 글 안에 청구금액이 있는지. → True / False / None(숫자를 못 읽음)"""
    nums = re.findall(r"\d{1,3}(?:,\d{3})+|\d{4,}", text or "")
    if not nums:
        return None
    vals = {int(n.replace(",", "")) for n in nums}
    return amt in vals


# ------------------------------------------------------------------ 단계
class Worker:
    """탭 하나. 한 건씩 받아 처리한다."""

    def __init__(self, browser, cfg, log, rec_dir):
        self.b, self.cfg, self.log, self.rec = browser, cfg, log, Path(rec_dir)
        self.page = browser.contexts[0].new_page()
        self.t = float(cfg.get("timeout") or 20)

    def close(self):
        try:
            self.page.close()
        except Exception:
            pass

    def shot(self, row, tag, page=None):
        try:
            d = self.rec / row["lk"]
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"{time.strftime('%H%M%S')}_{tag}.png"
            (page or self.page).screenshot(p)
            return str(p)
        except Exception:
            return ""

    def dump(self, row, tag, page=None):
        """못 찾았을 때 화면 구조를 기록 → 고칠 때 씀"""
        page = page or self.page
        try:
            d = self.rec / row["lk"]
            d.mkdir(parents=True, exist_ok=True)
            out = []
            for fr in page.frames:
                try:
                    out.append(fr.evaluate(JS_DIAG, None, timeout=15))
                except Exception as ex:
                    out.append({"url": fr.url, "error": str(ex)})
            (d / f"{time.strftime('%H%M%S')}_{tag}_구조.json").write_text(
                json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            self.shot(row, tag, page)
        except Exception:
            pass

    def open(self, url, row, what):
        self.page.goto(url, wait_until="load", timeout=self.t * 1000 * 2)
        self.page.wait_for_load_state("load", timeout=self.t * 1000)
        time.sleep(0.3)
        if is_login(self.page):
            raise StepError("관리 사이트 로그인이 필요합니다 — 열린 브라우저에서 로그인한 뒤 다시 실행하세요", "login")

    def mouse(self, frame, mark):
        """진짜 마우스 누름 (끌어올리는 드롭다운은 mousedown 에 열림 — 스크립트 click 으로는 안 열림)"""
        pos = frame.evaluate(JS_POS, mark, timeout=self.t + 10)
        if not pos:
            raise StepError(f"누를 곳({mark})이 화면에서 사라짐")
        ox, oy = frame.offset() if hasattr(frame, "offset") else (0.0, 0.0)
        x, y = float(pos["x"]) + ox, float(pos["y"]) + oy
        send = self.page.send
        send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1})
        send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "buttons": 0, "clickCount": 1})

    def key(self, name):
        codes = {"ArrowDown": 40, "ArrowUp": 38, "Enter": 13, "Escape": 27, "Home": 36}
        for t in ("rawKeyDown", "keyUp"):
            self.page.send("Input.dispatchKeyEvent", {"type": t, "key": name, "code": name,
                                                      "windowsVirtualKeyCode": codes[name], "nativeVirtualKeyCode": codes[name]})

    def pick_keys(self, frame, trig, text):
        """목록 항목을 마우스로 못 누를 때: 열고 ↓ 로 옮겨 가며 글자가 맞으면 Enter"""
        self.mouse(frame, trig)
        time.sleep(0.4)
        last, same = None, 0
        for _ in range(80):
            a = frame.evaluate(JS_ACTIVE, None) or {}
            cur = norm(a.get("text"))
            if cur == norm(text):
                self.key("Enter")
                return until(lambda: (frame.evaluate(JS_TRIGVAL, {"trig": trig, "text": text}) or {}).get("ok"), 3)
            same = same + 1 if cur == last else 0
            if same >= 3:
                break
            last = cur
            self.key("ArrowDown")
            time.sleep(0.08)
        self.key("Escape")
        return False

    def lists_closed(self, frame, timeout=2.0):
        """앞에서 고른 목록이 아직 닫히는 중이면 다 닫힐 때까지 기다림 (오래 남으면 Esc 한 번)"""
        n = lambda: frame.evaluate(JS_OPENLISTS, None) or 0
        try:
            if n() and not until(lambda: n() == 0, timeout, 0.1):
                self.key("Escape")
                until(lambda: n() == 0, 1.0, 0.1)
        except Exception:
            pass

    def pick(self, frame, trig, text, what):
        """끌어올리는 드롭다운(trig 표시)을 열고 text 항목을 고른 뒤, 칸에 그 글자가 보이는지 확인"""
        self.lists_closed(frame)
        frame.evaluate(JS_PREMARK, text)
        seen = []
        for attempt in range(3):
            try:
                self.page.bring_to_front()
            except Exception:
                pass
            self.mouse(frame, trig)
            r = until(lambda: (lambda x: x if x and x.get("found") else None)(frame.evaluate(JS_OPT, {"text": text, "trig": trig})), 4)
            if not r:
                rr = frame.evaluate(JS_OPT, {"text": text, "trig": trig}) or {}
                seen = rr.get("seen") or seen
                if rr.get("open"):   # 목록은 열렸는데 그 글자가 없음
                    break
                time.sleep(0.4)
                continue
            self.mouse(frame, "opt")
            if until(lambda: (frame.evaluate(JS_TRIGVAL, {"trig": trig, "text": text}) or {}).get("ok"), 3):
                return True
            time.sleep(0.4)
        try:   # 마지막으로 키보드로
            if self.pick_keys(frame, trig, text):
                return True
        except Exception:
            pass
        last = (frame.evaluate(JS_TRIGVAL, {"trig": trig, "text": text}) or {}).get("text") or ""
        if last and not seen:
            seen = [f"칸에 보이는 글자: {last}"]
        raise StepError(f"{what}에서 「{text}」를 고르지 못함" + (f" (목록: {', '.join(seen)})" if seen else ""), "fail")

    def click(self, frame, mark):
        if not frame.evaluate(JS_CLICK, mark, timeout=self.t + 10):
            raise StepError(f"버튼({mark})을 누르지 못함")

    # ---- ② 통지서
    def notice(self, row, folder, dest_name):
        url = fill(self.cfg["prof"]["img"], row)
        want = fill(self.cfg["notice_pat"], row)
        self.open(url, row, "이미지 화면")
        fr, r = None, None
        r0 = until(lambda: each_frame(self.page, JS_NOTICE, {"want": want, "name": row.get("name") or ""},
                                      lambda x: x and x.get("count"))[1], self.t)
        if r0:
            fr, r = each_frame(self.page, JS_NOTICE, {"want": want, "name": row.get("name") or ""},
                               lambda x: x and x.get("count"))
        if not r:
            self.dump(row, "통지서_못찾음")
            _, any_r = each_frame(self.page, JS_NOTICE, {"want": want, "name": ""}, lambda x: x is not None)
            have = ", ".join((any_r or {}).get("pdfs") or []) or "목록에 pdf 가 보이지 않음"
            raise StepError(f"이미지 화면에 「{want}」가 없음 (보이는 파일: {have[:300]})", "fail")
        if r.get("count", 0) > 1:
            self.dump(row, "통지서_여러개")
            raise StepError(f"「{want}」 비슷한 줄이 {r['count']}개 — 하나로 정하지 못함", "chk")
        if not r.get("dl"):
            self.dump(row, "통지서_다운로드버튼")
            raise StepError("그 줄에서 다운로드 버튼을 찾지 못함", "fail")
        note = "" if r.get("how") == "exact" else f" (이름이 조금 다름: {r.get('found')})"
        dest = Path(folder) / dest_name
        with DL_LOCK:
            w = self.page.expect_download(timeout=self.t * 1000 * 3)
            with w:
                self.click(fr, "dl")
            w.value.save_as(dest)
        head = dest.read_bytes()[:5] if dest.exists() else b""
        if not dest.exists() or dest.stat().st_size < 200:
            raise StepError("받은 파일이 비어 있음", "fail")
        if head != b"%PDF-":
            note += " (받은 파일이 PDF 형식이 아닌 것 같음 — 열어서 확인)"
        return f"이미지 화면에서 「{r.get('found') or want}」 받아 폴더에 「{dest_name}」로{note}"

    # ---- 법조치 화면 열기 + 파일 목록
    def open_legal(self, row):
        url = fill(self.cfg["prof"]["tpl"], row)
        self.open(url, row, "법조치 화면")
        r = until(lambda: each_frame(self.page, JS_FILES, None, lambda x: x and x.get("found"))[1], self.t)
        if not r:
            self.dump(row, "법조치화면_파일영역")
            raise StepError("법조치 화면에서 「파일추가」 버튼(파일 영역)을 찾지 못함", "fail")
        return r["rows"]

    def files_now(self):
        _, r = each_frame(self.page, JS_FILES, None, lambda x: x and x.get("found"))
        return (r or {}).get("rows") or []

    # ---- ③ 계산서
    def calc(self, row, up_name, amount_mode):
        fr, r = each_frame(self.page, JS_CALC, None, lambda x: x and x.get("ok"))
        if not r:
            _, r2 = each_frame(self.page, JS_CALC, None, lambda x: x is not None)
            self.dump(row, "계산서_생성버튼")
            raise StepError((r2 or {}).get("why") or "계산서 만드는 칸을 찾지 못함", "fail")
        if r.get("custom") and norm(r.get("cur")) != "미적용":
            try:
                self.pick(fr, "lcsel", "미적용", "법비용구분")
            except StepError:
                self.dump(row, "계산서_법비용구분")
                raise
            fr, r = each_frame(self.page, JS_CALC, None, lambda x: x and x.get("ok"))
            if not r:
                raise StepError("「미적용」을 고른 뒤 「생성」 버튼을 찾지 못함", "fail")
        before = {p.target_id for p in self.page.popups()}
        self.click(fr, "gen")
        # 새 창 또는 같은 화면 위 겹친 창 — 먼저 뜨는 쪽 (예전엔 새 창을 끝까지 기다려 건마다 20초씩 버림)
        box = {}

        def seen():
            pp = self.page.wait_popup(before, timeout=0.05)
            if pp:
                box["pop"] = pp
                return True
            return bool(each_frame(self.page, JS_PFORM, None, lambda x: x and x.get("ok"))[1])
        until(seen, self.t, step=0.2)
        pop = box.get("pop")
        where = pop or self.page
        # 팝업(또는 겹친 창) 안의 파일명 칸이 뜰 때까지
        got = until(lambda: each_frame(where, JS_PFORM, None, lambda x: x and x.get("ok"))[1], self.t * 2)
        if not got:
            self.dump(row, "계산서_팝업", where)
            self._close_pop(pop)
            raise StepError("계산서 창에서 「파일명」 칸·저장 버튼을 찾지 못함", "fail")
        pfr, _ = each_frame(where, JS_PFORM, None, lambda x: x and x.get("ok"))
        time.sleep(0.8)  # 계산서 그림이 다 그려지게
        msg = ""   # 금액은 맞춰 보지 않음 (현업 결정) — 생성된 계산서를 그대로 저장
        v = pfr.evaluate(JS_FILL, up_name)
        if norm(v) != norm(up_name):
            raise StepError("파일명 칸에 글자를 넣지 못함", "fail")
        n0 = len(where.dialogs)
        self.click(pfr, "psave")
        # 저장 → 목록에 들어올 때까지 (팝업이 닫히거나 알림이 뜸)
        until(lambda: (pop and pop.is_closed()) or len(where.dialogs) > n0 or
              any(norm(stem(f["name"])) == norm(stem(up_name)) for f in self.files_now()), self.t)
        said = "; ".join(m for _, m in where.dialogs[n0:])
        self._close_pop(pop)
        ok = until(lambda: any(norm(stem(f["name"])) == norm(stem(up_name)) for f in self.files_now()), self.t)
        if not ok:
            self.dump(row, "계산서_목록에없음")
            raise StepError(f"계산서를 저장했지만 파일 목록에 「{up_name}」가 보이지 않음{(' (알림: ' + said + ')') if said else ''}", "fail")
        return f"미적용 → 생성{msg} → 「{up_name}」 팝업 저장, 파일 목록에 들어옴" + (f" (알림: {said})" if said else "")

    def _close_pop(self, pop):
        if pop and not pop.is_closed():
            try:
                fr, r = each_frame(pop, JS_PFORM, None, lambda x: x and x.get("ok"))
                if fr:
                    fr.evaluate(JS_CLICK, "pclose", timeout=5)
                    time.sleep(0.5)
            except Exception:
                pass
            if not pop.is_closed():
                pop.close()

    # ---- ④ 파일추가 + 파일구분
    def add_files(self, row, files):
        fr, r = each_frame(self.page, JS_UPPREP, None, lambda x: x and x.get("add"))
        if not r:
            self.dump(row, "파일추가버튼")
            raise StepError("「파일추가」 버튼을 찾지 못함", "fail")
        names = [Path(f).name for f in files]
        before = {p.target_id for p in self.page.popups()}
        ok = self.page.files_by_chooser(lambda: self.click(fr, "add"), files, timeout=8)
        how = "파일 선택 창 대신 넣음"
        if not ok:
            pop = self.page.wait_popup(before, timeout=3)
            if pop:  # 파일 추가가 별도 창으로 뜨는 경우
                pfr = until(lambda: next((f for f in pop.frames if f.evaluate(
                    "() => !!document.querySelector('input[type=file]')", timeout=5)), None), self.t)
                if not pfr or not pfr.set_files("document.querySelector('input[type=file]')", files):
                    self.dump(row, "파일추가창", pop)
                    raise StepError("파일 추가 창에서 파일 칸을 찾지 못함", "fail")
                for t in ("업로드", "확인", "추가", "등록", "저장"):
                    if pfr.evaluate(_js(f"const b=findBtns('{t}')[0]; if(b){{b.click();return true}} return false;"), None):
                        break
                until(lambda: pop.is_closed(), self.t)
                how = "파일 추가 창에 넣음"
            else:
                ffr, fi = each_frame(self.page, JS_UPPREP, None, lambda x: x and x.get("input"))
                if not ffr or not ffr.set_files("document.querySelector('[data-po=\"file\"]')", files):
                    self.dump(row, "파일추가_창없음")
                    raise StepError("「파일추가」를 눌러도 파일 고르는 창이 뜨지 않음", "fail")
                how = "숨은 파일 칸에 넣음"
        got = until(lambda: all(any(norm(stem(f["name"])) == norm(stem(n)) for f in self.files_now()) for n in names), self.t)
        if not got:
            self.dump(row, "파일추가_목록")
            raise StepError(f"파일을 넣었지만 목록에 {', '.join(names)} 가 보이지 않음", "fail")
        return f"파일추가 → {', '.join(names)} ({how})"

    def gub_wrong(self, pairs):
        """파일 목록을 다시 읽어 파일구분이 원하는 값과 다른 줄 → [(파일, 원함, 지금)]"""
        rows = self.files_now()
        bad = []
        for name, gub in pairs:
            f = next((f for f in rows if norm(stem(f["name"])) == norm(stem(name))), None)
            if f is None or norm(f.get("gub")) != norm(gub):
                bad.append((name, gub, "줄 없음" if f is None else (f.get("gub") or "빈칸")))
        return bad

    def set_gub(self, row, pairs):
        """줄마다 파일구분을 고른 뒤, 모든 줄을 다시 읽어 다른 줄이 바뀌지 않았는지 확인 (바뀌었으면 한 번 다시 고름)"""
        out = self._set_gub(row, pairs)
        bad = self.gub_wrong(pairs)
        if bad:
            self._set_gub(row, [(n, g) for n, g, _ in bad])
            bad = self.gub_wrong(pairs)
        if bad:
            self.dump(row, "파일구분_확인")
            raise StepError("파일구분을 고른 뒤 다시 보니 " + ", ".join(f"「{stem(n)}」이 「{cur}」(원함: {g})" for n, g, cur in bad)
                            + " — [저장] 안 함", "chk")
        return out + " (전체 줄 다시 확인)"

    def _set_gub(self, row, pairs):
        out = []
        for name, gub in pairs:
            fr, r = each_frame(self.page, JS_GUB, {"name": stem(name), "gub": gub}, lambda x: x and x.get("matched"))
            for _ in range(4):   # 끌어올리는 드롭다운 줄은 하나씩 열어서 고름
                if not (r and r.get("pending")):
                    break
                try:
                    self.pick(fr, "gsel", gub, f"「{stem(name)}」 파일구분")
                except StepError:
                    self.dump(row, "파일구분_고르기")
                    raise
                fr, r = each_frame(self.page, JS_GUB, {"name": stem(name), "gub": gub}, lambda x: x and x.get("matched"))
            if not r:
                self.dump(row, "파일구분_줄없음")
                raise StepError(f"파일 목록에서 「{name}」 줄을 찾지 못함", "fail")
            if not r.get("done"):
                raise StepError(f"「{name}」 파일구분에 「{gub}」가 없음 (있는 값: {', '.join(r.get('opts') or [])})", "chk")
            out.append(f"{stem(name)}={gub}")
        return "파일구분 " + ", ".join(out)

    def final_save(self, row):
        fr, r = each_frame(self.page, JS_UPPREP, None, lambda x: x and x.get("save"))
        if not r:
            self.dump(row, "저장버튼")
            raise StepError("파일추가 옆 [저장] 버튼을 찾지 못함", "fail")
        n0 = len(self.page.dialogs)
        toast0 = bool(each_frame(self.page, JS_SAVED, None, lambda x: x)[1])
        self.page._load.clear()
        self.click(fr, "fsave")
        # 알림창 · 화면 새로 고침 · 「저장되었습니다」 안내 중 먼저 오는 것 (예전엔 알림창만 기다려 없으면 끝까지 기다림)
        until(lambda: len(self.page.dialogs) > n0 or self.page._load.is_set()
              or (not toast0 and bool(each_frame(self.page, JS_SAVED, None, lambda x: x)[1])), self.t)
        time.sleep(0.5)
        said = "; ".join(m for _, m in self.page.dialogs[n0:])
        self.shot(row, "저장후")
        if re.search(r"실패|오류|에러|error|선택하|입력하", said, re.I):
            raise StepError(f"[저장] 후 알림: {said}", "fail")
        return said

    def verify(self, row, names, gubs=None):
        """[저장] 뒤 화면을 다시 열어 → 없는 파일, (gubs 가 있으면) 파일구분이 다른 파일 「이름(지금→원함)」"""
        rows = self.open_legal(row)
        missing = [n for n in names if not any(norm(stem(f["name"])) == norm(stem(n)) for f in rows)]
        for n, g in (gubs or {}).items():
            f = next((f for f in rows if norm(stem(f["name"])) == norm(stem(n))), None)
            if f is not None and f.get("gub") and norm(f["gub"]) != norm(g):
                missing.append(f"{stem(n)} 파일구분({f['gub']}→{g} 이어야 함)")
        return missing


# ------------------------------------------------------------------ 브라우저
# ------------------------------------------------------------------ 채권 고르면 그 채권 주소 열고 로그인 단추 누르기
# 아이디·비밀번호는 브라우저에 저장된 것을 쓴다 (프로그램은 값을 읽지도 넣지도 않음).
# 크롬은 저장된 비밀번호를 사람 손길(진짜 마우스 누름)이 있어야 페이지에 넘겨 주므로 아이디 칸을 한 번 누르고 로그인 단추를 누른다.
JS_LOGIN = _js(r"""
const pw = [...document.querySelectorAll('input[type=password]')].filter(vis)[0];
if (!pw) return {login: false};
const box = pw.closest('form') || up(pw, e => e.querySelectorAll('input').length >= 2 && clickables(e).length > 0, 10) || document.body;
const ids = [...box.querySelectorAll('input')].filter(e => vis(e) && !/^(password|hidden|checkbox|radio|submit|button|image)$/i.test(e.type || 'text'));
mark(ids[0] || pw, 'lid');
const W = ['로그인', 'login', 'signin', 'log in', 'sign in'];
const txt = e => btnText(e).toLowerCase();
let btn = clickables(box).find(e => W.includes(txt(e)))
       || clickables(box).find(e => /로그인|log\s*in|sign\s*in/i.test(T(e) + ' ' + (e.id || '') + ' ' + (e.getAttribute('value') || '')) && !/유지|저장|찾기|기억|간편|인증서/.test(T(e)))
       || box.querySelector('button[type=submit],input[type=submit],input[type=image]')
       || clickables(document).find(e => W.includes(txt(e)));
mark(btn, 'lbtn');
return {login: true, btn: !!btn, label: btn ? (T(btn) || btn.getAttribute('value') || '').slice(0, 20) : ''};""")


def _press(page, frame, mark):
    pos = frame.evaluate(JS_POS, mark, timeout=10)
    if not pos:
        return False
    ox, oy = frame.offset() if hasattr(frame, "offset") else (0.0, 0.0)
    x, y = float(pos["x"]) + ox, float(pos["y"]) + oy
    for t, b in (("mouseMoved", 0), ("mousePressed", 1), ("mouseReleased", 0)):
        ev = {"type": t, "x": x, "y": y}
        if t != "mouseMoved":
            ev.update(button="left", buttons=b, clickCount=1)
        page.send("Input.dispatchMouseEvent", ev)
    return True


def auto_login(page, wait=10):
    """로그인 화면이면 아이디 칸을 누른 뒤 로그인 단추를 누른다 (없으면 비밀번호 칸에서 Enter).
    → ("already"|"done"|"still"|"nobutton", 설명)"""
    hit = None
    for fr in page.frames:
        try:
            r = fr.evaluate(JS_LOGIN, None, timeout=10) or {}
        except Exception:
            continue
        if r.get("login"):
            hit = (fr, r)
            break
    if not hit:
        return "already", "이미 로그인돼 있음"
    fr, r = hit
    _press(page, fr, "lid")
    time.sleep(0.6)   # 저장된 아이디·비밀번호가 칸에 들어갈 틈
    if r.get("btn"):
        _press(page, fr, "lbtn")
    else:
        for t in ("rawKeyDown", "keyUp"):
            page.send("Input.dispatchKeyEvent", {"type": t, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13})
    if until(lambda: not is_login(page), wait, 0.5):
        return "done", f"로그인 단추({r.get('label') or 'Enter'})를 눌러 로그인됨"
    if not r.get("btn"):
        return "nobutton", "로그인 단추를 찾지 못함 — 작업용 브라우저에서 직접 로그인해 주세요"
    return "still", "로그인 단추를 눌렀지만 아직 로그인 화면 — 브라우저에 아이디·비밀번호가 저장돼 있는지 확인하세요"


def book_home(book):
    """채권의 처음 주소: 채권에 「login」이 있으면 그것, 없으면 법조치 주소의 앞부분 (https://crm1101.example.com/)"""
    from urllib.parse import urlsplit
    if (book.get("login") or "").strip():
        return book["login"].strip()
    u = urlsplit((book.get("tpl") or "").replace("{", "").replace("}", ""))
    return f"{u.scheme}://{u.netloc}/" if u.scheme and u.netloc else ""


def browser_ready(port):
    import urllib.request
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1)
        return True
    except Exception:
        return False


def launch_browser(cfg, profile_dir):
    import os
    import subprocess
    port = int(cfg.get("cdp_port") or 9262)
    if browser_ready(port):
        return "이미 열려 있는 작업용 브라우저에 연결합니다."
    env = os.environ
    cands = [cfg.get("browser_path") or ""]
    for base in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    exe = next((c for c in cands if c and os.path.exists(c)), None)
    if not exe:
        raise RuntimeError("크롬·엣지를 찾지 못했습니다. 설정 → 브라우저 경로를 넣어 주세요.")
    args = [exe, f"--remote-debugging-port={port}", f"--user-data-dir={profile_dir}", "--no-first-run",
            "--no-default-browser-check", "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"]
    if cfg.get("headless"):
        args.append("--headless=new")
    if cfg.get("login_url"):
        args.append(cfg["login_url"])
    subprocess.Popen(args)
    for _ in range(40):
        if browser_ready(port):
            break
        time.sleep(0.25)
    return f"작업용 브라우저({os.path.basename(exe)})를 열었습니다 — 그 창에서 관리 사이트에 로그인하세요."


def connect(cfg):
    port = int(cfg.get("cdp_port") or 9262)
    try:
        return cdp.connect(port)
    except Exception as ex:
        raise RuntimeError(f"작업용 브라우저에 연결하지 못했습니다 — 「브라우저 열기」를 먼저 누르세요. ({ex})")


def diagnose(browser, cfg, row, out_dir):
    """한 건으로 이미지 화면·법조치 화면 구조를 저장 (바꾸지 않고 보기만) → 고칠 때 보내 주세요"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    page = browser.contexts[0].new_page()
    res = {}
    try:
        for tag, tpl in (("이미지화면", cfg["prof"]["img"]), ("법조치화면", cfg["prof"]["tpl"])):
            url = fill(tpl, row)
            try:
                page.goto(url, wait_until="load", timeout=40000)
                time.sleep(1.5)
                frames = []
                for fr in page.frames:
                    try:
                        frames.append({"diag": fr.evaluate(JS_DIAG, None, timeout=15),
                                       "html": fr.evaluate("() => document.documentElement.outerHTML", None, timeout=15)})
                    except Exception as ex:
                        frames.append({"url": fr.url, "error": str(ex)})
                (out / f"{tag}_구조.json").write_text(json.dumps([f.get("diag") or f for f in frames], ensure_ascii=False, indent=1), encoding="utf-8")
                for i, f in enumerate(frames):
                    if f.get("html"):
                        (out / f"{tag}_프레임{i}.html").write_text(f["html"], encoding="utf-8")
                page.screenshot(out / f"{tag}.png")
                res[tag] = "저장함"
            except Exception as ex:
                res[tag] = f"실패: {ex}"
    finally:
        page.close()
    return res
