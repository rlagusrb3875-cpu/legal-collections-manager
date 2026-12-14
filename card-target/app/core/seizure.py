# -*- coding: utf-8 -*-
"""압류추심 원자료(엑셀) — 양식 만들기 · 읽기.

양식: 한 줄에 제3채무자 하나.  채무자키 | 신청일자 | 제3채무자 | 사건번호(선택) | 비고(선택)
같은 신청(채무자키+신청일자)의 제3채무자가 여러 곳이면 줄을 여러 개.
한 칸에 「신한카드, 삼성카드」처럼 쉼표·줄바꿈으로 여러 곳을 써도 나눠 읽는다.
머리글 이름은 비슷하면 알아본다 (채무자번호 · 신청일 · 접수일자 · 제3채무자명 …).
신청한 적 없는 채무자는 제3채무자 칸에 「없음」(신청일자 비움) — 이력 없음과 자료 누락을 나누려고 (v1.2.0).
파일은 디스크에 두지 않고 메모리(바이트)로 받아 읽는다.
"""
import datetime as dt
import re

COLS = {
    "채무자키": ("채무자키", "채무자번호", "채무자코드", "채무자id", "키"),
    "신청일자": ("신청일자", "신청일", "접수일자", "접수일", "압류신청일", "신청날짜"),
    "제3채무자": ("제3채무자", "제3채무자명", "제삼채무자", "제3채무자이름", "제3채무자(기관)", "기관명"),
    "사건번호": ("사건번호", "사건"),
}


def _norm_head(v):
    return re.sub(r"[\s_·]", "", str(v or "")).lower()


def to_date(v):
    """엑셀 칸 값 → 'YYYY-MM-DD' / None"""
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, dt.date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        n = int(v)
        if 19000101 <= n <= 21001231:
            s = str(n)
            return _ok(int(s[:4]), int(s[4:6]), int(s[6:]))
        if 1 < n < 80000:   # 엑셀 날짜 일련번호
            return (dt.date(1899, 12, 30) + dt.timedelta(days=n)).strftime("%Y-%m-%d")
        return None
    s = str(v).strip()
    m = re.match(r"^((?:19|20)\d{2})(\d{2})(\d{2})$", s)
    if m:
        return _ok(*map(int, m.groups()))
    m = re.search(r"((?:19|20)\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", s)
    if m:
        return _ok(*map(int, m.groups()))
    return None


def _ok(y, m, d):
    try:
        return dt.date(y, m, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def make_template(path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "압류추심 원자료"
    heads = ["채무자키", "신청일자", "제3채무자", "사건번호", "비고"]
    ws.append(heads)
    fill = PatternFill("solid", fgColor="1F3A68")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fill
        c.alignment = Alignment(horizontal="center")
    for col, w in zip("ABCDE", (16, 14, 28, 20, 24)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    g = wb.create_sheet("쓰는 법")
    tips = [
        "압류추심 원자료 쓰는 법",
        "",
        "1. 「압류추심 원자료」 시트에 한 줄에 제3채무자 하나씩 씁니다.",
        "2. 같은 신청(같은 채무자키 · 같은 신청일자)에 제3채무자가 여러 곳이면 줄을 여러 개 씁니다.",
        "3. 신청이 여러 번이면 신청일자만 달리해서 계속 아래로 붙입니다.",
        "4. 신청일자는 2025-03-10 · 2025.03.10 · 20250310 모두 됩니다.",
        "5. 사건번호 · 비고는 비워도 됩니다 (결과 엑셀에 그대로 옮겨 적음).",
        "★ 압류추심을 한 번도 신청하지 않은 채무자는 채무자키만 쓰고 제3채무자 칸에 「없음」이라고 씁니다 (신청일자는 비움).",
        "   원자료에 없는 채무자는 「이력이 없는 것」인지 「자료가 빠진 것」인지 알 수 없어 결과가 「확인 필요」로 나옵니다.",
        "6. 다른 프로그램에서 받은 엑셀도 머리글이 채무자키 · 신청일자 · 제3채무자(또는 비슷한 이름)면 그대로 넣을 수 있습니다.",
        "",
        "예)",
        "채무자키\t신청일자\t제3채무자",
        "12345678\t2025-03-10\t신한카드 주식회사",
        "12345678\t2025-03-10\t주식회사 국민은행",
        "12345678\t2026-01-20\t삼성카드 주식회사",
        "87654321\t\t없음",
    ]
    for t in tips:
        g.append(t.split("\t"))
    g["A1"].font = Font(bold=True, size=13)
    g.column_dimensions["A"].width = 18
    g.column_dimensions["B"].width = 14
    g.column_dimensions["C"].width = 24
    wb.save(path)


def _rows_from_file(path, data=None):
    """path = 파일 이름(확장자로 종류 판단). data 가 있으면 디스크를 쓰지 않고 그 바이트를 읽음"""
    import io
    low = path.lower()
    if low.endswith(".csv"):
        import csv
        raw = data if data is not None else open(path, "rb").read()
        for enc in ("utf-8-sig", "cp949"):
            try:
                return [("csv", list(csv.reader(io.StringIO(raw.decode(enc), newline=""))))]
            except UnicodeDecodeError:
                continue
        raise ValueError("CSV 글자 모양(인코딩)을 알 수 없음")
    if low.endswith(".xls"):
        raise ValueError("옛 엑셀(.xls)은 못 읽습니다 — 엑셀에서 .xlsx 로 다시 저장해 주세요")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data) if data is not None else path, read_only=True, data_only=True)
    try:
        return [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
    finally:
        wb.close()


def _find_header(rows):
    for i, r in enumerate(rows[:15]):
        heads = [_norm_head(v) for v in r]
        idx = {}
        for key, names in COLS.items():
            for j, h in enumerate(heads):
                if h and any(h == _norm_head(n) for n in names):
                    idx.setdefault(key, j)
        if {"채무자키", "신청일자", "제3채무자"} <= set(idx):
            return i, idx
    return None, None


NONE_WORDS = {"없음", "이력없음", "신청없음", "신청이력없음", "해당없음", "-"}


def read_seizures(path, data=None):
    """→ {"apps": {채무자키: [{"신청일자", "제3채무자":[…], "사건번호"}]}, "none": [신청 이력 없음 채무자키],
          "bad_keys": [못 읽은 줄이 있는 채무자키], "lines": n, "problems": [..], "sheet"}"""
    problems = []
    for title, rows in _rows_from_file(path, data):
        hi, idx = _find_header(rows)
        if hi is None:
            continue
        apps, n, none, bad = {}, 0, set(), set()
        for rno, r in enumerate(rows[hi + 1:], hi + 2):
            def get(k):
                j = idx.get(k)
                return r[j] if j is not None and j < len(r) else None
            key, date_v, tp = get("채무자키"), get("신청일자"), get("제3채무자")
            if all(v in (None, "") for v in (key, date_v, tp)):
                continue
            key = _key_text(key)
            d = to_date(date_v)
            names = [x.strip() for x in re.split(r"[,\n;，]+", str(tp or "")) if x.strip()]
            if key and names and all(re.sub(r"\s", "", x) in NONE_WORDS for x in names):
                none.add(key)       # 「신청 이력 없음」으로 적은 채무자
                continue
            if not key or not d or not names:
                if key:
                    bad.add(key)
                miss = [w for w, ok in (("채무자키", key), ("신청일자", d), ("제3채무자", names)) if not ok]
                problems.append(f"{title} {rno}행: {'·'.join(miss)} 없음/알 수 없음 — 건너뜀")
                continue
            n += 1
            lst = apps.setdefault(key, [])
            app = next((a for a in lst if a["신청일자"] == d), None)
            if not app:
                app = {"신청일자": d, "제3채무자": [], "사건번호": ""}
                lst.append(app)
            for nm in names:
                if nm not in app["제3채무자"]:
                    app["제3채무자"].append(nm)
            case = get("사건번호")
            if case and str(case).strip() not in app["사건번호"]:
                app["사건번호"] = (app["사건번호"] + ", " + str(case).strip()).strip(", ")
        for lst in apps.values():
            lst.sort(key=lambda a: a["신청일자"])
        return {"apps": apps, "none": sorted(none - set(apps)), "bad_keys": sorted(bad),
                "lines": n, "problems": problems, "sheet": title}
    raise ValueError("머리글(채무자키 · 신청일자 · 제3채무자)이 있는 시트를 찾지 못했습니다")


def _key_text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()
