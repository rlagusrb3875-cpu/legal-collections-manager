# -*- coding: utf-8 -*-
"""
압류추심 검수 도구 (v0.6)

전산 화면(법조치 > 압류 및 추심)의 값과 초본/정본 PDF에서 추출한 값을 비교해
일치 / 불일치 / 확인필요 를 판정한다.

실행 예)
  python seizure_checker.py                      # 전산 화면 값 + 화면 파일목록의 초본/정본을 바로 읽어 검수
  python seizure_checker.py --from-folder        # PDF는 다운로드 폴더의 최신 초본/정본 사용
  python seizure_checker.py --chobon a.pdf --jeongbon b.pdf
  python seizure_checker.py --screen-json screen.json --chobon a.pdf --jeongbon b.pdf  # 전산 없이 테스트
  python seizure_checker.py --batch 목록.xlsx     # 일괄 검수 (헤더: 법조치키, URL)
  python seizure_checker.py --dump               # 화면 추출이 안 될 때 화면 HTML 저장(피드백용)
"""
import argparse
import calendar
import datetime as dt
import difflib
import json
import os
import re
import sys
import threading
import time
import traceback
import unicodedata
from pathlib import Path

VERSION = "1.9.0"
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 내장 파이썬(._pth)에서도 같은 폴더 모듈을 찾게
import cdp      # noqa: E402  크롬 원격 디버깅 연결 (Playwright 대체)
import pdfdoc   # noqa: E402  PDF 읽기 (PyMuPDF 대체)


def _data_dir():
    d = os.environ.get("SEIZURE_DATA_DIR")
    if not d:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        d = home / "Documents" / "압류추심검수"
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    return d


BASE_DIR = _data_dir()
CONFIG_PATH = BASE_DIR / "config.json"

# ─────────────────────────────────────────────────────────────
# 설정 (최초 실행 시 config.json 으로 저장됨 → 이후엔 파일을 수정해서 조정)
# ─────────────────────────────────────────────────────────────
DEFAULT_CONFIG = {
    "cdp_port": 9222,
    "page_keyword": "압류 및 추심",
    # mode: column = 머리글 아래 행의 값 / side = 라벨 오른쪽 칸의 값
    "screen_fields": {
        "성명": {"mode": "column", "label": "성명"},
        "주민등록번호": {"mode": "column", "label": "주민등록번호"},
        "초본주소": {"mode": "column", "label": "초본주소"},
        "위변조바코드": {"mode": "side", "label": "위변조바코드"},
        "관할법원": {"mode": "side", "label": "관할법원"},
        "청구금액": {"mode": "side", "label": "청구금액"},
        "독촉비용": {"mode": "side", "label": "독촉비용"},
        "총청구금액": {"mode": "side", "label": "총청구금액"},
        "신청원금": {"mode": "side", "label": "신청원금"},
        "청구내용": {"mode": "side", "label": "청구내용"},
        "법조치세부": {"mode": "side", "label": "법조치세부"},
        "집행권원서류명": {"mode": "side", "label": "집행권원서류명"},
        "신청합계": {"mode": "side", "label": "신청합계"},
        "접수일": {"mode": "side", "label": "접수일"},
        "채무자키": {"mode": "side", "label": "채무자키"},
    },
    "pdf_keywords": {"초본": "초본", "정본": "정본"},
    "third_debtor_headers": ["제3채무자명", "제3채무자", "제3채무자 명", "제3채무자상호"],
    "registry_kinds": ["등기부"],          # 파일구분에 이 낱말이 있으면 법인등기부로 봄
    "background_window": True,            # 일괄 검수용 창을 따로 열어 최소화(다른 작업 방해 최소화)
    "case_key_header": "법조치키",        # 법조치내역 표의 키 열 머리글
    "request_date_header": "승인요청일",  # 이자 종료일과 비교할 열 머리글
    "download_dir": "~/Downloads",
    "stale_minutes": 60,
    # 일부금 청구 기준: 차이 = 정본 기준 계산 총액(승인요청일까지) − 채권잔액(신청합계)
    "partial_gap": 1000000,             # 차이가 이 금액 이상이면 일부금 청구가 기본
    "partial_small_balance": 2000000,   # 채권잔액이 이 금액 이하면
    "partial_small_gap": 500000,        #   차이가 이 금액만 넘어도 일부금 청구
    "batch_page_timeout": 40,  # 일괄: 한 건 화면이 뜰 때까지 최대 대기(초)
    "mixed_books": True,       # 한 리스트에 채권이 섞였을 때: 목록 채권에서 안 열리는 건은 다른 채권으로 열어 봄 (그 채권 양식으로 검수)
    "mixed_probe_sec": 15,     # 다른 채권으로 열어 볼 때 채권마다 기다리는 초
    "batch_pause_sec": 0,      # 일괄: 건 사이 쉬는 시간(초). 전산에 부담이 되면 1~2 로
    "batch_tabs": 3,           # 일괄: 동시에 여는 전산 탭 수 (1~4). 탭마다 남은 건 중 맨 앞 건을 가져감
    "browser_path": "",        # 크롬/엣지 경로 (비우면 자동 탐색)
    "login_url": "",           # [브라우저 열기] 시 처음 열 전산 주소
    # 원래 신청 리스트(URL 칸 없이 법조치키·채무자키만)를 넣으면 이 주소 틀로 법조치 화면 주소를 만든다
    "case_urls": [
        {"name": "1101 채권", "tpl": "https://crm1101.example.com/legal?debtorId={채무자키}&caseId={법조치키}"},
        {"name": "1102 채권", "tpl": "https://crm1102.example.com/legal?debtorId={채무자키}&caseId={법조치키}"},
    ],
    "case_url_i": 0,
    "appr": "승인요청",   # 신청 리스트에 「결재상태」 칸이 있으면 이 값인 건만 검수 (빈칸이면 거르지 않음)
    "address_similarity": 0.85,
    "ocr_engine": "auto",  # auto(rapid→windows→paddle→tesseract) | rapid | windows | paddle | tesseract
    "ocr_min_score": 0.90,   # OCR 이 이 신뢰도보다 낮게 읽은 핵심 값(성명·주민번호·바코드·금액)은 다시 읽어 대조하고, 못 맞추면 확인필요
    "ocr_crosscheck": True,  # 의심 값은 그 줄만 확대해 RapidOCR · Windows OCR 로 한 번 더 읽어 대조
    "ocr_majority": True,    # 세 번 읽어(처음 · RapidOCR 다시 · Windows OCR) 두 번 같으면 일치로 봄 (현업 확인: 둘 중 하나만 틀리는 일이 많음)
    "ocr_min_text_chars": 30,
    "min_hangul_chars": 30,  # 페이지 글자층에 한글이 이보다 적으면 그 페이지는 OCR
    "ocr_dpi": 300,
    "ocr_threshold": 170,  # 이보다 밝은 픽셀(배경 무늬)은 흰색 처리. 0 이면 끔 (글자가 옅은 스캔은 자동으로 높여 글자를 살림)
    "ocr_retry": True,
    "retry_pages_only": True,  # 다시 읽기는 값이 있던 쪽만 (속도). OCR 시험 96칸 오기 288개 놓침 0 · 정확도 같음 확인(12-10) → v3.7.1 부터 켬. 끄면 예전처럼 모든 쪽
    "ocr_deskew": True,    # 기울어진 스캔을 OCR 전에 바로 세우기
    "registry_exclude": [],  # 등기부 검수에서 뺄 제3채무자명 (예: "국민은행") — 첨부·열림·발급일 검사를 하지 않음     # 흐린 스캔: 값을 못 찾거나 전산 값이 안 보이면 다른 전처리(선명·적응 이진화)로 다시 읽기
    "tesseract_cmd": "C:/Program Files/Tesseract-OCR/tesseract.exe",
    # 관할표는 프로그램에 전국 표가 내장됨. 여기에는 변경·누락분만 추가 (예: "경기 화성시": "수원지방법원")
    "court_map": {
    },
    # 채권별 검수 양식 — 채권 이름(또는 "기본") → 양식. 비운 칸은 「기본」을 따름. {세무서} · {공소청} 자리에 이름이 들어감.
    # tax_name: 세무서 제3채무자명 / tax_sogwan: 소관 칸 (비우면 보지 않음) / pros_name: 공소청 제3채무자명. 여러 양식 허용은 " / " 로 나눔
    "book_forms": {},
}
DEFAULT_FORM = {"tax_name": "대한민국(소관:{세무서}) / 대한민국({세무서})", "tax_sogwan": "{세무서}",
                "pros_name": "대한민국({공소청}) / 대한민국(소관:{공소청})"}
# 채권마다 정해진 양식 (현업 확인). 실제 관리 사이트는 이름 칸 + 아래 소관 칸(직접입력)
#   가온: 세무서 = 이름 「대한민국」 + 소관 「○○세무서」 / 우체국 = 이름 「대한민국」
#   crm 채권(1101·1102 …): 세무서 = 이름 「대한민국(소관:○○세무서)」 + 소관 「○○세무서」 / 우체국 = 이름 「대한민국(○○공소청)」
#   pros_name 은 세무서가 아닌 대한민국 줄(우체국 = 과학기술정보통신부 우정사업본부 등)의 이름 칸에도 씀 — {공소청} = 초본 주소지 관할 공소청
# 관리 사이트 법조치세부 드롭다운 값 (사용자 사진 12-10). 두 가지까지만 묶음이 있음 (세 가지 묶음 없음)
DETAIL_OPTIONS = ["관련사건", "기타", "예금", "보험", "예금+보험", "가맹점", "급여", "급여(공무원)", "세무서", "임차금", "증권",
                  "예금+세무서", "예금+증권", "가상화폐", "잉여금(공탁금)", "근저당권부", "가등기권", "지급수수료및대금",
                  "보험+증권", "보험+세무서", "증권+세무서", "선택안함"]
FORM_PRESETS = {
    "가온": {"tax_name": "대한민국", "tax_sogwan": "{세무서}", "pros_name": "대한민국"},
    "crm": {"tax_name": "대한민국(소관:{세무서})", "tax_sogwan": "{세무서}", "pros_name": "대한민국({공소청})"},
}


def form_preset_key(name, sets=None):
    """채권 이름 → 자동으로 쓸 양식 묶음 이름: 묶음 이름이 채권 이름에 들어 있으면 그 묶음(예: 「가온」),
    아니면 crm 번호 채권(4자리 번호·crm)은 「crm」. 없으면 None"""
    n, sets = str(name or ""), (FORM_PRESETS if sets is None else sets)
    for k in sets:
        if k and k != "crm" and k in n:
            return k
    if "crm" in sets and re.search(r"(?i)crm|\b\d{4}\b|^\d{4}", n):
        return "crm"
    return None


def form_sets(cfg):
    """양식 묶음 (설정 form_sets — 사용자가 더하고 고침. 없으면 프로그램 기본: 가온 · crm)"""
    s = cfg.get("form_sets")
    return s if isinstance(s, dict) else FORM_PRESETS


def form_set_for(cfg, name):
    """채권이 쓸 양식 묶음 이름 — 채권별 설정 「set」(「-」 = 묶음 안 씀) → 없으면 자동"""
    sets = form_sets(cfg)
    k = ((cfg.get("book_forms") or {}).get(name) or {}).get("set")
    if k == "-":
        return None
    if k and k in sets:
        return k
    return form_preset_key(name, sets)


# ─────────────────────────────────────────────────────────────
# 검수 항목 켜기/끄기 (config.json "checks": {"barcode": false, ...})
#   끈 항목은 결과에서 빼고, 그 항목에만 필요한 작업(초본·정본 받기, 등기부 열기)도 하지 않는다.
#   docs: 그 항목에 필요한 문서 / third: 제3채무자 표 검토가 필요한지
# ─────────────────────────────────────────────────────────────
CHECKS = [
    # id, 이름, 묶음, 필요한 문서
    ("name", "성명 (초본·정본)", "대상자", ("초본", "정본")),
    ("rrn", "주민등록번호 (초본·정본)", "대상자", ("초본", "정본")),
    ("barcode", "위변조바코드 (정본 집행문)", "사건·문서", ("정본",)),
    ("court", "관할법원 (전산 주소 기준)", "사건·문서", ()),
    ("doctitle", "집행권원 서류명 미기입", "사건·문서", ()),
    ("fee", "독촉비용 (정본 독촉절차비용)", "금액·이자", ("정본",)),
    ("amount", "청구금액·이자계산식 (청구내용·총청구금액·지연이자)", "금액·이자", ("정본",)),
    ("partial", "일부금 청구 (계산 총액 ↔ 채권잔액·「중 일부금」 표기)", "금액·이자", ()),
    ("dup", "제3채무자 중복청구", "제3채무자", ()),
    ("detail", "법조치세부 ↔ 압류구분", "제3채무자", ()),
    ("gov", "공소청·관할세무서 (대한민국)", "제3채무자", ("초본",)),  # 관할세무서는 초본 최종주소로
    ("registry", "법인등기부 (첨부·열림·발급일)", "제3채무자", ()),
    ("apportion", "안분금액 합계 (= 총청구금액)", "제3채무자", ()),
    ("thirdinfo", "제3채무자 이름·주소·대표자 (옛 이름·다른 건과 다른 기재)", "제3채무자", ()),
]
CHECK_IDS = [c[0] for c in CHECKS]
_AMOUNT_ITEMS = ("청구내용", "총청구금액", "지연이자", "이자 종료일", "정본 이자조항")


def check_of(item):
    """결과 행의 항목 이름 → 검수 항목 id (None = 늘 남기는 행: 법조치키·파일 오류 등)"""
    if item == "성명":
        return "name"
    if item == "주민등록번호":
        return "rrn"
    simple = {"위변조바코드": "barcode", "관할법원": "court", "집행권원 서류명": "doctitle", "독촉비용": "fee",
              "제3채무자 중복": "dup", "법조치세부": "detail", "공소청": "gov", "공소청 관할": "gov", "공소청 주소": "gov",
              "관할세무서": "gov", "등기부": "registry", "일부금 판정": "partial", "안분금액 합계": "apportion",
              "제3채무자 기재": "thirdinfo"}
    if item in simple:
        return simple[item]
    if item.startswith(_AMOUNT_ITEMS):
        return "amount"
    return None


def checks_on(cfg):
    ch = cfg.get("checks") or {}
    return {c: ch.get(c, True) is not False for c in CHECK_IDS}


def docs_needed(cfg):
    on = checks_on(cfg)
    return [d for d in ("초본", "정본") if any(on[c[0]] and d in c[3] for c in CHECKS)]


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception as e:
            print(f"[경고] config.json 읽기 실패 → 기본값 사용 ({e})")
    else:
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[안내] 기본 설정 파일 생성: {CONFIG_PATH}")
    cfg["screen_fields"].pop("별지내용1", None)  # 기존 설정 파일에서도 제거된 검사는 읽지 않는다.
    return cfg


# ─────────────────────────────────────────────────────────────
# 1. 전산 화면 추출 (브라우저 DOM 직접 읽기)
# ─────────────────────────────────────────────────────────────
EXTRACT_JS = r"""
(fields) => {
  const norm = s => (s || '').replace(/\s+/g, '');
  const SKIP = ['hidden', 'checkbox', 'radio', 'button', 'submit', 'file'];
  function valueOf(el) {
    if (!el) return null;
    const combos = [...el.querySelectorAll('[role="combobox"], .MuiSelect-select')].filter(c => c.tagName !== 'INPUT');
    if (combos.length) return combos.map(c => (c.innerText || '').trim()).join(' ').trim();
    const vals = [];
    let hasCtl = false;
    el.querySelectorAll('input, textarea, select').forEach(c => {
      if (c.tagName === 'SELECT') {
        hasCtl = true;
        vals.push(c.selectedIndex >= 0 ? c.options[c.selectedIndex].text.trim() : '');
      } else if (!SKIP.includes((c.type || '').toLowerCase())) {
        hasCtl = true;
        vals.push((c.value || '').trim());
      }
    });
    const v = vals.filter(x => x).join(' ');
    if (v || hasCtl) return v;
    return (el.innerText || '').trim();
  }
  function findLabel(label, mode) {
    const want = norm(label);
    let cands = [...document.querySelectorAll('th,td,label,span,div,p,b,strong')]
      .filter(e => norm(e.innerText) === want);
    if (!cands.length)  // 라벨 칸 안에 [적용]·[조회] 같은 버튼 글자가 붙은 경우
      cands = [...document.querySelectorAll('th,td')].filter(e => {
        const t = norm(e.innerText); return t.startsWith(want) && t.length <= want.length + 4 && !/^\d/.test(t.slice(want.length)); });
    const deep = cands.filter(e => !cands.some(o => o !== e && e.contains(o)));
    if (mode === 'side') {
      // 같은 이름이 목록 표의 머리글(예: 법조치내역의 '법조치세부' 열)에도 있을 수 있음
      // → 바로 옆 칸에 입력칸/선택칸이 있는 '입력 폼의 라벨'을 우선
      const CTL = 'input:not([type=hidden]):not([type=checkbox]), select, textarea, [role="combobox"], [aria-haspopup], .MuiSelect-select';
      const hasCtl = e => {   // 표 칸이든 div 배치든: 위로 4단계까지 올라가며 바로 옆 요소에 입력칸이 있는지
        let x = e.closest('th,td') || e;
        for (let k = 0; k < 4 && x; k++) {
          const nx = x.nextElementSibling;
          if (nx) return !!(nx.matches(CTL) || nx.querySelector(CTL));
          x = x.parentElement;
        }
        return false;
      };
      const form = deep.find(hasCtl);
      if (form) return form;
      // 입력칸을 못 찾았으면 적어도 '목록 표의 머리글 줄'은 피함 (같은 줄 칸이 4개 이상이고 입력칸이 하나도 없는 줄)
      const notHeader = deep.find(e => { const c = e.closest('th,td'); const tr = c && c.parentElement;
        return !(tr && tr.cells && tr.cells.length >= 4 && !tr.querySelector(CTL)); });
      if (notHeader) return notHeader;
      return null;
    }
    return deep[0] || null;
  }
  function colStart(row, cell) {
    let x = 0;
    for (const c of row.cells) { if (c === cell) return x; x += c.colSpan || 1; }
    return -1;
  }
  function byColumn(lab) {
    const cell = lab.closest('th,td');
    if (!cell) return null;
    const tr = cell.parentElement, table = cell.closest('table');
    const rows = [...table.rows], ri = rows.indexOf(tr);
    const s = colStart(tr, cell), e = s + (cell.colSpan || 1);
    for (let r = ri + 1; r < rows.length; r++) {
      const row = rows[r];
      if ([...row.cells].every(c => c.tagName === 'TH')) continue;
      const vals = []; let x = 0;
      for (const c of row.cells) {
        const cs = x, ce = x + (c.colSpan || 1);
        if (cs < e && ce > s) vals.push(valueOf(c));
        x = ce;
      }
      return vals.filter(v => v).join(' ');
    }
    return null;
  }
  function bySide(lab) {
    const cell = lab.closest('th,td');
    if (cell) return valueOf(cell.nextElementSibling);
    let e = lab;
    for (let k = 0; k < 4 && e; k++) {
      if (e.nextElementSibling) return valueOf(e.nextElementSibling);
      e = e.parentElement;
    }
    return null;
  }
  const out = {};
  for (const [key, f] of Object.entries(fields)) {
    const lab = findLabel(f.label, f.mode);
    if (!lab) { out[key] = null; continue; }
    const v = f.mode === 'column' ? byColumn(lab) : bySide(lab);
    out[key] = v === undefined ? null : v;
  }
  return out;
}
"""


def connect_browser(cfg):
    url = f"http://127.0.0.1:{cfg['cdp_port']}"
    try:
        return cdp.connect(cfg["cdp_port"])
    except Exception as e:
        raise RuntimeError(
            f"브라우저 연결 실패({url}).\n"
            "  → [브라우저 열기]로 연 브라우저에서 전산 화면을 띄운 뒤 다시 실행하세요.\n"
            f"  상세: {e}"
        )


def find_target_frame(browser, keyword):
    hits, seen = [], []
    for ctx in browser.contexts:
        for page in ctx.pages:
            for fr in page.frames:
                try:
                    txt = fr.evaluate("() => document.body ? document.body.innerText : ''")
                except Exception:
                    continue
                seen.append(page.url)
                if keyword in txt:
                    hits.append((page, fr))
    if not hits:
        raise RuntimeError(f"'{keyword}' 문구가 있는 화면을 찾지 못했습니다. 열린 페이지: {sorted(set(seen))}")
    return hits


# 제3채무자 목록: '제3채무자명' 머리글 아래 모든 행 값 (일반 표 / 머리글·본문 분리 표 / 그리드 컴포넌트)
EXTRACT_LIST_JS = r"""
(heads) => {
  const norm = s => (s || '').replace(/\s+/g, '');
  const want = heads.map(norm);
  const SKIP = ['hidden', 'checkbox', 'radio', 'button', 'submit', 'file'];
  function valueOf(el) {
    if (!el) return '';
    const combos = [...el.querySelectorAll('[role="combobox"], .MuiSelect-select')].filter(c => c.tagName !== 'INPUT');
    if (combos.length) return combos.map(c => (c.innerText || '').trim()).join(' ').trim();
    const vals = []; let hasCtl = false;
    el.querySelectorAll('input, textarea, select').forEach(c => {
      if (c.tagName === 'SELECT') { hasCtl = true; vals.push(c.selectedIndex >= 0 ? c.options[c.selectedIndex].text.trim() : ''); }
      else if (!SKIP.includes((c.type || '').toLowerCase())) { hasCtl = true; vals.push((c.value || '').trim()); }
    });
    const v = vals.filter(x => x).join(' ');
    return (v || hasCtl) ? v : (el.innerText || '').trim();
  }
  function colStart(row, cell) { let x = 0; for (const c of row.cells) { if (c === cell) return x; x += c.colSpan || 1; } return -1; }
  function colValues(rows, s, e) {
    const out = [];
    for (const row of rows) {
      if ([...row.cells].every(c => c.tagName === 'TH')) continue;
      let x = 0;
      for (const c of row.cells) {
        const cs = x, ce = x + (c.colSpan || 1);
        if (cs < e && ce > s) { const v = valueOf(c); if (v) out.push(v); }
        x = ce;
      }
    }
    return out;
  }
  const cands = [...document.querySelectorAll('th,td,[role="columnheader"],div,span')]
    .filter(el => want.includes(norm(el.innerText)));
  const deep = cands.filter(el => !cands.some(o => o !== el && el.contains(o)));
  const tables = [...document.querySelectorAll('table')];
  let found = false, values = [];
  for (const h of deep) {
    const cell = h.closest('th,td');
    if (cell && cell.closest('table')) {
      const table = cell.closest('table'), tr = cell.parentElement, rows = [...table.rows];
      const s = colStart(tr, cell), e = s + (cell.colSpan || 1);
      let vals = colValues(rows.slice(rows.indexOf(tr) + 1), s, e);
      if (!vals.length) {  // 머리글 표와 본문 표가 분리된 경우 → 바로 다음 표
        const nt = tables[tables.indexOf(table) + 1];
        if (nt) vals = colValues([...nt.rows], s, e);
      }
      found = true; values = values.concat(vals); continue;
    }
    const ch = h.closest('[role="columnheader"]');
    if (ch) {
      const idx = ch.getAttribute('aria-colindex') || ch.getAttribute('col-id');
      const grid = ch.closest('[role="grid"],[role="treegrid"],.ag-root,.tui-grid-container') || document;
      if (idx) {
        found = true;
        grid.querySelectorAll(`[role="gridcell"][aria-colindex="${idx}"],[role="gridcell"][col-id="${idx}"]`)
          .forEach(c => { const v = valueOf(c); if (v) values.push(v); });
      }
    }
  }
  return {found, values};
}
"""


def extract_third_debtors(frame, cfg):
    """전산 화면의 제3채무자명 목록. 화면에서 목록 머리글을 못 찾으면 None"""
    rows = extract_third_table(frame, cfg)
    return None if rows is None else [t["name"] for t in rows]


def norm_company(name):
    s = unicodedata.normalize("NFKC", name or "")
    s = re.sub(r"\(\s*주\s*\)|\(\s*유\s*\)|㈜|주식회사|유한회사|\(株\)", "", s)
    return re.sub(r"[\s.,\-·()\[\]]", "", s).upper()


def third_debtor_dups(names):
    """정규화한 이름이 같은 제3채무자 묶음 → [[원래이름, ...], ...] (2개 이상인 것만)"""
    groups = {}
    for n in names:
        groups.setdefault(norm_company(n), []).append(n)
    return [g for k, g in groups.items() if k and len(g) > 1]


# 표에서 '키 열 == key' 인 행의 다른 열 값 (예: 법조치내역에서 현재 법조치키의 승인요청일)
EXTRACT_ROW_VALUE_JS = r"""
([keyHead, valHead, key]) => {
  const norm = s => (s || '').replace(/\s+/g, '');
  const SKIP = ['hidden', 'checkbox', 'radio', 'button', 'submit', 'file'];
  function valueOf(el) {
    if (!el) return '';
    const vals = []; let hasCtl = false;
    el.querySelectorAll('input, textarea, select').forEach(c => {
      if (c.tagName === 'SELECT') { hasCtl = true; vals.push(c.selectedIndex >= 0 ? c.options[c.selectedIndex].text.trim() : ''); }
      else if (!SKIP.includes((c.type || '').toLowerCase())) { hasCtl = true; vals.push((c.value || '').trim()); }
    });
    const v = vals.filter(x => x).join(' ');
    return (v || hasCtl) ? v : (el.innerText || '').trim();
  }
  function colStart(row, cell) { let x = 0; for (const c of row.cells) { if (c === cell) return x; x += c.colSpan || 1; } return -1; }
  function cellAt(row, idx) { let x = 0; for (const c of row.cells) { const e = x + (c.colSpan || 1); if (idx >= x && idx < e) return c; x = e; } return null; }
  const heads = t => {
    const c = [...document.querySelectorAll('th,td,[role="columnheader"],div,span')].filter(e => norm(e.innerText) === norm(t));
    return c.filter(e => !c.some(o => o !== e && e.contains(o)));
  };
  const tables = [...document.querySelectorAll('table')];
  let found = false;
  for (const kh of heads(keyHead)) {
    const kc = kh.closest('th,td');
    if (kc && kc.closest('table')) {
      const table = kc.closest('table'), tr = kc.parentElement;
      const vc = [...tr.cells].find(c => norm(c.innerText) === norm(valHead));
      if (!vc) continue;
      found = true;
      const ks = colStart(tr, kc), vs = colStart(tr, vc);
      let rows = [...table.rows].slice([...table.rows].indexOf(tr) + 1);
      if (!rows.length && tables[tables.indexOf(table) + 1]) rows = [...tables[tables.indexOf(table) + 1].rows];
      for (const row of rows) {
        if (norm(valueOf(cellAt(row, ks))) === norm(key)) return {found, value: valueOf(cellAt(row, vs))};
      }
      continue;
    }
    const ch = kh.closest('[role="columnheader"]');
    const grid = ch && ch.closest('[role="grid"],[role="treegrid"]');
    const vh = grid && [...grid.querySelectorAll('[role="columnheader"]')].find(e => norm(e.innerText) === norm(valHead));
    if (!vh) continue;
    found = true;
    const ki = ch.getAttribute('aria-colindex'), vi = vh.getAttribute('aria-colindex');
    for (const row of grid.querySelectorAll('[role="row"]')) {
      const k = row.querySelector(`[role="gridcell"][aria-colindex="${ki}"]`);
      if (k && norm(valueOf(k)) === norm(key)) return {found, value: valueOf(row.querySelector(`[role="gridcell"][aria-colindex="${vi}"]`))};
    }
  }
  return {found, value: null};
}
"""


def current_case_key(page, frame):
    """화면의 현재 법조치키: '법조치: 159431' 표기 → 없으면 URL 의 caseId"""
    try:
        m = re.search(r"법조치\s*[:：]\s*(\d{3,})", frame.evaluate("() => document.body ? document.body.innerText : ''"))
        if m:
            return m.group(1)
    except Exception:
        pass
    m = re.search(r"caseId=(\d+)", page.url or "")
    return m.group(1) if m else None


DETAIL_RE = re.compile(r"^(가맹점|보험|세무서|예금|증권)(\+(가맹점|보험|세무서|예금|증권))*$")


def fix_detail(frame, screen, key, cfg):
    """법조치세부 값이 올바른 형식(예금, 예금+세무서 …)이 아니면 법조치내역 표의 해당 법조치키 행에서 다시 읽음"""
    cur = norm_space(screen.get("법조치세부") or "")
    if DETAIL_RE.match(cur) or not key:
        return
    try:
        r = frame.evaluate(EXTRACT_ROW_VALUE_JS, [cfg["case_key_header"], "법조치세부", str(key)])
        v = norm_space(r.get("value") or "")
    except Exception:
        v = ""
    screen["법조치세부"] = v if DETAIL_RE.match(v) else None


def extract_request_date(frame, key, cfg):
    """법조치내역 표에서 현재 법조치키 행의 승인요청일 (= 이자 종료일 기준)"""
    if not key:
        return None
    try:
        r = frame.evaluate(EXTRACT_ROW_VALUE_JS, [cfg["case_key_header"], cfg["request_date_header"], str(key)])
    except Exception:
        return None
    return r.get("value") or None


def extract_screen(browser, cfg):
    fields = cfg["screen_fields"]
    best, best_n, best_pf = None, -1, None
    for page, fr in find_target_frame(browser, cfg["page_keyword"]):
        data = fr.evaluate(EXTRACT_JS, fields)
        n = sum(1 for v in data.values() if v)
        if n > best_n:
            best, best_n, best_pf = data, n, (page, fr)
    return best, best_pf


def dump_pages(browser, out_dir):
    n = 0
    for ctx in browser.contexts:
        for pi, page in enumerate(ctx.pages):
            for fi, fr in enumerate(page.frames):
                try:
                    html = fr.content()
                except Exception:
                    continue
                p = out_dir / f"dump_page{pi}_frame{fi}.html"
                p.write_text(html, encoding="utf-8")
                n += 1
    return n


MARK_ROW_JS = r"""
(kw) => {
  document.querySelectorAll('[data-sc-row]').forEach(e => e.removeAttribute('data-sc-row'));
  const kindOf = tr => [
    ...[...tr.querySelectorAll('select')].map(s => s.selectedIndex >= 0 ? s.options[s.selectedIndex].text.trim() : ''),
    ...[...tr.querySelectorAll('[role="combobox"], .MuiSelect-select')].filter(c => c.tagName !== 'INPUT').map(c => (c.innerText || '').trim()),
  ];
  const rows = [...document.querySelectorAll('tr')].filter(tr => /다운로드|미리보기/.test(tr.innerText));
  // 1순위: 파일구분이 정확히 kw, 2순위: 파일명에 kw 포함
  let hit;
  if (kw.startsWith('@name:')) {
    hit = rows.filter(tr => [...tr.cells].some(c => c.innerText.trim() === kw.slice(6)));
  } else {
    hit = rows.filter(tr => kindOf(tr).includes(kw));
    if (!hit.length) hit = rows.filter(tr => [...tr.cells].some(c => /\.pdf/i.test(c.innerText) && c.innerText.includes(kw)));
  }
  if (hit.length) hit[0].setAttribute('data-sc-row', '1');
  return {count: hit.length, name: hit.length ? ([...hit[0].cells].map(c => c.innerText.trim()).find(t => /\.pdf/i.test(t)) || '') : ''};
}
"""

FETCH_URL_JS = r"""
async (u) => {
  const r = await fetch(u, {credentials: 'include'});
  const b = new Uint8Array(await r.arrayBuffer());
  let s = '';
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  return btoa(s);
}
"""

FETCH_POPUP_JS = r"""
async () => {
  let u = location.href;
  const e = document.querySelector('embed[src], iframe[src], object[data]');
  if (!/pdf/i.test(document.contentType) && e) u = e.src || e.data;
  const r = await fetch(u, {credentials: 'include'});
  const b = new Uint8Array(await r.arrayBuffer());
  let s = '';
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  return btoa(s);
}
"""


class NotPdfError(RuntimeError):
    pass


# PDF 를 가져온 방법 기억 (속도 12-10): [다운로드]가 안 되는 전산이면 문서마다 10초를 기다린 뒤 미리보기로 넘어갔음
# → 다운로드가 시간 초과로 안 되고 미리보기로 받은 적이 있으면 이 실행 동안은 미리보기를 먼저 (안 되면 다운로드)
_FETCH = {"preview_first": False}


def fetch_pdf_from_page(page, frame, keyword):
    """화면 파일 목록에서 keyword(파일구분/파일명) 행의 PDF를 파일 저장 없이 메모리로 가져온다."""
    import base64
    import tempfile
    info = frame.evaluate(MARK_ROW_JS, keyword)
    if not info["count"]:
        raise RuntimeError(f"파일 목록에서 '{keyword}' 행을 찾지 못함")
    note = f"{info['name']}" + (f" (같은 구분 {info['count']}건 중 첫 번째)" if info["count"] > 1 else "")
    row_sel = '[data-sc-row="1"]'
    errors = []

    if _FETCH["preview_first"] and not keyword.startswith("@name:"):
        try:
            with _PAGE_LOCK, cdp.DL_LOCK:
                return _fetch_by_preview(page, frame, row_sel, note, errors)
        except Exception:
            _FETCH["preview_first"] = False   # 미리보기가 안 되면 다시 다운로드부터

    # 방법 1) [다운로드] 클릭 → 임시파일로 받아 읽고 즉시 삭제
    try:
        with page.expect_download(timeout=10000) as d:
            frame.click_text(row_sel, r"^\s*다운로드\s*$")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "f.pdf"
            d.value.save_as(str(p))
            data = p.read_bytes()
        if data[:4] == b"%PDF":
            return data, note + " [다운로드]"
        if keyword.startswith("@name:"):  # 등기부 등: 받은 파일 자체가 PDF 가 아니면 바로 '안 열림' (미리보기 대기 생략)
            raise NotPdfError("받은 파일이 PDF 형식이 아님(손상 또는 다른 형식)")
        errors.append("다운로드 파일이 PDF가 아님")
    except NotPdfError:
        raise
    except Exception as e:
        errors.append(f"다운로드: {str(e).splitlines()[0]}")
    dl_timeout = any(x.startswith("다운로드:") and ("timeout" in x.lower() or "안에 끝나지 않음" in x) for x in errors)

    # 방법 2) [미리보기(팝업)] 클릭 → 브라우저가 받는 PDF를 가로채거나, 팝업 창에서 직접 읽기
    # 새 창·PDF 응답을 브라우저 전체에서 기다리므로, 탭 여러 개로 돌 때는 한 번에 하나만 (다른 탭 파일을 가로채지 않게)
    with _PAGE_LOCK, cdp.DL_LOCK:
        got = _fetch_by_preview(page, frame, row_sel, note, errors)
    if dl_timeout:
        _FETCH["preview_first"] = True
    return got


def _fetch_by_preview(page, frame, row_sel, note, errors):
    import base64
    ctx, captured, pop = page.context, [], None

    def on_resp(resp):
        ct = (resp.headers.get("content-type") or "").lower()
        if "pdf" in ct or "octet-stream" in ct:
            captured.append(resp)

    ctx.on("response", on_resp)
    try:
        with ctx.expect_page(timeout=15000) as pi:
            frame.click_text(row_sel, r"미리보기")
        pop = pi.value

        def from_captured():
            for resp in captured:
                try:
                    body = resp.body()
                except Exception:
                    body = b""
                if body[:4] == b"%PDF":
                    return body
                # 큰 파일은 브라우저가 내용을 넘겨주지 않음 → 같은 주소를 로그인 상태로 다시 요청
                if resp.request.method == "GET" and not resp.url.startswith("blob:"):
                    try:
                        body = base64.b64decode(frame.evaluate(FETCH_URL_JS, resp.url))
                    except Exception:
                        continue
                    if body[:4] == b"%PDF":
                        return body
            return None

        # 팝업이 빈 창(about:blank)으로 먼저 뜨고 나중에 PDF가 채워지는 경우 대기
        for _ in range(50):
            data = from_captured()
            if data:
                return data, note + " [미리보기]"
            if pop.url not in ("", "about:blank"):
                break
            page.wait_for_timeout(300)
        pop.wait_for_load_state()
        data = from_captured()
        if data:
            return data, note + " [미리보기]"
        data = base64.b64decode(pop.evaluate(FETCH_POPUP_JS))
        if data[:4] == b"%PDF":
            return data, note + " [미리보기]"
        errors.append("미리보기 내용이 PDF가 아님")
    except Exception as e:
        errors.append(f"미리보기: {str(e).splitlines()[0]}")
    finally:
        ctx.remove_listener("response", on_resp)
        if pop:
            try:
                pop.close()
            except Exception:
                pass
    raise RuntimeError(" / ".join(errors))


# ─────────────────────────────────────────────────────────────
# 2. PDF 텍스트 추출 (텍스트층 → 없으면 OCR)
# ─────────────────────────────────────────────────────────────
fitz = pdfdoc  # PyMuPDF 와 같은 이름으로 사용

_OCR = {}


def _group_rows(items):
    """items: [(x, y중심, 높이, …)] → 같은 줄끼리 묶은 목록 (줄 안은 왼쪽부터)"""
    items = sorted(items, key=lambda t: (t[1], t[0]))
    rows, cur, cur_y, cur_h = [], [], None, None
    for it in items:
        y, h = it[1], it[2]
        if cur and abs(y - cur_y) > max(cur_h, h) * 0.6:
            rows.append(sorted(cur, key=lambda t: t[0]))
            cur = []
        if not cur:
            cur_y, cur_h = y, h
        cur.append(it)
    if cur:
        rows.append(sorted(cur, key=lambda t: t[0]))
    return rows


def _lines_from_boxes(items):
    """items: [(x, y, h, text, …)] → y 기준으로 줄 묶기"""
    return "\n".join(" ".join(it[3] for it in row) for row in _group_rows(items))


class OcrText(str):
    """OCR 로 읽은 글자 + 조각 정보 segs: [(x0, y0, x1, y1, 글자, 신뢰도 또는 None)] (그림 픽셀 좌표)"""
    segs = ()


def _ocr_text(segs):
    t = OcrText(_lines_from_boxes([(s[0], (s[1] + s[3]) / 2, s[3] - s[1], s[4]) for s in segs]))
    t.segs = list(segs)
    return t


def seg_lines(segs):
    """조각들을 줄로 묶음 → [[seg, …], …]"""
    rows = _group_rows([(s[0], (s[1] + s[3]) / 2, max(s[3] - s[1], 1), s) for s in segs])
    return [[it[3] for it in row] for row in rows]


OCR_VARIANTS = ("기본", "무늬제거", "선명", "적응", "확대")  # 기본으로 못 읽으면 차례로 다시 읽는다 (확대: 작은 숫자·바코드)
# RapidOCR 은 배경 무늬를 지운 그림보다 원본 그림(기울기만 바로잡음)을 더 잘 읽는다 (흐린 초본 '홍길동' → 지우면 '흉길동').
# 그래서 RapidOCR 의 「기본」 = 원본, 「무늬제거」 = 다른 엔진의 기본 그림. 다른 엔진에는 「무늬제거」 = 「기본」이라 건너뛴다.
RAPID_PREP = {"기본": "원본", "무늬제거": "기본"}


def prep_variant(eng, variant):
    return RAPID_PREP.get(variant, variant) if eng == "rapid" else ("기본" if variant == "무늬제거" else variant)


def _ink_level(g):
    """가장 진한 글자의 밝기: 흰 바탕(245 이상)을 뺀 점들 중 아래쪽 3% 지점.
    정상 스캔은 0~60, 잉크가 옅은 스캔은 120 이상. 글자가 거의 없는 쪽(점 500개 미만)은 0 (= 정상으로 취급)"""
    hist = g.histogram()[:245]
    n = sum(hist)
    if n < 500:
        return 0
    acc = 0
    for v, c in enumerate(hist):
        acc += c
        if acc >= n * 0.03:
            return v
    return 0


def _clean(g, cfg):
    """배경 무늬 지우기 + 옅은 글자 진하게.
    정상 스캔(글자가 충분히 검음)은 예전과 똑같이 '설정값보다 밝은 점 = 흰색'만 한다.
    글자가 옅은 스캔은 기준을 글자 밝기에 맞춰 올리고(글자가 같이 지워지지 않게) 남은 글자를 검게 늘린다."""
    th = cfg["ocr_threshold"]
    lo = _ink_level(g)
    if lo < 90:
        return g.point(lambda p: 255 if p > th else p) if th else g
    cut = max(th or 0, int(lo + (255 - lo) * 0.45))
    span = max(cut - lo, 1)
    return g.point(lambda p: 255 if p > cut else max(0, int((p - lo) * 200 / span)))


def _upscale(g, f):
    from PIL import Image
    w, h = g.size
    if max(w, h) * f > 9000:  # Windows OCR 최대 10000px
        f = 9000 / max(w, h)
    return g.resize((int(w * f), int(h * f)), Image.LANCZOS) if f > 1.05 else g


def _skew_score(g, angle):
    """angle 만큼 돌렸을 때 글자 줄이 얼마나 가지런한지 (줄마다 어두운 정도의 분산)"""
    from PIL import Image
    r = g.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
    prof = list(r.resize((1, r.size[1]), Image.BOX).getdata())
    m = sum(prof) / len(prof)
    return sum((v - m) ** 2 for v in prof)


def deskew_angle(g):
    """기울어진 스캔의 각도(도). 글자 줄이 가장 가지런해지는 각도를 찾는다 (±7도, 0.1도 단위). 기울지 않았으면 0"""
    from PIL import Image
    w, h = g.size
    if w < 200 or h < 200:
        return 0.0
    small = g.resize((700, int(h * 700 / w)), Image.BILINEAR).point(lambda p: 0 if p < 170 else 255)
    if sum(small.histogram()[:1]) < 400:  # 글자가 거의 없는 쪽
        return 0.0
    base = _skew_score(small, 0)
    best_a, best = 0.0, base
    for i in range(-14, 15):
        a = i * 0.5
        sc = _skew_score(small, a)
        if sc > best:
            best_a, best = a, sc
    for i in range(-5, 6):
        a = round(best_a + i * 0.1, 2)
        sc = _skew_score(small, a)
        if sc > best:
            best_a, best = a, sc
    return best_a if abs(best_a) >= 0.3 and best > base * 1.03 else 0.0


def deskew(g):
    """기울어진 스캔을 바로 세움 (흰 배경으로 채움)"""
    from PIL import Image
    a = deskew_angle(g)
    if not a:
        return g, 0.0
    return g.rotate(a, resample=Image.BICUBIC, expand=True, fillcolor=255), a


def prep_image(g, cfg, variant="기본"):
    """OCR 전에 그림 다듬기 (g: 흑백 그림)
    기본 : 배경 무늬 지우기 (옅은 글자는 살림)
    선명 : 1.5배 확대 + 윤곽 선명하게 → 뿌연(초점 안 맞은·저해상도) 스캔
    적응 : 주변 밝기와 비교해 글자만 검게 (부분적으로 어둡거나 옅은 스캔, 배경 무늬가 진한 스캔)
    확대 : 2.2배 확대 + 약하게 선명 → 작은 숫자(위변조바코드)·흐린 숫자
    모든 변형 앞에서 기울어진 스캔은 바로 세운다 (cfg ocr_deskew)"""
    from PIL import ImageChops, ImageFilter
    if cfg.get("ocr_deskew", True):
        g, _ = deskew(g)
    if variant == "원본":
        return g
    if variant == "확대":
        g = _upscale(g, 2.2).filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
        return _clean(g, cfg)
    if variant == "선명":
        g = _upscale(g, 1.5).filter(ImageFilter.UnsharpMask(radius=2, percent=170, threshold=2))
        return _clean(g, cfg)
    if variant == "적응":
        g = _upscale(g, 1.3).filter(ImageFilter.GaussianBlur(0.7))
        mean = g.filter(ImageFilter.GaussianBlur(18))
        diff = ImageChops.subtract(mean, g)  # 주변보다 얼마나 어두운가
        lo = _ink_level(g)
        c = 10 if lo > 90 else 18  # 옅은 스캔은 작은 차이도 글자로
        return diff.point(lambda d: 0 if d > c else 255).filter(ImageFilter.MedianFilter(3))
    return _clean(g, cfg)


def page_gray(page, cfg, clip=None):
    from PIL import Image
    pix = page.get_pixmap(dpi=cfg["ocr_dpi"], clip=clip)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")


def page_image(page, cfg, clip=None, variant="기본"):
    """PDF 페이지(또는 clip 영역) → OCR 용 그림. 위변조방지 배경(연한 색 무늬·워터마크)은 흰색으로 날린다.
    variant 「원본」은 기울기만 바로잡는다."""
    return prep_image(page_gray(page, cfg, clip), cfg, variant)


WIN_OCR_MISSING = "Windows 한국어 OCR 미설치 (설정 > 시간 및 언어 > 언어 > 한국어 > 언어 옵션 > 광학 문자 인식)"


def _win_ocr_items(img):
    """Windows 기본 OCR 실행 → [(x, y중심, 높이, 줄텍스트, 오른쪽 끝 x)]"""
    import winocr
    try:
        r = winocr.recognize_pil_sync(img.convert("RGBA"), "ko")
    except AssertionError:
        raise RuntimeError(WIN_OCR_MISSING)
    items = []
    for ln in r.get("lines") or []:
        rects = [w["bounding_rect"] for w in ln.get("words") or []]
        if not rects:
            continue
        top = min(b["y"] for b in rects)
        bottom = max(b["y"] + b["height"] for b in rects)
        items.append((min(b["x"] for b in rects), (top + bottom) / 2, bottom - top, ln["text"],
                      max(b["x"] + b["width"] for b in rects)))
    return items


def _com_mta_init():
    try:  # pywin32 없이 COM 다중 스레드 모드로 (Windows OCR 용)
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    except Exception:
        pass


def ocr_worker_main(argv):
    """별도 프로세스 OCR: <exe> --ocr-worker 입력.png 결과.json"""
    from PIL import Image
    try:
        out = {"ok": True, "items": _win_ocr_items(Image.open(argv[0]))}
    except Exception as e:
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    Path(argv[1]).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


def _ocr_windows_subprocess(img):
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        ip, op = Path(tmp) / "page.png", Path(tmp) / "result.json"
        img.save(ip)
        me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
        subprocess.run(me + ["--ocr-worker", str(ip), str(op)], timeout=180,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
        if not op.exists():
            raise RuntimeError("OCR 프로세스가 결과를 만들지 못함")
        data = json.loads(op.read_text(encoding="utf-8"))
    if not data["ok"]:
        raise RuntimeError(data["error"])
    return data["items"]


def _ocr_windows(img, cfg):
    """① 전용 스레드(asyncio·COM 분리)에서 실행 → 실패 시 ② 별도 프로세스에서 실행
    (다른 스레드의 이벤트 루프·COM 상태와 섞이지 않게)"""
    from concurrent.futures import ThreadPoolExecutor
    import winocr  # noqa: F401  (미설치면 여기서 ImportError → 엔진 비활성)
    if "win_pool" not in _OCR:
        _OCR["win_pool"] = ThreadPoolExecutor(max_workers=1, initializer=_com_mta_init)
    try:
        items = _OCR["win_pool"].submit(_win_ocr_items, img).result()
    except RuntimeError as e:
        if str(e) == WIN_OCR_MISSING:
            raise
        items = _ocr_windows_subprocess(img)
    except Exception:
        items = _ocr_windows_subprocess(img)
    w = img.size[0]
    return _ocr_text([(x[0], x[1] - x[2] / 2, x[4] if len(x) > 4 else w, x[1] + x[2] / 2, x[3], None) for x in items])


# RapidOCR (PP-OCRv5 한국어, ONNX) — 프로그램 안에 모델을 넣어 두고 인터넷 없이 돈다.
# 글자 방향 판별(cls)은 끈다: 켜 두면 성명·주민번호 줄을 통째로 빠뜨리는 일이 있었다.
OCR_MODEL_DIR = Path(__file__).with_name("ocr_models")
OCR_REC_MODEL = "korean_PP-OCRv5_rec_mobile.onnx"
OCR_DET_MODELS = (("PP-OCRv6_det_small.onnx", "PP-OCRv6", "small"), ("ch_PP-OCRv5_det_mobile.onnx", "PP-OCRv5", "mobile"))


_TL = threading.local()   # 탭(스레드)마다 따로: RapidOCR 객체


def _rapid():
    if getattr(_TL, "rapid", None) is None:
        from rapidocr import RapidOCR, LangRec, ModelType, OCRVersion
        ver = {v.value: v for v in OCRVersion}
        typ = {v.value: v for v in ModelType}
        p = {"Global.use_cls": False, "Global.log_level": "critical",
             "Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE}
        det = next(((OCR_MODEL_DIR / f, v, t) for f, v, t in OCR_DET_MODELS if (OCR_MODEL_DIR / f).exists()), None)
        if det:
            p.update({"Det.model_path": str(det[0]), "Det.ocr_version": ver[det[1]], "Det.model_type": typ[det[2]]})
        else:  # 개발 PC: 패키지 기본 위치 (없으면 처음 한 번 내려받음)
            p.update({"Det.ocr_version": ver[OCR_DET_MODELS[0][1]], "Det.model_type": typ[OCR_DET_MODELS[0][2]]})
        if (OCR_MODEL_DIR / OCR_REC_MODEL).exists():
            p["Rec.model_path"] = str(OCR_MODEL_DIR / OCR_REC_MODEL)
        _TL.rapid = RapidOCR(params=p)
    return _TL.rapid


def _rapid_segs(img):
    """RapidOCR → 낱말 조각 [(x0, y0, x1, y1, 낱말, 신뢰도)].
    줄 단위 신뢰도는 한 글자 오인식(홍→흉)을 거의 못 드러내므로 낱말 단위로 받는다 (낱말 사이 띄어쓰기도 살아남)"""
    import numpy as np
    # use_det 등은 RapidOCR 안에 남으므로(다음 호출까지 이어짐) 매번 모두 넘긴다
    r = _rapid()(np.array(img.convert("RGB")), use_det=True, use_cls=False, use_rec=True, return_word_box=True)
    segs = []
    words = getattr(r, "word_results", None) or ()
    for i, (box, txt, sc) in enumerate(zip(r.boxes if r.boxes is not None else [], r.txts or (), r.scores or ())):
        ws = [w for w in (words[i] if i < len(words) else ()) if w and len(w) >= 3 and w[0]]
        if ws and "".join(w[0] for w in ws).replace(" ", "") == txt.replace(" ", ""):
            for wt, wsc, wb in ws:
                xs, ys = [float(q[0]) for q in wb], [float(q[1]) for q in wb]
                segs.append((min(xs), min(ys), max(xs), max(ys), wt, round(float(wsc), 4)))
            continue
        xs, ys = [float(q[0]) for q in box], [float(q[1]) for q in box]
        segs.append((min(xs), min(ys), max(xs), max(ys), txt, round(float(sc), 4)))
    return segs


def _ocr_rapid(img, cfg):
    return _ocr_text(_rapid_segs(img))


def _ocr_paddle(img, cfg):
    import numpy as np
    if "paddle" not in _OCR:
        from paddleocr import PaddleOCR
        try:
            _OCR["paddle"] = PaddleOCR(lang="korean", use_textline_orientation=True)
        except Exception:
            _OCR["paddle"] = PaddleOCR(lang="korean", use_angle_cls=True, show_log=False)
    arr = np.array(img.convert("RGB"))
    ocr = _OCR["paddle"]
    res = ocr.predict(arr) if hasattr(ocr, "predict") else ocr.ocr(arr)
    items = []
    for r in res or []:
        if r is None:
            continue
        if hasattr(r, "get") and r.get("rec_texts") is not None:  # PaddleOCR 3.x
            pairs = zip(r["rec_polys"], r["rec_texts"])
        else:  # PaddleOCR 2.x
            pairs = ((box, t) for box, (t, _score) in r)
        for poly, t in pairs:
            ys = [p[1] for p in poly]
            items.append((min(p[0] for p in poly), (min(ys) + max(ys)) / 2, max(ys) - min(ys), t))
    return _lines_from_boxes(items)


def _ocr_tesseract(img, cfg):
    import pytesseract
    if Path(cfg["tesseract_cmd"]).exists():
        pytesseract.pytesseract.tesseract_cmd = cfg["tesseract_cmd"]
    return pytesseract.image_to_string(img, lang="kor+eng", config="--psm 6")


OCR_ENGINES = {"rapid": _ocr_rapid, "windows": _ocr_windows, "paddle": _ocr_paddle, "tesseract": _ocr_tesseract}
OCR_NAMES = {"rapid": "RapidOCR", "windows": "Windows OCR", "paddle": "PaddleOCR", "tesseract": "Tesseract"}


def ocr_page(page, cfg, clip=None, variant="기본", trace=None):
    """trace(목록)를 주면 쪽 번호·변형·엔진·조각(segs)을 남긴다 → 나중에 값마다 신뢰도·원문 조각을 찾는 데 씀"""
    gray, imgs = page_gray(page, cfg, clip), {}
    engines = list(OCR_ENGINES) if cfg["ocr_engine"] == "auto" else [cfg["ocr_engine"]]
    failed, errors = _OCR.setdefault("failed", {}), {}
    for eng in engines:
        if eng in failed:
            continue
        pv = prep_variant(eng, variant)
        try:
            if pv not in imgs:
                imgs[pv] = prep_image(gray, cfg, pv)
            t = OCR_ENGINES[eng](imgs[pv], cfg)
        except Exception as e:
            msg = f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
            if isinstance(e, ImportError) or "미설치" in str(e):
                failed[eng] = msg  # 영구 실패만 기억
            errors[eng] = msg
            continue
        if trace is not None and clip is None:
            trace.append({"page": page.number, "variant": pv, "eng": eng, "segs": list(getattr(t, "segs", ()) or ())})
        return t, eng
    errors = {**failed, **errors}
    raise RuntimeError("스캔본 PDF인데 OCR 엔진을 사용할 수 없습니다 → "
                       + " / ".join(f"{k}: {v}" for k, v in errors.items()))


def text_layer_ok(t, cfg):
    """PDF 글자층을 믿어도 되는지: 글자 수 + 한글이 충분하고 깨진 문자(폰트 매핑 오류)가 적어야 함.
    (법원 정본은 본문은 스캔 이미지이고 문서확인번호 같은 꼬리말만 글자층인 경우가 많음)"""
    s = re.sub(r"\s", "", t or "")
    if len(s) < cfg["ocr_min_text_chars"]:
        return False
    hangul = len(re.findall(r"[가-힣]", s))
    junk = len(re.findall(r"[\ue000-\uf8ff\ufffd]", s))
    return hangul >= cfg.get("min_hangul_chars", 30) and junk / len(s) < 0.05


PAGE_SEP = "\n\f\n"  # 쪽 구분 표시 (정본에서 '집행문' 쪽을 가려내는 데 사용)
EXEC_HEAD_RE = re.compile(r"집\s*행\s*문")


def is_exec_page(page_text):
    """쪽 윗부분(공백 제외 앞 150자)에 '집행문' 제목이 있으면 집행문 쪽"""
    head, n = [], 0
    for ch in page_text or "":
        head.append(ch)
        n += not ch.isspace()
        if n >= 150:
            break
    return bool(EXEC_HEAD_RE.search("".join(head)))


def page_top_text(page, cfg):
    """쪽의 위쪽 30% 글자만 빠르게 읽기 (글자층 우선, 없으면 그 부분만 OCR)"""
    r = page.rect
    clip = fitz.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * 0.3)
    t = unicodedata.normalize("NFKC", page.get_text("text", clip=clip, sort=True))
    if len(re.findall(r"[가-힣]", t)) >= 3:
        return t
    try:
        return unicodedata.normalize("NFKC", ocr_page(page, cfg, clip)[0])
    except Exception:
        return ""


def pdf_text(src, cfg, force_ocr=False, done=None, variant="기본", trace=None, only=None, page_texts=None):
    """done(지금까지의 글자) 가 True 를 돌려주면 남은 쪽은 읽지 않는다(특히 OCR 시간 절약)
    only(쪽 번호 모음): 그 쪽만 읽음 — 다시 읽기에서 값이 있던 쪽만 / page_texts(dict): 읽은 쪽 글자를 쪽 번호로 남김"""
    doc = fitz.open(stream=src, filetype="pdf") if isinstance(src, bytes) else fitz.open(str(src))
    texts, methods = [], []
    stopped, skipped = False, 0
    for page in doc:
        if only is not None and page.number not in only:
            continue
        if done and texts and (stopped or done(PAGE_SEP.join(texts))):
            # 필요한 값은 다 찾음 → 남은 쪽은 맨 윗부분만 보고 '집행문' 쪽인지 확인, 집행문이면 전체를 읽음
            stopped = True
            if not is_exec_page(page_top_text(page, cfg)):
                skipped += 1
                continue
        t = page.get_text("text", sort=True)
        if not force_ocr and text_layer_ok(unicodedata.normalize("NFKC", t), cfg):
            texts.append(unicodedata.normalize("NFKC", t))  # 전각 숫자(８，９７６)·분해된 한글 자모 → 표준 문자
            methods.append("text")
        else:
            t, eng = ocr_page(page, cfg, variant=variant, trace=trace)
            texts.append(unicodedata.normalize("NFKC", t))
            methods.append("ocr-" + eng + ("" if variant == "기본" else f"({variant})"))
        if page_texts is not None:
            page_texts[page.number] = texts[-1]
    if skipped:
        methods.append(f"{skipped}쪽 생략")
    return PAGE_SEP.join(texts), methods


DOC_CRITICAL = {"초본": ("성명", "주민등록번호"), "정본": ("성명", "주민등록번호", "독촉비용")}


def _digits(s):
    return re.sub(r"[^0-9]", "", str(s or ""))


def doc_needs(kind, parsed, text, expect=None):
    """아직 못 읽은 것: 핵심 값이 비었거나, 전산 값(expect)이 문서에서 읽은 값과 다름.
    다시 읽어도 값이 달라지지 않으면 그대로 불일치로 남는다 (다시 읽기가 결과를 억지로 맞추지는 않음)."""
    need = [k for k in DOC_CRITICAL[kind] if not parsed.get(k)]
    if kind == "정본" and "독촉비용" in need and not re.search(L("독촉"), text or ""):
        need.remove("독촉비용")  # 독촉절차가 없는 집행권원(판결 등)은 원래 없음
    ex = expect or {}
    if ex.get("성명") and parsed.get("성명") and re.sub(r"\s", "", ex["성명"]) != parsed["성명"]:
        need.append("성명")
    if ex.get("주민등록번호") and parsed.get("주민등록번호") and \
            _digits(ex["주민등록번호"])[:7] != _digits(parsed["주민등록번호"])[:7]:
        need.append("주민등록번호")
    if kind == "정본":
        cands = parsed.get("바코드후보") or []
        want = ex.get("위변조바코드")
        if not cands or (want and not any(bc_match(want, b, ocr=True)[0] for b in cands)):
            need.append("바코드")
    return list(dict.fromkeys(need))


def _retry_pages(need, parsed, page_texts):
    """다시 읽을 쪽: 다른 값이 적힌 쪽(성명·주민번호)과 집행문 쪽(바코드)만. 어디인지 모르면 None = 모든 쪽.
    (속도 12-10: 전산 오기 한 건마다 문서 전체를 네 번 더 OCR 해 16~20초 걸리던 것 → 그 쪽만)"""
    squash = lambda x: re.sub(r"[\s\-–—~_.]", "", str(x or ""))
    pages = set()
    for k in need:
        if k == "바코드":
            hit = [n for n, t in page_texts.items() if is_exec_page(t)]
        elif k in ("성명", "주민등록번호") and parsed.get(k):
            v = squash(parsed[k])
            hit = [n for n, t in page_texts.items() if v and v in squash(t)]
        else:
            return None
        if not hit:
            return None
        pages |= set(hit)
    return pages or None


def read_doc(src, kind, cfg, expect=None):
    """PDF 읽기 → 파싱. 글자층으로 읽었는데 핵심 값이 비면 전 페이지 OCR 로 다시 읽어 빈 값만 보완.
    흐린 스캔: 그래도 못 읽었거나 전산 값(expect)과 다르면 다른 전처리(선명·적응)로 다시 읽어 빈 값·후보를 보완."""
    parser = parse_chobon if kind == "초본" else parse_jeongbon

    def enough(t):  # 청구취지까지 읽어 이자조항을 확보한 뒤 청구원인 등은 생략한다.
        p = parse_jeongbon(t)
        return all(p.get(k) for k in DOC_CRITICAL["정본"]) and bool(p.get("바코드후보")) and bool(claim_windows(t))
    done = enough if kind == "정본" and cfg.get("stop_when_found", True) else None
    trace, page_texts = [], {}
    text, methods = pdf_text(src, cfg, done=done, trace=trace, page_texts=page_texts)
    parsed = parser(text)
    missing = [k for k in DOC_CRITICAL[kind] if not parsed.get(k)]
    if missing and "text" in methods:
        try:
            ocr_texts = {}
            text2, methods2 = pdf_text(src, cfg, force_ocr=True, done=done, trace=trace, page_texts=ocr_texts)
            page_texts.update(ocr_texts)
            p2 = parser(text2)
            filled = [k for k in missing if p2.get(k)]
            if kind == "정본" and p2.get("집행문") and not parsed.get("집행문"):
                parsed["바코드후보"] = []  # 글자층에서는 집행문 쪽을 못 알아봤음 → OCR 로 찾은 집행문 쪽 번호를 기준으로
            for k, v in p2.items():
                if not parsed.get(k) and v:
                    parsed[k] = v
            text += "\n\n===== 전체 OCR 재추출 =====\n" + text2
            methods.append(f"OCR재추출({','.join(sorted(set(methods2)))})→보완:{','.join(filled) or '없음'}")
        except Exception as e:
            methods.append(f"OCR재추출 실패: {str(e).splitlines()[0][:80]}")
    if cfg.get("ocr_retry", True) and any(m.startswith("ocr") or m.startswith("OCR재추출(") for m in methods):
        rapid_used = any("ocr-rapid" in m for m in methods)
        for variant in OCR_VARIANTS[1:]:
            if variant == "무늬제거" and not rapid_used:
                continue
            need = doc_needs(kind, parsed, text, expect)
            if not need:
                break
            only = _retry_pages(need, parsed, page_texts) if cfg.get("retry_pages_only", True) else None
            try:
                text2, methods2 = pdf_text(src, cfg, force_ocr=True, done=None if only else done, variant=variant,
                                           trace=trace, only=only)
            except Exception as e:
                methods.append(f"OCR보정({variant}) 실패: {str(e).splitlines()[0][:80]}")
                break
            p2 = parser(text2)
            fixed = []
            for k, v in p2.items():
                if k == "바코드후보":
                    new = [b for b in v if b not in (parsed.get(k) or [])]
                    if new:
                        parsed[k] = list(parsed.get(k) or []) + new
                        fixed.append("바코드후보")
                elif v and (not parsed.get(k) or k in need):
                    if parsed.get(k) != v and k in need:
                        # 전산 값과 달랐던 값: 새로 읽은 값이 전산 값과 같을 때만 바꾼다
                        ex = (expect or {}).get(k)
                        same = ex is not None and (_digits(ex)[:7] == _digits(v)[:7] if k == "주민등록번호"
                                                   else re.sub(r"\s", "", str(ex)) == str(v))
                        if parsed.get(k) and not same:
                            continue
                    if parsed.get(k) != v:
                        parsed[k] = v
                        fixed.append(k)
            text += f"\n\n===== OCR 보정({variant}) =====\n" + text2
            methods.append(f"OCR보정({variant}{'·' + ','.join(str(n + 1) for n in sorted(only)) + '쪽' if only else ''})"
                           f"→보완:{','.join(dict.fromkeys(fixed)) or '없음'}")
    parsed["_text"] = text
    parsed["_ocr"] = any("ocr" in m.lower() for m in methods)
    parsed["_trace"], parsed["_src"] = trace, src  # ocr_review 가 값마다 신뢰도·원문 조각을 찾는 데 씀 (검수 끝나면 버림)
    return text, parsed, methods


# ─────────────────────────────────────────────────────────────
# 3. 초본/정본 파싱
# ─────────────────────────────────────────────────────────────
SIDO_FULL = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원특별자치도": "강원", "강원도": "강원", "충청북도": "충북", "충청남도": "충남",
    "전북특별자치도": "전북", "전라북도": "전북", "전라남도": "전남", "경상북도": "경북",
    "경상남도": "경남", "제주특별자치도": "제주",
    "전남광주통합특별시": "전남광주",
    "부산직할시": "부산", "대구직할시": "대구", "인천직할시": "인천", "광주직할시": "광주", "대전직할시": "대전",
    # 전산에 흔히 쓰는 줄임 (실제 화면 「대구시 수성구 동대구로 366」). 광주시는 경기 광주시와 헷갈려 넣지 않음
    "서울시": "서울", "부산시": "부산", "대구시": "대구", "인천시": "인천", "대전시": "대전", "울산시": "울산", "세종시": "세종",
}
SIDO_RE = "|".join(sorted(set(SIDO_FULL) | set(SIDO_FULL.values()), key=len, reverse=True))
RRN_RE = re.compile(r"(?<!\d)(\d{6})\s*[-–—~_]\s*([0-9*＊xX]{1,7})(?![0-9])")
RRN_OCR = r"[0-9OoIl]{6}\s*[-–—~_]\s*[0-9OoIl*＊xX]{1,7}"  # OCR 오인식 허용(O→0, I/l→1)


def fix_rrn(s):
    s = re.sub(r"\s+", "", s).translate(str.maketrans("OoIl–—~_", "0011----"))
    m = re.match(r"(\d{6})-([0-9*＊xX]{1,7})", s)
    return f"{m.group(1)}-{m.group(2)}" if m else None
NOT_NAME = {"성명", "한자", "주민", "주민등록", "주소", "세대주", "번호", "에게", "에대한", "및", "등록", "구분", "변동"}


def L(word):
    """'청구금액' → 글자 사이 공백 허용 정규식"""
    return r"\s*".join(map(re.escape, word))


def to_int(s):
    if s is None:
        return None
    d = re.sub(r"[^0-9]", "", str(s))
    return int(d) if d else None


def to_float(s):
    """'70' · '33.33' · '15%' → 숫자 (없으면 None)"""
    m = re.search(r"\d+(?:\.\d+)?", str(s or "").replace(",", ""))
    return float(m.group(0)) if m else None


def valid_name(n):
    return n and 2 <= len(n) <= 5 and n not in NOT_NAME and not any(w in n for w in ("등록", "번호", "주소"))


MONEY_NUM = r"([0-9]{1,6}(?:\s?[,\.]\s?[0-9]{3})+|[0-9]{3,})"  # 맨 앞 묶음 4자리 = OCR 이 첫 쉼표를 빠뜨린 경우(5469,000)  # OCR의 '9,114, 815' 같은 공백 허용
MONEY_GROUPED = r"([0-9]{1,3}(?:\s?[,\.]\s?[0-9]{3})+)"  # 천 단위 쉼표가 있는 금액만 (뒤 '원' 오인식 무시)


def find_money(text, labels, skip=None):
    for lab in labels:
        for m in re.finditer(L(lab) + r"([^0-9\n]{0,20}?)" + MONEY_NUM + r"\s*원", text):
            if skip and re.search(skip, m.group(1)):
                continue
            return to_int(m.group(2))
    return None


def first_geum(text):
    """'금 N원'으로 시작하는 첫 금액 (비용·송달료·인지액, '~원에 대하여'(이자 원금)는 제외)"""
    for m in re.finditer(r"금\s*" + MONEY_NUM + r"\s*원", text):
        if re.search(r"(비\s*용|송\s*달\s*료|인\s*지)", text[max(0, m.start() - 15): m.start()]):
            continue
        if re.match(r"\s*(?:에|\S{0,2})\s*대\s*하\s*여", text[m.end(): m.end() + 8]):
            continue
        return to_int(m.group(1))
    return None


def claim_windows(text, size=1200):
    """'청구취지' 제목 아래 본문 조각들 (제목 줄 우선, 없으면 문장 속 '청구취지')"""
    head = r"청\s*구\s*[취춰]\s*[지치기]"  # OCR 오인식(취지→취치 등) 허용
    heads = list(re.finditer(r"(?m)^\s*" + head + r"\s*$", text)) or list(re.finditer(head, text))
    return [text[h.end(): h.end() + size] for h in heads]


def claim_after_heading(text):
    """정본 청구금액 = '청구취지' 아래 '1. 금 N원' (없으면 '금 N원'으로 시작하는 첫 값)"""
    candidates = claim_candidates(text)
    return int(candidates[0]) if len(candidates) == 1 else None


DUNNING_LABEL = r"[독득]\s*[촉측축족]\s*절\s*[차자]\s*비\s*용"  # OCR 오인식 허용 (독→득, 촉→측·축, 차→자)
DUNNING_RE = re.compile(DUNNING_LABEL + r"[^0-9\n]{0,10}?(?:금\s*)?" + MONEY_GROUPED)
DUNNING_NOTE_RE = re.compile(r"(?m)^\s*(?:※|\*|m|M|Mm|x)\s*[^\n0-9]{0,12}비\s*용[^0-9\n]{0,6}?(?:금\s*)?" + MONEY_GROUPED)


def dunning_cost(text):
    """정본 독촉비용 = '청구취지' 아래 '※ 독촉절차 비용 N원' (OCR '절자' 오인식 허용)"""
    for w in claim_windows(text) + [text]:
        m = DUNNING_RE.search(w)
        if m:
            return to_int(m.group(1))
    v = find_money(text, ["독촉비용"])
    if v is None:  # 라벨이 깨져 읽힌 경우: 청구취지 아래 '※ ○○ 비용 N원' 줄
        for w in claim_windows(text):
            m = DUNNING_NOTE_RE.search(w)
            if m:
                return to_int(m.group(1))
    return v


def parse_chobon(text):
    r = {"성명": None, "주민등록번호": None, "주소": None, "주소후보": []}
    m = RRN_RE.search(text)
    if not m:  # OCR 오인식(O/l 등) → '주민등록번호' 라벨 근처에서 다시 찾기
        lm = re.search(L("주민등록번호"), text)
        tm = re.search(RRN_OCR, text[lm.end(): lm.end() + 200]) if lm else None
        if tm and fix_rrn(tm.group(0)):
            r["주민등록번호"] = fix_rrn(tm.group(0))
    if m:
        r["주민등록번호"] = f"{m.group(1)}-{m.group(2)}"
        before = re.findall(r"([가-힣]{2,5})\s*(?:\([^)]*\))?\s*$", text[:m.start()].rstrip())
        if before and valid_name(before[-1]):
            r["성명"] = before[-1]
    if not r["성명"]:
        for m2 in re.finditer(L("성명") + r"\s*(?:\(\s*한\s*자\s*\))?[\s:：]*([가-힣]{2,5})", text):
            if valid_name(m2.group(1)):
                r["성명"] = m2.group(1)
                break

    lines = [ln.strip() for ln in text.splitlines()]
    cands = []
    for i, ln in enumerate(lines):
        m3 = re.search(rf"(?:^|[\s\d])(({SIDO_RE})\s*[가-힣]{{1,5}}?[시군구](?=[\s가-힣0-9]|$).*)", ln)
        if not m3:
            continue
        addr = m3.group(1)
        if re.search(r"(발급|동장|읍장|면장|구청장|시장|군수|귀하)(\s|\(|$)", addr):
            continue
        addr = re.sub(r"\s*-{3,}.*$", "", addr)
        addr = re.sub(r"\s+\d{4}\s*[-.]\s*\d{1,2}\s*[-.]\s*\d{1,2}.*$", "", addr)
        head, rest = addr.split(" ", 1) if " " in addr else (addr, "")
        rest = re.sub("|".join(SIDO_FULL), "", rest)  # 배경 워터마크(시도명) 제거
        addr = re.sub(r"\s+", " ", f"{head} {rest}")
        addr = re.sub(r"\s+(전입|거주|세대주|등록|정정|말소|재등록).*$", "", addr).strip()
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        nxt = re.sub(r"\s+(전입|거주|세대주|등록|정정|말소|재등록|명칭변경|통반변경)\s*$", "", re.sub(r"\s+", " ", nxt))
        if (nxt and len(nxt) < 30 and not re.search(SIDO_RE, nxt) and not re.search(r"\d{4}[-.]\d{2}", nxt)
                and re.search(r"(\d+\s*호|\d+\s*동|\d+\s*층|^\()", nxt)):
            addr += " " + nxt
        cands.append(addr)
    r["주소후보"] = cands
    r["주소"] = cands[-1] if cands else None  # 초본은 시간순 → 마지막이 현주소
    return r


DEBTOR_LABEL = r"[채체재]\s*[무부]\s*자"  # OCR 오인식 허용 (채→체·재, 무→부)
DEBTOR_RE = re.compile(
    DEBTOR_LABEL + r"\s*[:：]?\s*(?:\d+\s*[.．]\s*)?(?P<name>[가-힣](?:\s?[가-힣]){1,3}?)\s*[\(（\[]?\s*"
    r"(?:주\s*민\s*등\s*록\s*번\s*호\s*[:：]?\s*)?(?P<rrn>" + RRN_OCR + r")")


def parse_debtor(text):
    """정본 당사자 표시 '채무자 김OO (930726-1******)' → (성명, 주민번호)"""
    for m in DEBTOR_RE.finditer(text):
        name = re.sub(r"\s", "", m.group("name"))
        if valid_name(name):
            return name, fix_rrn(m.group("rrn"))
    # 이름과 주민번호 사이에 줄바꿈 등이 끼인 경우: '채무자' 다음 이름 → 그 뒤 120자 안의 주민번호
    for m in re.finditer(DEBTOR_LABEL + r"\s*[:：]?\s*(?:\d+\s*[.．]\s*)?([가-힣](?:\s?[가-힣]){1,3})(?![가-힣])", text):
        name = re.sub(r"\s", "", m.group(1))
        if valid_name(name):
            rm = re.search(RRN_OCR, text[m.end(): m.end() + 120])
            return name, fix_rrn(rm.group(0)) if rm else None
    # 이름이 깨져 읽힌 경우(영문·기호): 이름은 비우고, '채무자' 바로 뒤 주민번호만이라도
    for m in re.finditer(DEBTOR_LABEL, text):
        if re.search(r"3\s*$", text[max(0, m.start() - 3): m.start()]):  # '제3채무자' 는 건너뜀
            continue
        rm = re.search(RRN_OCR, text[m.end(): m.end() + 40])
        if rm and fix_rrn(rm.group(0)):
            return None, fix_rrn(rm.group(0))
    return None, None


def parse_jeongbon(text):
    r = {"법원": None, "사건번호": None, "성명": None, "주민등록번호": None,
         "청구금액": None, "독촉비용": None, "바코드후보": [], "이자조항": []}
    m = re.search(r"([가-힣]+지방법원(?:\s*[가-힣]+지원)?)", text)
    if m:
        r["법원"] = re.sub(r"\s+", " ", m.group(1))
    m = re.search(r"(20\d{2}\s*[가-힣]{1,3}\s*\d{2,7})", text)
    if m:
        r["사건번호"] = re.sub(r"\s+", "", m.group(1))

    r["성명"], r["주민등록번호"] = parse_debtor(text)

    r["청구금액"] = claim_after_heading(text)
    r["독촉비용"] = dunning_cost(text)
    r["청구금액후보"], r["독촉비용후보"] = claim_candidates(text), dunning_candidates(text)
    if r["청구금액"] is None and len(r["청구금액후보"]) == 1:
        r["청구금액"] = int(r["청구금액후보"][0])
    if r["독촉비용"] is None and r["독촉비용후보"]:
        r["독촉비용"] = int(r["독촉비용후보"][0])
    wins = claim_windows(text)
    r["청구취지원문"] = (snippet_near("\n".join(wins) or text, r"(?m)^\s*[1lI]\s*[.,．]", 45)
                     or (re.sub(r"\s+", " ", wins[0][:60]).strip() if wins else "청구취지 제목을 찾지 못함"))
    r["이자조항"] = parse_interest_clauses(text)
    r["이자문구"] = interest_mentioned(text)
    r["송달확정"] = sd = service_dates(text)
    # 「지급명령 정본 송달 다음 날부터」 → 정본에 적힌 송달일 다음 날. 판결의 「소장 부본 송달 다음 날」은
    # 송달증명원의 날짜(판결정본 송달일)와 다른 날이라 채우지 않는다 → 기산일 해석 불가로 확인필요
    for c in r["이자조항"]:
        if c.get("송달기산") in ("지급명령", "송달") and c["시작"] is None and sd["송달일"]:
            c["시작"] = sd["송달일"] + dt.timedelta(days=1)
            c["원문"] += f" [송달 {sd['송달일'].year}. {sd['송달일'].month}. {sd['송달일'].day}.{'(공시)' if sd['공시송달'] else ''} → 기산일 {c['시작']}]"

    # 위변조바코드: '집행문' 쪽이 있으면 반드시 집행문 쪽에 적힌 번호만 기준으로 함 (판결문·지급명령 공통)
    exec_pages = [pg for pg in text.split("\f") if is_exec_page(pg)]
    r["집행문"] = bool(exec_pages)
    src = "\n".join(exec_pages) if exec_pages else text
    rrns = {m.group(0) for m in RRN_RE.finditer(src)}
    for m in BARCODE_RE.finditer(src):
        c = re.sub(r"\s+", "", m.group(1))
        c = re.sub(r"[–—~_·.]", "-", c)
        if sum(ch.isdigit() for ch in c) < 6:  # 숫자가 거의 없는 것(낱말)은 아님
            continue
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", c) or c in rrns or c in r["바코드후보"]:
            continue
        r["바코드후보"].append(c)
    # 라벨 바로 뒤 번호 (붙임표가 빠지거나 띄어쓰기로 읽힌 경우)
    for m in re.finditer(r"(?:위\s*변\s*조|바\s*코\s*드|문\s*서\s*확\s*인\s*번\s*호)[^0-9A-Za-z\n]{0,20}((?:[0-9A-Za-z|!]{3,6}[\s\-–—~_.·]{0,3}){3,6})", src):
        c = re.sub(r"[\s–—~_.·]+", "-", m.group(1).strip()).strip("-")
        if sum(ch.isdigit() for ch in c) >= 8 and c not in r["바코드후보"] and c not in rrns:
            r["바코드후보"].append(c)
    return r


BARCODE_RE = re.compile(r"(?<![0-9A-Za-z])([0-9OoIlL|]{4}(?:\s*[-–—~_.·]\s*[0-9A-Za-z|!]{2,}){2,})(?![0-9A-Za-z])")


# ─────────────────────────────────────────────────────────────
# 3-1. 이자 (전산 '청구내용' 계산식 / 정본 청구취지 이자 조항)
# ─────────────────────────────────────────────────────────────
DATE_NC = r"\d{4}\s*[.\-년]\s*\d{1,2}\s*[.\-월]\s*\d{1,2}\s*[.일]?"
# 정본에 이자가 없을 때 관리 사이트 계산기가 남기는 줄: 「(1) (5,097,208 원 X %) / 365(366) X 85일 = 0 원」 (이율 비움, 이자 0원) — 사용자 사진 12-10
CLAIM_ZERO_RE = re.compile(r"\(\s*\d+\s*\)\s*\(\s*[\d,]+\s*원\s*[Xx×*]\s*%\s*\)\s*/\s*36[56](?:\s*\(\s*36[56]\s*\))?\s*[Xx×*]\s*\d+\s*일\s*=\s*0\s*원")
CLAIM_ITEM_RE = re.compile(
    r"\(\s*(\d+)\s*\)\s*\(\s*([\d,]+)\s*원\s*[Xx×*]\s*([\d.]+)\s*%\s*\)\s*/\s*36[56](?:\s*\(\s*36[56]\s*\))?"
    r"\s*[Xx×*]\s*(\d+)\s*일\s*=\s*([\d,]+)\s*원\s*\(\s*(" + DATE_NC + r")\s*~\s*(" + DATE_NC + r")\s*:\s*(\d+)\s*일\s*\)")


def to_date(s):
    m = re.search(r"(\d{4})\s*[.\-년]\s*(\d{1,2})\s*[.\-월]\s*(\d{1,2})", s or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_claim_text(t):
    """전산 '청구내용'(채권액계산) 해석"""
    if not t:
        return None
    t = unicodedata.normalize("NFKC", t)

    def money(label):
        m = re.search(r"(?m)^\s*" + label + r"\s*[:：]\s*([\d,]+)\s*원", t)
        return to_int(m.group(1)) if m else None

    # 일부금 청구: 마지막 줄 「합계: 15,168,837 원 중 일부금 15,105,532원」
    pm = re.search(L("합계") + r"\s*[:：]\s*[\d,]+\s*원\s*중\s*" + L("일부금") + r"\s*(?:[:：]\s*)?(?:금\s*)?([\d,]+)?", t)
    items = [{"번호": int(m.group(1)), "원금": to_int(m.group(2)), "이율": float(m.group(3)),
              "일수": int(m.group(4)), "이자": to_int(m.group(5)), "시작": to_date(m.group(6)),
              "종료": to_date(m.group(7)), "기간일수": int(m.group(8))} for m in CLAIM_ITEM_RE.finditer(t)]
    return {"청구금": money(L("청구금")), "지연이자합계": money(L("지연이자") + r"\s*" + L("합계")),
            "회수금합계": money(L("회수금") + r"\s*" + L("합계")), "독촉절차비용": money(L("독촉절차비용")),
            "합계": money(L("합계")), "이자항목": items,
            "지연이자표기": bool(re.search(L("지연이자") + r"\s*[:：]", t)),
            "일부금표기": bool(pm), "일부금": to_int(pm.group(1)) if pm and pm.group(1) else None,
            "빈이율0": len(CLAIM_ZERO_RE.findall(t))}


def _ocr_num_fix(t):
    """숫자 덩어리 속 OCR 오인식 글자 → 숫자 (2O23 → 2023, l2% → 12%, 4,2OO,OOO → 4,200,000)"""
    def fix(m):
        w = m.group(0)
        return w.translate(OCR_DIGITS) if len(w) >= 2 and any(ch.isdigit() for ch in w) else w
    t = re.sub(r"[0-9OoIl|]+(?:[.,][0-9OoIl|]+)*", fix, t)
    # 날짜 속 한 글자 월·일 (2023. l. 5. → 2023. 1. 5.)
    return re.sub(r"(\d{4}\s*[.,]\s*)([0-9lI|]{1,2})(\s*[.,]\s*)([0-9lI|OoQ]{1,2})",
                  lambda m: m.group(1) + m.group(2).translate(OCR_DIGITS) + m.group(3) + m.group(4).translate(OCR_DIGITS), t)


def _rate_norm(t):
    """이율 표기 통일: '연 100분의 15' · '연 2할 4푼 5리' · '15퍼센트' → '15%'"""
    t = re.sub(r"(?:100|백)\s*분\s*의\s*([0-9]+(?:\.[0-9]+)?)", r"\1%", t)
    t = re.sub(r"퍼\s*센\s*트", "%", t)

    def hpr(m):
        h, p, r = (float(x) if x else 0 for x in (m.group(1), m.group(2), m.group(3)))
        v = h * 10 + p + r * 0.1
        return f"연 {v:g}%"
    return re.sub(r"연\s*(?:([0-9]+)\s*할)?\s*(?:([0-9]+)\s*푼)?\s*(?:([0-9]+)\s*리)?(?=\s*(?:의|비율|,|\s))",
                  lambda m: hpr(m) if any(m.groups()) else m.group(0), t)


INTEREST_CUE_RE = re.compile(r"대\s*하\s*여|에\s*대\s*한|비\s*율|다\s*갚|완\s*제|%|퍼\s*센\s*트|\d\s*할|\d\s*푼|지\s*연\s*손\s*해|이\s*자")


def interest_mentioned(text):
    """정본 청구취지·주문에 이자 문구가 있는가 → True / False / None(청구취지·주문을 못 찾아 모름)"""
    t = unicodedata.normalize("NFKC", text or "")
    heads = list(re.finditer(r"(?m)청\s*구\s*[취춰]\s*[지치기]|^\s*주\s*문\s*$", t))
    if not heads:
        return None
    for h in heads:
        w = t[h.end(): h.end() + 900]
        stop = re.search(r"청\s*구\s*원\s*인|이\s*유|※", w)
        w = w[: stop.start()] if stop else w
        if INTEREST_CUE_RE.search(w):
            return True
    return False


# 「지급명령 정본 송달 다음 날부터」 · 「소장 부본 송달 다음날부터」 · 「송달일 익일부터」
SERVICE_NEXT = r"(?:이\s*사건\s*)?(?:지\s*급\s*명\s*령\s*(?:정\s*본\s*)?|소\s*장\s*(?:부\s*본\s*)?|판\s*결\s*(?:정\s*본\s*)?|정\s*본\s*|부\s*본\s*)?" \
               r"(?:의\s*)?송\s*달\s*(?:일\s*)?(?:의\s*)?(?:다\s*음\s*날|익\s*일)"


def service_kind(s):
    """송달 기산 문구 → '지급명령' / '소장' / '판결' / '송달' (송달 문구가 아니면 None)"""
    z = re.sub(r"\s", "", s or "")
    if "송달" not in z:
        return None
    return "지급명령" if "지급명령" in z else "소장" if ("소장" in z or "부본" in z) else "판결" if "판결" in z else "송달"


def service_dates(text):
    """정본에 함께 든 송달·확정 날짜.
       지급명령 옛 양식: 첫 쪽 「2020.1.29.송달(공시), 2020.2.12.확정」 / 새 양식: 끝 쪽(또는 그 앞 쪽)
       판결: 송달증명원 「2021. 8. 28. 판결정본 송달」 · 확정증명원 「2021. 9. 11. 확정」
       → {"송달일", "확정일", "공시송달", "원문"} (못 찾은 값은 None)"""
    t = unicodedata.normalize("NFKC", text or "")
    t = _ocr_num_fix(t)
    r = {"송달일": None, "확정일": None, "공시송달": False, "원문": []}
    d_re = r"(\d{4}\s*[.\-년]\s*\d{1,2}\s*[.\-월]\s*\d{1,2}\s*[.일]?)"
    sv = re.search(d_re + r"\s*(?:자\s*)?(?:[^\d\n]{0,12}?정\s*본\s*)?송\s*달(?!\s*(?:다\s*음|익\s*일|증))(\s*\(\s*공\s*시\s*\))?", t) or \
        re.search(r"송\s*달\s*일\s*(?:자)?\s*[:：]?\s*" + d_re + r"()", t)
    if sv:
        r["송달일"], r["공시송달"] = to_date(sv.group(1)), bool(sv.group(2) or re.search(r"공\s*시\s*송\s*달", t))
        r["원문"].append(re.sub(r"\s+", " ", sv.group(0)).strip())
    cf = re.search(d_re + r"\s*(?:자\s*)?확\s*정(?!\s*증)", t) or re.search(r"확\s*정\s*일\s*(?:자)?\s*[:：]?\s*" + d_re, t)
    if cf:
        r["확정일"] = to_date(cf.group(1))
        r["원문"].append(re.sub(r"\s+", " ", cf.group(0)).strip())
    return r


def parse_interest_clauses(text):
    """정본 '금 X원에 대하여 YYYY.MM.DD.부터 다 갚는 날까지 연 R%' → [{원금, 시작, 종료, 이율, 원문}]
    '금 X원 및 이에 대하여(대한)' · '위 금원에 대하여' · 할푼리 · 100분의 · OCR 숫자 오인식도 읽는다"""
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or ""))
    t = _rate_norm(_ocr_num_fix(t))
    # 2020, 1. 1. → 2020. 1. 1. / 2021,03.23부터 → 2021. 03. 23.부터 (OCR 이 첫 점을 쉼표로)
    t = re.sub(r"(?<![\d,])(\d{4})\s*,\s*(\d{1,2})\s*[.,]\s*(\d{1,2})(?![\d,])\s*[.,]?", r"\1. \2. \3.", t)
    # 줄바꿈에 이율이 갈린 경우: 「연 2⏎7.90%」 → 「연 27.90%」
    t = re.sub(r"(연\s*)(\d)\s+(\d(?:\s*\.\s*\d+)?\s*%)", lambda m: m.group(1) + m.group(2) + re.sub(r"\s", "", m.group(3)), t)
    out = _interest_scan(t)
    # 흐린 스캔에서 기산일 점이 빠진 경우: 「20251 1.부터」·「2025.1 15.부터」 (OCR 시험 1001·1008 「둘다」)
    # 바르게 읽은 원금에는 쓰지 않고, 못 읽은 원금만 채움. 표시 「날짜보정」 → 전산과 다르면 불일치 대신 확인필요
    t2 = re.sub(LOOSE_START_RE, _loose_date, t)
    if t2 != t:
        have = {c["원금"] for c in out}
        for c in _interest_scan(t2):
            if c["원금"] not in have:
                c["날짜보정"] = True
                out.append(c)
    return out


# 「부터」 바로 앞 날짜인데 점이 빠진 꼴: 연·월이 붙었거나(20251) 월·일 사이가 띄어쓰기뿐(2025.1 15). 월·일 사이 구분은 꼭 있어야 함
LOOSE_START_RE = r"(?<![\d.,])(\d{4})\s*[.,]?\s*(\d{1,2})(?:\s*[.,]\s*|\s+)(\d{1,2})\s*[.,]?\s*(?=부\s*터)"


def _loose_date(m):
    if re.match(DATE_NC, m.group(0)):  # 이미 바른 꼴
        return m.group(0)
    try:
        dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return m.group(0)
    return f"{m.group(1)}. {int(m.group(2))}. {int(m.group(3))}."


def _interest_scan(t):
    out, seen = [], set()
    starts = []
    for m in re.finditer(r"금\s*" + MONEY_NUM + r"\s*(?:원\s*에|\S{1,3})\s*대\s*(?:하\s*여|한)", t):  # OCR 오인식 약간 허용
        starts.append((m.start(), m.end(), to_int(m.group(1))))
    for m in re.finditer(r"(?:금\s*|(?<![0-9,.])\S?\s)" + MONEY_NUM + r"\s*원\s*(?:및|과|와)\s*(?:이에|위\s*금원에|위\s*돈에|이\s*돈에|위\s*금액에)\s*대\s*(?:하\s*여|한)", t):
        starts.append((m.start(), m.end(), to_int(m.group(1))))
    # 판결 주문: 「2,328,967원과 그 중 1,176,900원에 대하여」 (「금」 없음)
    for m in re.finditer(r"그\s*중\s*(?:금\s*)?" + MONEY_NUM + r"\s*원\s*에\s*대\s*(?:하\s*여|한)", t):
        if not any(a <= m.start() + 4 < b for a, b, _ in starts):
            starts.append((m.start(), m.end(), to_int(m.group(1))))
    for _, m_end, principal in sorted(starts):
        if principal is None:
            continue
        class _M:  # 아래 기존 코드가 m.end() 를 씀
            pass
        m = _M()
        m.end = (lambda e: (lambda: e))(m_end)
        tail = t[m.end(): m.end() + 500]
        stop = re.search(r"금\s*[0-9][0-9,\s]*(?:원\s*에|\S{1,3})\s*대\s*하\s*여|※|" + L("청구원인"), tail)
        tail = tail[: stop.start()] if stop else tail
        prev_end = None
        seg_re = (r"(" + DATE_NC + r"|그\s*다음\s*날|" + SERVICE_NEXT + r")\s*부터\s*(" + DATE_NC + r"|[^,%]{0,40}?)\s*까지\s*(?:는|은)?\s*"
                  r"(?:연|[^\d\s%]{1,2})?\s*([0-9]+(?:\s*\.\s*[0-9]+)?)\s*%")
        for s in re.finditer(seg_re, tail):
            start = to_date(s.group(1))
            served = None if start else service_kind(s.group(1))  # 「지급명령 정본 송달 다음 날부터」
            if start is None and prev_end and not served:
                start = prev_end + dt.timedelta(days=1)
            end = to_date(s.group(2))
            key = (principal, start, end, s.group(3))
            if key in seen:  # 주문·청구취지에 같은 문구가 두 번
                prev_end = end
                continue
            seen.add(key)
            out.append({"원금": principal, "시작": start, "종료": end, "이율": float(re.sub(r"\s", "", s.group(3))),
                        "원문": f"금 {principal:,}원 {s.group(0).strip()}", "송달기산": served})
            prev_end = end
    return out


def calc_interest(principal, rate, start, end):
    """이자계산기 규칙 (실데이터 4건으로 확인):
       일수 = 시작일~종료일 양편 넣기(초일·말일 모두 산입), 이자 = 원금 × 연이율 × 일수 / 365(윤년 366), 원 미만 절사
       → (이자, 일수, 허용값 집합) — 윤년에 걸치면 '전체 절사'와 '연도별 절사 합' 둘 다 허용"""
    total, days, parts, d = 0.0, 0, [], start
    while d <= end:
        seg_end = min(end, dt.date(d.year, 12, 31))
        n = (seg_end - d).days + 1
        part = principal * rate / 100 * n / (366 if calendar.isleap(d.year) else 365)
        total, days, d = total + part, days + n, seg_end + dt.timedelta(days=1)
        parts.append(part)
    amt = int(total + 1e-6)
    return amt, days, {amt, sum(int(x + 1e-6) for x in parts)}


def interest_seen_in_text(it, text):
    """정본 청구취지 부근에 '금 {원금}원 … {기산일}부터 … 연 {이율}%' 가 그대로 있는지 (공백·쉼표·OCR 숫자 오인식 무시)"""
    for w in claim_windows(text or "", 1500):
        z = re.sub(r"[\s,]", "", w)
        zd = z.translate(OCR_DIGITS)
        d = it["시작"]
        dates = {f"{d.year}.{d.month:02d}.{d.day:02d}", f"{d.year}.{d.month}.{d.day}", f"{d.year}-{d.month:02d}-{d.day:02d}",
                 f"{d.year}년{d.month}월{d.day}일"}
        pm = re.search(r"(?<!\d)" + str(it["원금"]) + r"(?!\d)", zd)  # 숫자 경계 (50000000 속 5000000 은 아님)
        if not pm:
            continue
        pi = pm.start()
        tail = z[pi: pi + 160]
        rate = re.escape("{:g}".format(it["이율"]))
        if any(x in tail for x in dates) and re.search(r"(?<![\d.])" + rate + "%", tail):
            return True
    return False


def amount_close(doc_amt, screen_amt):
    """OCR 금액 오인식 허용: 같거나, 정본 쪽 '쉼표 자리'에 숫자 하나가 끼어든 경우만 (6,703,500 → 66703500).
    숫자가 다른 것(5,000,000 ↔ 6,000,000)은 같은 것으로 보지 않는다 (실제 오기를 덮지 않게)"""
    a, b = str(doc_amt or ""), str(screen_amt or "")
    if not a or not b:
        return False
    if a == b:
        return True
    return len(a) == len(b) + 1 and len(b) >= 4 and any(
        a[:i] + a[i + 1:] == b and (len(b) - i) % 3 == 0 for i in range(1, len(b)))


def rate_close(doc_rate, screen_rate):
    """OCR 이율 오인식 허용: '연 5%' → '915%' 처럼 100% 넘는 값의 끝자리가 전산 이율이면 같은 것"""
    if abs(doc_rate - screen_rate) < 1e-9:
        return True
    d, sr = "{:g}".format(doc_rate), "{:g}".format(screen_rate)
    return doc_rate > 100 and d.endswith(sr)


def check_interest(add, scr, jeong, s_claim, s_cost, s_total, cfg=None):
    ct = parse_claim_text(scr.get("청구내용"))
    clauses = jeong.get("이자조항") or []
    if ct is None:
        add("청구내용", None, "-", None, (CHK, "화면에서 청구내용을 찾지 못함"))
        calc = s_claim + s_cost if s_claim is not None and s_cost is not None else None
        add("총청구금액", scr.get("총청구금액"), "계산(청구금액+독촉비용)", calc, cmp_amount(s_total, calc))
        return

    add("청구내용 청구금", ct["청구금"], "전산 청구금액", s_claim, cmp_amount(ct["청구금"], s_claim))
    add("청구내용 독촉비용", ct["독촉절차비용"], "전산 독촉비용", s_cost, cmp_amount(ct["독촉절차비용"], s_cost))

    items = ct["이자항목"]
    if ct["지연이자표기"] and not items and ct.get("빈이율0") and not (ct["지연이자합계"] or 0):
        # 이율을 비우고 0원으로 둔 줄 — 정본에 이자가 없으면 정상 (사용자 사진 12-10: 「1. 금 ○원」만 있는 지급명령)
        if not clauses and jeong.get("이자문구") is False:
            add("지연이자", "이율 비움 · 0원", "정본 청구취지", "이자 조항 없음", (OK, "정본에 이자 없음 — 전산 지연이자 줄은 이율을 비운 0원"))
        elif not clauses:
            add("지연이자", "이율 비움 · 0원", "정본 청구취지", None, (CHK, "전산 지연이자 줄이 이율 비운 0원 — 정본에 이자가 없는지 원문 확인"))
    elif ct["지연이자표기"] and not items:
        add("지연이자", None, "청구내용", None, (CHK, "지연이자 계산식을 해석하지 못함(형식 확인)"))
    used = set()
    for it in items:
        tag = f"지연이자({it['번호']})"
        desc = f"{it['원금']:,}원 × {it['이율']:g}% ({it['시작']} ~ {it['종료']})"
        # ① 계산 검증
        if it["시작"] and it["종료"]:
            amt, days, allowed = calc_interest(it["원금"], it["이율"], it["시작"], it["종료"])
            notes = []
            if days != it["일수"] or days != it["기간일수"]:
                notes.append(f"일수 다름: 계산 {days}일(양편 넣기) / 표기 {it['일수']}일")
            if it["이자"] not in allowed:
                notes.append(f"이자 차이 {it['이자'] - amt:+,}원" + (" (반올림한 값으로 보임, 규칙은 원 미만 절사)"
                                                                if it["이자"] - amt == 1 else ""))
            res = (NG, ", ".join(notes)) if notes else (OK, "")
            add(f"{tag} 계산", f"{desc} = {it['이자']:,}원 ({it['일수']}일)", "재계산", f"{amt:,}원 ({days}일)", res)
        else:
            add(f"{tag} 계산", desc, "재계산", None, (CHK, "기간 날짜 해석 실패"))

        # ② 정본 이자 조항과 대조
        if it["이율"] == 0 and it["이자"] == 0:
            res = (CHK, "정본에 이자 조항이 있는데 0%로 계산") if clauses else (OK, "정본·전산 모두 이자 없음")
            add(f"{tag} 정본대조", desc, "정본 청구취지", "; ".join(c["원문"] for c in clauses) or "이자 조항 없음", res)
            continue
        ocr = bool(jeong.get("_ocr"))
        same_p = [(i, c) for i, c in enumerate(clauses) if c["원금"] == it["원금"] or (ocr and amount_close(c["원금"], it["원금"]))]
        same_r = [(i, c) for i, c in same_p if abs(c["이율"] - it["이율"]) < 1e-9 or (ocr and rate_close(c["이율"], it["이율"]))]
        fuzzy = any(c["원금"] != it["원금"] or abs(c["이율"] - it["이율"]) >= 1e-9 for _, c in same_r)
        if not clauses and jeong.get("이자문구") is False:
            res, doc = (NG, "정본 청구취지에 이자 청구가 없는데 전산에 지연이자 계산이 있음"), "이자 조항 없음"
        elif not clauses:
            res, doc = (CHK, "정본에 이자 문구가 있으나 원금·기산일·이율을 해석하지 못함 → 원문 확인"
                        if jeong.get("이자문구") else "정본에서 청구취지(이자 조항)를 찾지 못함 → 원문 확인"), None
        elif not same_p:
            reduced = [(i, c) for i, c in enumerate(clauses)
                       if (ct["회수금합계"] or 0) > 0 and c["원금"] > it["원금"] and abs(c["이율"] - it["이율"]) < 1e-9]
            if reduced:
                used.update(i for i, _ in reduced)
                res, doc = (CHK, "변제로 원금 감소 추정 → 변제내역 확인"), "; ".join(c["원문"] for _, c in reduced)
            else:
                res, doc = (NG, "정본에 같은 원금의 이자 조항 없음"), "; ".join(c["원문"] for c in clauses)
        elif not same_r:
            rates = ", ".join("{:g}%".format(c["이율"]) for _, c in same_p)
            used.update(i for i, _ in same_p)
            res, doc = (NG, f"이율 다름 (정본 연 {rates})"), "; ".join(c["원문"] for _, c in same_p)
        else:
            i, c = next(((i, c) for i, c in same_r if not c["시작"] or not it["시작"] or c["시작"] <= it["시작"]), same_r[0])
            used.add(i)
            doc, notes, bad = c["원문"], [], False
            if c["시작"] and it["시작"]:
                if it["시작"] < c["시작"]:
                    notes.append(f"기산일이 정본({c['시작']})보다 빠름")
                    bad = True
                elif it["시작"] > c["시작"]:
                    notes.append(f"기산일이 정본({c['시작']})보다 늦음")
            elif not c["시작"]:
                notes.append("정본 기산일이 「소장 부본 송달 다음 날」 — 소장 송달일은 정본에 없음 → 원문 확인"
                             if c.get("송달기산") == "소장" else
                             "정본 기산일이 「송달 다음 날」인데 정본에서 송달일을 찾지 못함" if c.get("송달기산") else "정본 기산일 해석 불가")
            if c["종료"] and it["종료"] and it["종료"] > c["종료"]:
                notes.append(f"종료일이 정본({c['종료']})보다 늦음")
                bad = True
            if fuzzy and not bad:  # 쉼표→숫자·'연'→숫자 같은 OCR 오인식일 수도, 실제 자릿수 오기일 수도 → 사람이 확인
                cc = next(c for _, c in same_r)
                notes.append(f"정본이 OCR 로 '금 {cc['원금']:,}원 · 연 {cc['이율']:g}%'로 읽힘 — 전산 '{it['원금']:,}원 · 연 {it['이율']:g}%'와 "
                             f"글자 하나 차이(쉼표·'연' 오인식 추정) → 원문 확인")
            res = (NG if bad else CHK if notes else OK, ", ".join(notes))
            if c.get("날짜보정"):  # 점 빠진 날짜를 짐작해 읽음 → 맞으면 그대로, 다르면 짐작이 틀렸을 수도 있어 확인필요
                res = (OK, "정본 기산일 점이 빠져 읽혔으나 전산과 같음") if res[0] == OK else \
                    (CHK, res[1] + " (정본 기산일은 점이 빠진 OCR 글자로 짐작 → 원문 확인)")
        if res[0] != OK and it["시작"] and interest_seen_in_text(it, jeong.get("_text", "")):
            res, doc = (OK, "정본 본문에서 원금·이율·기산일 확인 (OCR 보정)"), doc or "정본 본문"
        add(f"{tag} 정본대조", desc, "정본 청구취지", doc, res)

    for i, c in enumerate(clauses):
        if i not in used and items and not all(it["이율"] == 0 for it in items):
            add("정본 이자조항", None, "정본 청구취지", c["원문"], (CHK, "전산 청구내용에 해당 이자 계산 없음"))
    if clauses and not items:  # 정본엔 이자 조항이 있는데 청구내용엔 지연이자 계산 줄이 없음 (예: 지연이자 합계 0원)
        add("정본 이자조항", ct.get("지연이자합계"), "정본 청구취지", "; ".join(c["원문"] for c in clauses),
            (CHK, "정본에 이자 조항이 있으나 전산 청구내용에 지연이자 계산이 없음"))
    if not clauses and not items and not (ct["지연이자합계"] or 0):
        if jeong.get("이자문구") is False:
            add("정본 이자조항", ct.get("지연이자합계") or 0, "정본 청구취지", "이자 조항 없음", (OK, "정본·전산 모두 이자 없음"))
        elif jeong.get("이자문구"):
            add("정본 이자조항", ct.get("지연이자합계") or 0, "정본 청구취지", None,
                (CHK, "정본에 이자 문구가 있으나 해석하지 못했고 전산에도 지연이자 계산이 없음 → 원문 확인"))

    # 이자계산기 규칙: 청구금 = 원금(신청원금) + 이자(신청이자), 계산 원금 = 신청원금
    p_amt, p_int = to_int(scr.get("신청원금")), to_int(scr.get("신청이자"))
    if len(items) > 1:
        gaps = [f"({a['번호']})→({b['번호']})" for a, b in zip(items, items[1:])
                if a["종료"] and b["시작"] and b["시작"] != a["종료"] + dt.timedelta(days=1)]
        add("지연이자 기간연속", f"{items[0]['시작']} ~ {items[-1]['종료']}", "항목 간", None,
            (NG, "기간이 끊기거나 겹침: " + ", ".join(gaps)) if gaps else (OK, f"{len(items)}개 구간 연속"))
    # 규칙: 이자 종료일 = 법조치내역의 해당 법조치키 승인요청일
    if items and items[-1]["종료"] and "승인요청일" in scr:
        last, req = items[-1]["종료"], to_date(scr.get("승인요청일") or "")
        if req is None:
            res = (CHK, "법조치내역에서 이 법조치키의 승인요청일을 찾지 못함")
        else:
            res = (OK, "") if last == req else (NG, f"종료일 {'늦음' if last > req else '빠름'} ({(last - req).days:+}일)")
        add("이자 종료일", str(last), "승인요청일", str(req) if req else scr.get("승인요청일"), res)

    s_int = sum(it["이자"] for it in items)
    if ct["지연이자합계"] is not None:
        add("지연이자 합계", ct["지연이자합계"], "항목 합산", s_int, cmp_amount(ct["지연이자합계"], s_int))
    interest = ct["지연이자합계"] if ct["지연이자합계"] is not None else s_int
    calc = (s_claim + interest - (ct["회수금합계"] or 0) + s_cost) if s_claim is not None and s_cost is not None else None
    bal = to_int(scr.get("신청합계"))
    if ct.get("일부금표기"):
        # 일부금 청구: 청구내용 합계 = 승인요청일까지 계산한 전체, 「중 일부금」 금액 = 총청구금액 = 채권잔액(신청합계)
        add("청구내용 합계", ct["합계"], "계산(청구금+지연이자-회수금+독촉비용)", calc, cmp_amount(ct["합계"], calc))
        if ct.get("일부금") is None:
            add("청구내용 일부금", None, "전산 총청구금액", s_total, (CHK, "「중 일부금」 뒤에 금액이 없음"))
        else:
            add("청구내용 일부금", ct["일부금"], "전산 총청구금액", s_total, cmp_amount(ct["일부금"], s_total))
        if bal is None:
            add("총청구금액", scr.get("총청구금액"), "채권잔액(신청합계)", None, (CHK, "일부금 청구인데 화면에서 신청합계를 찾지 못함"))
        else:
            r = cmp_amount(s_total, bal)
            add("총청구금액", scr.get("총청구금액"), "채권잔액(신청합계)", bal,
                r if r[0] == OK else (r[0], "일부금 청구면 총청구금액 = 채권잔액이어야 함" + (f" ({r[1]})" if r[1] else "")))
    else:
        add("총청구금액", scr.get("총청구금액"), "계산(청구금+지연이자-회수금+독촉비용)", calc, cmp_amount(s_total, calc))
        add("청구내용 합계", ct["합계"], "전산 총청구금액", s_total, cmp_amount(ct["합계"], s_total))
    p = partial_judge(calc, bal, bool(ct.get("일부금표기")), cfg)
    if p:
        add("일부금 판정", "일부금 청구" if ct.get("일부금표기") else "전액 청구", "계산 총액 − 채권잔액", p["desc"], (p["res"], p["note"]))


# ─────────────────────────────────────────────────────────────
# 3-2. 전산값 기준 확인 (OCR 오인식 보정)
# ─────────────────────────────────────────────────────────────
OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "I": "1", "l": "1", "|": "1", "!": "1",
                            "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2"})


def amount_after(snippet):
    """'금 8,976,52O윈 …' → '8976520' : 앞쪽 글자(금·오인식) 건너뛰고 숫자 오인식·공백·구분자 보정"""
    seg = re.split(r"[원윈웬\n]", snippet, maxsplit=1)[0]
    first = re.search(r"\d", seg)
    if not first or first.start() > 8:
        return None
    rem = seg[first.start():].translate(OCR_DIGITS)
    m = re.match(r"\d{1,3}(?:\s?[,.]\s?\d{3})+", rem) or re.match(r"\d{3,}", rem)
    return re.sub(r"\D", "", m.group(0)) if m else None


def claim_candidates(text):
    """첫 항의 금액 전체를 읽는다. 부분 숫자·청구원인 금액은 후보로 쓰지 않는다."""
    out = []
    normalized = unicodedata.normalize("NFKC", text).replace("ᅵ", "ㅣ")
    windows = claim_windows(normalized)
    for w in windows or [normalized]:
        # 「※ 독촉절차 비용」 줄에서 끊는다 (새 양식 첫 줄 「아래 청구금액 및 독촉절차비용을 지급하라」에서 끊으면 안 됨)
        region = re.split(L("청구원인") + r"|^[^\S\n]*\S{0,2}[^\S\n]*" + DUNNING_LABEL, w, maxsplit=1, flags=re.M)[0]
        pattern = r"(?m)^\s*(?:[1lI|!ㅣ\]]\s*[.,:]\s*(?:금\s*)?|[1lI|!ㅣ\]]?\s*금\s*)([0-9OoIl|!SsBZzQ D, .\t\r\n]+)\s*[원윈웬]"
        for m in re.finditer(pattern, region):
            if re.match(r"\s*에\s*대\s*하\s*여", region[m.end():]):
                continue
            token = re.sub(r"\s+", "", m.group(1).translate(OCR_DIGITS))
            if not (re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", token) or re.fullmatch(r"\d+", token)):
                continue
            value = re.sub(r"\D", "", token)
            if value not in out:
                out.append(value)
    return out


def dunning_candidates(text):
    out = []
    for w in claim_windows(text) + [text]:
        for m in re.finditer(DUNNING_LABEL, w):
            v = amount_after(w[m.end(): m.end() + 30])
            if v and v not in out:
                out.append(v)
        if out:
            break
    return out


def amount_seen(screen_amt, cands):
    """전산 금액이 정본 후보와 같은지 (OCR 이 '원'을 숫자로 읽어 끝에 1자리 붙은 경우 허용)"""
    if screen_amt is None:
        return False
    s = str(screen_amt)
    return any(c == s or (c.startswith(s) and len(c) - len(s) == 1) for c in cands)


def snippet_near(text, pattern, n=40):
    m = re.search(pattern, text or "")
    return re.sub(r"\s+", " ", text[m.start(): m.start() + n]).strip() if m else ""


def addr_norm_text(t):
    t = unicodedata.normalize("NFKC", t or "")
    for full, short in sorted(SIDO_FULL.items(), key=lambda x: -len(x[0])):
        t = t.replace(full, short)
    t = re.sub(r"\([^()\n]{0,40}\)", "", t)
    return re.sub(r"[\s,]", "", t)


LATER_ADDR_RE = re.compile(rf"({'|'.join(sorted(set(SIDO_FULL.values()), key=len, reverse=True))})"
                           r"([가-힣]{1,5}?[시군구])([가-힣0-9]{1,20}?(?:로|길|동|리|가))\d")


ADDR_MATCH_RATIO = 0.9  # 도로명까지 비교한 일치율이 이 이상이면 일치


ADMIN_RE = rf"^(?:{'|'.join(sorted(set(SIDO_FULL.values()), key=len, reverse=True))})(?:[가-힣]{{1,5}}?[시군구]){{1,2}}"


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def check_final_address(screen_addr, cho_text, threshold):
    """전산 주소(도로명까지)가 초본에 있고, 그 뒤에 다른 주소가 없으면 = 초본 최종주소"""
    key, typ = addr_key(screen_addr or "")
    if not key or len(key) < 4 or not cho_text:
        return None
    T = addr_norm_text(cho_text)
    pos, note = T.rfind(key), ""
    fuzzy_chk = False
    if pos < 0:  # 도로명까지 일치율 90% 이상이면 일치 (시도·시군구는 정확히 같아야 함 — 남구↔북구 오인 방지)
        am = re.match(ADMIN_RE, key)
        admin, road = (am.group(0), key[am.end():]) if am else ("", "")
        best = None
        if admin and len(road) >= 2:
            for m in re.finditer(re.escape(admin), T):
                for n in (len(road), len(road) - 1, len(road) + 1):  # 같은 길이 우선
                    cand = admin + T[m.end(): m.end() + n]
                    r = difflib.SequenceMatcher(None, key, cand).ratio()
                    if r >= ADDR_MATCH_RATIO and (best is None or r > best[0]):
                        best = (r, m.start(), cand)
        if best:
            pos, key = best[1], best[2]
            note = f" (일치율 {best[0]:.0%})"
    if pos < 0:
        return None
    later = [m.group(0)[:-1] for m in LATER_ADDR_RE.finditer(T, pos + len(key)) if not m.group(0).startswith(key)]
    later = [x for x in later if not re.search(r"(동장|읍장|면장|구청장|시장|군수)", T[T.find(x): T.find(x) + len(x) + 3])]
    if later:
        return NG, f"초본 최종주소 아님 — 이후 주소: {later[-1]}", key
    if fuzzy_chk:
        return CHK, f"도로명 1글자 차이 — OCR 오인식인지 원문 확인{note}", key
    return OK, f"초본 최종주소와 {typ}까지 일치{note}", key


# ─────────────────────────────────────────────────────────────
# 4. 비교
# ─────────────────────────────────────────────────────────────
OK, NG, CHK = "일치", "불일치", "확인필요"
# 판정 규칙 판: 같은 항목이라도 판정 방법이 바뀌면 올린다 → 검수원장의 예전 「정상」을 믿지 않고 다시 검수
RULES = "규칙3.7.2"
OPTIONAL_FIELDS = {"채무자키", "신청원금", "신청이자", "접수일", "신청합계", "제3채무자목록", "승인요청일", "법조치세부", "집행권원서류명"}


def partial_limit(bal, cfg):
    """일부금 청구 기준 금액: 채권잔액이 작으면(기본 200만원 이하) 50만원, 아니면 100만원"""
    cfg = cfg or {}
    if bal is not None and bal <= cfg.get("partial_small_balance", 2000000):
        return cfg.get("partial_small_gap", 500000)
    return cfg.get("partial_gap", 1000000)


def partial_judge(calc, bal, part, cfg):
    """차이 = 계산 총액(정본 기준, 승인요청일까지) − 채권잔액(신청합계).
    기준 이상이면 일부금 청구가 기본 → 「중 일부금」 표기가 없으면 불일치. 기준 미만은 전액·일부금 둘 다 허용."""
    if calc is None or bal is None:
        return None
    gap, lim = calc - bal, partial_limit(bal, cfg)
    need = gap >= lim
    desc = f"{calc:,} − {bal:,} = {gap:+,}원 (기준 {lim:,}원)"
    if need and not part:
        res, note = NG, f"차이가 기준 {lim:,}원 이상 → 일부금 청구 대상인데 청구내용에 「중 일부금」이 없음"
    elif part and gap <= 0:
        res, note = CHK, "계산 총액이 채권잔액보다 크지 않은데 일부금 청구로 적힘"
    elif part:
        res, note = OK, "일부금 청구" + ("" if need else " (기준 미만이지만 일부금으로 청구)")
    else:
        res, note = OK, "전액 청구 (차이가 기준 미만)" if gap > 0 else "전액 청구"
    return {"gap": gap, "limit": lim, "need": need, "res": res, "note": note, "desc": desc}


def partial_claim(scr, cfg):
    """화면용 일부금 정보 (판정 자체는 결과 행 「일부금 판정」에 있음 → flag 는 늘 False: 같은 문제를 두 번 세지 않음)
    part = 청구내용에 「중 일부금」이 있음 / need = 차이가 기준 이상"""
    a, t = to_int(scr.get("신청합계")), to_int(scr.get("총청구금액"))
    ct = parse_claim_text(scr.get("청구내용")) or {}
    s_claim, s_cost = to_int(scr.get("청구금액")), to_int(scr.get("독촉비용"))
    interest = ct.get("지연이자합계")
    if interest is None:
        interest = sum(it["이자"] for it in ct.get("이자항목") or [])
    calc = (s_claim + interest - (ct.get("회수금합계") or 0) + s_cost) if s_claim is not None and s_cost is not None and ct else None
    j = partial_judge(calc, a, bool(ct.get("일부금표기")), cfg) or {}
    return {"flag": False, "part": bool(ct.get("일부금표기")), "need": bool(j.get("need")), "diff": j.get("gap"),
            "limit": j.get("limit"), "계산": calc, "신청합계": a, "총청구금액": t}


def norm_space(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))


def short_sido(addr):
    addr = unicodedata.normalize("NFKC", addr or "").strip()
    for full, short in SIDO_FULL.items():
        if addr.startswith(full):
            return short + addr[len(full):]
    return addr


def norm_addr(s):
    s = short_sido(s)
    s = re.sub(r"\([^)]*\)", "", s)
    return re.sub(r"[\s,]", "", s)


def cmp_name(a, b, doc_text=""):
    if a and not b and len(norm_space(a)) >= 2 and norm_space(a) in norm_space(doc_text):
        return OK, "문서 본문에서 성명 확인"
    if not a or not b:
        return CHK, "추출 실패"
    return (OK, "") if norm_space(a) == norm_space(b) else (NG, "")


def cmp_rrn(a, b):
    if not a or not b:
        return CHK, "추출 실패"
    x = re.sub(r"[^0-9*＊xX]", "", a)
    y = re.sub(r"[^0-9*＊xX]", "", b)
    pairs = [(p, q) for p, q in zip(x, y) if p.isdigit() and q.isdigit()]
    if any(p != q for p, q in pairs):
        return NG, f"비교 {len(pairs)}자리"
    if len(pairs) < 6:
        return CHK, f"비교 가능 자리 부족({len(pairs)}자리)"
    return OK, f"비교 {len(pairs)}/13자리"


def addr_key(s):
    """주소의 '도로명까지' 부분 (예: 부산남구수영로 / 부산남구대연로12번길). 지번 주소는 동·리까지"""
    x = norm_addr(s)
    m = re.match(r"(.*?(?:대로|로|길)(?:\d+번?[가-힣]*길)?)(?=\d)", x)
    if m:
        return m.group(1), "도로명"
    m = re.match(r"(.*?(?:동|리|가))(?=\d)", x)
    return (m.group(1), "지번(동·리)") if m else (None, None)


def cmp_addr(a, b, threshold):
    if not a or not b:
        return CHK, "추출 실패"
    x, y = norm_addr(a), norm_addr(b)
    if x == y:
        return OK, ""
    (ka, ta), (kb, tb) = addr_key(a), addr_key(b)
    if ka and kb:
        if ka == kb or (min(len(ka), len(kb)) >= 4 and (ka.endswith(kb) or kb.endswith(ka))):
            return OK, f"{ta}까지 일치 (상세주소 차이 무시)"
        aa, ab = re.match(ADMIN_RE, ka), re.match(ADMIN_RE, kb)
        if aa and ab and aa.group(0) != ab.group(0) and not (aa.group(0).endswith(ab.group(0)) or ab.group(0).endswith(aa.group(0))):
            return NG, f"시군구 다름 ({aa.group(0)} ↔ {ab.group(0)})"
        if ta != tb:
            return CHK, "도로명/지번 표기 형식 다름"
        ratio = difflib.SequenceMatcher(None, ka, kb).ratio()
        if ratio >= ADDR_MATCH_RATIO:
            return OK, f"{ta}까지 일치율 {ratio:.0%}"
        return (CHK if ratio >= threshold else NG), f"{ta} 다름 (일치율 {ratio:.0%})"
    ratio = difflib.SequenceMatcher(None, x, y).ratio()
    return (CHK if ratio >= threshold else NG), f"유사도 {ratio:.0%}"


def cmp_amount(a, b):
    if a is None or b is None:
        return CHK, "추출 실패"
    return (OK, "") if a == b else (NG, f"차이 {a - b:+,}")


# OCR 이 자주 헷갈리는 글자 → 숫자 (0↔O·Q·D, 1↔l·I·|·!, 5↔S, 8↔B, 2↔Z, 6↔G)
BC_FOLD = str.maketrans({"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "|": "1", "!": "1", "J": "1",
                         "S": "5", "B": "8", "Z": "2", "G": "6"})


def bc_key(s):
    """바코드 비교용: 대문자 · 영숫자만 ('l'→'L', 'o'→'O' 는 대문자로만 바뀜)"""
    return re.sub(r"[^0-9A-Z|!]", "", str(s or "").upper())


def bc_match(screen, doc, ocr=False):
    """전산 바코드와 정본 후보가 같은지 → (같음, 보정 설명)
    글자층(정확한 글자)은 그대로 비교. OCR 로 읽은 정본은 '정본 쪽' 글자만 헷갈리는 숫자로 접어 본다:
    정본 O·l 을 전산 0·1 로는 인정하지만, 전산에 O·l 이 들어간 오기는 그대로 불일치로 남긴다."""
    a, b = bc_key(screen), bc_key(doc)
    if a == b:
        return True, ""
    if not ocr or len(a) != len(b):
        return False, ""
    fixed = []
    for sc, dc in zip(a, b):
        if sc == dc:
            continue
        if dc.translate(BC_FOLD) == sc:
            fixed.append(f"{dc}→{sc}")
            continue
        return False, ""
    return True, "OCR 혼동 글자 보정 " + ", ".join(dict.fromkeys(fixed)) + " (원문 한 번 확인)"


def bc_groups(s):
    return [g for g in re.split(r"[\s\-–—~_.·]+", str(s or "").strip()) if g]


def bc_form_issue(screen):
    """전산 바코드 자체의 오기: 숫자만 있어야 할 묶음(마지막 묶음 빼고)에 O·I·L 같은 영문이 섞임 → 설명 / 없으면 None"""
    gs = bc_groups(screen)
    bad = []
    for g in gs[:-1] if len(gs) > 1 else []:
        letters = [c for c in g if not c.isdigit()]
        if letters and len(letters) <= 2 and sum(c.isdigit() for c in g) >= len(g) - 2 and all(c in "OoIlL|" for c in letters):
            bad += letters
    if bad:
        return "전산 번호의 숫자 자리에 영문 " + ", ".join(f"「{c}」" for c in dict.fromkeys(bad)) + " (0·1 을 잘못 친 것)"
    return None


def bc_diff(screen, doc):
    """전산 ↔ 정본 번호가 어떻게 다른지 사람이 바로 알 수 있게 → 설명 / 모르면 ''"""
    ga, gb = bc_groups(screen), bc_groups(doc)
    if len(ga) == len(gb) and [len(g) for g in ga] != [len(g) for g in gb]:
        return f"자리 수 다름: 전산 {'-'.join(str(len(g)) for g in ga)} / 정본 {'-'.join(str(len(g)) for g in gb)}"
    a, b = bc_key(screen), bc_key(doc)
    if len(a) == len(b):
        pos = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(pos) == 1:
            i = pos[0]
            return f"{i + 1}번째 글자 하나 다름: 전산 「{a[i]}」 · 정본 「{b[i]}」"
        if len(pos) == 2 and pos[1] == pos[0] + 1 and a[pos[0]] == b[pos[1]] and a[pos[1]] == b[pos[0]]:
            return f"{pos[0] + 1}·{pos[1] + 1}번째 두 글자 순서 바뀜 (전산 「{a[pos[0]]}{a[pos[1]]}」 · 정본 「{b[pos[0]]}{b[pos[1]]}」)"
        if len(pos) <= 3:
            return f"{len(pos)}글자 다름 ({', '.join(str(i + 1) for i in pos)}번째)"
    elif abs(len(a) - len(b)) == 1:
        return "한 자리 " + ("빠짐" if len(a) < len(b) else "더 있음") + " (전산 기준)"
    return ""


def cmp_barcode(screen, cands, ocr=False):
    res, note, hit = _cmp_barcode(screen, cands, ocr)
    form = bc_form_issue(screen) if screen else None
    if form and res != OK:
        return NG, form + (" / " + note if note else ""), hit
    if res == NG and hit:
        d = bc_diff(screen, hit)
        if d:
            note = d + " / " + note
    return res, note, hit


def _cmp_barcode(screen, cands, ocr=False):
    if not screen:
        return CHK, "전산값 없음", None
    if not cands:
        return CHK, "정본에서 번호를 찾지 못함", None
    key = bc_key
    k = key(screen)
    for c in cands:
        if key(c) == k:
            return OK, "", c
    for c in cands:
        same, note = bc_match(screen, c, ocr)
        if same:
            return OK, note, c
    best = max(cands, key=lambda c: difflib.SequenceMatcher(None, key(c), k).ratio())
    ratio = difflib.SequenceMatcher(None, key(best), k).ratio()
    return NG, f"가장 유사한 번호 {ratio:.0%} (OCR 추출이면 원문 확인)", best


# ─────────────────────────────────────────────────────────────
# 관할법원 표 (각급 법원의 설치와 관할구역에 관한 법률 기준, 시군구 → 지방법원/지원)
#  - config.json 의 court_map 에 같은 키를 넣으면 이 표보다 우선 적용 (변경·누락 보완용)
# ─────────────────────────────────────────────────────────────
def _jur(*groups):
    return [f"{sido} {g}" for sido, names in groups for g in names.split()]


COURT_JURISDICTION = {
    "서울중앙지방법원": _jur(("서울", "종로구 중구 강남구 서초구 관악구 동작구")),
    "서울동부지방법원": _jur(("서울", "성동구 광진구 강동구 송파구")),
    "서울남부지방법원": _jur(("서울", "영등포구 강서구 양천구 구로구 금천구")),
    "서울북부지방법원": _jur(("서울", "동대문구 중랑구 성북구 도봉구 강북구 노원구")),
    "서울서부지방법원": _jur(("서울", "서대문구 마포구 은평구 용산구")),
    "의정부지방법원": _jur(("경기", "의정부시 동두천시 양주시 연천군 포천시"), ("강원", "철원군")),
    "의정부지방법원 고양지원": _jur(("경기", "고양시 파주시")),
    "의정부지방법원 남양주지원": _jur(("경기", "남양주시 구리시 가평군")),
    "인천지방법원": _jur(("인천", "중구 동구 미추홀구 남구 연수구 남동구 부평구 계양구 서구 강화군 옹진군")),
    "인천지방법원 부천지원": _jur(("경기", "부천시 김포시")),
    "수원지방법원": _jur(("경기", "수원시 오산시 용인시 화성시")),
    "수원지방법원 성남지원": _jur(("경기", "성남시 하남시 광주시")),
    "수원지방법원 여주지원": _jur(("경기", "이천시 여주시 양평군")),
    "수원지방법원 평택지원": _jur(("경기", "평택시 안성시")),
    "수원지방법원 안산지원": _jur(("경기", "안산시 광명시 시흥시")),
    "수원지방법원 안양지원": _jur(("경기", "안양시 과천시 의왕시 군포시")),
    "춘천지방법원": _jur(("강원", "춘천시 화천군 양구군 인제군 홍천군")),
    "춘천지방법원 강릉지원": _jur(("강원", "강릉시 동해시 삼척시")),
    "춘천지방법원 원주지원": _jur(("강원", "원주시 횡성군")),
    "춘천지방법원 속초지원": _jur(("강원", "속초시 양양군 고성군")),
    "춘천지방법원 영월지원": _jur(("강원", "태백시 영월군 정선군 평창군")),
    "대전지방법원": _jur(("대전", "동구 중구 서구 유성구 대덕구"), ("충남", "금산군"), ("세종", "세종시")),
    "대전지방법원 홍성지원": _jur(("충남", "보령시 홍성군 예산군 서천군")),
    "대전지방법원 공주지원": _jur(("충남", "공주시 청양군")),
    "대전지방법원 논산지원": _jur(("충남", "논산시 계룡시 부여군")),
    "대전지방법원 서산지원": _jur(("충남", "서산시 태안군 당진시")),
    "대전지방법원 천안지원": _jur(("충남", "천안시 아산시")),
    "청주지방법원": _jur(("충북", "청주시 진천군 보은군 괴산군 증평군")),
    "청주지방법원 충주지원": _jur(("충북", "충주시 음성군")),
    "청주지방법원 제천지원": _jur(("충북", "제천시 단양군")),
    "청주지방법원 영동지원": _jur(("충북", "영동군 옥천군")),
    "대구지방법원": _jur(("대구", "중구 동구 남구 북구 수성구"), ("경북", "영천시 경산시 칠곡군 청도군")),
    "대구지방법원 서부지원": _jur(("대구", "서구 달서구 달성군"), ("경북", "고령군 성주군")),
    "대구지방법원 안동지원": _jur(("경북", "안동시 영주시 봉화군")),
    "대구지방법원 경주지원": _jur(("경북", "경주시")),
    "대구지방법원 김천지원": _jur(("경북", "김천시 구미시")),
    "대구지방법원 상주지원": _jur(("경북", "상주시 문경시 예천군")),
    "대구지방법원 의성지원": _jur(("경북", "의성군 군위군 청송군")),
    "대구지방법원 영덕지원": _jur(("경북", "영덕군 영양군 울진군")),
    "대구지방법원 포항지원": _jur(("경북", "포항시 울릉군")),
    "부산지방법원": _jur(("부산", "중구 동구 영도구 부산진구 동래구 연제구 금정구")),
    "부산지방법원 동부지원": _jur(("부산", "해운대구 남구 수영구 기장군")),
    "부산지방법원 서부지원": _jur(("부산", "서구 북구 사상구 사하구 강서구")),
    "울산지방법원": _jur(("울산", "중구 남구 동구 북구 울주군"), ("경남", "양산시")),
    "창원지방법원": _jur(("경남", "창원시 김해시")),
    "창원지방법원 마산지원": _jur(("경남", "함안군 의령군")) + ["경남 창원시 마산합포구", "경남 창원시 마산회원구"],
    "창원지방법원 통영지원": _jur(("경남", "통영시 거제시 고성군")),
    "창원지방법원 밀양지원": _jur(("경남", "밀양시 창녕군")),
    "창원지방법원 거창지원": _jur(("경남", "거창군 함양군 합천군")),
    "창원지방법원 진주지원": _jur(("경남", "진주시 사천시 남해군 하동군 산청군")),
    "광주지방법원": _jur(("광주", "동구 서구 남구 북구 광산구"), ("전남", "나주시 화순군 장성군 담양군 곡성군 영광군")),
    "광주지방법원 목포지원": _jur(("전남", "목포시 무안군 신안군 함평군 영암군")),
    "광주지방법원 장흥지원": _jur(("전남", "장흥군 강진군")),
    "광주지방법원 순천지원": _jur(("전남", "순천시 여수시 광양시 구례군 고흥군 보성군")),
    "광주지방법원 해남지원": _jur(("전남", "해남군 완도군 진도군")),
    "전주지방법원": _jur(("전북", "전주시 김제시 완주군 임실군 진안군 무주군")),
    "전주지방법원 군산지원": _jur(("전북", "군산시 익산시")),
    "전주지방법원 정읍지원": _jur(("전북", "정읍시 부안군 고창군")),
    "전주지방법원 남원지원": _jur(("전북", "남원시 장수군 순창군")),
    "제주지방법원": _jur(("제주", "제주시 서귀포시")),
}
COURT_MAP = {area: court for court, areas in COURT_JURISDICTION.items() for area in areas}


def court_for(addr, court_map):
    """주소 → (관할 키, 관할법원). 구 단위 관할(창원시 마산합포구 등)을 먼저 확인"""
    table = {**COURT_MAP, **(court_map or {})}
    a = short_sido(addr or "")
    if re.match(r"세종", a):
        return "세종 세종시", table.get("세종 세종시")
    m = re.match(rf"({SIDO_RE})\s*(\S+?[시군구])(?![시군구])(?:\s*(\S+?구)(?=\s|$))?", a)  # (?!…): 양구군을 「양구」로 끊지 않게
    if not m:
        return None, None
    if m.group(1) == "전남광주":  # 통합특별시: 옛 전남 시·군 / 옛 광주 구 순서로 찾음
        for sido in ("전남", "광주"):
            if f"{sido} {m.group(2)}" in table:
                return f"{sido} {m.group(2)}", table[f"{sido} {m.group(2)}"]
    k2 = f"{m.group(1)} {m.group(2)}"
    if m.group(3) and f"{k2} {m.group(3)}" in table:
        k3 = f"{k2} {m.group(3)}"
        return k3, table[k3]
    return k2, table.get(k2)


def court_norm(s):
    return norm_space(s).replace("지법", "지방법원").replace("본원", "")


def court_match(screen, expected):
    """전산 관할법원 표기('수원지방법원 안양지원', '안양지원', '서울중앙지법')와 관할표 값 비교"""
    a, b = court_norm(screen), court_norm(expected)
    if not a or not b:
        return False
    if a == b:
        return True
    return "지원" in b and a == b.split("지방법원")[-1]


def run_checks(scr, cho, jeong, cfg):
    rows = []

    def add(item, screen_v, doc_name, doc_v, res):
        result, note = res
        rows.append({"항목": item, "전산값": screen_v, "비교문서": doc_name,
                     "문서값": doc_v, "결과": result, "비고": note})

    add("성명", scr.get("성명"), "초본", cho["성명"], cmp_name(scr.get("성명"), cho["성명"], cho.get("_text", "")))
    add("성명", scr.get("성명"), "정본", jeong["성명"], cmp_name(scr.get("성명"), jeong["성명"], jeong.get("_text", "")))
    add("주민등록번호", scr.get("주민등록번호"), "초본", cho["주민등록번호"],
        cmp_rrn(scr.get("주민등록번호"), cho["주민등록번호"]))
    add("주민등록번호", scr.get("주민등록번호"), "정본", jeong["주민등록번호"],
        cmp_rrn(scr.get("주민등록번호"), jeong["주민등록번호"]))
    # 초본 주소와 전산 주소의 대조는 하지 않는다.

    # 집행권원 서류명은 전산에서 미선택·미기재인지 확인한다.
    if "집행권원서류명" in scr:
        v = (scr.get("집행권원서류명") or "").strip()
        if scr.get("집행권원서류명") is None:
            res = (CHK, "화면에서 '집행권원 서류명' 입력란을 찾지 못함")
        elif not v or re.fullmatch(r"[-\s]*(선택|선택하세요|미선택)?[-\s]*", v):
            res = (NG, "미선택·미기재")
        else:
            res = (OK, "")
        add("집행권원 서류명", (v[:60] + "…") if len(v) > 60 else (v or None),
            "전산 필수 입력", None, res)

    if "제3채무자목록" in scr:
        names = scr.get("제3채무자목록")
        if names is None:
            res = (CHK, "화면에서 제3채무자 목록을 찾지 못함 → dump_screen 결과로 피드백")
        elif not names:
            res = (CHK, "제3채무자 목록이 비어 있음")
        else:
            dups = third_debtor_dups(names)
            res = (NG, "중복: " + " / ".join(f"{g[0]} {len(g)}건" + (f" ({', '.join(sorted(set(g)))})" if len(set(g)) > 1 else "")
                                              for g in dups)) if dups else (OK, f"{len(names)}건, 중복 없음")
        add("제3채무자 중복", ", ".join(names or []) or None, "전산 제3채무자 목록", None, res)

    res, note, hit = cmp_barcode(scr.get("위변조바코드"), jeong["바코드후보"], ocr=bool(jeong.get("_ocr")))
    bdoc = "정본 집행문" if jeong.get("집행문") else "정본"
    if jeong.get("집행문"):
        note = (note.replace("정본에서", "집행문 쪽에서") + " (집행문 기준)").strip() if note else "집행문 기준"
    add("위변조바코드", scr.get("위변조바코드"), bdoc, hit or ", ".join(jeong["바코드후보"][:3]), (res, note))

    key, court = court_for(scr.get("초본주소"), cfg["court_map"])
    sc = scr.get("관할법원")
    if not court:
        res = (CHK, f"관할표에 '{key}' 없음 → config.json court_map에 추가" if key else "주소에서 시군구를 찾지 못함")
    elif not sc:
        res = (CHK, "전산 관할법원 값 없음")
    else:
        res = (OK, f"{key} 기준") if court_match(sc, court) else (NG, f"{key} 기준")
    add("관할법원", sc, "전산 주소→관할표", court, res)

    s_claim = to_int(scr.get("청구금액"))
    s_cost0, j_cost = to_int(scr.get("독촉비용")), jeong["독촉비용"]
    res = cmp_amount(s_cost0, j_cost)
    if res[0] != OK and amount_seen(s_cost0, jeong.get("독촉비용후보", [])):
        res, j_cost = (OK, "정본 독촉절차 비용 확인 (OCR 오인식 보정)"), s_cost0
    add("독촉비용", scr.get("독촉비용"), "정본 독촉절차비용", j_cost, res)

    s_cost, s_total = to_int(scr.get("독촉비용")), to_int(scr.get("총청구금액"))
    check_interest(add, scr, jeong, s_claim, s_cost, s_total, cfg)
    return rows


# ─────────────────────────────────────────────────────────────
# 4-2. OCR 로 읽은 핵심 값 다시 보기 (신뢰도·다시 읽어 대조·주민번호 검증번호)
#   OCR 이 낮은 신뢰도로 읽었거나, 혼동 글자를 접어서야 맞았거나, 전산과 다르게 읽힌 값은
#   그 줄만 확대해 RapidOCR · Windows OCR 로 다시 읽는다. 보정 없이 그대로 같은 값이 나와야 「일치」.
#   못 맞추면 「확인필요」로 남기고, 원문 조각 그림과 읽은 값을 결과에 붙인다.
# ─────────────────────────────────────────────────────────────
RRN_WEIGHTS = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)


def rrn_check_ok(v):
    """주민번호 13자리 검증번호가 맞는지 → True / False / None(판단 못 함: 13자리 아님·2020년 이후 출생·외국인).
    2020-10 이전 발급 번호에만 검증번호 규칙이 있다."""
    d = _digits(v)
    if len(d) != 13:
        return None
    century = {"1": 1900, "2": 1900, "3": 2000, "4": 2000}.get(d[6])
    if century is None or century + int(d[:2]) >= 2020:
        return None
    s = sum(int(a) * w for a, w in zip(d[:12], RRN_WEIGHTS))
    return (11 - s % 11) % 10 == int(d[12])


def _review_target(row):
    """OCR 다시 보기 대상 행 → (문서, 종류, 전산 값, 문서 값) 또는 None"""
    it, doc = row["항목"], str(row.get("비교문서") or "")
    d = "초본" if doc.startswith("초본") else "정본" if doc.startswith("정본") else None
    if not d:
        return None
    if it == "성명":
        return d, "name", row.get("전산값"), row.get("문서값")
    if it == "주민등록번호":
        return d, "rrn", row.get("전산값"), row.get("문서값")
    if it == "위변조바코드":
        return d, "barcode", row.get("전산값"), str(row.get("문서값") or "").split(", ")[0]
    if it == "독촉비용":
        return d, "amount", to_int(row.get("전산값")), row.get("문서값")
    if re.fullmatch(r"지연이자\(\d+\) 정본대조", it):
        m = re.match(r"\s*([\d,]+)\s*원", str(row.get("전산값") or ""))
        dm = re.search(r"금\s*([\d,.\s]{3,}?)\s*원", str(row.get("문서값") or ""))
        return d, "amount", int(m.group(1).replace(",", "")) if m else None, int(_digits(dm.group(1))) if dm and _digits(dm.group(1)) else None
    return None


def _val_key(kind, v, fold=False, n=None):
    """값 비교 열쇠. fold=True 면 OCR 혼동 글자(O→0, l→1 …)를 접는다 (원문에서 줄을 찾을 때만)"""
    s = unicodedata.normalize("NFKC", "" if v is None else str(v))
    if kind == "name":
        return re.sub(r"[^가-힣A-Za-z]", "", s)
    if kind == "barcode":
        k = bc_key(s)
        return k.translate(BC_FOLD) if fold else k
    if fold:
        s = s.translate(OCR_DIGITS)
    d = re.sub(r"\D", "", s)
    if kind == "digits":
        return d
    if kind == "rrn":
        return d[:n or 7]
    return d if kind != "amount" or d != "0" else ""


def _rrn_len(doc_v):
    """문서에 보이는 주민번호 숫자 수 (뒷자리 가림 전까지, 7~13)"""
    m = re.match(r"[\d\s\-–—~_OoIl]*", unicodedata.normalize("NFKC", str(doc_v or "")))
    return max(7, min(13, len(re.sub(r"\D", "", (m.group(0) if m else "").translate(OCR_DIGITS)))))


def _has_value(kind, text, want, n=None):
    """다시 읽은 글자에 want(보정 없는 열쇠)가 그대로 있는지. 금액은 숫자 덩어리 하나가 통째로 같아야 함"""
    if not want:
        return False
    if kind == "amount":
        t = unicodedata.normalize("NFKC", str(text or ""))
        return any(re.sub(r"\D", "", m) == want for m in re.findall(r"\d[\d,.]*\d|\d", t))
    return want in _val_key(kind, text, n=99)


def _overlap(a, b):
    if not a or not b:
        return 0
    m = difflib.SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b))
    return m.size


def find_ocr_line(trace, kind, value, n=None):
    """trace(쪽마다 OCR 조각)에서 value 를 담은 조각·줄 중 신뢰도가 가장 높은 것"""
    want = _val_key(kind, value, fold=True, n=n)
    if not want:
        return None
    best = None
    for tr in trace or ():
        for line in seg_lines(tr["segs"]):
            keys = [_val_key(kind, s[4], fold=True, n=99) for s in line]
            cands = [[s] for s, k in zip(line, keys) if want in k]
            if not cands and want in "".join(keys):
                part = [s for s, k in zip(line, keys) if k and (k in want or _overlap(k, want) >= min(2, len(k)))]
                cands = [part or line]
            for segs in cands:
                scs = [s[5] for s in segs if s[5] is not None]
                sc = min(scs) if scs else None
                rank = (sc if sc is not None else -1, -len(segs))
                if best is None or rank > best["_rank"]:
                    best = {"_rank": rank, "page": tr["page"], "variant": tr["variant"], "eng": tr["eng"], "score": sc,
                            "box": (min(s[0] for s in segs), min(s[1] for s in segs), max(s[2] for s in segs), max(s[3] for s in segs)),
                            "line": line, "text": " ".join(s[4] for s in line)}
    return best


def _page_img(src, cfg, page_no, variant, cache):
    k = (page_no, variant)
    if k not in cache:
        if "doc" not in cache:
            cache["doc"] = fitz.open(stream=src, filetype="pdf") if isinstance(src, bytes) else fitz.open(str(src))
        cache[k] = page_image(cache["doc"][page_no], cfg, variant=variant)
    return cache[k]


RRN_SEG_RE = re.compile(r"[0-9OoIl]{6}\s*[-–—~_]\s*[0-9OoIl]")


def _mask_rrn_img(img, line, off):
    """그림 조각에서 주민번호 뒷자리(성별 숫자 다음)를 흰색으로 가린다 — 글자 위치는 조각 안 비율로 어림"""
    from PIL import ImageDraw
    dr = ImageDraw.Draw(img)
    ox, oy = off
    prev_open = False
    for s in sorted(line, key=lambda s: s[0]):
        x0, y0, x1, y1, t = s[0] - ox, s[1] - oy, s[2] - ox, s[3] - oy, s[4]
        m = RRN_SEG_RE.search(t)
        if m and len(t):
            xs = x0 + (x1 - x0) * m.end() / len(t)
            dr.rectangle([xs, y0 - 2, x1 + 2, y1 + 2], fill=(255, 255, 255))
            prev_open = False
        elif prev_open and re.fullmatch(r"[\s0-9OoIl*]{1,7}", t):
            dr.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(255, 255, 255))
        prev_open = bool(re.search(r"[0-9OoIl]{6}\s*[-–—~_]\s*[0-9OoIl]?$", t))
    return img


def ocr_crop_uri(img, hit, mark=True):
    """원문 줄 조각 → data URI (PNG). 읽은 자리는 파란 테두리, 주민번호 뒷자리는 가림"""
    import base64
    import io
    from PIL import Image, ImageDraw
    line = hit["line"]
    lx0, ly0 = min(s[0] for s in line), min(s[1] for s in line)
    lx1, ly1 = max(s[2] for s in line), max(s[3] for s in line)
    h = max(ly1 - ly0, 10)
    W, H = img.size
    box = (max(0, int(lx0 - h)), max(0, int(ly0 - h * 0.6)), min(W, int(lx1 + h)), min(H, int(ly1 + h * 0.6)))
    c = img.crop(box).convert("RGB")
    _mask_rrn_img(c, line, box[:2])
    if mark:
        x0, y0, x1, y1 = hit["box"]
        ImageDraw.Draw(c).rectangle([x0 - box[0] - 4, y0 - box[1] - 4, x1 - box[0] + 4, y1 - box[1] + 4], outline=(54, 90, 189), width=3)
    f = min(1.0, 110 / max(c.size[1], 1), 1400 / max(c.size[0], 1))
    if f < 1:
        c = c.resize((max(1, int(c.size[0] * f)), max(1, int(c.size[1] * f))), Image.LANCZOS)
    buf = io.BytesIO()
    c.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _crop(img, box, px, py, min_h=0):
    from PIL import Image
    x0, y0, x1, y1 = box
    h = max(y1 - y0, 10)
    W, H = img.size
    c = img.crop((max(0, int(x0 - h * px)), max(0, int(y0 - h * py)), min(W, int(x1 + h * px)), min(H, int(y1 + h * py))))
    f = min(3.0, min_h / h) if min_h else 1
    if f > 1.05:
        c = c.resize((int(c.size[0] * f), int(c.size[1] * f)), Image.LANCZOS)
    return c


def ocr_reread(img, hit, cfg):
    """읽은 자리만 잘라 RapidOCR · Windows OCR 로 다시 읽기 → [{eng, text, score}]
    RapidOCR: 꼭 맞게 자른 조각(작으면 키움) → 글자 찾기가 못 찾으면 읽기 모델만으로.
    Windows OCR: 여백을 두고 2배로 키운 조각 (Windows OCR 은 여백·크기가 있어야 잘 읽음)"""
    import numpy as np
    out, failed = [], _OCR.setdefault("failed", {})
    if "rapid" not in failed:
        try:
            c = _crop(img, hit["box"], 0.3, 0.15, min_h=40).convert("RGB")
            segs = _rapid_segs(c)
            if not segs:
                r = _rapid()(np.array(c), use_det=False, use_cls=False, use_rec=True, return_word_box=False)
                segs = [(0, 0, c.size[0], c.size[1], t, round(float(sc), 4)) for t, sc in zip(r.txts or (), r.scores or ()) if t]
            scs = [x[5] for x in segs if x[5] is not None]
            out.append({"eng": "rapid", "text": " ".join(str(_ocr_text(segs)).split()), "score": min(scs) if scs else None})
        except Exception as e:
            if isinstance(e, ImportError):
                failed["rapid"] = f"{type(e).__name__}: {e}"
    if "windows" not in failed:
        try:
            t = OCR_ENGINES["windows"](_crop(img, hit["box"], 0.8, 0.45, min_h=80), cfg)
            out.append({"eng": "windows", "text": " ".join(str(t).split()), "score": None})
        except Exception as e:
            if isinstance(e, ImportError) or "미설치" in str(e):
                failed["windows"] = f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
    return out


# OCR 이 서로 헷갈리는 글자 쌍 (바코드처럼 숫자·영문이 섞인 값)
OCR_CONFUSE = {frozenset(p) for p in ("B8", "O0", "D0", "Q0", "U0", "I1", "L1", "J1", "S5", "Z2", "G6", "A4", "T7")}


def _confusable(kind, text, want):
    """다시 읽은 글자가 want 와 헷갈리는 글자(B↔8, O↔0 …) 한두 자만 다른지"""
    if kind != "barcode" or not want:
        return False
    k = bc_key(text)
    for i in range(len(k) - len(want) + 1):
        diff = [(a, b) for a, b in zip(k[i:i + len(want)], want) if a != b]
        if 0 < len(diff) <= 2 and all(frozenset(d) in OCR_CONFUSE for d in diff):
            return True
    return False


def ocr_majority(orig_ok, hit, reads, agree, kind, want, min_s, cfg):
    """세 번 읽은 값(처음 읽기 · RapidOCR 다시 · Windows OCR) 중 두 번 이상이 같으면 그 값으로 봄 → 설명 글 또는 None
    - 같다고 본 읽기는 모두 신뢰도가 기준 이상이어야 함
    - 같은 프로그램(RapidOCR)만 두 번 같고 Windows OCR 이 다르면, 그 차이가 헷갈리는 글자(B↔8 등)이거나 못 읽은 경우만
    - 읽은 횟수가 셋이 안 되면(Windows OCR 없음) 쓰지 않음 — 예전처럼 모두 같아야"""
    if not cfg.get("ocr_majority", True):
        return None
    votes = [{"eng": hit["eng"], "score": hit["score"], "ok": bool(orig_ok), "text": None}] + \
            [{"eng": r["eng"], "score": r["score"], "ok": any(r is a for a in agree), "text": r["text"]} for r in reads]
    if len(votes) < 3:
        return None
    yes = [v for v in votes if v["ok"]]
    no = [v for v in votes if not v["ok"]]
    if len(yes) < 2 or len(yes) <= len(no):
        return None
    if any(v["score"] is not None and v["score"] < min_s for v in yes):
        return None
    if len({v["eng"] for v in yes}) < 2 and not all(not (v["text"] or "").strip() or _confusable(kind, v["text"], want) for v in no):
        return None
    odd = ", ".join(f"{OCR_NAMES.get(v['eng'], v['eng'])}{' 다시' if v['text'] is not None and v['eng'] == 'rapid' else ''}" for v in no)
    return f"{len(votes)}번 읽어 {len(yes)}번 같음 ({odd}만 다르게 읽음) → 다수결로 일치"


def _reads_note(reads):
    return " · ".join(f"{OCR_NAMES.get(r['eng'], r['eng'])}{' 다시' if r['eng'] == 'rapid' else ''} '{r['text'] or '(못 읽음)'}'"
                      + (f"({r['score']:.2f})" if r.get("score") is not None else "") for r in reads)


def _add_note(row, s):
    row["비고"] = " · ".join(x for x in (row.get("비고") or "", s) if x)


def ocr_review(rows, parsed, cfg):
    """run_checks 결과 중 OCR 로 읽은 핵심 값을 다시 본다 (rows 를 고쳐 씀)"""
    min_s = float(cfg.get("ocr_min_score", 0.9) or 0)
    caches = {}
    rrn_noted = False
    for row in rows:
        tgt = _review_target(row)
        if not tgt:
            continue
        dname, kind, sv, dv = tgt
        p = parsed.get(dname) or {}
        res0 = row["결과"]
        n = _rrn_len(dv) if kind == "rrn" else None
        # 주민번호 검증번호 (글자층 문서도)
        chk_doc = chk_scr = None
        if kind == "rrn":
            chk_doc, chk_scr = rrn_check_ok(dv), rrn_check_ok(sv)
            if res0 == NG and chk_doc is False and chk_scr is True:
                _add_note(row, "문서 쪽 번호는 검증번호가 맞지 않음 → OCR 오인식 가능성 큼")
            elif res0 == NG and chk_scr is False and chk_doc is True:
                _add_note(row, "전산 번호의 검증번호가 맞지 않음 → 전산 오기 가능성 큼")
            elif res0 == OK and chk_scr is False and not rrn_noted:
                row["결과"] = CHK
                _add_note(row, "전산 주민번호의 검증번호가 맞지 않음 → 뒷자리 오기 가능성 (2020-10 이전 번호 기준)")
                rrn_noted = True
        if not p.get("_ocr") or not p.get("_trace"):
            if kind == "rrn" and row["결과"] == NG and chk_doc is False and chk_scr is True:
                row["결과"] = CHK
            continue
        hit = find_ocr_line(p["_trace"], kind, dv if dv not in (None, "") else sv, n=n)
        if hit is None and res0 == OK and sv not in (None, ""):
            hit = find_ocr_line(p["_trace"], kind, sv, n=n)
        info = {"eng": OCR_NAMES.get(hit["eng"], hit["eng"]) if hit else None, "score": hit["score"] if hit else None,
                "page": hit["page"] + 1 if hit else None, "variant": hit["variant"] if hit else None}
        row["ocr"] = info
        note = row.get("비고") or ""
        interest = row["항목"].startswith("지연이자")
        if interest and res0 != OK:
            continue  # 이자 행은 원금만 다시 읽는다 — 이율·기산일 때문에 나온 불일치·확인필요는 그대로 둔다
        folded = res0 == OK and ("보정" in note)
        low = bool(hit) and hit["score"] is not None and hit["score"] < min_s
        ocr_chk = res0 == CHK and "OCR" in note
        always = kind == "barcode"  # 위변조바코드는 자주 틀려서 OCR 로 읽었으면 늘 한 번 더 읽어 대조
        if not (res0 == NG or folded or low or ocr_chk or always):
            continue
        if not hit:
            if folded:
                row["결과"] = CHK
                _add_note(row, "OCR 혼동 글자를 접어야만 맞음 → 원문 확인")
            continue
        key = id(p)
        if key not in caches:
            caches[key] = {}
        try:
            img = _page_img(p["_src"], cfg, hit["page"], hit["variant"], caches[key])
            info["crop"] = ocr_crop_uri(img, hit)
            reads = ocr_reread(img, hit, cfg) if cfg.get("ocr_crosscheck", True) else []
        except Exception as e:
            img, reads = None, []
            info["error"] = f"{type(e).__name__}: {str(e)[:80]}"
        info["reads"] = reads
        win_off = cfg.get("ocr_crosscheck", True) and "windows" in _OCR.get("failed", {})
        info["win"] = not win_off
        win_note = " · Windows OCR 대조 못 함 (이 PC에 한국어 Windows OCR 없음)" if win_off else ""
        want = _val_key(kind, sv, n=n)
        agree = [r for r in reads if _has_value(kind, r["text"], want)]
        all_agree = bool(reads) and len(agree) == len(reads)
        indep = [r for r in agree if r["eng"] != hit["eng"]]
        same_hi = [r for r in agree if r["eng"] == hit["eng"] and (r["score"] is None or r["score"] >= min_s)]
        strong = all_agree and bool(indep)
        weak = all_agree and bool(same_hi) and not any(r["eng"] != hit["eng"] for r in reads)
        sc = f"신뢰도 {hit['score']:.2f}" if hit["score"] is not None else ""
        how = _reads_note(reads) + win_note
        maj = ocr_majority(res0 == OK and not folded and not low, hit, reads, agree, kind, want, min_s, cfg)
        if always and res0 == OK and not (folded or low):
            if strong or weak:
                _add_note(row, f"바코드는 한 번 더 읽어 같음 확인 ({how})")
                info["verdict"] = "다시 읽어 확인"
            elif maj:
                _add_note(row, f"바코드 {maj} ({how})")
                info["verdict"] = "다수결 확인"
                row["majority"] = True
            else:
                row["결과"] = CHK
                _add_note(row, f"바코드를 다시 읽으니 다르게 나옴 → 원문 확인 ({how or '다시 읽어 대조 못 함'})")
                info["verdict"] = "읽을 때마다 다름"
            continue
        if strong or (weak and res0 != NG):
            row["결과"] = OK
            why = ("처음 읽은 값이 전산과 달랐으나" if res0 == NG else
                   "혼동 글자를 접어야 맞았으나" if folded else f"OCR {sc} 낮았으나" if low else "OCR 값이 애매했으나")
            row["비고"] = f"{why} 그 줄을 다시 읽어 전산 값과 같음 확인 ({how})"
            info["verdict"] = "다시 읽어 확인"
        elif maj:
            row["결과"] = OK
            row["비고"] = f"{maj} ({how})"
            info["verdict"] = "다수결 확인"
            row["majority"] = True
        elif res0 == NG and agree:
            row["결과"] = CHK
            _add_note(row, f"다시 읽으니 전산 값과 같게 나옴 → 원문 확인 ({how})")
            info["verdict"] = "읽을 때마다 다름"
        elif res0 == NG:
            if kind == "rrn" and chk_doc is False and chk_scr is True:
                row["결과"] = CHK
            if reads:
                _add_note(row, f"다시 읽은 값: {how}")
            info["verdict"] = "다시 읽어도 다름"
        else:
            row["결과"] = CHK
            if folded:  # 원래 메모의 「(원문 한 번 확인)」을 이 판정으로 바꿔 씀
                row["비고"] = re.sub(r"\s*\(원문 한 번 확인\)", "", note)
                why = "보정 없이 다시 읽어도 전산 값이 안 나옴"
            else:
                why = f"OCR {sc} 낮음" if low else "OCR 값 애매"
            _add_note(row, f"{why} → 원문 확인" + (f" (다시 읽은 값: {how})" if reads else " (다시 읽어 대조 못 함)"))
            info["verdict"] = "확인 필요"
    for c in caches.values():
        d = c.pop("doc", None)
        if d is not None:
            try:
                d.close()
            except Exception:
                pass
    return rows


# ─────────────────────────────────────────────────────────────
# 5. 출력
# ─────────────────────────────────────────────────────────────
def mask_rrn(s):
    return RRN_RE.sub(lambda m: f"{m.group(1)}-{m.group(2)[0]}******", s) if isinstance(s, str) else s


def fmt(v):
    if v is None:
        return "-"
    return f"{v:,}" if isinstance(v, int) else str(v)


def print_rows(rows):
    mark = {OK: "O", NG: "X", CHK: "?"}
    print("\n" + "=" * 100)
    for r in rows:
        print(f" [{mark[r['결과']]}] {r['결과']:<5} {r['항목']:<7}({r['비교문서']})")
        print(f"        전산: {mask_rrn(fmt(r['전산값']))}")
        print(f"        문서: {mask_rrn(fmt(r['문서값']))}" + (f"   ※ {r['비고']}" if r["비고"] else ""))
    print("=" * 100)
    cnt = {k: sum(1 for r in rows if r["결과"] == k) for k in (OK, NG, CHK)}
    print(f" 요약: 일치 {cnt[OK]} / 불일치 {cnt[NG]} / 확인필요 {cnt[CHK]}\n")


# ─────────────────────────────────────────────────────────────
# 5-1. 결과 엑셀 (요약 / 조치필요 / 상세 / 실행정보)
# ─────────────────────────────────────────────────────────────
REPORT_GROUPS = [
    ("대상자", ["성명(초본)", "성명(정본)", "주민등록번호(초본)", "주민등록번호(정본)"]),
    ("사건·문서", ["법조치키", "위변조바코드", "관할법원", "집행권원 서류명"]),
    ("제3채무자", ["제3채무자 중복", "법조치세부", "공소청", "공소청 관할", "공소청 주소", "관할세무서", "등기부", "안분금액 합계", "제3채무자 기재", "제3채무자 검토"]),
    ("금액", ["독촉비용", "청구내용 청구금", "청구내용 독촉비용", "총청구금액", "청구내용 합계", "청구내용 일부금", "일부금 판정"]),
    ("이자", ["지연이자 합계", "지연이자 기간연속", "이자 종료일", "정본 이자조항", "지연이자", "청구내용"]),
]
SHORT_HEAD = {"성명(초본)": "성명\n초본", "성명(정본)": "성명\n정본", "주민등록번호(초본)": "주민번호\n초본",
              "주민등록번호(정본)": "주민번호\n정본", "초본주소": "초본\n주소", "법조치키": "법조치키\n화면",
              "위변조바코드": "위변조\n바코드", "제3채무자 중복": "제3채무자\n중복", "관할법원": "관할\n법원", "청구금액": "청구\n금액", "독촉비용": "독촉\n비용",
              "청구내용 청구금": "청구내용\n청구금", "청구내용 독촉비용": "청구내용\n독촉비용", "총청구금액": "총청구\n금액",
              "청구내용 합계": "청구내용\n합계", "청구내용 일부금": "청구내용\n일부금", "일부금 판정": "일부금\n판정",
              "안분금액 합계": "안분금액\n합계", "지연이자 합계": "지연이자\n합계", "지연이자 기간연속": "이자\n기간연속",
              "이자 종료일": "이자종료일\n=승인요청일", "정본 이자조항": "정본\n이자조항", "지연이자": "지연이자\n해석", "청구내용": "청구\n내용"}
MARK = {OK: "○", NG: "✕", CHK: "△"}
XL = dict(navy="1F2A44", line="D9DEE7", sub="64748B", band="EEF2F8",
          ok=("E6F4EA", "1E7B34"), ng=("FDE7E7", "C62828"), chk=("FFF4DC", "B26A00"), err=("ECEFF1", "546E7A"))
XL_STATUS = {OK: XL["ok"], "정상": XL["ok"], NG: XL["ng"], CHK: XL["chk"], "오류": XL["err"]}


def item_label(r):
    return f"{r['항목']}({r['비교문서']})" if r["항목"] in ("성명", "주민등록번호") else r["항목"]


SHORT_ERR = {"독촉비용": "독촉비용 오류", "제3채무자 중복": "제3채무자 중복",
             "관할법원": "관할법원 오류", "위변조바코드": "바코드 오류", "총청구금액": "총청구금액 오류", "법조치키": "법조치키 불일치",
             "이자 종료일": "이자 종료일 오류", "지연이자 합계": "이자합계 오류", "지연이자 기간연속": "이자기간 오류",
             "정본 이자조항": "이자 미청구", "법조치세부": "법조치세부 오류", "공소청": "공소청 오류", "공소청 관할": "공소청 관할오류", "공소청 주소": "공소청 주소오류",
             "관할세무서": "관할세무서 오류", "등기부": "등기부 오류", "집행권원 서류명": "집행권원 서류명 누락", "초본 파일": "초본 파일 오류", "정본 파일": "정본 파일 오류",
             "청구내용 청구금": "청구내용 청구금 오류", "청구내용 독촉비용": "청구내용 독촉비용 오류", "청구내용 합계": "청구내용 합계 오류",
             "제3채무자 기재": "제3채무자 기재 오류"}

# 오류 요약의 고정 분류번호. 건마다 발견 순서가 달라도 같은 오류는 항상 같은 번호·문구를 사용한다.
FIXED_ERROR_RESULT = {
    "위변조바코드": "1. 위변조바코드 오기",
    "등기부": "3. 등기부 재발급 필요",
    "관할법원": "4. 관할법원 오류",
    "집행권원 서류명": "5. 집행권원 서류명 미기입",
    "제3채무자 중복": "6. 제3채무자 중복청구",
    "법조치세부": "7. 법조치세부 오선택",
    "안분금액 합계": "8. 안분금액 합계 오류",
    "일부금 판정": "9. 일부금청구 확인",
    "청구내용 일부금": "9. 일부금청구 확인",
    "제3채무자 기재": "10. 제3채무자 기재 오류",
}
PARTIAL_CLAIM_RESULT = "9. 일부금청구 확인"


def result_status(res):
    """처리 오류 > 불일치 > 확인필요(일부금 포함) > 정상."""
    if res.get("error") or res.get("status") == "오류":
        return "오류"
    status = overall(res.get("rows", []))
    if status == "정상" and (res.get("partial") or {}).get("flag"):
        return CHK
    return status


def issue_summary(res, separator="  |  "):
    """화면·엑셀 공통 조치 목록. 판정 종류와 처리 실패 사유를 보존한다."""
    groups = {NG: [], CHK: []}
    for r in res.get("rows", []):
        if r["결과"] in groups:
            groups[r["결과"]].append(short_err(item_label(r)))
    p = res.get("partial") or {}
    if p.get("flag"):
        groups[CHK].append(PARTIAL_CLAIM_RESULT + f" (차이 {p['diff']:+,}원)")
    parts = []
    if res.get("error") or res.get("status") == "오류":
        message = mask_rrn(str(res.get("error") or "실행 로그 확인"))
        parts.append("[처리 오류] " + re.sub(r"\s+", " ", message))
    for status in (NG, CHK):
        if groups[status]:
            parts.append(f"[{status}] " + numbered(groups[status]))
    return separator.join(parts)


def issue_details(res):
    """요약 시트용 '확인필요/불일치 항목': 번호·항목 — 사유 · 전산값 / 문서값 (오류상세 시트의 사유와 같은 내용)"""
    def clean(v):
        return mask_rrn(fmt(v)).replace("\n", " / ").strip() if v not in (None, "") else ""

    def order(label):
        m = re.match(r"^(\d)\. ", label)
        return (0, int(m.group(1))) if m else (1, 0)

    lines = []
    if res.get("error"):
        lines.append("[처리 오류] " + re.sub(r"\s+", " ", mask_rrn(str(res["error"]))))
    p = res.get("partial") or {}
    for status in (NG, CHK):
        items = []
        for r in res.get("rows", []):
            if r["결과"] != status:
                continue
            label = short_err(item_label(r))
            sv, dv = clean(r.get("전산값")), clean(r.get("문서값"))
            vals = " / ".join(x for x in (f"전산 {sv}" if sv else "",
                                          f"{r.get('비교문서') or '문서'} {dv}" if dv else "") if x)
            detail = " · ".join(x for x in (clean(r.get("비고")), vals) if x)
            items.append((label, detail))
        if status == CHK and p.get("flag"):
            items.append((PARTIAL_CLAIM_RESULT, f"신청합계 {p['신청합계']:,} / 총청구금액 {p['총청구금액']:,} (차이 {p['diff']:+,}원)"))
        if not items:
            continue
        items.sort(key=lambda x: order(x[0]))
        lines.append(f"[{status}]")
        lines += [f"{label} — {detail}" if detail else label for label, detail in items]
    return "\n".join(lines)


def short_err(label):
    if label in FIXED_ERROR_RESULT:
        return FIXED_ERROR_RESULT[label]
    if label in ("이자 종료일", "지연이자 합계", "지연이자 기간연속", "정본 이자조항") or \
            re.match(r"지연이자\(\d+\) (계산|정본대조)", label):
        return "2. 이자계산식 오기"
    if label in SHORT_ERR:
        return SHORT_ERR[label]
    m = re.match(r"(성명|주민등록번호)\((.+)\)", label)
    if m:
        return f"{m.group(1).replace('주민등록번호', '주민번호')} 오류({m.group(2)})"
    if re.match(r"지연이자\(\d+\) 계산", label):
        return "이자계산 오류"
    if re.match(r"지연이자\(\d+\) 정본대조", label):
        return "이자 정본 불일치"
    return label + " 오류"


def numbered(labels):
    uniq = list(dict.fromkeys(labels))
    # 고정 분류는 번호순으로, 그 밖의 기존 오류는 뒤에 표시한다.
    fixed = sorted((x for x in uniq if re.match(r"^[1-9]\. ", x)), key=lambda x: int(x.split(".", 1)[0]))
    other = [x for x in uniq if x not in fixed]
    return " / ".join(fixed + other)


def item_group(label):
    for g, names in REPORT_GROUPS:
        if label in names:
            return g
    return "이자" if "이자" in label else "기타"


def short_head(label):
    if label in SHORT_HEAD:
        return SHORT_HEAD[label]
    m = re.match(r"지연이자\((\d+)\) (.+)", label)
    return f"이자({m.group(1)})\n{m.group(2)}" if m else label.replace(" ", "\n", 1)


def _text_width(s):
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)


def _row_height(texts_widths, base=15):
    lines = 1
    for text, width in texts_widths:
        n = sum(max(1, -(-_text_width(part) // max(int(width * 1.1), 1))) for part in str(text or "").split("\n"))
        lines = max(lines, n)
    return min(base * lines + 6, 400)


def write_report(results, path, meta=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as COL

    FONT = "맑은 고딕"
    thin = Side(style="thin", color=XL["line"])
    BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill = lambda c: PatternFill("solid", fgColor=c)
    font = lambda size=10, bold=False, color="1E293B": Font(name=FONT, size=size, bold=bold, color=color)
    CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
    LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
    TOPLEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)
    meta = meta or {}

    def header_row(ws, row, heads, widths=None):
        for ci, h in enumerate(heads, 1):
            c = ws.cell(row, ci, h)
            c.font, c.fill, c.alignment, c.border = font(10, True, "FFFFFF"), fill(XL["navy"]), CENTER, BOX
            if widths:
                ws.column_dimensions[COL(ci)].width = widths[ci - 1]

    def status_cell(c, status, text=None):
        bg, fg = XL_STATUS.get(status, XL["err"])
        c.value = text if text is not None else status
        c.fill, c.font, c.alignment, c.border = fill(bg), font(10, True, fg), CENTER, BOX

    def page_setup(ws):
        ws.sheet_view.showGridLines = False
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    for res in results:
        res["status"] = result_status(res)
        for r in res["rows"]:
            r["_col"] = item_label(r)
    seen = []
    for res in results:
        for r in res["rows"]:
            if r["_col"] not in seen and not r["항목"].endswith("파일"):
                seen.append(r["_col"])
    order = [n for _, names in REPORT_GROUPS for n in names]
    item_cols = sorted(seen, key=lambda x: ([g for g, _ in REPORT_GROUPS] + ["기타"]).index(item_group(x)) * 1000
                       + (order.index(x) if x in order else 500 + seen.index(x)))
    cnt = {s: sum(1 for r in results if r["status"] == s) for s in ("정상", NG, CHK, "오류")}

    wb = Workbook()
    # ── 요약 ──
    ws = wb.active
    ws.title = "요약"
    page_setup(ws)
    ws["A1"] = "압류추심 검수 결과"
    ws["A1"].font = font(16, True, XL["navy"])
    info = [f"실행 {meta.get('실행시각', dt.datetime.now().strftime('%Y-%m-%d %H:%M'))}"]
    if meta.get("목록"):
        info.append(f"목록 {Path(str(meta['목록'])).name}")
    info.append(f"검수도구 v{VERSION}")
    ws["A2"] = "   ·   ".join(info)
    ws["A2"].font = font(9, False, XL["sub"])
    kpi = [("전체", len(results), ("E8EEF8", XL["navy"])), ("정상", cnt["정상"], XL["ok"]), ("불일치", cnt[NG], XL["ng"]),
           ("확인필요", cnt[CHK], XL["chk"]), ("오류", cnt["오류"], XL["err"])]

    base = ["No", "법조치키", "채무자키", "결과", "확인필요/불일치 항목 (사유 · 전산값 / 문서값)"]
    tail = ["조치", "메모", "URL"]
    heads = base + tail
    widths = [5, 13, 14, 12, 100, 10, 30, 9]
    HR = 4  # 머리글 행
    header_row(ws, HR, heads, widths)
    ws.row_dimensions[HR].height = 30
    for r in (1, 2, 3):  # 제목·실행 정보·건수 줄은 표 너비만큼 합쳐 한 줄로 (좁은 No 칸에서 꺾이지 않게)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(heads))
    ws["A1"].alignment = ws["A2"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
    ws.row_dimensions[1].height = 28
    c = ws.cell(3, 1, "    ·    ".join(f"{name} {n}건" for name, n, _ in kpi))
    c.font, c.fill, c.alignment = font(10, True, XL["navy"]), fill(XL["band"]), LEFT
    ws.row_dimensions[3].height = 26

    for no, res in enumerate(results, 1):
        row = HR + no
        detail = issue_details(res)
        vals = [no, res["key"], res.get("debtor_key") or "", None, detail]
        for ci, v in enumerate(vals, 1):
            c = ws.cell(row, ci, v)
            c.font, c.border = font(10), BOX
            c.alignment = CENTER if ci <= 4 else TOPLEFT
        ws.cell(row, 5).font = font(10, False, "1E293B")
        status_cell(ws.cell(row, 4), res["status"])
        nc = len(base) + 1
        act = "" if res["status"] == "정상" else ("조치 완료" if res.get("done") else "미조치")
        for off, v in enumerate((act, res.get("memo") or "")):
            c = ws.cell(row, nc + off, v)
            c.font = font(10, act == "조치 완료" and off == 0, XL["ok"][1] if (off == 0 and act == "조치 완료") else "334155")
            c.border, c.alignment = BOX, CENTER if off == 0 else TOPLEFT
        nc += 2
        c = ws.cell(row, nc, "열기" if res.get("url") else "")
        if res.get("url"):
            c.hyperlink = res["url"]
            c.font = Font(name=FONT, size=9, color="2563EB", underline="single")
        c.alignment, c.border = CENTER, BOX
        ws.row_dimensions[row].height = max(24, _row_height([(detail, 100), (res.get("memo") or "", 30)]))
    ws.freeze_panes = ws.cell(HR + 1, 4)
    ws.auto_filter.ref = f"A{HR}:{COL(len(heads))}{HR + max(len(results), 1)}"

    # ── 조치필요 (불일치·확인필요·오류만) ──
    wa = wb.create_sheet("오류상세")
    page_setup(wa)
    ah = ["법조치키", "채무자키", "결과", "구분", "항목", "항목 판정", "전산값", "문서값", "사유"]
    header_row(wa, 1, ah, [11, 13, 10, 10, 20, 10, 32, 32, 42])
    wa.row_dimensions[1].height = 28
    todo = []
    for res in results:
        if res["status"] == "오류":
            todo.append((0, res, {"_col": "처리 오류", "결과": NG, "전산값": None, "문서값": None,
                                  "비고": res.get("error") or ""}, "오류"))
        p = res.get("partial") or {}
        if p.get("flag"):
            todo.append((1, res, {"_col": PARTIAL_CLAIM_RESULT, "결과": CHK, "전산값": f"신청합계 {p['신청합계']:,}",
                                  "문서값": f"총청구금액 {p['총청구금액']:,}",
                                  "비고": f"차이 {p['diff']:+,}원 — 일부금청구 여부 확인"}, "금액"))
        for r in res["rows"]:
            if r["결과"] in (NG, CHK):
                todo.append((0 if r["결과"] == NG else 1, res, r, item_group(r["_col"])))
    todo.sort(key=lambda t: t[0])
    for res_i, (_, res, r, grp) in enumerate(todo, 2):
        clean = lambda v: mask_rrn(fmt(v)).replace("\n", " / ") if v is not None else ""
        vals = [res["key"], res.get("debtor_key") or "", None, grp, r["_col"], None, clean(r["전산값"]), clean(r["문서값"]),
                r["비고"] or ""]
        for ci, v in enumerate(vals, 1):
            c = wa.cell(res_i, ci, v)
            c.font, c.border = font(10), BOX
            c.alignment = CENTER if ci in (1, 2, 4) else LEFT
        status_cell(wa.cell(res_i, 3), res["status"])
        status_cell(wa.cell(res_i, 6), r["결과"])
        wa.row_dimensions[res_i].height = max(22, _row_height([(vals[6], 32), (vals[7], 32), (vals[8], 42)]))
    if not todo:
        wa.cell(2, 1, "조치가 필요한 항목이 없습니다.").font = font(10, False, XL["sub"])
    wa.freeze_panes = "C2"
    wa.auto_filter.ref = f"A1:I{max(len(todo), 1) + 1}"

    # ── 실행정보 ──
    wm = wb.create_sheet("실행정보")
    page_setup(wm)
    header_row(wm, 1, ["항목", "내용"], [18, 90])
    for i, (k, v) in enumerate({"검수도구": f"v{VERSION}", **meta}.items(), 2):
        wm.cell(i, 1, k).font, wm.cell(i, 2, str(v)).font = font(10, True), font(10)
        for ci in (1, 2):
            wm.cell(i, ci).border, wm.cell(i, ci).alignment = BOX, LEFT
    wb.save(path)
    return path


def save_excel(rows, meta, path, partial=None):
    return write_report([{"key": meta.get("법조치키") or "현재 화면", "url": "", "rows": rows,
                          "status": overall(rows), "error": "", "partial": partial}], path, meta)


# ─────────────────────────────────────────────────────────────
# 6. 일괄 검수 (엑셀의 법조치키 / URL 목록)
# ─────────────────────────────────────────────────────────────
def _sheets_openpyxl(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    for ws in wb.worksheets:
        yield [[(c.value, c.hyperlink.target if c.hyperlink is not None else None) for c in row]
               for row in ws.iter_rows()]


def _sheets_excel_com(path):
    """PC에 설치된 엑셀로 직접 열어서 읽기 (문서보안(DRM) 파일, .xls, 전산 다운로드 파일 대응)
    — PowerShell 로 엑셀을 열어 값만 JSON 으로 받아온다 (파일을 풀거나 변환하지 않음)"""
    import base64
    import subprocess
    import tempfile
    if os.name != "nt":
        raise RuntimeError("엑셀 직접 열기는 Windows 에서만 가능")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "sheets.json"
        ps = r"""
$ErrorActionPreference = 'Stop'
$src = [Environment]::GetEnvironmentVariable('SC_XL_SRC'); $dst = [Environment]::GetEnvironmentVariable('SC_XL_DST')
$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false; $xl.DisplayAlerts = $false
$wb = $null
try {
  $wb = $xl.Workbooks.Open($src, 0, $true)
  $sheets = @()
  foreach ($ws in $wb.Worksheets) {
    $u = $ws.UsedRange; $r0 = $u.Row; $c0 = $u.Column
    $links = @{}
    foreach ($h in $ws.Hyperlinks) { try { $links["$($h.Range.Row - $r0),$($h.Range.Column - $c0)"] = $h.Address } catch {} }
    $rows = @()
    for ($r = 1; $r -le $u.Rows.Count; $r++) {
      $row = @()
      for ($c = 1; $c -le $u.Columns.Count; $c++) {
        $v = $u.Cells.Item($r, $c).Value2
        $row += ,@($v, $links["$($r - 1),$($c - 1)"])
      }
      $rows += ,$row
    }
    $sheets += ,$rows
  }
  [IO.File]::WriteAllText($dst, (ConvertTo-Json -InputObject $sheets -Depth 6 -Compress), [Text.Encoding]::UTF8)
} finally {
  if ($wb) { $wb.Close($false) }
  $xl.Quit()
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl)
}
"""
        enc = base64.b64encode(ps.encode("utf-16-le")).decode()
        env = dict(os.environ, SC_XL_SRC=os.path.abspath(path), SC_XL_DST=str(out))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           env=env, capture_output=True, timeout=180, creationflags=0x08000000)
        if not out.exists():
            raise RuntimeError("엑셀로 열기 실패: " + (r.stderr or b"").decode("cp949", "ignore").strip()[:200])
        data = json.loads(out.read_text(encoding="utf-8-sig"))
    if data and isinstance(data[0], list) and data[0] and isinstance(data[0][0], list) and data[0][0] and not isinstance(data[0][0][0], list):
        data = [data]  # 시트가 하나면 PowerShell 이 한 겹을 벗김
    return [[[(c[0] if isinstance(c, list) else c, c[1] if isinstance(c, list) and len(c) > 1 else None) for c in row]
             for row in sheet] for sheet in data]


def _read_text_guess(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def _sheets_html(path):
    """확장자만 엑셀이고 실제로는 HTML 표인 파일 (전산 '엑셀 다운로드'에 흔함)"""
    from html.parser import HTMLParser
    text = _read_text_guess(path)
    if "<table" not in text.lower():
        raise ValueError("HTML 표 아님")

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tables, self.row, self.cell, self.href = [], None, None, None

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                self.tables.append([])
            elif tag == "tr" and self.tables:
                self.row = []
                self.tables[-1].append(self.row)
            elif tag in ("td", "th") and self.row is not None:
                self.cell, self.href = [], None
            elif tag == "a" and self.cell is not None:
                self.href = dict(attrs).get("href")

        def handle_endtag(self, tag):
            if tag in ("td", "th") and self.cell is not None:
                self.row.append(("".join(self.cell).strip(), self.href))
                self.cell = None

        def handle_data(self, data):
            if self.cell is not None:
                self.cell.append(data)

    p = P()
    p.feed(text)
    return p.tables


def _sheets_csv(path):
    import csv
    text = _read_text_guess(path)
    dialect = csv.Sniffer().sniff(text[:2000], delimiters=",\t;")
    return [[[(v, None) for v in row] for row in csv.reader(text.splitlines(), dialect)]]


DEBTOR_KEY_HEADS = ("채무자키", "채무자KEY", "채무자번호", "채무자ID", "채무자코드", "고객키", "고객번호")
CASE_KEY_HEADS = ("법조치키", "법조치KEY", "법조치번호", "법조치ID")
APPR_HEADS = ("결재상태", "결재상태명", "승인상태")
LIST_EXTRA = {}  # 법조치키 → {"채무자키": …} (목록 엑셀에서 읽은 덧붙임 값)
LIST_INFO = {}   # 마지막으로 읽은 목록: {"kind": "url"|"raw", "rows": [(법조치키, 채무자키)], "skipped": n, "dups": n}


def case_url(cfg):
    """지금 고른 채권의 법조치 화면 주소 틀 → (이름, 틀)"""
    urls = cfg.get("case_urls") or DEFAULT_CONFIG["case_urls"]
    i = int(cfg.get("case_url_i") or 0)
    u = urls[min(max(i, 0), len(urls) - 1)]
    return u.get("name", ""), u.get("tpl", "")


def fill_case_url(tpl, key, dkey):
    return tpl.replace("{법조치키}", str(key)).replace("{채무자키}", str(dkey or ""))


# ── 한 리스트에 채권이 섞인 경우 (예전: 첫 건 채권으로 모두 엶) ──
NOT_OPEN = "화면이 뜨지 않음"   # wait_case_page 가 이 건 화면을 못 띄웠을 때 오류 글에 넣는 말
CASE_BOOK = {}   # 법조치키 → case_urls 번호: 목록 채권이 아닌 다른 채권에서 열린 건 (다시 검수·고치기도 그 채권으로)
_BOOK_HITS = {}  # case_urls 번호 → 다른 채권으로 열린 수 (많이 열린 채권부터 열어 봄)


def _ro(word):
    """「…」(으)로 — 받침 있으면 「으로」, 없거나 ㄹ 받침이면 「로」 (hub._ro 와 같음)"""
    c = str(word or "").strip()[-1:] or "가"
    if "가" <= c <= "힣":
        return "로" if (ord(c) - 0xAC00) % 28 in (0, 8) else "으로"
    return "으로" if c in "013678" else "로"


def cfg_for_case(cfg, key):
    """이 건에 쓸 설정 — 다른 채권에서 열린 건이면 그 채권(양식·주소 틀)으로"""
    j = CASE_BOOK.get(str(key))
    return cfg if j is None or j == int(cfg.get("case_url_i") or 0) else dict(cfg, case_url_i=j)


def other_books(cfg, key, url):
    """목록 채권 말고 열어 볼 채권들 → [(번호, 이름, 주소)] — 다른 채권으로 많이 열린 순"""
    urls = cfg.get("case_urls") or DEFAULT_CONFIG["case_urls"]
    cur = int(cfg.get("case_url_i") or 0)
    m = re.search(r"debtorId=([^&#]+)|[?&]ck=([^&#]+)", url or "")
    dk = (LIST_EXTRA.get(str(key)) or {}).get("채무자키") or (m and (m.group(1) or m.group(2))) or ""
    order = sorted((j for j in range(len(urls)) if j != cur), key=lambda j: -_BOOK_HITS.get(j, 0))
    out = []
    for j in order:
        tpl = urls[j].get("tpl") or ""
        if "{법조치키}" in tpl and ("{채무자키}" not in tpl or dk):
            out.append((j, urls[j].get("name", ""), fill_case_url(tpl, key, dk)))
    return out


def _sheets_xlsx_raw(path):
    """서식(셀 스타일)을 읽지 않고 값만 — 회사 리스트처럼 서식이 깨진 엑셀도 열린다 (하이퍼링크는 못 읽음)"""
    import posixpath
    import zipfile
    import xml.etree.ElementTree as ET

    def tag(e):
        return e.tag.rsplit("}", 1)[-1]

    def col_no(ref):
        n = 0
        for ch in re.match(r"[A-Z]*", ref).group(0):
            n = n * 26 + ord(ch) - 64
        return n - 1

    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        sheets = []
        try:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for sh in (e for e in wb.iter() if tag(e) == "sheet"):
                rid = next(v for k, v in sh.attrib.items() if k.endswith("}id"))
                tgt = next(e.get("Target") for e in rels.iter() if e.get("Id") == rid)
                sheets.append(tgt.lstrip("/") if tgt.startswith("/") else posixpath.normpath(posixpath.join("xl", tgt)))
        except Exception:
            pass
        sheets = [x for x in sheets if x in names] or sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
                shared.append("".join(t.text or "" for t in si.iter() if tag(t) == "t"))
        out = []
        for sheet in sheets:
            rows = []
            for row in ET.fromstring(z.read(sheet)).iter():
                if tag(row) != "row":
                    continue
                cells, auto = {}, 0
                for c in row:
                    if tag(c) != "c":
                        continue
                    i = col_no(c.get("r")) if c.get("r") else auto
                    auto = i + 1
                    t = c.get("t", "n")
                    v = next((x.text for x in c if tag(x) == "v"), None)
                    if t == "s" and v is not None:
                        val = shared[int(v)] if int(v) < len(shared) else ""
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter() if tag(x) == "t")
                    elif t == "n" and v is not None:
                        try:
                            f = float(v)
                            val = int(f) if f.is_integer() else f
                        except ValueError:
                            val = v
                    else:
                        val = v
                    cells[i] = val
                r_i = int(row.get("r")) - 1 if row.get("r") else len(rows)
                while len(rows) < r_i:
                    rows.append([])
                rows.append([(cells.get(i), None) for i in range(max(cells) + 1)] if cells else [])
            out.append(rows)
        return out


def _cell_text(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v or "").strip()


def _items_from_sheets(sheets, tpl="", appr=""):
    """검수 목록 → [(법조치키, URL)]
    · 「URL」 칸이 있으면 그 주소 (예전 방식: VBA 로 URL 을 붙인 목록)
    · 없으면 원래 신청 리스트 — 법조치키·채무자키로 tpl 에 끼워 주소를 만든다"""
    for rows in sheets:
        for hi, hr in enumerate(rows[:20]):
            heads = [norm_space(str(v)).upper() if v is not None else "" for v, _ in hr]
            compact = [h.replace(" ", "") for h in heads]
            ik = next((compact.index(h) for h in CASE_KEY_HEADS if h in compact), None)
            if ik is None:
                continue
            iu = heads.index("URL") if "URL" in heads else None
            idk = next((compact.index(h) for h in DEBTOR_KEY_HEADS if h in compact), None)
            ia = next((compact.index(h) for h in APPR_HEADS if h in compact), None) if appr else None
            if iu is None:
                if not tpl:
                    raise RuntimeError("목록에 URL 칸이 없습니다. 설정 › 전산 주소에서 법조치 화면 주소 틀을 넣어 주세요.")
                if "{채무자키}" in tpl and idk is None:
                    raise RuntimeError("원래 신청 리스트로 보이는데 「채무자키」 칸을 찾지 못했습니다. (머리글: 채무자키 · 채무자번호 · 고객번호 등)")
            LIST_EXTRA.clear()
            items, raw, seen, skipped, dups, na = [], [], set(), 0, 0, []
            for row in rows[hi + 1:]:
                if len(row) <= ik:
                    continue
                key = _cell_text(row[ik][0])
                if not key:
                    continue
                dkey = _cell_text(row[idk][0]) if idk is not None and idk < len(row) else ""
                if ia is not None:   # 지급명령과 같은 기준: 결재상태가 「승인요청」인 건만
                    av = _cell_text(row[ia][0]) if ia < len(row) else ""
                    if av.replace(" ", "") != appr.replace(" ", ""):
                        na.append((key, dkey, av or "빈칸"))
                        continue
                if iu is not None:
                    if len(row) <= iu:
                        continue
                    uv, ul = row[iu]
                    url = str(uv or "").strip()
                    if not url.lower().startswith("http") and ul:
                        url = ul
                else:
                    if "{채무자키}" in tpl and not dkey:
                        skipped += 1
                        continue
                    url = fill_case_url(tpl, key, dkey)
                if not url:
                    continue
                if key in seen:     # 같은 법조치키가 두 번 — 한 번만 검수
                    dups += 1
                    continue
                seen.add(key)
                items.append((key, url))
                raw.append((key, dkey))
                if dkey:
                    LIST_EXTRA[key] = {"채무자키": dkey}
            LIST_INFO.clear()
            LIST_INFO.update(kind="url" if iu is not None else "raw", rows=raw, skipped=skipped, dups=dups, na=na,
                             appr=appr if ia is not None else "")
            return items
    return None


def read_batch_list(path, tpl="", appr=""):
    """검수 목록 읽기: xlsx → 서식 무시 xlsx → 엑셀 프로그램(DRM/xls) → HTML 표 → CSV 순서로 시도
    tpl: URL 칸이 없는 원래 신청 리스트일 때 쓸 법조치 화면 주소 틀"""
    with open(path, "rb") as f:
        head = f.read(8)
    readers = []
    if head[:2] == b"PK":
        readers.append(("xlsx", _sheets_openpyxl))
        readers.append(("xlsx 값만", _sheets_xlsx_raw))
    if os.name == "nt":
        readers.append(("엑셀 프로그램", _sheets_excel_com))
    readers += [("HTML 표", _sheets_html), ("CSV", _sheets_csv)]
    errors, header_missing = [], False
    for name, fn in readers:
        try:
            items = _items_from_sheets(list(fn(path)), tpl, appr)
        except RuntimeError as e:
            if "목록에 URL 칸이" in str(e) or "채무자키」 칸을" in str(e):
                raise
            errors.append(f"{name}: {str(e).splitlines()[0][:80]}")
            continue
        except Exception as e:
            errors.append(f"{name}: {str(e).splitlines()[0][:80] if str(e) else type(e).__name__}")
            continue
        if items is not None:
            return items
        header_missing = True
    if header_missing:
        raise RuntimeError("엑셀에서 「법조치키」 머리글을 찾지 못했습니다. (첫 20행 안에 법조치키 칸과, URL 칸 또는 채무자키 칸이 있어야 합니다)")
    raise RuntimeError("목록 파일을 읽지 못했습니다. 엑셀에서 열어 '다른 이름으로 저장 → Excel 통합 문서(*.xlsx)'로 "
                       "저장 후 다시 선택해 보세요.\n  시도 결과: " + " / ".join(errors))


def wait_case_page(page, key, cfg):
    """URL 이동 후 해당 법조치 화면이 뜨고 값이 채워질 때까지 대기"""
    deadline = dt.datetime.now().timestamp() + cfg["batch_page_timeout"]
    best = (None, None, None, -1)
    # 화면에 「법조치 : 번호」 글자가 없는 화면이면 주소의 caseId 로 이 건인지 본다
    # (예전엔 글자가 없으면 값이 다 채워져도 batch_page_timeout(40초)을 꽉 채워 기다렸음)
    um = re.search(r"caseId=(\d+)", getattr(page, "url", "") or "")
    url_key = um.group(1) if um else None
    while dt.datetime.now().timestamp() < deadline:
        for fr in page.frames:
            try:
                txt = fr.evaluate("() => document.body ? document.body.innerText : ''")
                if cfg["page_keyword"] not in txt:
                    continue
                data = fr.evaluate(EXTRACT_JS, cfg["screen_fields"])
            except Exception:
                continue
            m = re.search(r"법조치\s*[:：]\s*(\d+)", txt)
            shown = m.group(1) if m else None
            n = sum(1 for v in data.values() if v)
            if n > best[3]:
                best = (data, fr, shown, n)
            if n >= 5 and (not key or shown == key or (shown is None and url_key == str(key))):
                return data, fr, shown or url_key
        page.wait_for_timeout(500)
    if best[0] is None:
        raise RuntimeError(f"'{cfg['page_keyword']}' {NOT_OPEN} (로그인 만료 또는 URL 확인)")
    if key and best[2] and best[2] != str(key):   # 다른 건 화면이 떠 있음 — 그 건을 이 건으로 검수하면 안 됨
        raise RuntimeError(f"{key} {NOT_OPEN} (화면은 법조치 {best[2]})")
    return best[0], best[1], best[2]


# ─────────────────────────────────────────────────────────────
# 8. 제3채무자·법조치세부·공소청·세무서·등기부 검토
#    기준자료(reference.json): 공소청 주소표 / 관할세무서표 — 비어 있으면 해당 항목은 '확인필요'
# ─────────────────────────────────────────────────────────────
REFERENCE_PATH = BASE_DIR / "reference.json"
DEFAULT_REFERENCE = {
    "_설명": "prosecution_addresses: 공소청명→송달주소 / tax_office_map: '시도 시군구'→관할세무서. 채워 넣으면 자동 검수됩니다.",
    "prosecution_addresses": {"예시) 새로생긴공소청": "주소 (내장 기준표에 없는 곳만 추가)"},
    "tax_office_map": {"예시) 부산 남구": "부산진세무서"},
    "company_renamed": {"예시) 옛회사이름": "지금 등기부 상호 (제3채무자명에 옛 이름을 쓰면 불일치)"},
}
# 법조치세부 구성요소 → 제3채무자 이름에 들어가는 낱말 (config.json 의 third_type_keywords 로 수정 가능)
THIRD_TYPE_KEYWORDS = {
    "예금": ["은행", "금고", "조합", "수협", "농협", "축협", "신협", "우체국", "우정사업", "뱅크", "저축", "산림조합"],
    "보험": ["보험", "생명", "화재", "해상", "손해", "공제"],
    "증권": ["증권", "투자", "자산운용"],
    "세무서": ["대한민국", "세무서"],
    "가맹점": ["카드", "캐피탈", "페이", "결제", "밴", "VAN", "PG"],
}

# ── 공소청 송달주소 / 소관 세무서별 공소청 (사용자 제공 기준표, 2026-10) ──
PROSECUTION_ADDR = {
    "서울광역공소청": "서울 서초구 반포대로 172 (서울광역공소청)",
    "수원광역공소청": "경기 수원시 영통구 법조로 91 (하동, 수원광역공소청)",
    "부산광역공소청": "부산 연제구 법원로 15 (거제동, 부산광역공소청)",
    "대전광역공소청": "대전 서구 둔산중로78번길 15 (둔산동, 대전광역공소청)",
    "대구광역공소청": "대구 수성구 동대구로 366 (범어동, 대구광역공소청)",
    "광주광역공소청": "전남광주통합특별시 동구 준법로 7-12 (지산동, 광주광역공소청)",
    "춘천지방공소청": "강원 춘천시 공지로 288 (효자동, 춘천지방공소청)",
    "청주지방공소청": "충북 청주시 서원구 산남로70번길 51 (산남동, 청주지방공소청)",
    "창원지방공소청": "경남 창원시 성산구 창이대로 669 (사파동, 창원지방공소청)",
    "전주지방공소청": "전북특별자치도 전주시 덕진구 가인로 11 (만성동, 전주지방공소청)",
    "의정부지방공소청": "경기 의정부시 녹양로34번길 23 (가능동, 의정부지방공소청)",
    "인천지방공소청": "인천광역시 미추홀구 소성로163번길 49 (인천지방공소청)",
    "울산지방공소청": "울산광역시 남구 법대로 45 (울산지방공소청)",
    "제주지방공소청": "제주특별자치도 제주시 남광북5길 3 (이도일동, 제주지방공소청)",
}
_TAX_BY_OFFICE = {
    "서울광역공소청": "중부 중랑 종로 잠실 은평 용산 영등포 역삼 양천 송파 성북 성동 서초 서대문 삼성 반포 마포 동작 동대문 도봉 노원 남대문 금천 구로 관악 강서 강동 강남",
    "수원광역공소청": "화성 평택 이천 용인 안양 안산 시흥 수원 성남 분당 동화성 동안양 동안산 동수원 기흥 광명 경기광주",
    "부산광역공소청": "해운대 중부산 수영 서부산 북부산 부산진 부산강서 동래 금정",
    "대전광역공소청": "홍성 천안 예산 아산 세종 서산 서대전 북대전 보령 대전 논산 공주",
    "대구광역공소청": "포항 영주 영덕 안동 수성 서대구 상주 북대구 동대구 남대구 김천 경주 경산 구미",
    "광주광역공소청": "해남 여수 순천 서광주 북광주 목포 나주 광주 광산",
    "춘천지방공소청": "홍천 원주 영월 속초 삼척 강릉 춘천",
    "청주지방공소청": "충주 청주 제천 영동 동청주",
    "창원지방공소청": "통영 창원 진주 마산 거창 김해",
    "전주지방공소청": "전주 익산 북전주 남원 군산 정읍",
    "의정부지방공소청": "포천 의정부 동고양 남양주 구리 고양 파주",
    "인천지방공소청": "연수 서인천 부평 부천 남부천 김포 계양 남동 인천",
    "울산지방공소청": "울산 양산 동울산",
    "제주지방공소청": "제주",
}
TAX_PROSECUTION = {f"{t}세무서": o for o, ts in _TAX_BY_OFFICE.items() for t in ts.split()}
# 이름이 바뀐 세무서 (국세청 각 세무서 연혁) — 전산에 옛 이름이 있으면 「옛 이름」으로 잡음
# 금융회사 옛 이름·브랜드 이름 (제3채무자명은 등기부 상호 그대로 써야 함)
#   renamed: 지금은 다른 이름 → 불일치 / brand: 광고 이름이라 상호와 다름 → 확인필요 / maybe: 바뀌었을 수 있음 → 확인필요
#   기준표(reference.json) 「company_renamed」 에 {"옛 이름": "새 이름"} 을 보태면 불일치로 같이 봄
COMPANY_NAMES = [
    # (옛·잘못 쓰는 이름들, 지금 상호, 바뀐 때, 종류)
    (("한국외환은행", "외환은행"), "주식회사 하나은행", "2015-09", "renamed"),
    (("KEB하나은행", "케이이비하나은행"), "주식회사 하나은행", "2020-02", "renamed"),
    (("서울은행",), "주식회사 하나은행", "2002-12", "renamed"),
    (("대구은행", "DGB대구은행", "디지비대구은행"), "주식회사 아이엠뱅크", "2024-06", "renamed"),
    (("조흥은행",), "주식회사 신한은행", "2006-04", "renamed"),
    (("한미은행",), "한국씨티은행", "2004-11", "renamed"),
    (("제일은행", "SC제일은행", "한국스탠다드차타드제일은행", "에스씨제일은행"), "한국스탠다드차타드은행", "2012-01", "brand"),
    (("씨티은행",), "한국씨티은행", "", "brand"),
    (("KB국민은행", "케이비국민은행"), "주식회사 국민은행", "", "brand"),
    (("NH농협은행", "엔에이치농협은행"), "농협은행 주식회사", "", "brand"),
    (("IBK기업은행", "기업은행", "아이비케이기업은행"), "중소기업은행", "", "brand"),
    (("iM뱅크", "IM뱅크"), "주식회사 아이엠뱅크", "", "brand"),
    (("Sh수협은행",), "수협은행", "", "brand"),
    (("신한금융투자",), "신한투자증권 주식회사", "2023-01", "renamed"),
    (("미래에셋대우", "대우증권", "케이디비대우증권", "KDB대우증권"), "미래에셋증권 주식회사", "2021-03", "renamed"),
    (("KTB투자증권", "케이티비투자증권"), "다올투자증권 주식회사", "2022-03", "renamed"),
    (("동양증권", "동양종합금융증권"), "유안타증권 주식회사", "2014-10", "renamed"),
    (("이베스트투자증권",), "LS증권 주식회사", "2024", "maybe"),
    (("하이투자증권",), "아이엠증권 주식회사", "2024", "maybe"),
    (("동부화재해상보험", "동부화재"), "DB손해보험 주식회사", "2017-11", "renamed"),
    (("동부생명보험", "동부생명"), "DB생명보험 주식회사", "2017-11", "renamed"),
    (("LIG손해보험", "엘아이지손해보험"), "KB손해보험 주식회사", "2015-06", "renamed"),
    (("신한생명보험", "신한생명"), "신한라이프생명보험 주식회사", "2021-07", "renamed"),
    (("오렌지라이프생명보험", "오렌지라이프", "ING생명보험", "아이엔지생명보험"), "신한라이프생명보험 주식회사", "2021-07", "renamed"),
    (("KB생명보험", "케이비생명보험", "푸르덴셜생명보험"), "KB라이프생명보험 주식회사", "2023-01", "renamed"),
    (("PCA생명보험", "피씨에이생명보험"), "미래에셋생명보험 주식회사", "2018-03", "renamed"),
    (("알리안츠생명보험",), "에이비엘생명보험 주식회사", "2017", "renamed"),
    (("현대라이프생명보험", "현대라이프"), "푸본현대생명보험 주식회사", "2018-09", "renamed"),
    (("하나HSBC생명보험",), "하나생명보험 주식회사", "2013", "renamed"),
    (("대한화재해상보험", "대한화재"), "롯데손해보험 주식회사", "2008", "renamed"),
    (("신동아화재해상보험", "신동아화재"), "한화손해보험 주식회사", "2009", "renamed"),
    (("그린손해보험",), "MG손해보험 주식회사", "2013", "renamed"),
    (("더케이손해보험",), "하나손해보험 주식회사", "2020-06", "renamed"),
    (("외환카드", "하나SK카드", "하나에스케이카드"), "하나카드 주식회사", "2014-12", "renamed"),
    (("LG카드", "엘지카드"), "신한카드 주식회사", "2007-10", "renamed"),
]


def company_name_issue(name, extra=None):
    """제3채무자명이 옛 이름·브랜드 이름이면 → (결과, 설명) / 아니면 None"""
    nn = norm_company(name)
    if not nn:
        return None
    for old, new in (extra or {}).items():
        if norm_company(old) == nn:
            return NG, f"옛 이름 「{name}」 — 지금 상호 「{new}」 (기준표)"
    for olds, new, since, kind in COMPANY_NAMES:
        if nn in {norm_company(o) for o in olds}:
            when = (f"{since[:4]}년 {int(since[5:])}월부터 " if len(since) >= 7 else f"{since}년부터 " if since else "")
            if kind == "renamed":
                return NG, f"옛 이름 「{name}」 — {when}「{new}」"
            if kind == "maybe":
                return CHK, f"「{name}」은 {when}「{new}」로 바뀌었을 수 있음 — 등기부 상호 확인"
            return CHK, f"「{name}」은 광고 이름 — 등기부 상호는 「{new}」"
    return None


def _rep_key(s):
    return re.sub(r"[\s,·./]", "", unicodedata.normalize("NFKC", s or ""))


class ThirdHistory:
    """여러 건에 걸친 제3채무자 기재 기록 → 같은 회사인데 이 건만 주소·대표자·이름 글자가 다르면 확인필요.
    파일: {정규화한 이름: {법조치키: [이름, 송달주소, 대표자]}} — 같은 건을 다시 보면 덮어씀(두 번 세지 않음)"""
    MIN = 5        # 이만큼 다른 건이 있어야 비교
    SHARE = 0.7    # 가장 많이 쓴 값이 이 비율 이상일 때만 「다수」로 봄

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _major(vals, keyf):
        cnt, raw = {}, {}
        for v in vals:
            k = keyf(v)
            if k:
                cnt[k] = cnt.get(k, 0) + 1
                raw.setdefault(k, v)
        if not cnt:
            return None, 0, 0, cnt
        top = max(cnt, key=cnt.get)
        return raw[top], cnt[top], sum(cnt.values()), cnt

    def check(self, thirds, key):
        """→ [(결과, 설명)] (문제만)"""
        out = []
        key = str(key or "")
        with self.lock:
            for t in thirds:
                nn = norm_company(t["name"])
                if not nn or "대한민국" in t["name"]:
                    continue
                others = {k: v for k, v in (self.data.get(nn) or {}).items() if k != key}
                if len(others) < self.MIN:
                    # 처음 보는 이름인데 자주 쓰는 이름과 한두 글자만 다르면 오타일 수 있음
                    best = None
                    for on, rows in self.data.items():
                        n_on = len({k for k in rows if k != key})
                        if on == nn or n_on < self.MIN or abs(len(on) - len(nn)) > 2:
                            continue
                        r = difflib.SequenceMatcher(None, on, nn).ratio()
                        if r >= 0.85 and (best is None or r > best[0]):
                            best = (r, next(iter(rows.values()))[0], n_on)
                    if best:
                        out.append((CHK, f"「{t['name']}」 — 다른 건 {best[2]}건은 「{best[1]}」 (글자 확인)"))
                    continue
                for label, idx, keyf, mine in (("송달주소", 1, norm_addr, t.get("address")), ("대표자", 2, _rep_key, t.get("rep"))):
                    if not keyf(mine or ""):
                        continue
                    top, c, n, cnt = self._major([v[idx] for v in others.values()], keyf)
                    if top is None or n < self.MIN or c < n * self.SHARE:
                        continue
                    if keyf(mine) != keyf(top) and cnt.get(keyf(mine), 0) <= max(1, n // 10):
                        out.append((CHK, f"{t['name']} {label} 「{mine}」 — 다른 건 {n}건 중 {c}건은 「{top}」"))
        return out

    def add(self, thirds, key):
        key = str(key or "")
        if not key:
            return
        with self.lock:
            for t in thirds:
                nn = norm_company(t["name"])
                if nn and "대한민국" not in t["name"]:
                    self.data.setdefault(nn, {})[key] = [t["name"], t.get("address") or "", t.get("rep") or ""]
            try:
                self._save()
            except Exception:
                pass


_HIST = {}


def third_history():
    p = BASE_DIR / "제3채무자기록.json"
    if str(p) not in _HIST:
        _HIST[str(p)] = ThirdHistory(p)
    return _HIST[str(p)]


def third_info_rows(thirds, key, cfg, ref=None, hist=None):
    """제3채무자 기재: 옛 이름·브랜드 이름 + 다른 건과 다른 주소·대표자·이름 글자 → 행 하나"""
    others = [t for t in (thirds or []) if t.get("name") and "대한민국" not in t["name"]]
    if not others:
        return None
    hist = hist if hist is not None else third_history()
    found = []
    for t in others:
        r = company_name_issue(t["name"], (ref or {}).get("company_renamed"))
        if r:
            found.append(r)
    found += hist.check(others, key)
    hist.add(others, key)
    names = ", ".join(t["name"] for t in others)
    if not found:
        return names, None, (OK, f"{len(others)}곳 — 옛 이름 없음, 다른 건 기록과 같음")
    res = NG if any(r == NG for r, _ in found) else CHK
    return names, None, (res, " / ".join(dict.fromkeys(n for _, n in found)))


TAX_RENAMED = {"북인천세무서": ("부평세무서", "2022-04"), "남인천세무서": ("남동세무서", "2022-04")}
# 관할법원(지방법원 이름 앞부분) → 공소청
COURT_PROSECUTION = {"서울중앙": "서울광역공소청", "서울동부": "서울광역공소청", "서울남부": "서울광역공소청", "서울북부": "서울광역공소청",
                     "서울서부": "서울광역공소청", "수원": "수원광역공소청", "부산": "부산광역공소청", "대전": "대전광역공소청",
                     "대구": "대구광역공소청", "광주": "광주광역공소청", "춘천": "춘천지방공소청", "청주": "청주지방공소청",
                     "창원": "창원지방공소청", "전주": "전주지방공소청", "의정부": "의정부지방공소청", "인천": "인천지방공소청",
                     "울산": "울산지방공소청", "제주": "제주지방공소청"}


def prosecution_for_court(court):
    """관할법원 → 공소청 (예: 광주지방법원 목포지원 → 광주광역공소청, 서울○○지방법원 → 서울광역공소청)
    시·군법원(「영암군법원」처럼 지방법원 이름 없이)은 그 시·군을 맡는 지방법원으로 → 그 공소청 (현업 확인)"""
    m = re.match(r"\s*([가-힣]+?)지(?:방법원|법)", court or "")
    if m:
        return COURT_PROSECUTION.get(m.group(1))
    m = re.match(r"\s*([가-힣]+?[시군])\s*법원", court or "")
    if not m:
        return None
    offs = {prosecution_for_court(c) for k, c in COURT_MAP.items() if len(k.split()) > 1 and k.split()[1] == m.group(1)}
    offs.discard(None)
    return offs.pop() if len(offs) == 1 else None   # 고성군(강원·경남)처럼 둘이면 모름


# ── 채권별 검수 양식 (제3채무자명 · 소관 칸 모양) ──
def form_for(cfg):
    """지금 채권의 검수 양식 → (채권 이름, {tax_name, tax_sogwan, pros_name})  비운 칸은 「기본」 → 프로그램 기본값"""
    urls = cfg.get("case_urls") or []
    i = cfg.get("case_url_i") or 0
    name = urls[i]["name"] if 0 <= i < len(urls) else ""
    forms = cfg.get("book_forms") or {}
    f = dict(DEFAULT_FORM)
    for src in (forms.get("기본") or {}, form_sets(cfg).get(form_set_for(cfg, name)) or {}, forms.get(name) or {}):
        f.update({k: v for k, v in src.items() if k in DEFAULT_FORM and v is not None and str(v).strip() != ""})
    if (forms.get(name) or {}).get("tax_sogwan") == "-":  # 「-」 = 소관 칸 보지 않음
        f["tax_sogwan"] = ""
    return name, f


def form_alts(tpl):
    return [t.strip() for t in re.split(r"\s+/\s+|\n", tpl or "") if t.strip()]


def form_regex(tpl):
    """'대한민국(소관:{세무서})' → 띄어쓰기·전각 괄호·콜론 차이는 봐주는 정규식 (이름은 x 묶음)"""
    out = []
    for part in re.split(r"(\{세무서\}|\{공소청\})", tpl):
        if part == "{세무서}":
            out.append(r"(?P<x>[가-힣A-Za-z]+?세무서)")
        elif part == "{공소청}":
            out.append(r"(?P<x>[가-힣A-Za-z]+?(?:공소청|검찰청))")
        else:
            for ch in part:
                if ch.isspace():
                    continue
                out.append({"(": r"\s*[(（]\s*", ")": r"\s*[)）]\s*", ":": r"\s*[:：]\s*"}.get(ch, re.escape(ch) + r"\s*"))
    return re.compile(r"\s*" + "".join(out) + r"\s*$")


def form_match(value, tpl):
    """값이 양식(여러 개면 그중 하나)에 맞으면 들어간 이름, 아니면 None"""
    for t in form_alts(tpl):
        m = form_regex(t).match(value or "")
        if m:
            return m.groupdict().get("x") or ""
    return None


def form_ok(value, tpl, inner):
    """값이 양식에 맞고, 양식의 {세무서}·{공소청} 자리에 inner 가 들어 있는지"""
    for t in form_alts(tpl):
        m = form_regex(t).match(value or "")
        if m and (m.groupdict().get("x") is None or norm_space(m.group("x")) == norm_space(inner or "")):
            return True
    return False


def form_example(tpl, name):
    t = form_alts(tpl)
    return t[0].replace("{세무서}", name).replace("{공소청}", name) if t else ""


# ── 주소 → 관할 세무서 (국세청 「세무서 관할구역」 전국 표, app/core/tax_offices.json) ──
TAX_TABLE_PATH = Path(__file__).with_name("tax_offices.json")


def load_tax_table(path=TAX_TABLE_PATH):
    """{'시도 시군구[ 구]': 세무서 또는 {동이름: 세무서, '*': 나머지 세무서}}"""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))["offices"]
    table = {}
    for office, areas in spec.items():
        for area in areas:
            key, _, dongs = area.partition(":")
            key = key.strip()
            if not _:
                table[key] = office
                continue
            d = table.setdefault(key, {})
            for dn in dongs.split():
                d[dn] = office
    return table


try:
    TAX_TABLE = load_tax_table()
except Exception:  # 표 파일이 없거나 깨져도 검수는 돈다 (그 항목만 확인필요)
    TAX_TABLE = {}

# 도로명 → 동 (동마다 세무서가 갈리는 시군구만, 행정안전부 도로명주소 DB로 만듦 — dev/build_road_dong.py)
ROAD_DONG_PATH = Path(__file__).with_name("road_dong.json")
try:
    ROAD_DONG = json.loads(ROAD_DONG_PATH.read_text(encoding="utf-8"))["roads"]
except Exception:
    ROAD_DONG = {}


def road_dong(key, rest, roads=None):
    """주소의 도로명·건물번호 → 「법정동 행정동」 (표에 없으면 None). '테헤란로 7길' 처럼 띄어 쓴 것도 붙여 봄"""
    tbl = (ROAD_DONG if roads is None else roads).get(key)
    if not tbl:
        return None
    t = re.sub(r"(\S)\s+(\d+(?:번)?길)", r"\1\2", rest or "")
    # 건물번호 뒤에 가·동·길 등이 붙으면 번호가 아님 (「을지로6가」 → 을지로 6 아님)
    for m in re.finditer(r"([가-힣0-9]+(?:로|길))\s*(?:지하\s*)?(\d+)(?:\s*-\s*(\d+))?(?![가-힣\d])", t):
        v = tbl.get(m.group(1))
        if v is None:
            continue
        if isinstance(v, str):
            return v
        no = m.group(2) + (f"-{m.group(3)}" if m.group(3) and m.group(3) != "0" else "")
        if no in v:
            return v[no]
        same = {d for k, d in v.items() if k.split("-")[0] == m.group(2)}
        if len(same) == 1:
            return same.pop()
    return None


def dong_stem(tok):
    """'역삼1동'→'역삼', '심곡본동'→'심곡본', '봉담읍'→'봉담', '을지로3가'→'을지로3가' (동·읍·면·가가 아니면 None)"""
    tok = re.sub(r"\s", "", tok or "")
    if re.fullmatch(r"[가-힣]+\d*가", tok):
        return tok
    m = re.fullmatch(r"([가-힣]+?)(?:제?\d+)?(?:동|읍|면)", tok)
    return m.group(1) if m else None


def tax_office_for(addr, extra=None, table=None):
    """주소 → {'key': 시도 시군구, 'office': 세무서 또는 None, 'cands': 후보 세무서들, 'dong': 판단에 쓴 동}
    동마다 세무서가 갈리는 곳(강남구 등)은 주소의 동·읍·면으로 고르고, 동을 모르면 후보만 돌려준다."""
    table = TAX_TABLE if table is None else table
    out = {"key": None, "office": None, "cands": [], "dong": None}
    a = short_sido(addr or "")
    if re.match(r"세종", a):
        keys, rest = ["세종 세종시"], a
    else:
        m = re.match(rf"({SIDO_RE})\s*(\S+?[시군구])(?![시군구])(?:\s*(\S+?구)(?=[\s,(]|$))?", a)
        if not m:
            return out
        si = m.group(2).replace("특례시", "시")
        sidos = ("전남", "광주") if m.group(1) == "전남광주" else (m.group(1),)
        keys = [f"{s} {si} {m.group(3)}" for s in sidos if m.group(3)] + [f"{s} {si}" for s in sidos]
        rest = a[m.end(2):]
    extra = {k: v for k, v in (extra or {}).items() if not k.startswith("예시")}
    hit = next((k for k in keys if k in extra), None)
    if hit:
        return {**out, "key": hit, "office": extra[hit], "cands": [extra[hit]]}
    hit = next((k for k in keys if k in table), None)
    out["key"] = hit or keys[-1]
    if not hit:  # 구가 있는 시인데 주소에 구가 없음 (예: 경기 고양시 …) → 그 시의 세무서들이 후보
        subs = [o for k in keys for kk, o in table.items() if kk.startswith(k + " ")]
        flat = [x for o in subs for x in ([o] if isinstance(o, str) else o.values())]
        return {**out, "cands": list(dict.fromkeys(flat))}
    v = table[hit]
    if isinstance(v, str):
        return {**out, "office": v, "cands": [v]}
    cands = list(dict.fromkeys(v.values()))

    def pick(stems):
        """동 이름들 → (세무서, 쓴 동) / 못 고르면 None"""
        for s in stems:
            if s in v and s != "*":
                return v[s], s
        for s in stems:  # 행정동 이름(반포본동·잠실본동 …)은 앞부분으로
            pre = {o for k, o in v.items() if k != "*" and len(k) >= 2 and s.startswith(k)}
            if len(pre) == 1:
                return pre.pop(), s
        if stems and "*" in v:  # 동은 읽었는데 따로 적힌 동이 아님 → 나머지 세무서
            return v["*"], stems[0]
        return None

    written = pick([s for s in (dong_stem(t) for t in re.split(r"[\s,()]+", rest)) if s])
    rd = road_dong(hit, rest)   # 도로명·건물번호 → 동 (행정안전부 도로명주소 DB) — 주소에 동이 없어도 하나로
    by_road = pick([s for s in (dong_stem(t) for t in rd.split()) if s]) if rd else None
    if by_road and written and by_road[0] != written[0]:
        # 적힌 동과 도로명의 동이 서로 다른 세무서 → 어느 쪽이 맞는지 모름 (건물번호·동 오기) → 후보만
        return {**out, "cands": list(dict.fromkeys([by_road[0], written[0]])), "dong": written[1], "road": rd, "conflict": True}
    if by_road:
        return {**out, "office": by_road[0], "cands": cands, "dong": by_road[1], "road": rd}
    if written:
        return {**out, "office": written[0], "cands": cands, "dong": written[1]}
    return {**out, "cands": cands}


def judge_tax_office(inner, cho_addr, screen_addr, extra=None, cho_tried=False):
    """제3채무자 세무서(inner)가 채무자 주소의 관할 세무서인지 → (결과, 비고, 기준, 기대값)
    기준 주소: 초본 최종주소 → (못 읽었으면) 전산 초본주소. cho_tried: 초본을 읽으려 했는지 (안내 문구용)"""
    a = tax_office_for(cho_addr, extra) if cho_addr else None
    b = tax_office_for(screen_addr, extra) if screen_addr else None
    if a and a["key"] and (a["office"] or a["cands"]):
        use, basis, other = a, "초본 최종주소", b
    elif b and b["key"]:
        use, basis, other = b, "전산 초본주소" + (" (초본 주소를 읽지 못함)" if cho_tried else ""), None
    else:
        return CHK, "채무자 주소에서 시군구를 찾지 못함", "초본 최종주소", None
    key, office, cands = use["key"], use["office"], use["cands"]
    same = lambda x, y: norm_space(x) == norm_space(y)
    if office:
        res = (OK, f"{key}{' ' + use['dong'] if use['dong'] else ''} 기준") if same(inner, office) \
            else (NG, f"{key}{' ' + use['dong'] if use['dong'] else ''} 관할은 {office}")
        if res[0] == OK and other and other["office"] and not same(other["office"], office):
            res = (CHK, f"초본 최종주소로는 {office}, 전산 초본주소({other['key']})로는 {other['office']} — 주소 확인")
        return res[0], res[1], basis, office
    if cands:
        if any(same(inner, c) for c in cands):
            return CHK, f"{key}는 동마다 관할 세무서가 다름 — 주소의 동 확인 (후보: {'·'.join(cands)})", basis, "후보: " + "·".join(cands)
        return NG, f"{key} 관할 세무서가 아님 (후보: {'·'.join(cands)})", basis, "후보: " + "·".join(cands)
    return CHK, f"관할 세무서 표에 '{key}' 없음 → reference.json tax_office_map 에 추가", basis, None


EXTRACT_TABLE_JS = r"""
(heads) => {
  const norm = s => (s || '').replace(/\s+/g, '');
  const want = heads.map(norm);
  const SKIP = ['hidden', 'checkbox', 'radio', 'button', 'submit', 'file'];
  function valuesOf(el) {   // 칸 안의 입력칸 값을 위에서부터 차례로 (입력칸이 없으면 글자)
    const vals = [];
    el.querySelectorAll('input, textarea, select, [role="combobox"]').forEach(c => {
      if (c.tagName === 'SELECT') vals.push(c.selectedIndex >= 0 ? c.options[c.selectedIndex].text.trim() : '');
      else if (c.tagName === 'INPUT' || c.tagName === 'TEXTAREA') { if (!SKIP.includes((c.type || '').toLowerCase())) vals.push((c.value || '').trim()); }
      else vals.push((c.innerText || '').trim());
    });
    return vals.length ? vals : [(el.innerText || '').trim()];
  }
  const tables = [...document.querySelectorAll('table')];
  for (const cell of document.querySelectorAll('th,td')) {
    if (!want.includes(norm(cell.innerText))) continue;
    const table = cell.closest('table'), tr = cell.parentElement;
    const headers = [...tr.cells].map(c => norm(c.innerText));
    let rows = [...table.rows].slice([...table.rows].indexOf(tr) + 1);
    if (!rows.length && tables[tables.indexOf(table) + 1]) rows = [...tables[tables.indexOf(table) + 1].rows];
    const data = rows.filter(r => ![...r.cells].every(c => c.tagName === 'TH')).map(r => [...r.cells].map(valuesOf));
    return {found: true, headers, rows: data, nameCol: headers.indexOf(norm(cell.innerText))};
  }
  return {found: false, headers: [], rows: [], nameCol: -1};
}
"""

LIST_FILES_JS = r"""
() => {
  const kindOf = tr => [
    ...[...tr.querySelectorAll('select')].map(s => s.selectedIndex >= 0 ? s.options[s.selectedIndex].text.trim() : ''),
    ...[...tr.querySelectorAll('[role="combobox"], .MuiSelect-select')].filter(c => c.tagName !== 'INPUT').map(c => (c.innerText || '').trim()),
  ];
  return [...document.querySelectorAll('tr')].filter(tr => /다운로드|미리보기/.test(tr.innerText)).map(tr => ({
    name: ([...tr.cells].map(c => c.innerText.trim()).find(t => /\.[a-z]{3,4}$/i.test(t)) || ''), kind: kindOf(tr)[0] || ''}));
}
"""


def load_reference():
    if not REFERENCE_PATH.exists():
        REFERENCE_PATH.write_text(json.dumps(DEFAULT_REFERENCE, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        ref = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    except Exception:
        ref = {}
    clean = lambda d: {k: v for k, v in (d or {}).items() if not k.startswith("예시")}
    return {"prosecution_addresses": clean(ref.get("prosecution_addresses")), "tax_office_map": clean(ref.get("tax_office_map")),
            "company_renamed": clean(ref.get("company_renamed"))}


def extract_third_table(frame, cfg):
    """제3채무자 표 → [{'name', 'sogwan', 'kind'(압류구분), 'rep'(대표자), 'address'(송달주소), 'ratio'(안분비율), 'amount'(안분금액)}]
    (표를 못 찾으면 None. 안분 칸이 없는 화면이면 ratio·amount 는 None)"""
    try:
        r = frame.evaluate(EXTRACT_TABLE_JS, cfg["third_debtor_headers"])
    except Exception:
        return None
    if not r["found"]:
        return None
    hs = r["headers"]
    col = lambda *words: next((i for i, h in enumerate(hs) if all(w in h for w in words)), None)
    ac, kc, rc, mc = col("송달주소"), col("압류구분"), col("안분비율"), col("안분금액")
    cell1 = lambda cells, i: next((v for v in cells[i] if v), "") if i is not None and i < len(cells) else None
    if ac is None:
        ac = col("주소")
    out = []
    for cells in r["rows"]:
        nv = [v for v in (cells[r["nameCol"]] if r["nameCol"] < len(cells) else []) if v]
        if not nv or re.fullmatch(r"[\d\s,.\-]*", nv[0]):
            continue
        av = [v for v in (cells[ac] if ac is not None and ac < len(cells) else []) if v]
        out.append({"name": nv[0], "sogwan": nv[-1] if len(nv) > 1 else "",
                    "kind": (cells[kc][0] if kc is not None and kc < len(cells) and cells[kc] else ""),
                    "rep": av[0] if len(av) > 1 else "", "address": av[-1] if av else "",
                    "ratio": cell1(cells, rc), "amount": cell1(cells, mc)})
    return out


def check_apportion(thirds, screen):
    """안분금액을 모두 더하면 총청구금액과 1원도 틀리지 않고 같아야 함 → (전산값, 문서값, (결과, 비고)) / 안분 칸이 없으면 None"""
    if not thirds or all(t.get("amount") is None for t in thirds):
        return None
    total = to_int(screen.get("총청구금액"))
    amts = [to_int(t.get("amount")) for t in thirds]
    ratios = [to_float(t.get("ratio")) for t in thirds]
    rsum = sum(ratios) if all(r is not None for r in ratios) else None
    if any(a is None for a in amts):
        miss = [t["name"] for t, a in zip(thirds, amts) if a is None]
        return None, total, (CHK, "안분금액을 읽지 못한 제3채무자: " + ", ".join(miss))
    s = sum(amts)
    shown = f"{s:,} ({len(amts)}곳" + (f", 비율 합 {rsum:g}%" if rsum is not None else "") + ")"
    if total is None:
        return shown, None, (CHK, "화면에서 총청구금액을 찾지 못함")
    notes = [] if s == total else [f"안분금액 합계가 총청구금액과 {s - total:+,}원 다름"]
    if rsum is not None and abs(rsum - 100) > 0.05:
        notes.append(f"안분비율 합이 {rsum:g}% (100 이어야 함)")
    if not notes:
        return shown, total, (OK, "")
    return shown, total, (NG, " / ".join(notes))   # 비율 합 100 이 아니어도 불일치 (현업 확인)


def apportion_want(thirds, total):
    """관리 사이트 안분 규칙: 총청구금액 × 비율을 반올림, 끝 줄은 나머지 (실제 표 두 개로 확인) → 줄마다 금액 / 못 정하면 None"""
    ratios = [to_float(t.get("ratio")) for t in thirds]
    if total is None or not thirds or any(r is None for r in ratios) or abs(sum(ratios) - 100) > 0.05:
        return None
    out = [int(total * r / 100 + 0.5) for r in ratios[:-1]]
    out.append(total - sum(out))
    return out


def field_fix(what, why, label, old, new):
    """사건기본정보 칸 고칠 값 (「압류및추심 수정」으로 저장)"""
    return {"what": what, "why": why, "sig": ["", "", ""], "nth": 0,
            "changes": [{"col": "field", "label": label, "pick": "", "old": old or "", "new": new}]}


def want_kind(t, kw_map):
    """제3채무자 이름으로 정한 압류구분 (하나로 안 정해지면 None).
    대한민국 줄: 소관이 우정사업본부·우체국이면 예금, 세무서·공소청이면 세무서"""
    nm, sg = norm_space(t.get("name")), norm_space(t.get("sogwan") or "")
    if nm.startswith("대한민국"):
        ts = [x for x in third_types(sg or nm.replace("대한민국", ""), kw_map) if x != "세무서"]
        return ts[0] if len(ts) == 1 else ("세무서" if not ts else None)
    ts = third_types(nm, kw_map)
    if set(ts) == {"예금", "보험"}:   # 농협생명·수협공제처럼 「농협·수협」 + 「생명·공제」 → 보험
        return "보험"
    return ts[0] if len(ts) == 1 else None


def third_types(name, kw_map):
    n = norm_company(name)
    return [t for t, kws in kw_map.items() if any(k.upper() in n for k in kws)]


def office_norm(s):
    return re.sub(r"검찰청|공소청", "공소청", norm_space(s)).replace("지방", "")


def month_before(d):
    """d 의 한 달 전 날짜 (말일 보정)"""
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


REG_DATE_RE = r"(\d{4}\s*[./\-년]\s*\d{1,2}\s*[./\-월]\s*\d{1,2})"


def _dates_in(text):
    t = unicodedata.normalize("NFKC", text or "")
    return [d for d in (to_date(re.sub(r"/", "-", x)) for x in re.findall(REG_DATE_RE, t)) if d]


def registry_issue_date(data, cfg, info=None):
    """법인등기부(등기사항증명서) 마지막 쪽의 발행(발급)일.
    info(dict)를 주면 OCR 로 읽은 경우 그 줄의 신뢰도·원문 조각·다시 읽은 값과 「uncertain」(믿기 어려움 사유)을 채운다.
    흐린 등기부는 발급일을 잘못 읽기 쉬워 OCR 로 읽었으면 그 줄만 늘 한 번 더 읽는다 (잘못 읽은 날짜가 「1달 안」으로 지나가면 안 됨)."""
    doc = fitz.open(stream=data, filetype="pdf")
    if doc.page_count == 0:
        raise RuntimeError("페이지 없음")
    for pi in (doc.page_count - 1, 0):
        page = doc[pi]
        trace = []
        t = unicodedata.normalize("NFKC", page.get_text("text", sort=True))
        if not text_layer_ok(t, cfg):
            t = unicodedata.normalize("NFKC", ocr_page(page, cfg, trace=trace)[0])
        m = re.search(r"발\s*[행급]\s*일\s*자?\s*[:：]?\s*" + REG_DATE_RE, t)
        raw = m.group(1) if m else None
        if not raw and pi == doc.page_count - 1:
            ds = re.findall(r"(20\d{2}\s*[./\-년]\s*\d{1,2}\s*[./\-월]\s*\d{1,2})", t)
            raw = ds[-1] if ds else None
        if not raw:
            continue
        d = to_date(re.sub(r"/", "-", raw))
        if d and trace and info is not None:
            _review_reg_date(d, raw, trace, data, cfg, info)
        return d
    return None


def _review_reg_date(d, raw, trace, data, cfg, info):
    min_s = float(cfg.get("ocr_min_score", 0.9) or 0)
    hit = find_ocr_line(trace, "digits", raw)
    info.update(eng=OCR_NAMES.get(trace[0]["eng"], trace[0]["eng"]), score=hit["score"] if hit else None,
                page=(hit or trace[0])["page"] + 1, variant=(hit or trace[0])["variant"])
    if not hit:
        info["uncertain"] = "OCR 로 읽은 발급일 줄을 다시 찾지 못함"
        return
    img = _page_img(data, cfg, hit["page"], hit["variant"], {})
    info["crop"] = ocr_crop_uri(img, hit)
    reads = ocr_reread(img, hit, cfg) if cfg.get("ocr_crosscheck", True) else []
    info["reads"] = reads
    win_off = cfg.get("ocr_crosscheck", True) and "windows" in _OCR.get("failed", {})
    info["win"] = not win_off
    agree = [r for r in reads if d in _dates_in(r["text"])]
    low = hit["score"] is not None and hit["score"] < min_s
    indep = [r for r in agree if r["eng"] != hit["eng"]]
    same_hi = [r for r in agree if r["eng"] == hit["eng"] and (r["score"] is None or r["score"] >= min_s)]
    all_agree = bool(reads) and len(agree) == len(reads)
    ok = all_agree and (indep or (same_hi and not low))
    how = _reads_note(reads) + (" · Windows OCR 대조 못 함 (이 PC에 한국어 Windows OCR 없음)" if win_off else "")
    maj = None if ok else ocr_majority(not low, hit, reads, agree, "digits", None, min_s, cfg)
    if ok:
        info["verdict"] = "다시 읽어 확인"
    elif maj:
        info["verdict"] = "다수결 확인"
        info["majority"] = f"발급일 {maj} ({how})"
    else:
        info["verdict"] = "확인 필요"
        why = f"OCR 신뢰도 {hit['score']:.2f} 낮음" if low and hit["score"] is not None else "다시 읽은 날짜가 다르거나 못 읽음"
        info["uncertain"] = f"{why} ({how or '다시 읽어 대조 못 함'})"


def registry_excluded(name, cfg):
    """설정의 '등기부 검수 제외 제3채무자'에 든 이름인지 (주식회사·(주)·띄어쓰기 무시, 서로 포함이면 같은 곳)"""
    nn = norm_company(name)
    if not nn:
        return False
    for x in cfg.get("registry_exclude") or []:
        ex = norm_company(str(x))
        if len(ex) >= 2 and (ex == nn or ex in nn or nn in ex):
            return True
    return False


def third_party_checks(page, frame, screen, cfg, cho=None, key=None):
    """cho: 초본 파싱 결과(있으면 관할세무서를 초본 최종주소로 판단)
    법조치세부 ↔ 제3채무자 구성, 대한민국(공소청·세무서), 법인등기부 첨부/열림/발급월 → 검수 행 목록"""
    rows = []
    add = lambda item, sv, doc, dv, res: rows.append(
        {"항목": item, "전산값": sv, "비교문서": doc, "문서값": dv, "결과": res[0], "비고": res[1]})
    ref = load_reference()
    kw_map = cfg.get("third_type_keywords") or THIRD_TYPE_KEYWORDS
    thirds = extract_third_table(frame, cfg)
    detail = norm_space(screen.get("법조치세부") or "")
    parts = [p for p in re.split(r"[+,/]", detail) if p]
    # 같은 이름·소관·주소 줄이 여럿일 때 몇 번째인지 (전산 바로 고치기에서 그 줄을 찾는 데 씀)
    nth, seen_sig = {}, {}
    for t in thirds or []:
        sg_ = (t["name"], t.get("sogwan") or "", t.get("address") or "")
        nth[id(t)] = seen_sig.get(sg_, 0)
        seen_sig[sg_] = nth[id(t)] + 1
    nth_of = lambda t: nth.get(id(t), 0)

    # ① 안분금액 합계 = 총청구금액
    ap = check_apportion(thirds, screen)
    if ap:
        add("안분금액 합계", ap[0], "전산 총청구금액", ap[1], ap[2])
        want_amt = apportion_want(thirds, to_int(screen.get("총청구금액"))) if ap[2][0] == NG else None
        if want_amt:   # 비율 합이 100 일 때만 금액을 고침 (비율은 사람이 — 현업 확인)
            fx = {"what": "안분금액", "why": "총청구금액 × 안분비율 반올림, 끝 줄은 나머지", "sig": ["", "", ""], "nth": 0, "changes": []}
            for t, w in zip(thirds, want_amt):
                if to_int(t.get("amount")) != w:
                    old = str(t.get("amount") or "")
                    fx["changes"].append({"col": "amt", "pick": "last", "old": old, "new": f"{w:,}" if ("," in old or not old) else str(w),
                                          "sig": [t["name"], t.get("sogwan") or "", t.get("address") or ""], "nth": nth_of(t),
                                          "row": t["name"] + (f"({t['sogwan']})" if t.get("sogwan") else "")})
            if fx["changes"]:
                rows[-1]["fix"] = fx

    # ①-2 제3채무자 기재: 옛 이름·브랜드 이름, 다른 건과 다른 주소·대표자·이름 글자
    if checks_on(cfg).get("thirdinfo") and thirds:
        ti = third_info_rows(thirds, key or screen.get("법조치키"), cfg, ref)
        if ti:
            add("제3채무자 기재", ti[0], "옛 이름 표 · 다른 건 기록", ti[1], ti[2])

    # ② 법조치세부 ↔ 제3채무자 '압류구분' 열
    kinds = [norm_space(t["kind"]) for t in (thirds or []) if t["kind"]]
    if not detail:
        add("법조치세부", None, "제3채무자 압류구분", None, (CHK, "화면에서 법조치세부를 찾지 못함"))
    elif thirds is None:
        add("법조치세부", detail, "제3채무자 압류구분", None, (CHK, "화면에서 제3채무자 목록을 찾지 못함"))
    elif not kinds:
        add("법조치세부", detail, "제3채무자 압류구분", None, (CHK, "제3채무자 압류구분 값을 읽지 못함"))
    else:
        missing = [p for p in parts if p not in kinds]
        stray = [f"{t['name']}({t['kind']})" for t in thirds if t["kind"] and norm_space(t["kind"]) not in parts]
        # 이름으로 정한 압류구분과 다른 줄 (예: 수성세무서인데 압류구분 「예금」) — 세부·압류구분이 서로 맞아도 둘 다 틀린 경우
        odd = [f"{t['name']}{'(' + t['sogwan'] + ')' if t.get('sogwan') else ''} {t['kind']}→{w}"
               for t in thirds for w in [want_kind(t, kw_map)] if t["kind"] and w and norm_space(t["kind"]) != w]
        notes = (["해당 압류구분의 제3채무자 없음: " + ", ".join(missing)] if missing else []) + \
                (["법조치세부에 없는 압류구분: " + ", ".join(stray)] if stray else []) + \
                (["이름으로 보면 압류구분이 다름: " + ", ".join(odd)] if odd else [])
        add("법조치세부", detail, "제3채무자 압류구분", "+".join(dict.fromkeys(kinds)), (NG, " / ".join(notes)) if notes else (OK, ""))
        if notes:   # 고칠 값: 이름으로 압류구분을 정하고, 법조치세부는 그 압류구분들을 합친 것 (현업 확인)
            wants = [want_kind(t, kw_map) for t in thirds]
            fx = {"what": "법조치세부·압류구분", "why": "제3채무자 이름으로 압류구분 → 법조치세부는 그 압류구분을 합친 것",
                  "sig": ["", "", ""], "nth": 0, "changes": []}
            for t, w in zip(thirds, wants):
                if w and norm_space(t["kind"]) != w:
                    fx["changes"].append({"col": "kind", "pick": "first", "old": t["kind"] or "", "new": w,
                                          "sig": [t["name"], t.get("sogwan") or "", t.get("address") or ""], "nth": nth_of(t),
                                          "row": t["name"] + (f"({t['sogwan']})" if t.get("sogwan") else "")})
            if all(wants):
                order = list(kw_map)
                new_detail = "+".join(sorted(dict.fromkeys(wants), key=lambda x: order.index(x) if x in order else 99))
                if set(parts) != set(wants) and new_detail in DETAIL_OPTIONS:
                    fx["changes"].append({"col": "field", "label": "법조치세부", "pick": "", "old": detail, "new": new_detail})
                elif set(parts) != set(wants):   # 드롭다운에 없는 묶음(예: 예금+증권+세무서) → 사람이 고름
                    fx["why"] += f" (법조치세부 목록에 「{new_detail}」이 없어 세부는 사람이 고름)"
                    rows[-1]["결과"] = CHK if not odd else rows[-1]["결과"]
                    rows[-1]["비고"] = " / ".join(x for x in (rows[-1].get("비고"), f"관리 사이트 법조치세부 목록에 「{new_detail}」 없음 → 어느 값으로 할지 확인") if x)
            else:
                fx["why"] += " (이름으로 못 정한 제3채무자가 있어 법조치세부는 그대로)"
            if fx["changes"]:
                rows[-1]["fix"] = fx

    # ③④ 대한민국: 대한민국(소관:○○세무서) / 대한민국(○○공소청) → 공소청 송달주소
    addr_table = {**PROSECUTION_ADDR, **ref["prosecution_addresses"]}
    court_office = prosecution_for_court(screen.get("관할법원"))
    akey, acourt = court_for((cho or {}).get("주소"), cfg.get("court_map"))
    a_src = "초본 최종주소"
    if not acourt:
        akey, acourt = court_for(screen.get("초본주소"), cfg.get("court_map"))
        a_src = "전산 초본주소"
    addr_office = prosecution_for_court(acourt)  # 초본 주소지 → 관할법원 → 관할 공소청 (현업 확인: 「채무자 초본상 주소지」)
    book, form = form_for(cfg)
    bname = f"「{book}」" if book else "이 채권"
    loose = lambda v: (re.search(r"([가-힣]+?(?:세무서|공소청|검찰청))", v or "") or [None, None])[1]
    gov = [t for t in (thirds or []) if t["name"].startswith("대한민국") or form_match(t["name"], form["tax_name"])
           or form_match(t["name"], form["pros_name"]) or re.search(r"(세무서|공소청)\s*[)）]?\s*$", t["name"])]
    def fixer(t, what, why):
        return {"what": what, "why": why, "sig": [t["name"], t.get("sogwan") or "", t.get("address") or ""], "nth": nth[id(t)],
                "changes": []}

    def change(fx, col, pick, old, new):
        if old is not None and new and norm_space(old) != norm_space(new):
            fx["changes"].append({"col": col, "pick": pick, "old": old, "new": new})

    def name_change(fx, t, split, old_inner, new_inner, new_full=None):
        """이름 칸 고치기: 실제 관리 사이트(이름 칸 + 소관 칸)면 소관 칸 + (양식이 다르면) 이름 칸, 한 칸에 다 쓰는 모양이면 그 칸 글자 안의 기관 이름만"""
        if split:
            change(fx, "name", "last", t["sogwan"], new_inner)
            if new_full:
                change(fx, "name", "first", t["name"], new_full)
        else:
            change(fx, "name", "first", t["name"], new_full or t["name"].replace(old_inner, new_inner))

    def pros_addr_of(office):
        return addr_table.get(office) if office else None

    for t in gov:
        # 실제 관리 사이트: 이름 칸은 「대한민국」, 소관은 따로 (드롭다운 「직접입력」 + 글자 칸). 예전 화면·가짜 전산: 「대한민국(소관:○○세무서)」 한 칸
        sg0 = norm_space(t.get("sogwan") or "")
        split = t["name"].strip().startswith("대한민국") and bool(sg0) and (
            norm_space(t["name"]) == "대한민국" or "세무서" in sg0 or (not re.search(r"(공소청|검찰청|세무서)", sg0) and "세무서" not in t["name"]))
        shown = f"{t['name'].strip()} / 소관 {sg0}" if split else t["name"]
        tax_in = pros_in = None
        other = False   # 세무서·공소청이 아닌 기관 (과학기술정보통신부 우정사업본부 = 우체국 등)
        if split:
            mt = re.search(r"([가-힣A-Za-z]+?세무서)\s*$", sg0)
            if mt:
                tax_in = mt.group(1)
            elif re.search(r"(공소청|검찰청)(지청)?$", sg0) or re.search(r"(공소청|검찰청)\s*\S*지청$", sg0):
                pros_in = sg0
            inner = tax_in or pros_in
            form_note = None
            if tax_in:
                nx = form_match(t["name"], form["tax_name"])
                if nx and norm_space(nx) != norm_space(tax_in):
                    form_note = f"소관 칸({t['sogwan']})과 이름의 세무서 다름"
                elif nx is None:
                    form_note = f"이름 칸 양식이 {bname}과 다름 — 「{form_example(form['tax_name'], tax_in)}」"
                if form["tax_sogwan"] and not form_ok(t["sogwan"], form["tax_sogwan"], tax_in):
                    form_note = " / ".join(x for x in (form_note, f"소관 칸 양식이 {bname}과 다름 ({t['sogwan']} → {form_example(form['tax_sogwan'], tax_in)})") if x)
            if not inner:   # 우체국 등 → 이름 칸 양식({공소청} = 초본 주소지 관할) + 송달주소의 공소청
                other = True
                office = loose(t["address"])
                want_o = addr_office or office or court_office
                want_nm = form_example(form["pros_name"], want_o or "○○공소청")
                if not want_o and "{공소청}" in form["pros_name"]:
                    add("공소청", t["name"], f"이름 칸 양식 ({bname})", want_nm, (CHK, f"{shown}: 관할 공소청을 정하지 못함"))
                elif not form_ok(t["name"], form["pros_name"], want_o):
                    add("공소청", t["name"], f"이름 칸 양식 ({bname})", want_nm, (NG, f"{shown}: 이름 칸 양식이 {bname}과 다름"))
                    if want_o:
                        fx = fixer(t, "공소청 이름 양식", f"{bname} 양식 · 관할 {want_o}")
                        change(fx, "name", "first", t["name"], want_nm)
                        if fx["changes"]:
                            rows[-1]["fix"] = fx
                else:
                    add("공소청", t["name"], f"이름 칸 양식 ({bname})", want_nm, (OK, ""))
                if not office:
                    add("공소청 주소", t["address"] or None, "송달주소", pros_addr_of(want_o), (CHK, f"{shown}: 송달주소에 공소청 이름이 없음"))
                    continue
                inner, is_tax = office, False
            else:
                is_tax = bool(tax_in)
        else:
            tax_in, pros_in = form_match(t["name"], form["tax_name"]), form_match(t["name"], form["pros_name"])
            inner = tax_in or pros_in or loose(t["name"]) or ""
            form_note = None
            if not inner:
                add("공소청", t["name"], f"이름 양식 ({bname})", form_example(form["tax_name"], "○○세무서") + " 또는 " + form_example(form["pros_name"], "○○공소청"),
                    (NG, "제3채무자명 형식 오류"))
                continue
            is_tax = inner.endswith("세무서")
            if not (tax_in or pros_in):
                want_form = form["tax_name"] if is_tax else form["pros_name"]
                form_note = f"이름 양식이 {bname}과 다름 — {form_example(want_form, inner)} 처럼"
        fixed_row = False
        if is_tax:
            notes = [form_note] if form_note else []
            renamed = TAX_RENAMED.get(inner)
            if renamed:
                notes.append(f"옛 이름 — {renamed[1][:4]}년 {int(renamed[1][5:])}월부터 {renamed[0]}")
            now = renamed[0] if renamed else inner
            office = TAX_PROSECUTION.get(now)
            if form["tax_sogwan"] and t["sogwan"] and not split:
                sg = form_match(t["sogwan"], form["tax_sogwan"])
                if sg is None:
                    notes.append(f"소관 칸 양식이 {bname}과 다름 ({t['sogwan']} → {form_example(form['tax_sogwan'], inner)})")
                elif norm_space(sg) != norm_space(inner):
                    notes.append(f"소관 칸({t['sogwan']})과 이름의 세무서 다름")
            if t["kind"] and norm_space(t["kind"]) != "세무서":
                notes.append(f"압류구분이 '{t['kind']}'")
            tr, tnote, basis, want_tax = judge_tax_office(
                now, (cho or {}).get("주소"), screen.get("초본주소"), ref["tax_office_map"], cho_tried=cho is not None)
            if tr == NG:
                notes.append(tnote)
            res = (NG, " / ".join(notes)) if notes else (tr, tnote)
            add("관할세무서", inner, basis, want_tax, res)
            # 고칠 값: 관할 세무서가 하나로 정해질 때만 (동마다 갈리는 「후보:」는 사람이 고름)
            target = want_tax if (tr == NG and want_tax and not str(want_tax).startswith("후보")) else (now if renamed and tr == OK else None)
            if res[0] == NG and (target or form_note):
                tgt = target or now
                fx = fixer(t, "관할세무서", f"{basis} → {tgt}" + (" (옛 이름)" if renamed and not target else ""))
                full = form_example(form["tax_name"], tgt) if (form_note or (split and not form_ok(t["name"], form["tax_name"], tgt))) else None
                name_change(fx, t, split, inner, tgt, full)
                new_office = TAX_PROSECUTION.get(tgt)
                want_addr = pros_addr_of(new_office)
                if want_addr and t["address"] and norm_addr(t["address"]) != norm_addr(want_addr):
                    change(fx, "addr", "last", t["address"], want_addr)
                    fx["why"] += f" · 송달주소는 {new_office}"
                if fx["changes"]:
                    rows[-1]["fix"] = fx
                    fixed_row = True
            if not office:
                add("공소청 주소", t["address"] or None, "공소청 기준표", None, (CHK, f"기준표에 '{inner}' 없음"))
                continue
        else:
            office = inner
            if form_note:
                add("공소청", t["name"], f"이름 양식 ({bname})", form_example(form["pros_name"], inner), (NG, form_note))
                fx = fixer(t, "공소청 이름 양식", f"{bname} 양식")
                change(fx, "name", "first", t["name"], form_example(form["pros_name"], inner))
                if fx["changes"]:
                    rows[-1]["fix"] = fx
                    fixed_row = True
        pros_row = not is_tax and (pros_in is not None or not split)
        # 공소청 관할: 전산 초본주소 기준(주소로 판단이 안 되면 전산 관할법원 기준)
        if addr_office:
            ok_j = office_norm(office) == office_norm(addr_office)
            add("공소청 관할", office, f"{a_src}({akey}) 기준", addr_office, (OK, "") if ok_j else (NG, f"{akey} 관할은 {addr_office}"))
            if not ok_j and not fixed_row and other:
                want_addr = pros_addr_of(addr_office)
                fx = fixer(t, "공소청 관할", f"{a_src} {akey} → {addr_office} 송달주소")
                if want_addr:
                    change(fx, "addr", "last", t["address"] or "", want_addr)
                    office = addr_office   # 아래 「공소청 주소」는 고칠 공소청 기준으로
                if fx["changes"]:
                    rows[-1]["fix"] = fx
                    fixed_row = True
            elif not ok_j and not fixed_row and pros_row and (pros_in or not split):
                fx = fixer(t, "공소청 관할", f"초본주소 {akey} → {addr_office}")
                name_change(fx, t, split, office, addr_office)
                want_addr = pros_addr_of(addr_office)
                if want_addr:
                    change(fx, "addr", "last", t["address"] or "", want_addr)
                if fx["changes"]:
                    rows[-1]["fix"] = fx
                    fixed_row = True
        elif court_office:
            add("공소청 관할", office, "관할법원 기준", court_office,
                (OK, "초본주소로 판단 불가 → 관할법원 기준") if office_norm(office) == office_norm(court_office)
                else (CHK, "관할법원 권역의 공소청과 다름 (초본주소로는 판단 불가)"))
        else:
            add("공소청 관할", office, "초본주소 기준", None, (CHK, "초본주소·관할법원으로 관할 공소청을 판단하지 못함"))
        want = addr_table.get(office)
        if not want:
            add("공소청 주소", t["address"] or None, "공소청 기준표", None, (CHK, f"기준표에 '{office}' 없음"))
        elif not t["address"]:
            add("공소청 주소", None, "공소청 기준표", want, (NG, "송달주소 없음"))
            if not fixed_row:
                fx = fixer(t, "공소청 주소", f"공소청 기준표 — {office}")
                change(fx, "addr", "last", "", want)
                rows[-1]["fix"] = fx
        elif norm_addr(t["address"]) == norm_addr(want):
            ok_name = office in t["address"]
            add("공소청 주소", t["address"], "공소청 기준표", want, (OK, "") if ok_name else (CHK, f"주소 괄호에 '{office}' 표기 없음"))
        else:
            add("공소청 주소", t["address"], "공소청 기준표", want, (NG, f"{office} 송달주소와 다름"))
            if not fixed_row:
                fx = fixer(t, "공소청 주소", f"공소청 기준표 — {office}")
                change(fx, "addr", "last", t["address"], want)
                if fx["changes"]:
                    rows[-1]["fix"] = fx
    taxname = lambda t: (norm_space(t["name"]) == "대한민국" and norm_space(t.get("sogwan") or "").endswith("세무서")) \
        or re.search(r"세무서\s*[)）]?\s*$", t["name"])
    if "세무서" in parts and not any(taxname(t) for t in gov):
        add("관할세무서", None, "제3채무자 목록", None,
            (NG, f"법조치세부에 세무서가 있는데 '{form_example(form['tax_name'], '○○세무서')}' 없음"))

    # ⑤⑧ 법인등기부: 제3채무자별 첨부 / 파일명 / 열림 / (조합·금고) 발급월 = 승인요청월
    if not checks_on(cfg)["registry"]:
        return rows
    try:
        files = frame.evaluate(LIST_FILES_JS)
    except Exception:
        files = None
    if files is None or thirds is None:
        add("등기부", None, "파일 목록", None, (CHK, "파일 목록 또는 제3채무자 목록을 찾지 못함"))
        return rows
    regs = [f for f in files if any(k in f["kind"] for k in cfg["registry_kinds"])]
    req = to_date(screen.get("승인요청일") or "")
    used, problems, reg_ocr = set(), [], None
    stem = lambda fn: re.sub(r"\.[A-Za-z]{3,4}$", "", fn)
    excluded = []
    for t in thirds:
        if "대한민국" in t["name"]:
            continue
        if registry_excluded(t["name"], cfg):
            excluded.append(t["name"])
            continue
        nn = norm_company(t["name"])
        hit = next((f for f in regs if nn and (nn in norm_company(re.sub(r"\.[A-Za-z]{3,4}$", "", f["name"])) or
                                               norm_company(re.sub(r"\.[A-Za-z]{3,4}$", "", f["name"])) in nn)), None)
        if not hit:
            problems.append(f"{t['name']}: 등기부 미첨부(또는 파일명 불일치)")
            continue
        used.add(hit["name"])
        try:
            data, _ = fetch_pdf_from_page(page, frame, "@name:" + hit["name"])
            if fitz.open(stream=data, filetype="pdf").page_count < 1:
                raise RuntimeError("페이지 없음")
        except Exception as e:
            problems.append(f"{hit['name']}: 파일이 열리지 않음 ({str(e)[:60]})")
            continue
        rinfo = {}
        try:
            issued = registry_issue_date(data, cfg, rinfo)
        except Exception:
            issued = None
        if rinfo.get("eng") and (reg_ocr is None or rinfo.get("uncertain")):
            reg_ocr = dict(rinfo, label=hit["name"])
        if issued and rinfo.get("uncertain"):
            problems.append(f"?{hit['name']}: 발급일 {issued} 을 OCR 로 읽음 — {rinfo['uncertain']} → 원문 확인")
        if not issued:
            problems.append(f"?{hit['name']}: 발급일을 읽지 못함")
        elif not req:
            problems.append(f"?{hit['name']}: 승인요청일을 찾지 못해 발급일 비교 불가")
        elif issued > req:
            problems.append(f"?{hit['name']}: 발급일 {issued} 이 승인요청일 {req} 보다 늦음")
        elif issued < month_before(req):
            problems.append(f"{hit['name']}: 발급일 {issued} — 승인요청일 {req} 기준 1달 초과")
    for f in regs:
        if f["name"] not in used and not registry_excluded(stem(f["name"]), cfg):
            problems.append(f"{f['name']}: 해당하는 제3채무자 없음(파일명 확인)")
    problems = list(dict.fromkeys(problems))
    hard = [p for p in problems if not p.startswith("?")]
    ex_note = f"검수 제외(설정): {', '.join(dict.fromkeys(excluded))}" if excluded else ""
    if problems:
        msg = " / ".join(p.lstrip("?") for p in problems) + (f" / {ex_note}" if ex_note else "")
        res = (NG if hard else CHK, msg)
    else:
        res = (OK, " / ".join(x for x in (f"등기부 {len(used)}건 확인" if used or not excluded else "", ex_note) if x))
    add("등기부", ", ".join(f["name"] for f in regs) or None, "제3채무자 목록",
        ", ".join(t["name"] for t in thirds if "대한민국" not in t["name"]) or None, res)
    if reg_ocr:
        rows[-1]["ocr"] = reg_ocr
    return rows


class _ThreadTiming:
    """탭(스레드)마다 따로 쓰는 「구간별 소요 시간」. 화면 쪽은 of(스레드 번호)로 다른 탭의 지금 단계를 본다"""

    def __init__(self):
        self._all = {}

    def _d(self):
        return self._all.setdefault(threading.get_ident(), {})

    def of(self, tid):
        return dict(self._all.get(tid) or {})

    def clear(self):
        self._d().clear()

    def __setitem__(self, k, v):
        self._d()[k] = v

    def __getitem__(self, k):
        return self._d()[k]

    def __contains__(self, k):
        return k in self._d()

    def __iter__(self):
        return iter(list(self._d()))

    def __len__(self):
        return len(self._d())

    def get(self, k, default=None):
        return self._d().get(k, default)

    def items(self):
        return list(self._d().items())

    def keys(self):
        return list(self._d().keys())

    def values(self):
        return list(self._d().values())


TIMING = _ThreadTiming()  # 최근 건의 구간별 소요 시간(초) — 탭마다 따로


def check_case(page, frame, screen, key, shown, cfg):
    """한 건 검수: 화면 PDF 가져오기 → 추출 → 비교. (일괄 모드는 다운로드 폴더를 쓰지 않음)"""
    kw = cfg["pdf_keywords"]
    docs, extra, parsed = {}, [], {}
    on = checks_on(cfg)
    TIMING.clear()
    for name in ("초본", "정본"):
        if name not in docs_needed(cfg):
            TIMING[name] = 0.0
            continue
        t0 = time.time()
        try:
            data, note = fetch_pdf_from_page(page, frame, kw[name])
            text, parsed[name], methods = read_doc(data, name, cfg, expect=screen)
            docs[name] = (text, f"{note} / {','.join(methods)}")
        except Exception as e:
            docs[name] = ("", f"실패: {e}")
            extra.append({"항목": f"{name} 파일", "전산값": None, "비교문서": name, "문서값": None,
                          "결과": NG, "비고": f"미첨부 또는 열리지 않음: {str(e)[:150]}"})
        TIMING[name] = time.time() - t0
    cho = parsed.get("초본") or dict(parse_chobon(""), _text="")
    jeong = parsed.get("정본") or dict(parse_jeongbon(""), _text="")
    key_res = (CHK, "화면에서 법조치 번호를 찾지 못함") if not shown else ((OK, "") if shown == key else (NG, "다른 건 화면!"))
    rows = [{"항목": "법조치키", "전산값": shown, "비교문서": "엑셀", "문서값": key, "결과": key_res[0], "비고": key_res[1]}]
    rows += extra + run_checks(screen, cho, jeong, cfg)
    t0 = time.time()
    try:
        ocr_review(rows, parsed, cfg)
    except Exception as e:  # 다시 보기에서 오류가 나도 검수 결과는 그대로
        rows.append({"항목": "OCR 다시 보기", "전산값": None, "비교문서": "-", "문서값": None, "결과": CHK,
                     "비고": f"OCR 다시 보기 중 오류: {str(e)[:120]}"})
    basic_fixes(rows, parsed)
    for p in parsed.values():
        p.pop("_trace", None), p.pop("_src", None)
    if any(p.get("_ocr") for p in parsed.values()):
        TIMING["OCR 다시 보기"] = time.time() - t0
    t0 = time.time()
    if on["detail"] or on["gov"] or on["registry"] or on["apportion"] or on["thirdinfo"]:
        try:
            rows += third_party_checks(page, frame, screen, cfg, cho, key=key)
        except Exception as e:
            rows.append({"항목": "제3채무자 검토", "전산값": None, "비교문서": "-", "문서값": None, "결과": CHK,
                         "비고": f"검토 중 오류: {str(e)[:120]}"})
    TIMING["제3채무자·등기부"] = time.time() - t0
    rows = [r for r in rows if check_of(r["항목"]) is None or on[check_of(r["항목"])]]
    return rows, docs


def basic_fixes(rows, parsed):
    """사건기본정보 칸의 고칠 값 (전산 바로 고치기 → 「압류및추심 수정」)
    - 위변조바코드: 정본 번호가 글자층이거나, OCR 이면 다시 읽은 값이 모두 정본 번호와 같을 때만 (흐린 스캔 값으로 고치면 안 됨)
    - 관할법원: 전산 초본주소 기준 관할표 값"""
    j = parsed.get("정본") or {}
    for r in rows:
        if r.get("fix") or r["결과"] != NG or not r.get("문서값"):
            continue
        sv, dv = r.get("전산값"), str(r["문서값"])
        if r["항목"] == "위변조바코드" and sv and "," not in dv:
            ok = not j.get("_ocr")
            if j.get("_ocr"):
                reads = (r.get("ocr") or {}).get("reads") or []
                want = _val_key("barcode", dv)
                ok = bool(reads) and all(_has_value("barcode", x.get("text") or "", want) for x in reads)
            if ok:
                r["fix"] = field_fix("위변조바코드", f"{r.get('비교문서') or '정본'} 번호" + (" (OCR — 다시 읽어 같음)" if j.get("_ocr") else ""),
                                     "위변조바코드", sv, re.sub(r"\s+", "", dv))
        elif r["항목"] == "관할법원" and sv:
            r["fix"] = field_fix("관할법원", f"전산 초본주소 {r.get('비고') or ''}".strip(), "관할법원", sv, dv)


def overall(rows):
    res = {r["결과"] for r in rows}
    return NG if NG in res else CHK if CHK in res else "정상"


def save_batch_excel(results, path, meta=None):
    return write_report(results, path, meta)


_PAGE_LOCK = threading.Lock()


def new_work_page(browser, ctx, cfg):
    """검수용 탭. background_window 가 켜져 있으면 별도 창을 열어 최소화 → 사용자가 쓰는 창을 가리지 않음
    (여러 탭이 동시에 만들면 「새로 생긴 탭」을 서로 가로챌 수 있어 한 번에 하나씩)"""
    with _PAGE_LOCK:
        return _new_work_page(browser, ctx, cfg)


def _new_work_page(browser, ctx, cfg):
    if cfg.get("background_window"):
        try:
            before = set(ctx.pages)
            cdp = browser.new_browser_cdp_session()
            tid = cdp.send("Target.createTarget", {"url": "about:blank", "newWindow": True, "background": True})["targetId"]
            page = None
            for _ in range(50):
                new = [p for p in ctx.pages if p not in before]
                if new:
                    page = new[0]
                    break
                time.sleep(0.1)
            if page:
                try:
                    win = cdp.send("Browser.getWindowForTarget", {"targetId": tid})
                    cdp.send("Browser.setWindowBounds", {"windowId": win["windowId"], "bounds": {"windowState": "minimized"}})
                except Exception:
                    pass
                return page
        except Exception:
            pass
    return ctx.new_page()


def check_loaded_page(page, key, cfg, txt_dir, res, fallback_name="case"):
    """이미 열린(또는 여는 중인) 법조치 화면 한 건 검수 → res 에 결과를 채운다. 화면이 뜨기까지 걸린 초를 돌려준다."""
    t0 = time.time()
    screen, frame, shown = wait_case_page(page, key, cfg)
    t_screen = time.time() - t0
    key = key or shown
    res["key"] = res.get("key") or key
    res["name"] = screen.get("성명") or ""
    res["debtor_key"] = (LIST_EXTRA.get(str(key)) or {}).get("채무자키") or (screen.get("채무자키") or "").strip()
    screen["제3채무자목록"] = extract_third_debtors(frame, cfg)
    screen["승인요청일"] = extract_request_date(frame, shown or key, cfg)
    fix_detail(frame, screen, shown or key, cfg)
    rows, docs = check_case(page, frame, screen, key, shown, cfg)
    part = partial_claim(screen, cfg)
    if not checks_on(cfg)["partial"]:
        part = dict(part, flag=False)
    res["docs"] = {n: mask_rrn(d[1]) for n, d in docs.items()}
    res.update(rows=rows, status=overall(rows), partial=part,
               error=" / ".join(f"{n}: {d[1]}" for n, d in docs.items() if d[1].startswith("실패")))
    if txt_dir is not None:
        txt_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r'[\\/:*?"<>|]', "_", key or fallback_name)
        for n, d in docs.items():
            (txt_dir / f"{safe}_{n}.txt").write_text(mask_rrn(d[0]), encoding="utf-8")
    return t_screen


def open_other_book(browser, ctx, cfg, key, url, txt_dir, i):
    """목록 채권에서 화면이 안 뜬 건을 다른 채권으로 열어 검수 → (res, 화면 초, 창), 모두 안 열리면 열어 본 채권 이름 목록"""
    tried = []
    for j, name, url2 in other_books(cfg, key, url):
        page = new_work_page(browser, ctx, cfg)
        cfg2 = dict(cfg, case_url_i=j, batch_page_timeout=min(cfg["batch_page_timeout"], cfg.get("mixed_probe_sec") or 15))
        res = {"key": key, "url": url2, "rows": [], "status": "오류", "_i": i, "_probe": True}
        try:
            page.goto(url2, wait_until="domcontentloaded", timeout=cfg["batch_page_timeout"] * 1000)
            t = check_loaded_page(page, key, cfg2, txt_dir, res, f"row{i}")
        except Exception as e:
            tried.append(name)
            try:
                page.close()
            except Exception:
                pass
            if NOT_OPEN in str(e):
                continue
            res.pop("_probe", None)   # 화면은 떴는데 검수 중 오류 — 이 채권 건이 맞음
            res.update(error=str(e).splitlines()[0][:300], book=name)
            CASE_BOOK[str(key)] = j
            return res, 0, None
        res.pop("_probe", None)
        CASE_BOOK[str(key)] = j
        _BOOK_HITS[j] = _BOOK_HITS.get(j, 0) + 1
        res["book"] = name
        res["rows"].insert(0, {"항목": "채권", "전산값": case_url(cfg)[0], "비교문서": "-", "문서값": name, "결과": OK,
                               "비고": f"목록 채권 「{case_url(cfg)[0]}」에서 안 열려 「{name}」{_ro(name)} 열어 검수 (리스트에 채권이 섞임)"})
        print(f"  {key}: 「{case_url(cfg)[0]}」에서 안 열려 「{name}」{_ro(name)} 검수")
        return res, t, page
    return tried   # 열어 본 채권 이름들 (모두 안 열림)


def batch_tabs(cfg, n_items):
    try:
        n = int(cfg.get("batch_tabs") or 1)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(4, n, n_items or 1))


def run_batch(list_path, cfg, out_dir, no_open, items=None, on_progress=None, on_result=None):
    """on_progress(i, n, key): 각 건 시작 시 / on_result(res): 각 건 완료 시 (실행 화면 갱신용)
    batch_tabs 개의 탭이 남은 건 중 맨 앞 건을 하나씩 가져가 동시에 검수한다. 두 콜백은 그 탭의 스레드에서 불린다."""
    items = items if items is not None else read_batch_list(list_path, case_url(cfg)[1])
    if not items:
        raise RuntimeError("엑셀에 URL이 있는 행이 없습니다.")
    _FETCH["preview_first"] = False   # 받기 방법은 실행마다 새로 알아냄
    n_tabs = batch_tabs(cfg, len(items))
    print(f"[일괄] {len(items)}건 검수 시작 ({list_path})" + (f" · 탭 {n_tabs}개 동시" if n_tabs > 1 else ""))
    txt_dir = out_dir / "텍스트"
    txt_dir.mkdir(exist_ok=True)
    xlsx = out_dir / "일괄검수결과.xlsx"
    results = []
    meta = {"실행시각": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "목록": list_path, "대상 건수": len(items)}
    todo = list(enumerate(items, 1))
    lock = threading.Lock()   # 다음 건 가져오기 · 결과 모으기 · 엑셀 쓰기 · 콜백
    # 결과 엑셀: 앱(on_result)이면 화면 쪽이 실행 전체로 쓰므로 여기서는 쓰지 않음.
    # 혼자 돌 때도 건마다 통째로 다시 쓰면 건이 쌓일수록 느려짐(200건이면 한 번 6초) → 간격을 두고 쓰고, 끝에 꼭 씀 (속도 12-10)
    xl = {"last": 0.0, "cost": 0.0}

    def save_xlsx(force=False):
        if on_result is not None:
            return
        if not force and time.time() - xl["last"] < max(10.0, xl["cost"] * 4):
            return
        t = time.time()
        try:
            save_batch_excel(results, xlsx, meta)
        except PermissionError:
            print("  결과 엑셀이 열려 있어 저장하지 못했습니다 (닫으면 다음에 다시 저장)")
        xl["cost"], xl["last"] = time.time() - t, time.time()

    def take():
        with lock:
            if CANCEL is not None and CANCEL.is_set():
                return None
            return todo.pop(0) if todo else None

    def worker(slot):
        browser = connect_browser(cfg)
        ctx = browser.contexts[0]
        work = None
        try:
            while True:
                nxt = take()
                if nxt is None:
                    break
                i, (key, url) = nxt
                res = {"key": key, "url": url, "rows": [], "status": "오류", "_i": i}
                t_case = time.time()
                TIMING.clear()
                if on_progress:
                    with lock:
                        on_progress(i, len(items), key)
                page, t_screen = None, 0
                cfg_k = cfg_for_case(cfg, key)
                try:
                    if work is None or work.is_closed():
                        work = new_work_page(browser, ctx, cfg)
                    page = work
                    page.goto(url, wait_until="domcontentloaded", timeout=cfg["batch_page_timeout"] * 1000)
                    t_screen = check_loaded_page(page, key, cfg_k, txt_dir, res, f"row{i}")
                except Exception as e:
                    res["error"] = str(e).splitlines()[0][:300]
                    try:
                        work.close()  # 오류가 난 창은 버리고 다음 건에서 새로 만듦
                    except Exception:
                        pass
                    work = None
                    if NOT_OPEN in str(e) and cfg.get("mixed_books", True) and not (CANCEL is not None and CANCEL.is_set()):
                        alt = open_other_book(browser, ctx, cfg_k, key, url, txt_dir, i)
                        if isinstance(alt, tuple):
                            res, t_screen, work = alt[0], alt[1], alt[2]
                        elif alt:
                            res["error"] = (res["error"] + f" · 다른 채권({', '.join(alt)})에서도 안 열림")[:400]
                res["status"] = result_status(res)
                res["sec"] = round(time.time() - t_case, 1)
                cnt = {k: sum(1 for r in res["rows"] if r["결과"] == k) for k in (OK, NG, CHK)}
                detail = res.get("error") if res["status"] == "오류" else f"일치 {cnt[OK]} / 불일치 {cnt[NG]} / 확인필요 {cnt[CHK]}"
                took = " · ".join(f"{k} {v:.0f}초" for k, v in TIMING.items())
                tab = f" (탭{slot})" if n_tabs > 1 else ""
                with lock:
                    results.append(res)
                    print(f"  [{i}/{len(items)}] {key:<10} {res['status']:<5} {detail}{tab}")
                    print(f"        소요 {res['sec']:.0f}초" + (f" (화면 {t_screen:.0f}초 · {took})" if took else ""))
                    results.sort(key=lambda r: r.get("_i", 0))
                    save_xlsx()  # 중간에 멈춰도 결과 보존 (간격을 두고)
                    if on_result:
                        on_result(res)
                if cfg.get("batch_pause_sec"):
                    time.sleep(cfg["batch_pause_sec"])
        finally:
            try:
                if work is not None:
                    work.close()  # 검수용 창 닫기
            except Exception:
                pass
            browser.close()

    try:
        if n_tabs == 1:
            worker(1)
        else:
            errs = []

            def run(slot):
                try:
                    worker(slot)
                except Exception as e:  # 브라우저 연결 실패 등 — 다른 탭은 계속
                    errs.append(e)
                    print(f"  [탭{slot}] 멈춤: {str(e).splitlines()[0][:200]}")
            ths = [threading.Thread(target=run, args=(k + 1,), daemon=True) for k in range(n_tabs)]
            for k, t in enumerate(ths):
                t.start()
                time.sleep(0.4 if k < n_tabs - 1 else 0)   # 전산에 한꺼번에 몰리지 않게 조금씩 띄워 시작
            for t in ths:
                t.join()
            if errs and len(errs) == n_tabs:
                raise errs[0]
    finally:
        save_xlsx(force=True)   # 멈추거나 오류로 끝나도 결과 엑셀은 끝까지
    if CANCEL is not None and CANCEL.is_set() and todo:
        print(f"  [중지] {len(items) - len(todo)}건까지 처리하고 멈췄습니다.")
    summary = {s: sum(1 for r in results if r["status"] == s) for s in ("정상", NG, CHK, "오류")}
    print(f"\n[일괄] 완료: 정상 {summary['정상']} / 불일치 {summary[NG]} / 확인필요 {summary[CHK]} / 오류 {summary['오류']}")
    print(f"결과 저장: {xlsx}")
    if not no_open and os.name == "nt":
        os.startfile(str(xlsx))
    return xlsx


# ─────────────────────────────────────────────────────────────
# 7. 실행 화면 (exe / 인자 없이 실행 시)
# ─────────────────────────────────────────────────────────────
def browser_ready(cfg):
    import urllib.request
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{cfg['cdp_port']}/json/version", timeout=1)
        return True
    except Exception:
        return False


def launch_browser(cfg):
    """start_browser.bat 과 동일: 원격 디버깅 포트로 크롬(없으면 엣지) 실행"""
    import subprocess
    if browser_ready(cfg):
        return "이미 연결 가능한 브라우저가 열려 있습니다."
    env = os.environ
    cands = [cfg.get("browser_path") or ""]
    for base in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    exe = next((c for c in cands if c and os.path.exists(c)), None)
    if not exe:
        raise RuntimeError("크롬/엣지를 찾지 못했습니다. config.json 의 browser_path 에 경로를 지정하세요.")
    profile = Path(env.get("LOCALAPPDATA") or Path.home()) / "seizure_checker_browser"
    args = [exe, f"--remote-debugging-port={cfg['cdp_port']}", f"--user-data-dir={profile}", "--no-first-run",
            # 최소화·가려진 창에서도 속도가 떨어지지 않게
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows"]
    if cfg.get("login_url"):
        args.append(cfg["login_url"])
    subprocess.Popen(args)
    return f"브라우저 실행: {os.path.basename(exe)} → 이 창에서 전산에 로그인하세요."


CANCEL = None  # threading.Event (실행 화면에서 [중지] 시 설정)



def latest_pdf(folder, keyword):
    files = [p for p in Path(folder).expanduser().glob("*.pdf") if keyword in p.name]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def main():
    ap = argparse.ArgumentParser(description="압류추심 검수 도구")
    ap.add_argument("--screen-json", help="전산 값을 브라우저 대신 JSON 파일에서 읽기(테스트용)")
    ap.add_argument("--chobon", help="초본 PDF 경로")
    ap.add_argument("--jeongbon", help="정본 PDF 경로")
    ap.add_argument("--pdf-dir", help="초본/정본을 찾을 폴더(기본: 다운로드 폴더)")
    ap.add_argument("--from-folder", action="store_true", help="화면에서 PDF를 가져오지 않고 다운로드 폴더에서 찾기")
    ap.add_argument("--auto-download", action="store_true", help=argparse.SUPPRESS)  # v0.1 호환(현재 기본 동작)
    ap.add_argument("--dump", action="store_true", help="화면 HTML 저장만 하고 종료(피드백용)")
    ap.add_argument("--no-open", action="store_true", help="결과 엑셀 자동으로 열지 않기")
    ap.add_argument("--batch", nargs="?", const="", help="일괄 검수: 법조치키/URL 엑셀(.xlsx). 경로 생략 시 파일 선택 창")
    ap.add_argument("--single", action="store_true", help="현재 띄워둔 화면 1건 검수 (인자 없이 실행하면 실행 화면이 열림)")
    args = ap.parse_args()

    print(f"압류추심 검수 도구 v{VERSION}")
    cfg = load_config()
    out_dir = BASE_DIR / "결과" / dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.batch is not None:
        path = args.batch
        if not path:
            raise RuntimeError("검수 목록 엑셀을 선택하지 않았습니다.")
        return run_batch(path, cfg, out_dir, args.no_open)
    return run_single(cfg, out_dir, args)


def run_single(cfg, out_dir, args):
    extra_rows = []
    """현재 브라우저에 띄워둔 화면 1건 (또는 --screen-json / --chobon / --jeongbon 지정)"""
    args.dump = getattr(args, "dump", False)
    kw_c, kw_j = cfg["pdf_keywords"]["초본"], cfg["pdf_keywords"]["정본"]
    chobon = Path(args.chobon) if args.chobon else None
    jeongbon = Path(args.jeongbon) if args.jeongbon else None
    sources = {}

    # 1) 전산 값
    if args.screen_json:
        screen = json.loads(Path(args.screen_json).read_text(encoding="utf-8"))
        print(f"[1] 전산 값: JSON 파일 사용 ({args.screen_json})")
    else:
        if True:
            browser = connect_browser(cfg)
            if args.dump:
                n = dump_pages(browser, out_dir)
                print(f"화면 HTML {n}개 저장 → {out_dir}\n※ 개인정보가 포함되어 있으니 외부 전송 전 반드시 마스킹하세요.")
                return
            screen, (page, frame) = extract_screen(browser, cfg)
            screen["제3채무자목록"] = extract_third_debtors(frame, cfg)
            screen["승인요청일"] = extract_request_date(frame, current_case_key(page, frame), cfg)
            fix_detail(frame, screen, current_case_key(page, frame), cfg)
            print("[1] 전산 값 추출 완료")
            try:
                extra_rows = third_party_checks(page, frame, screen, cfg)
            except Exception as e:
                print(f"    [경고] 제3채무자 검토 실패: {e}")
            # 2) 화면 파일 목록에서 PDF 바로 가져오기 (--from-folder 면 생략)
            if not args.from_folder:
                for kw in (kw_c, kw_j):
                    if (kw == kw_c and chobon) or (kw == kw_j and jeongbon):
                        continue
                    try:
                        data, note = fetch_pdf_from_page(page, frame, kw)
                        sources["초본" if kw == kw_c else "정본"] = f"화면: {note}"
                        if kw == kw_c:
                            chobon = data
                        else:
                            jeongbon = data
                    except Exception as e:
                        print(f"    [경고] 화면에서 '{kw}' 가져오기 실패 → 다운로드 폴더에서 찾습니다 ({e})")
    for k, v in screen.items():
        if isinstance(v, list):
            v = f"{len(v)}건: " + ", ".join(v)
        print(f"    {k:<7}: {mask_rrn(v).replace(chr(10), ' / ') if v else '(못 찾음)'}")
    missing = [k for k, v in screen.items() if not v and k not in OPTIONAL_FIELDS]
    if missing:
        print(f"    [경고] 화면에서 못 찾은 항목: {missing} → dump_screen.bat 결과로 피드백 주세요.")

    # 2-1) 화면에서 못 가져온 PDF는 폴더에서 찾기
    folder = args.pdf_dir or cfg["download_dir"]
    chobon = chobon or latest_pdf(folder, kw_c)
    jeongbon = jeongbon or latest_pdf(folder, kw_j)
    for name, p in (("초본", chobon), ("정본", jeongbon)):
        if isinstance(p, bytes):
            print(f"[2] {name}: {sources[name]}")
            continue
        if not p or not Path(p).exists():
            raise RuntimeError(f"{name} PDF를 찾지 못했습니다. (폴더: {Path(folder).expanduser()}, 파일명에 '{name}' 포함)")
        age = (dt.datetime.now().timestamp() - Path(p).stat().st_mtime) / 60
        warn = f"  ← [주의] {age:.0f}분 전 파일. 이번 건 파일이 맞는지 확인!" if age > cfg["stale_minutes"] else ""
        sources[name] = str(p)
        print(f"[2] {name}: {p}{warn}")

    # 3) PDF 추출/파싱
    cho_text, cho, cho_m = read_doc(chobon, "초본", cfg)
    jeo_text, jeong, jeo_m = read_doc(jeongbon, "정본", cfg)
    print(f"[3] 추출 방식 - 초본: {cho_m}, 정본: {jeo_m}")

    # 4) 비교
    rows = run_checks(screen, cho, jeong, cfg) + extra_rows
    print_rows(rows)
    partial = partial_claim(screen, cfg)
    if partial["flag"]:
        print(f" ※ {PARTIAL_CLAIM_RESULT}: 신청합계 {partial['신청합계']:,} / 총청구금액 {partial['총청구금액']:,} "
              f"(차이 {partial['diff']:+,})\n")

    # 5) 저장 (디버그 파일의 주민번호 뒷자리는 마스킹)
    (out_dir / "초본_추출텍스트.txt").write_text(mask_rrn(cho_text), encoding="utf-8")
    (out_dir / "정본_추출텍스트.txt").write_text(mask_rrn(jeo_text), encoding="utf-8")
    parsed = {"전산": screen, "초본": {k: v for k, v in cho.items() if k != "_text"},
              "정본": {k: v for k, v in jeong.items() if k != "_text"}}
    (out_dir / "추출결과.json").write_text(
        mask_rrn(json.dumps(parsed, ensure_ascii=False, indent=2, default=str)), encoding="utf-8")
    meta = {"버전": VERSION, "실행시각": dt.datetime.now().isoformat(timespec="seconds"),
            "초본파일": sources.get("초본"), "정본파일": sources.get("정본"), "초본추출": cho_m, "정본추출": jeo_m}
    xlsx = save_excel(rows, meta, out_dir / "검수결과.xlsx", partial)
    print(f"결과 저장: {xlsx}")
    if not args.no_open and os.name == "nt":
        os.startfile(str(xlsx))
    return {"rows": rows, "partial": partial}


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--ocr-worker":
        ocr_worker_main(sys.argv[2:])
        sys.exit(0)
    try:
        main()
    except Exception as e:
        print(f"\n[오류] {e}")
        if not isinstance(e, RuntimeError):
            traceback.print_exc()
        sys.exit(1)
