# -*- coding: utf-8 -*-
"""KCB 신용정보 PDF 에서 「카드 개설정보」 표만 읽는다.

읽는 순서
  1) 글자마다 위치를 받아(pypdfium2) 줄 → 칸(글자 사이가 넓게 벌어진 곳)으로 묶는다.
  2) 「카드 개설」 글자가 든 줄부터 다음 제목 줄 전까지가 그 표다 (다음 쪽으로 이어져도 따라감).
  3) 표 머리글(기관·카드종류·개설일자)이 있으면 그 칸 위치로 값을 나눈다.
     머리글을 못 찾으면 모양으로 나눈다: 날짜 = 개설일자, 신용·체크 같은 말 = 카드종류, 나머지 글 = 기관1·기관2.
  4) 날짜가 있는 줄만 카드 한 장. 긴 기관 이름이 다음 줄로 넘어간 것은 앞 줄에 붙인다.

글자 없는 PDF(스캔 그림)는 읽지 않고 「글자 없음」으로 돌려준다.
"""
import re
from dataclasses import dataclass, field

DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*[.\-/년]\s*(\d{1,2})(?:\s*[.\-/월]\s*(\d{1,2})\s*일?)?(?!\d)")
DATE8_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(\d{2})(\d{2})(?!\d)")
CARD_TYPE_RE = re.compile(r"(신용|체크|직불|선불|하이브리드|법인|개인|기업|가족|복지|기프트|선불|후불|비씨|BC|일반)")
SECTION_RE = re.compile(r"카드\s*개\s*설")
PAGE_MARK_RE = re.compile(r"(조회서|조회일|출력일|발급일|발행일|인쇄일|페이지|[Pp]age|\d+/\d+쪽)")
NUM_ONLY_RE = re.compile(r"^[\d\s.,()\-]+$")


@dataclass
class Cell:
    x0: float
    x1: float
    text: str
    score: float = 1.0      # OCR 신뢰도 (글자 PDF 는 1)

    @property
    def xc(self):
        return (self.x0 + self.x1) / 2


@dataclass
class Line:
    page: int
    y: float          # 위에서부터 (작을수록 위)
    h: float
    cells: list = field(default_factory=list)

    @property
    def text(self):
        return " ".join(c.text for c in self.cells)

    @property
    def flat(self):
        return re.sub(r"\s+", "", self.text)


def find_date(text):
    """글에서 날짜 하나 → ('2024-03-15', 정밀도 'day'|'month') / 없으면 None"""
    t = text.strip()
    m = DATE8_RE.search(t)
    if m:
        y, mo, d = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", "day"
    m = DATE_RE.search(t)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            return None
        if m.group(3):
            d = int(m.group(3))
            if 1 <= d <= 31:
                return f"{y:04d}-{mo:02d}-{d:02d}", "day"
            return None
        return f"{y:04d}-{mo:02d}", "month"
    return None


# ---------------------------------------------------------------- 글자 → 줄·칸
def read_lines(path):
    """PDF → (줄 목록, 쪽 수, 글자 수)."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    lines, total = [], 0
    try:
        for pno in range(len(pdf)):
            page = pdf[pno]
            ph = page.get_height()
            tp = page.get_textpage()
            chars = []
            for i in range(tp.count_chars()):
                ch = tp.get_text_range(i, 1)
                if not ch or ch in "\r\n":
                    continue
                l, b, r, t = tp.get_charbox(i, loose=True)
                if r - l <= 0 and ch.strip():
                    continue
                chars.append((ch, l, ph - t, r, ph - b))   # 위에서부터 y
            total += sum(1 for c in chars if c[0].strip())
            lines.extend(_group(chars, pno + 1))
            tp.close()
            page.close()
        return lines, len(pdf), total
    finally:
        pdf.close()


def _group(chars, pno):
    """글자 → 줄(세로 가운데가 가까운 것끼리) → 칸(가로 틈이 넓은 곳에서 끊음)."""
    vis = [c for c in chars if c[0].strip()]
    if not vis:
        return []
    vis.sort(key=lambda c: ((c[2] + c[4]) / 2, c[1]))
    rows = []
    for c in vis:
        yc, h = (c[2] + c[4]) / 2, max(c[4] - c[2], 1.0)
        if rows and abs(rows[-1]["yc"] - yc) <= max(rows[-1]["h"], h) * 0.45:
            rows[-1]["cs"].append(c)
            n = len(rows[-1]["cs"])
            rows[-1]["yc"] += (yc - rows[-1]["yc"]) / n
            rows[-1]["h"] = max(rows[-1]["h"], h)
        else:
            rows.append({"yc": yc, "h": h, "cs": [c]})
    out = []
    for r in rows:
        cs = sorted(r["cs"], key=lambda c: c[1])
        widths = sorted(c[3] - c[1] for c in cs)
        em = max(widths[len(widths) // 2], r["h"] * 0.5)
        cells, cur = [], None
        for ch, l, t, rr, b in cs:
            if cur and l - cur["x1"] <= em * 1.6:
                if l - cur["x1"] > em * 0.2:
                    cur["t"] += " "
                cur["t"] += ch
                cur["x1"] = max(cur["x1"], rr)
            else:
                if cur:
                    cells.append(Cell(cur["x0"], cur["x1"], cur["t"]))
                cur = {"x0": l, "x1": rr, "t": ch}
        if cur:
            cells.append(Cell(cur["x0"], cur["x1"], cur["t"]))
        out.append(Line(pno, r["yc"], r["h"], cells))
    return out


# ---------------------------------------------------------------- 표 찾기
def _is_header(line):
    f = line.flat
    return "개설" in f and ("기관" in f or "종류" in f or "카드" in f) and not find_date(line.text)


def _is_stop(line):
    """다음 표 제목인가 — 날짜가 없고, 번호·기호로 시작하거나 「…정보/내역/현황」으로 끝나는 짧은 줄"""
    if find_date(line.text):
        return False
    f = line.flat
    if SECTION_RE.search(f):
        return False            # 같은 표 제목이 다음 쪽에 다시 나온 것 (계속)
    if any(k in f for k in ("조회서", "페이지", "page", "Page")):
        return False
    if re.match(r"^(\d{1,2}[.)]|[IVX]+[.)]|[■□▶▷●○◆◇◎※\[【<〈])", f) and len(f) <= 40:
        return True
    return len(f) <= 30 and bool(re.search(r"(정보|내역|현황)\)?$", f))


def _header_map(hlines):
    """머리글 줄(1~2줄) → [(x0, x1, 이름)] 이름 = 기관1·기관2·종류·개설·기타"""
    cols = []
    if not hlines:
        return cols
    main = hlines[0]
    sub = hlines[1] if len(hlines) > 1 else None
    mc = main.cells
    for j, c in enumerate(mc):
        f = re.sub(r"\s+", "", c.text)
        lo = mc[j - 1].x1 if j > 0 else -1e9          # 앞 머리글 칸 끝 ~ 뒤 머리글 칸 시작 사이의 아랫줄 칸
        hi = mc[j + 1].x0 if j + 1 < len(mc) else 1e9
        subs = [s for s in sub.cells if lo < s.xc < hi] if sub else []
        if "기관" in f and len(subs) >= 2:
            for i, s in enumerate(subs[:2]):
                cols.append([s.x0, s.x1, f"기관{i + 1}", re.sub(r"\s+", "", s.text)])
            continue
        if "기관" in f:
            m = re.search(r"기관\D*([12])", f)
            cols.append([c.x0, c.x1, f"기관{m.group(1)}" if m else "기관", f])
        elif "종류" in f or f in ("카드구분", "구분", "카드명"):
            cols.append([c.x0, c.x1, "종류", f])
        elif "개설" in f or "발급" in f:
            cols.append([c.x0, c.x1, "개설", f])
        else:
            cols.append([c.x0, c.x1, "기타", f])
    # 「기관」 이름 칸이 둘이면 앞에서부터 기관1·기관2
    gi = [c for c in cols if c[2] == "기관"]
    if gi:
        named = {c[2] for c in cols}
        for i, c in enumerate(gi):
            want = f"기관{i + 1}"
            c[2] = want if want not in named else "기타"
    return [tuple(c) for c in cols]


def _assign(cells, cols):
    """칸 → 머리글 칸(가로로 가장 많이 겹치거나 가장 가까운 것)"""
    out = {}
    for c in cells:
        best, score = None, None
        for x0, x1, name, _ in cols:
            ov = min(c.x1, x1) - max(c.x0, x0)
            dist = abs(c.xc - (x0 + x1) / 2)
            s = (ov > 0, ov, -dist)
            if score is None or s > score:
                best, score = name, s
        out.setdefault(best, []).append(c.text.strip())
    return {k: " ".join(v) for k, v in out.items()}


def _shape_split(cells):
    """머리글 없이 모양으로: 날짜·카드종류·기관 글"""
    rec = {"기관1": "", "기관2": "", "종류": "", "개설": ""}
    texts = []
    for c in cells:
        t = c.text.strip()
        if not rec["개설"] and find_date(t):
            rec["개설"] = t
            continue
        if find_date(t) or NUM_ONLY_RE.match(t):
            continue
        texts.append(t)
    # 카드종류: 짧고 신용·체크 같은 말이 든 칸 (뒤쪽 것을 고름 — 기관 이름은 보통 앞)
    for t in reversed(texts):
        if len(t) <= 12 and re.match(r"^(신용|체크|직불|선불|하이브리드|법인|개인|기업|가족|복지|기프트|후불|일반)", re.sub(r"\s", "", t)):
            rec["종류"] = t
            texts.remove(t)
            break
    if len(texts) >= 1:
        rec["기관1"] = texts[0]
    if len(texts) >= 2:
        rec["기관2"] = texts[1]
    if len(texts) >= 3:
        rec["기관2"] = " ".join(texts[1:])
    return rec


def _parse(lines):
    """줄 목록 → (카드 줄들, 머리글 줄들, 표를 찾았나, 표가 끝났나)"""
    start = next((i for i, ln in enumerate(lines) if SECTION_RE.search(ln.flat) and not find_date(ln.text)), None)
    if start is None:
        return [], [], False, False
    rows, hlines, cols, last, ended = [], [], [], None, False
    i = start + 1
    while i < len(lines):
        ln = lines[i]
        if _is_stop(ln):
            ended = True
            break
        if _is_header(ln):
            if not cols:
                hlines = [ln]
                nxt = lines[i + 1] if i + 1 < len(lines) else None
                if nxt and nxt.page == ln.page and not find_date(nxt.text) and not _is_stop(nxt) \
                        and not _is_header(nxt) and nxt.y - ln.y < ln.h * 2.6 and len(nxt.cells) >= 2 \
                        and not any(CARD_TYPE_RE.search(c.text) for c in nxt.cells):
                    hlines.append(nxt)
                    i += 1
                cols = _header_map(hlines)
            i += 1
            continue
        if PAGE_MARK_RE.search(ln.flat):     # 쪽마다 붙는 머리말·꼬리말 (조회일 날짜를 카드로 읽지 않게)
            i += 1
            continue
        d = find_date(ln.text)
        if d and len(ln.cells) >= 2:
            if cols and any(c[2] == "개설" for c in cols):
                got = _assign(ln.cells, cols)
                rec = {"기관1": got.get("기관1", ""), "기관2": got.get("기관2", ""),
                       "종류": got.get("종류", ""), "개설": got.get("개설", "")}
                if not find_date(rec["개설"]):   # 칸이 어긋나면 모양으로
                    rec = _shape_split(ln.cells)
            else:
                rec = _shape_split(ln.cells)
            od = find_date(rec["개설"]) or d
            score = min((c.score for c in ln.cells), default=1.0)
            row = {"기관1": rec["기관1"].strip(), "기관2": rec["기관2"].strip(), "카드종류": rec["종류"].strip(),
                   "개설일자": od[0], "개설정밀도": od[1], "쪽": ln.page, "원문": ln.text, "신뢰도": round(score, 3)}
            rows.append(row)
            last = (ln, row)
        elif last and ln.page == last[0].page and 0 < ln.y - last[0].y < last[0].h * 2.2 and len(ln.flat) <= 30:
            # 긴 기관 이름이 아랫줄로 넘어간 것
            if cols:
                got = _assign(ln.cells, cols)
                for k, name in (("기관1", "기관1"), ("기관2", "기관2"), ("종류", "카드종류")):
                    if got.get(k):
                        last[1][name] = (last[1][name] + got[k]).strip()
            else:
                last[1]["기관1"] = (last[1]["기관1"] + ln.flat).strip()
            last[1]["원문"] += " / " + ln.text
            last = (ln, last[1])
        i += 1
    return rows, hlines, True, ended


# ---------------------------------------------------------------- 그림 PDF (OCR)
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "l": "1", "I": "1", "|": "1", "i": "1",
                            "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "g": "9", "b": "6", "T": "7"})


def _ocr_fix(t):
    """OCR 이 자주 틀리는 모양 바로잡기 — 날짜 칸의 O→0 · l→1, 「체크카드」·「(카드)」 꼬리"""
    s = t.strip()
    flat = re.sub(r"\s", "", s)
    if 6 <= len(flat) <= 12 and sum(ch.isdigit() for ch in flat) >= len(flat) - 3 and flat[:2] in ("19", "20", "2O", "2o"):
        fixed = flat.translate(_DIGIT_FIX)
        if fixed.isdigit() or re.fullmatch(r"[\d.\-/]+", fixed):
            return fixed
    s = re.sub(r"[게괴]\s*설", "개설", s)          # 「게설일자」 → 「개설일자」
    flat = re.sub(r"\s", "", s)
    if re.fullmatch(r"(체|제|채)(크|그)카(드|트)", flat):
        return "체크카드"
    if re.fullmatch(r"신(용|웅)카(드|트)", flat):
        return "신용카드"
    s = re.sub(r"\(\s*카\s*[드트]\s*\)?\s*$|\(?\s*카\s*[드트]\s*\)\s*$", "(카드)", s) if re.search(r"[(（)）]", s) else s
    return s


def _ocr_page_lines(page, pno):
    from core import ocr
    segs = sorted(ocr.page_segments(page), key=lambda g: ((g[1] + g[3]) / 2, g[0]))
    rows = []
    for g in segs:
        yc, h = (g[1] + g[3]) / 2, max(g[3] - g[1], 1.0)
        if rows and abs(rows[-1]["yc"] - yc) <= max(rows[-1]["h"], h) * 0.5:
            rows[-1]["gs"].append(g)
            rows[-1]["h"] = max(rows[-1]["h"], h)
        else:
            rows.append({"yc": yc, "h": h, "gs": [g]})
    out = []
    for r in rows:
        cells = []
        for g in sorted(r["gs"], key=lambda g: g[0]):
            if cells and g[0] - cells[-1].x1 <= r["h"] * 0.8:     # 한 칸 안의 낱말 조각
                c = cells[-1]
                c.text += " " + g[4]
                c.x1 = max(c.x1, g[2])
                c.score = min(c.score, g[5])
            else:
                cells.append(Cell(g[0], g[2], g[4], g[5]))
        for c in cells:
            c.text = _ocr_fix(c.text)
        out.append(Line(pno, r["yc"], r["h"], cells))
    return out


def _ocr_lines(path):
    """그림 PDF: 쪽마다 OCR 해 줄을 모으다가, 카드 개설정보 표가 끝나면 남은 쪽은 읽지 않는다"""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    lines = []
    try:
        for pno in range(len(pdf)):
            page = pdf[pno]
            lines.extend(_ocr_page_lines(page, pno + 1))
            page.close()
            _, _, found, ended = _parse(lines)
            if found and ended:
                break
        return lines, len(pdf)
    finally:
        pdf.close()


def extract_cards(path):
    """PDF 하나 → {"rows":[{기관1,기관2,카드종류,개설일자,개설정밀도,쪽,원문,신뢰도}], "problem", "pages", "header", "ocr"}
    글자 PDF 는 글자 그대로, 글자가 없거나(그림) 글자로는 표를 못 찾으면 OCR 로."""
    try:
        lines, npages, nchars = read_lines(path)
    except Exception as e:  # 깨진·암호 PDF
        return {"rows": [], "problem": f"PDF를 열지 못함 ({type(e).__name__})", "pages": 0, "header": ""}
    used_ocr = False
    rows, hlines, found, _ = _parse(lines) if nchars >= 20 else ([], [], False, False)
    if not found:
        from core import ocr
        if not ocr.available():
            why = "글자 없는 PDF (그림)" if nchars < 20 else "「카드 개설정보」 부분을 찾지 못함"
            return {"rows": [], "problem": why + " — OCR 부품이 없어 읽지 못함", "pages": npages, "header": ""}
        try:
            olines, npages = _ocr_lines(path)
        except Exception as e:
            return {"rows": [], "problem": f"OCR 실패 ({type(e).__name__}: {e})", "pages": npages, "header": ""}
        used_ocr = True
        rows, hlines, found, _ = _parse(olines)
        if not found:
            return {"rows": [], "problem": "「카드 개설정보」 부분을 찾지 못함 (OCR 로도)", "pages": npages, "header": "", "ocr": True}
    for r in rows:
        r["OCR"] = used_ocr
    header = " | ".join(h.text for h in hlines)
    # 표는 있는데 줄이 없으면 「개설 내역 없음」 — 문제가 아니라 대상이 없는 것
    return {"rows": rows, "problem": None, "pages": npages, "header": header, "empty": not rows, "ocr": used_ocr}


def dump_text(path):
    """확인용: PDF 글자를 줄·칸 그대로 (사용자에게 받은 PDF 모양 맞출 때)"""
    lines, _, n = read_lines(path)
    head = ""
    if n < 20 or not _parse(lines)[2]:
        from core import ocr
        if ocr.available():
            lines, _ = _ocr_lines(path)
            head = "(글자 없는 PDF — OCR 로 읽은 글자 · 뒤 숫자는 신뢰도)\n"
            return head + "\n".join(f"[{ln.page}쪽 y{ln.y:6.1f}] " + " ┃ ".join(f"{c.text} ({c.score:.2f})" for c in ln.cells) for ln in lines)
    return "\n".join(f"[{ln.page}쪽 y{ln.y:6.1f}] " + " ┃ ".join(c.text for c in ln.cells) for ln in lines)
