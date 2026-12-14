# -*- coding: utf-8 -*-
"""신청리스트 읽기 — 관리 사이트에서 받은 엑셀(.xlsx / .xls / 엑셀처럼 보이는 HTML) 또는 .csv

머리글 줄을 알아서 찾고(법조치키·채무자키가 함께 있는 줄), 설정의 칸 이름으로 값을 꺼낸다.
"""
import csv
import html
import io
import re
from pathlib import Path

DEFAULT_COLS = {
    "lk": "법조치키", "dk": "채무자키", "name": "채무자명",
    "info": "매입정보", "appr": "결재상태", "amt": "청구금액",
}
REQUIRED = ("lk", "dk")


def _norm(s):
    return re.sub(r"\s+", "", str(s or "")).strip()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


# ---------------------------------------------------------------- 표 읽기
def _col_no(ref):
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n - 1


def _rows_xlsx_raw(path):
    """서식(셀 스타일)을 읽지 않고 값만 — 서식이 깨진 엑셀도 열린다"""
    import posixpath
    import zipfile
    import xml.etree.ElementTree as ET

    def tag(e):
        return e.tag.rsplit("}", 1)[-1]

    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        sheet = None
        try:   # 통합 문서의 첫 번째 시트 위치 찾기
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            first = next(e for e in wb.iter() if tag(e) == "sheet")
            rid = next(v for k, v in first.attrib.items() if k.endswith("}id"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            tgt = next(e.get("Target") for e in rels.iter() if e.get("Id") == rid)
            sheet = tgt.lstrip("/") if tgt.startswith("/") else posixpath.normpath(posixpath.join("xl", tgt))
        except Exception:
            pass
        if sheet not in names:
            sheet = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))[0]
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
                shared.append("".join(t.text or "" for t in si.iter() if tag(t) == "t"))
        out = []
        for row in ET.fromstring(z.read(sheet)).iter():
            if tag(row) != "row":
                continue
            cells = {}
            auto = 0
            for c in row:
                if tag(c) != "c":
                    continue
                i = _col_no(c.get("r", "")) if c.get("r") else auto
                auto = i + 1
                t = c.get("t", "n")
                v = next((x.text for x in c if tag(x) == "v"), None)
                if t == "s" and v is not None:
                    val = shared[int(v)] if int(v) < len(shared) else ""
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter() if tag(x) == "t")
                elif t == "b":
                    val = "TRUE" if v == "1" else "FALSE"
                elif t == "n" and v is not None:
                    try:
                        f = float(v)
                        val = int(f) if f.is_integer() else f
                    except ValueError:
                        val = v
                else:
                    val = v
                cells[i] = _cell(val)
            r_i = int(row.get("r")) - 1 if row.get("r") else len(out)
            while len(out) < r_i:
                out.append([])
            out.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
        return out


def _rows_xlsx(path):
    try:
        return _rows_xlsx_raw(path)
    except Exception:
        pass
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    out = [[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
    wb.close()
    return out


def _rows_xls(path):
    import xlrd
    book = xlrd.open_workbook(path, formatting_info=False, on_demand=True)
    sh = book.sheet_by_index(0)
    return [[_cell(sh.cell_value(r, c)) for c in range(sh.ncols)] for r in range(sh.nrows)]


class _TableParser:
    """HTML 표(엑셀로 저장된 웹 표) → 줄 목록"""

    def __init__(self, text):
        self.rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, flags=re.S | re.I):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)
            self.rows.append([html.unescape(re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip() for c in cells])


def _rows_html(raw):
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "ignore")
    return _TableParser(text).rows


def _rows_csv(raw):
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "ignore")
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]


def read_table(path):
    path = Path(path)
    raw = path.read_bytes()
    head = raw[:512].lstrip().lower()
    if head.startswith(b"<") or b"<table" in raw[:4096].lower():
        return _rows_html(raw)            # 확장자는 xls 지만 실제로는 웹 표
    if raw[:2] == b"PK":
        return _rows_xlsx(path)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return _rows_xls(path)
    if path.suffix.lower() in (".csv", ".txt"):
        return _rows_csv(raw)
    raise ValueError("읽을 수 없는 파일 형식입니다 (.xlsx · .xls · .csv)")


# ---------------------------------------------------------------- 매입정보 나누기
_ROUND = re.compile(r"(\d{1,3})\s*(?:차|회차)")


def split_info(info):
    """'A카드 04차' → ('A카드', '4').  차수가 없으면 ('D은행', '')"""
    s = str(info or "").strip()
    m = None
    for m in _ROUND.finditer(s):
        pass
    if not m:
        return s, ""
    rd = str(int(m.group(1)))
    sep = "\\s_\\-·/"
    before = re.sub(f"[{sep}(\\[]+$", "", s[:m.start()]).strip()
    after = re.sub(f"^[{sep})\\]]+|[{sep}]+$", "", s[m.end():]).strip()
    co = (before + " " + after).strip()
    co = re.sub(r"[\(\[]\s*[\)\]]", " ", co)            # 차수를 뺀 뒤 남은 빈 괄호
    co = re.sub(r"^[\s_\-·/]+|[\s_\-·/(\[]+$", "", co).strip()
    return co, rd


def _amount(v):
    s = re.sub(r"[^\d\-]", "", str(v or ""))
    try:
        return int(s) if s not in ("", "-") else None
    except ValueError:
        return None


# ---------------------------------------------------------------- 리스트 → 건
FIELDS = [("lk", "법조치키"), ("dk", "채무자키"), ("name", "채무자명"), ("info", "매입정보"),
          ("appr", "결재상태"), ("amt", "청구금액")]


def _names(v):
    """칸 이름 설정은 글자 하나 또는 여러 개(예전에 고른 이름들)"""
    vs = v if isinstance(v, (list, tuple)) else [v]
    return [_norm(x) for x in vs if _norm(x)]


def _find_header(table, cols):
    """법조치키·채무자키 칸이 모두 있는 줄 → (줄 번호, {칸: 열 번호})"""
    for i, r in enumerate(table[:40]):
        names = [_norm(c) for c in r]
        idx = {}
        for k, v in cols.items():
            for n in _names(v):
                if n in names:
                    idx[k] = names.index(n)
                    break
        if "lk" in idx and "dk" in idx:
            return i, idx
    return None, {}


def inspect(path, cols=None):
    """칸을 직접 고르는 창에 쓸 자료: 머리글 후보 줄, 칸 이름, 예시 값"""
    cols = {**DEFAULT_COLS, **(cols or {})}
    table = read_table(path)
    hdr, idx = _find_header(table, cols)
    if hdr is None:   # 글자가 가장 많이 든 줄을 머리글로 짐작
        best = -1
        for i, r in enumerate(table[:40]):
            n = sum(1 for c in r if c and not re.fullmatch(r"[\d,.\-]+", c))
            if n > best:
                best, hdr = n, i
        hdr = hdr or 0
    return {"table": [r[:60] for r in table[:40]], "header_row": hdr, "idx": idx, "rows": len(table)}


def load(path, cols=None, header_row=None, idx=None):
    """idx 를 주면 그 열 번호를 그대로 쓴다 (사람이 고른 칸). -1/None = 그 칸 없음"""
    cols = {**DEFAULT_COLS, **(cols or {})}
    table = read_table(path)
    if idx is not None and header_row is not None:
        hdr_i = int(header_row)
        idx = {k: int(v) for k, v in idx.items() if v is not None and int(v) >= 0}
    else:
        hdr_i, idx = _find_header(table, cols)
        if hdr_i is None:
            raise ValueError("머리글에서 법조치키·채무자키 칸을 찾지 못했습니다")
    if "lk" not in idx or "dk" not in idx:
        raise ValueError("법조치키·채무자키 칸은 꼭 골라야 합니다")
    head = table[hdr_i] if hdr_i < len(table) else []
    missing = [lab for k, lab in FIELDS if k not in idx]
    items = []
    for r in table[hdr_i + 1:]:
        get = lambda k: (r[idx[k]] if k in idx and idx[k] < len(r) else "").strip()  # noqa: E731
        lk, dk = get("lk"), get("dk")
        if not lk and not dk:
            continue
        info = get("info")
        co, rd = split_info(info)
        # raw: 리스트의 모든 칸(머리글 → 값) — 분석 화면에서 담당자·접수유형 등 어떤 칸으로든 나눠 보려고
        raw = {_cell(h): _cell(r[i]) for i, h in enumerate(head) if _cell(h) and i < len(r)}
        items.append({"lk": lk, "dk": dk, "name": get("name"), "info": info, "co": co, "rd": rd,
                      "appr": get("appr") if "appr" in idx else None, "amt": _amount(get("amt")), "raw": raw})
    return {"items": items, "missing_cols": missing, "header_row": hdr_i + 1,
            "used": {k: (head[i] if i < len(head) else "") for k, i in idx.items()}}
