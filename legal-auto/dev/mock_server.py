# -*- coding: utf-8 -*-
"""가짜 전산 화면 (개발·시험용). 실제 개인정보 없음 — 모든 값은 지어낸 것.

  python dev/mock_server.py 8765
  http://127.0.0.1:8765/case?key=1001   (1001: 다운로드로 받기 / 1002: 다운로드가 깨져 미리보기로 받기)
"""
import html
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import fitz

FONT = next((p for p in ("/System/Library/Fonts/AppleSDGothicNeo.ttc",               # macOS
                         r"C:\Windows\Fonts\malgun.ttf",                          # Windows
                         "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",         # Linux (fonts-nanum)
                         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")  # Linux (fonts-noto-cjk)
             if Path(p).exists()), None)

CASES = {
    "1001": dict(name="홍길동", rrn="800101-1234567", addr="서울특별시 강남구 테헤란로 123, 101동 202호 (역삼동)",
                 barcode="1234-5678-9012-3456", court="서울중앙지방법원", claim="12,345,678", fee="35,000",
                 total="12,380,678", principal="12,345,678", sum_="12,380,678", detail="예금",
                 content="청구금 12,345,678원", doc="지급명령", req="2026-10-20",
                 thirds=[("주식회사 국민은행", "예금", "서울특별시 영등포구 국제금융로8길 26"),
                         ("주식회사 신한은행", "예금", "서울특별시 중구 세종대로9길 20")]),
    "1002": dict(name="김철수", rrn="750505-1111111", addr="부산광역시 해운대구 센텀중앙로 55, 1203호 (재송동)",
                 barcode="9999-8888-7777-6666", court="부산지방법원 동부지원", claim="5,000,000", fee="20,000",
                 total="5,020,000", principal="5,000,000", sum_="4,000,000", detail="예금",
                 content="청구금 5,000,000원", doc="", req="2026-10-21",
                 thirds=[("주식회사 하나은행", "예금", "서울특별시 중구 을지로 35"),
                         ("주식회사 하나은행", "예금", "서울특별시 중구 을지로 35")]),
}


# 화면 점검용으로 건을 더 만든다 (지어낸 이름·번호). 일부는 일부러 틀리게.
_NAMES = ["이영희", "박민수", "최지은", "정우진", "강하린", "조은비", "윤서준", "장미영", "임도윤", "한소영"]
_ADDRS = [("서울특별시 서초구 반포대로 58, 3층 (서초동)", "서울중앙지방법원"), ("부산광역시 남구 수영로 123, 105동 1203호 (대연동)", "부산지방법원"),
          ("대구광역시 수성구 동대구로 364 (범어동)", "대구지방법원"), ("인천광역시 남동구 정각로 29 (구월동)", "인천지방법원"),
          ("경기도 수원시 영통구 광교중앙로 140", "수원지방법원")]
for _i, _n in enumerate(_NAMES):
    _k = str(1003 + _i)
    _a, _c = _ADDRS[_i % len(_ADDRS)]
    _claim = 3_000_000 + _i * 1_234_500
    _case = dict(name=_n, rrn=f"{80 + _i % 15:02d}0{1 + _i % 9}1{_i % 3}-{1 + _i % 2}{_i:06d}", addr=_a,
                 barcode=f"{4000 + _i}-{5100 + _i}-{6200 + _i}-{7300 + _i}", court=_c, claim=f"{_claim:,}", fee="30,000",
                 total=f"{_claim + 30000:,}", principal=f"{_claim:,}", sum_=f"{_claim + 30000:,}", detail="예금",
                 content=f"청구금 {_claim:,}원", doc="지급명령", req="2026-10-22",
                 thirds=[("주식회사 우리은행", "예금", "서울특별시 중구 소공로 51"), ("농협은행 주식회사", "예금", "서울특별시 중구 통일로 120")])
    if _i == 1:
        _case["court"] = "서울남부지방법원"          # 관할법원 오류
    if _i == 2:  # 1005 대구 수성구 — 관할 세무서가 아닌 서대구세무서 (예전엔 「대구」 글자만 보고 정상)
        _case["detail"] = "예금+세무서"
        _case["thirds"].append(("대한민국(소관:서대구세무서)", "세무서", "대구 수성구 동대구로 366 (범어동, 대구광역공소청)"))
    if _i == 7:  # 1010 대구 수성구 — 맞는 수성세무서
        _case["detail"] = "예금+세무서"
        _case["thirds"].append(("대한민국(소관:수성세무서)", "세무서", "대구 수성구 동대구로 366 (범어동, 대구광역공소청)"))
    if _i == 3:
        _case["doc_barcode"] = "4003-5103-6203-9999"  # 정본 바코드가 전산과 다름
    if _i == 4:
        _case["sum_"] = f"{_claim - 800000:,}"       # 일부금
    if _i == 6:
        _case["doc"] = ""                             # 집행권원 서류명 미선택
        _case["thirds"].append(("주식회사 우리은행", "예금", "서울특별시 중구 소공로 51"))
    if _i == 8:
        _case["fee"], _case["doc_fee"] = "25,000", "30,000"  # 독촉비용 다름
    if _i == 9:
        _case["apportion_off"] = -1                   # 안분금액 합계가 총청구금액보다 1원 적음
    CASES[_k] = _case


# 실제 관리 사이트 모양 제3채무자 표 (real3): 칸마다 입력칸 · 「대한민국」 + 소관(드롭다운 「직접입력」 + 글자 칸) · 대표자·송달주소 입력칸 ·
# 선택 칸 · 「제3채무자 저장」 (선택한 줄만 저장 → 다시 열면 바뀐 값). 이름에 「|」가 있으면 앞 = 이름 칸, 뒤 = 소관 칸
_REP = "위 법률상 대표자 법무부장관 이용철"
for _k, _gov in (("2001", ("대한민국|서대구세무서", "세무서", "대구시 수성구 동대구로 366 (대구광역공소청)")),
                 ("2002", ("대한민국|과학기술정보통신부 우정사업본부", "예금", "대구시 수성구 동대구로 363 (대구광역공소청)"))):
    _c = dict(CASES["1005"])
    _c.update(name="서지호" if _k == "2001" else "문가영", real3=True, detail="예금+세무서" if _k == "2001" else "예금",
              thirds=[("주식회사 우리은행", "예금", "서울특별시 중구 소공로 51"), _gov],
              reps=["은행장 조병규", _REP])
    CASES[_k] = _c
_c = dict(CASES["1005"])
_c.update(name="배수지", real3=True, detail="예금", court="서울남부지방법원", doc_barcode="4002-5102-6202-7302", barcode="4002-5102-6202-7392",
          thirds=[("주식회사 우리은행", "예금", "서울특별시 중구 소공로 51"), ("대한민국|수성세무서", "예금", "대구시 수성구 동대구로 366 (대구광역공소청)")],
          reps=["은행장 조병규", _REP], apportion_off=-1)
CASES["2003"] = _c


def _valid_rrn(r):
    """지어낸 주민번호의 끝자리를 검증번호 규칙에 맞춘다 (엔진이 검증번호 틀린 전산 번호를 확인필요로 잡으므로)"""
    d = "".join(ch for ch in r if ch.isdigit())
    s = sum(int(a) * w for a, w in zip(d[:12], (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)))
    return r[:-1] + str((11 - s % 11) % 10)


for _case in CASES.values():
    _case["rrn"] = _valid_rrn(_case["rrn"])


SCANNED ={("1003", "jeongbon"): "옅음", ("1008", "chobon"): "흐림"}  # 흐린 스캔본으로 줄 건


# ── 이자 시나리오 (정본 이자 문구 여러 형태 + 전산 청구내용 계산식) ──
import calendar as _cal
import datetime as _dt


def _d(s):
    return _dt.date.fromisoformat(s)


def _calc(principal, rate, start, end):
    """이자계산기 규칙: 양편 넣기, 원금×이율×일수/365(윤년 366), 원 미만 절사"""
    total, days, d = 0.0, 0, start
    while d <= end:
        seg_end = min(end, _dt.date(d.year, 12, 31))
        n = (seg_end - d).days + 1
        total += principal * rate / 100 * n / (366 if _cal.isleap(d.year) else 365)
        days += n
        d = seg_end + _dt.timedelta(days=1)
    return int(total + 1e-6), days


def _num(s):
    return int(str(s).replace(",", ""))


# key: (정본 문구 형태, [(원금 비율, 이율, 시작, 끝(None=승인요청일))], 전산 조정)
INTEREST = {
    "1001": ("및이에", [(1.0, 12, "2025-01-01", None)], {}),
    "1003": ("위금원중", [(1.0, 15, "2025-03-01", None)], {}),
    "1004": ("두구간", [(1.0, 5, "2025-01-01", "2025-06-30"), (1.0, 12, "2025-07-01", None)], {}),
    "1005": ("할푼", [(1.0, 24, "2025-02-01", None)], {}),
    "1006": ("100분의", [(1.0, 15, "2025-04-01", None)], {}),
    "1007": ("그중", [(0.8, 12, "2025-05-01", None)], {}),
    "1008": ("및이에", [(1.0, 12, "2025-01-15", None)], {}),
    "1009": ("없음", [(1.0, 12, "2025-01-01", None)], {"jeongbon_none": True}),   # 정본엔 이자 없는데 전산에 이자 → 불일치
    "1010": ("및이에", [(1.0, 12, "2025-01-01", None)], {"plus1": True}),        # 전산 이자 1원 많음 → 계산 불일치
    "1012": ("및이에", [(1.0, 12, "2025-01-01", None)], {"start": "2024-12-01"}),  # 전산 기산일이 정본보다 빠름 → 불일치
}


def _wrap(text, n=38):
    out, line = [], ""
    for w in text.split(" "):
        if len(line) + len(w) + 1 > n and line:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    return out + ([line] if line else [])


def _ymd(d):
    return f"{d.year}. {d.month}. {d.day}."


def _apply_interest():
    for key, c in CASES.items():
        claim, fee = _num(c["claim"]), _num(c["fee"])
        style, segs, adj = INTEREST.get(key, ("없음", [], {}))
        end_default = _d(c["req"])
        items, clause = [], []
        for i, (ratio, rate, st, en) in enumerate(segs, 1):
            principal = int(claim * ratio)
            start = _d(adj.get("start", st)) if i == 1 else _d(st)
            end = _d(en) if en else end_default
            amt, days = _calc(principal, rate, start, end)
            if adj.get("plus1"):
                amt += 1
            leap = any(_cal.isleap(y) for y in range(start.year, end.year + 1))
            items.append(f"({i})({principal:,}원 X {rate}%)/365{'(366)' if leap else ''} X {days}일 = {amt:,}원 "
                         f"({start:%Y.%m.%d}~{end:%Y.%m.%d} : {days}일)")
            c.setdefault("_amts", []).append(amt)
        interest = sum(c.get("_amts", []))
        lines = [f"청구금 : {claim:,}원"]
        if items:
            lines += ["지연이자 :"] + items
        lines += [f"지연이자 합계 : {interest:,}원", "회수금 합계 : 0원", f"독촉절차비용 : {fee:,}원",
                  f"합계 : {claim + interest + fee:,}원"]
        c["content"] = "\n".join(lines)
        total = claim + interest + fee
        c["total"] = f"{total:,}"
        if key == "1002":
            c["sum_"] = f"{total - 1_020_000:,}"
        elif key == "1007":  # 일부금 청구 (실제 화면 모양: 「합계: X 원 중 일부금 Y원」, 총청구금액 = 채권잔액)
            c["sum_"] = f"{total - 830_000:,}"
            c["content"] += f" 중 일부금 {total - 830_000:,}원"
            c["total"] = c["sum_"]
        else:
            c["sum_"] = f"{total:,}"
        # 정본 청구취지 문구
        if style == "없음" or adj.get("jeongbon_none"):
            clause = [f"1. 금 {c['claim']}원"]
        else:
            s0 = segs[0]
            p0 = int(claim * s0[0])
            rate_txt = {"할푼": "연 2할 4푼", "100분의": "연 100분의 15"}.get(style, f"연 {s0[1]}%")
            if style == "두구간":
                body = (f"1. 금 {c['claim']}원 및 이에 대하여 {_ymd(_d(s0[2]))}부터 {_ymd(_d(s0[3]))}까지는 연 {s0[1]}%, "
                        f"그 다음 날부터 다 갚는 날까지는 연 {segs[1][1]}%의 각 비율로 계산한 돈")
            elif style == "위금원중":
                body = f"1. 금 {c['claim']}원 및 위 금원 중 금 {p0:,}원에 대하여 {_ymd(_d(s0[2]))}부터 다 갚는 날까지 {rate_txt}의 비율로 계산한 돈"
            elif style == "그중":
                body = f"1. 금 {c['claim']}원 및 그 중 금 {p0:,}원에 대하여 {_ymd(_d(s0[2]))}부터 다 갚는 날까지 {rate_txt}의 비율로 계산한 돈"
            elif style == "할푼":
                body = f"1. 금 {c['claim']}원 및 이에 대한 {_ymd(_d(s0[2]))}부터 완제일까지 {rate_txt}의 비율에 의한 금원"
            else:
                body = f"1. 금 {c['claim']}원 및 이에 대하여 {_ymd(_d(s0[2]))}부터 다 갚는 날까지 {rate_txt}의 비율로 계산한 돈"
            clause = _wrap(body)
        c["clause_lines"] = clause


_apply_interest()


def _pdf(lines_by_page):
    d = fitz.open()
    for lines in lines_by_page:
        p = d.new_page()
        p.insert_font(fontname="ko", fontfile=FONT)
        y = 80
        for ln in lines:
            p.insert_text((60, y), ln, fontname="ko", fontsize=10.5)
            y += 22
    return d.tobytes()


def chobon(c):
    return _pdf([["주민등록표(초본)", "", f"성명  {c['name']}   주민등록번호  {c['rrn']}", "",
                  "주소 변동 사항", "1  경기도 수원시 팔달구 효원로 1   2015-03-02 전입",
                  f"2  {c['addr']}   2021-07-15 전입"]])


def jeongbon(c):
    return _pdf([
        [f"{c['doc'] or '판결'}", "", f"채    무    자   {c['name']} ({c['rrn']})", f"   {c['addr']}", "",
         "청 구 취 지", *c.get("clause_lines", [f"1. 금 {c['claim']}원"]),
         f"※ 독촉절차 비용 {c.get('doc_fee', c['fee'])}원"],
        ["집  행  문", "", "위 정본은 피고(채무자)에 대한 강제집행을 실시하기 위하여 원고에게 내어 준다.",
         f"위변조방지 바코드  {c.get('doc_barcode', c['barcode'])}", f"{c['court']}"],
    ])


def registry(name):
    return _pdf([["등기사항전부증명서(현재사항)", f"상호  {name}", "", "발행일 2026/10/10"]])


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>법조치</title>
<style>body{{font:13px sans-serif}} table{{border-collapse:collapse;margin:8px 0}} th,td{{border:1px solid #ccc;padding:3px 6px}}</style></head>
<body><h3>압류 및 추심</h3><div>법조치 : {key}</div>
<table><tr><th>성명</th><th>주민등록번호</th><th>초본주소</th></tr>
<tr><td>{name}</td><td>{rrn}</td><td>{addr}</td></tr></table>
<table>
<tr><th>위변조바코드</th><td><input value="{barcode}"></td><th>관할법원</th><td><input value="{court}"></td></tr>
<tr><th>청구금액</th><td><input value="{claim}"></td><th>독촉비용</th><td><input value="{fee}"></td></tr>
<tr><th>총청구금액</th><td><input value="{total}"></td><th>신청원금</th><td><input value="{principal}"></td></tr>
<tr><th>청구내용</th><td><textarea>{content}</textarea></td><th>법조치세부</th><td><select><option>법원</option><option selected>{detail}</option></select></td></tr>
<tr><th>집행권원서류명</th><td><select><option value="">선택</option>{docopt}</select></td><th>신청합계</th><td><input value="{sum_}"></td></tr>
<tr><th>접수일</th><td><input value="2026-10-25"></td><th>채무자키</th><td><input value="{dkey}"></td></tr>
</table>
<h4>법조치내역</h4>
<table><tr><th>법조치키</th><th>법조치</th><th>법조치세부</th><th>승인요청일</th></tr>
<tr><td>{key}</td><td>압류및추심</td><td>{detail}</td><td>{req}</td></tr></table>
<h4>제3채무자</h4>
<table><tr><th>제3채무자명</th><th>압류구분</th><th>송달주소</th><th><input type="checkbox" checked> 안분비율</th><th><input type="checkbox"> 안분금액</th></tr>{thirds}</table>
<h4>첨부파일</h4>
<table id="files"><tr><th>파일구분</th><th>파일명</th><th></th><th></th></tr>{files}</table>
</body></html>"""


REAL_HEAD_OLD = '<tr><th>제3채무자명</th><th>압류구분</th><th>송달주소</th>'
REAL_HEAD = '<tr><th>선택</th><th>제3채무자명</th><th>압류구분</th><th>대표자송달주소</th>'
REAL_JS = """<button type="button" id="save3" onclick="save3()">제3채무자 저장</button>
<script>
function save3() {
  const rows = [...document.querySelectorAll('tr[data-i]')].filter(tr => tr.querySelector('.sel').checked).map(tr => {
    const n = [...tr.querySelectorAll('td.nm input:not([aria-hidden])')].map(i => i.value);
    const a = [...tr.querySelectorAll('td.ad input')].map(i => i.value);
    const kd = tr.querySelector('td.kd select'), am = tr.querySelector('td.am input');
    return {i: +tr.dataset.i, name: n[0], sogwan: n.length > 1 ? n[n.length - 1] : '', rep: a[0], addr: a[a.length - 1],
            kind: kd ? kd.value : null, amt: am ? am.value : null};
  });
  if (!rows.length) { alert('저장할 제3채무자를 선택하세요'); return; }
  fetch('/save3?key=' + KEY, {method: 'POST', body: JSON.stringify(rows)}).then(r => r.text()).then(t => { alert(t); location.reload(); });
}
function save1() {
  if (!confirm('수정하시겠습니까?')) return;
  const v = {barcode: document.getElementById('f_bc').value, court: document.getElementById('f_court').value, detail: document.getElementById('f_detail').value};
  fetch('/save1?key=' + KEY, {method: 'POST', body: JSON.stringify(v)}).then(r => r.text()).then(t => { alert(t); location.reload(); });
}
</script>"""


def _real_row(i, n, k, a, rep, r, m):
    nm, _, sg = n.partition("|")
    E = html.escape
    sog = (f'<div role="combobox" class="MuiSelect-select" aria-haspopup="listbox">직접입력</div>'
           f'<input aria-hidden="true" tabindex="-1" class="MuiSelect-nativeInput" value="직접입력"><input value="{E(sg)}">') if sg else ""
    kinds = "".join(f'<option{" selected" if x == k else ""}>{x}</option>' for x in ("예금", "보험", "증권", "세무서", "가맹점"))
    return (f'<tr data-i="{i}"><td><input type="checkbox" class="sel"></td><td class="nm"><input value="{E(nm)}">{sog}</td>'
            f'<td class="kd"><select>{kinds}</select></td>'
            f'<td class="ad"><input value="{E(rep)}"><input value="{E(a)}"></td><td><input value="{r}"></td><td class="am"><input value="{m:,}"></td></tr>')


def page(key):
    c = dict(CASES[key])
    c.setdefault("dkey", f"D{int(key) * 7 % 100000:06d}")  # 지어낸 채무자키
    e = {k: html.escape(v) if isinstance(v, str) else v for k, v in c.items()}
    # 안분: 비율은 똑같이 나누고 금액은 총청구금액을 비율로 나눈 뒤 끝 줄에 나머지 (합계 = 총청구금액). apportion_off 면 1원 틀리게
    tot, n3 = _num(c["total"]), len(c["thirds"])
    ratios = [100 // n3] * (n3 - 1) + [100 - 100 // n3 * (n3 - 1)]
    amts = [tot * r // 100 for r in ratios[:-1]]
    amts.append(tot - sum(amts) + c.get("apportion_off", 0))
    if c.get("amts"):
        amts = list(c["amts"])
    thirds = "".join(f"<tr><td>{html.escape(n)}</td><td>{k}</td><td>{html.escape(a)}</td><td><input value=\"{r}\"></td><td>{m:,}</td></tr>"
                     for (n, k, a), r, m in zip(c["thirds"], ratios, amts))
    if c.get("real3"):
        thirds = "".join(_real_row(i, n, k, a, (c.get("reps") or [""] * n3)[i], r, m)
                         for i, ((n, k, a), r, m) in enumerate(zip(c["thirds"], ratios, amts)))
    files = [("초본", f"{key}_초본.pdf", f"/f/{key}/chobon"), ("정본", f"{key}_정본.pdf", f"/f/{key}/jeongbon")]
    for i, (n, _, _) in enumerate(t for t in dict.fromkeys(c["thirds"]) if not t[0].startswith("대한민국")):
        files.append(("법인등기부", f"{n}.pdf", f"/f/{key}/reg{i}"))
    rows = "".join(
        f"<tr><td><select><option>기타</option><option selected>{k}</option></select></td><td>{html.escape(fn)}</td>"
        f"<td><button onclick=\"location.href='{u}?dl=1'\">다운로드</button></td>"
        f"<td><button onclick=\"window.open('{u}','pv','width=600,height=700')\">미리보기(팝업)</button></td></tr>"
        for k, fn, u in files)
    docopt = f"<option selected>{e['doc']}</option>" if c["doc"] else ""
    out = PAGE.format(key=key, thirds=thirds, files=rows, docopt=docopt, **{k: v for k, v in e.items() if k != "thirds" and k != "reps"})
    if c.get("real3"):
        out = out.replace(REAL_HEAD_OLD, REAL_HEAD).replace("</body>", REAL_JS.replace("KEY", repr(key)) + "</body>")
        courts = ["서울중앙지방법원", "서울남부지방법원", "대구지방법원", "대구지방법원 서부지원", "부산지방법원"]
        out = out.replace(f'<th>위변조바코드</th><td><input value="{e["barcode"]}">', f'<th>위변조바코드</th><td><input id="f_bc" value="{e["barcode"]}">')
        out = out.replace(f'<th>관할법원</th><td><input value="{e["court"]}"></td>',
                          '<th>관할법원</th><td><select id="f_court">' + "".join(f'<option{" selected" if x == c["court"] else ""}>{x}</option>' for x in courts) + '</select></td>')
        details = ["예금", "보험", "세무서", "예금+세무서", "예금+보험", "예금+보험+세무서", "가맹점"]
        out = out.replace(f'<select><option>법원</option><option selected>{e["detail"]}</option></select>',
                          '<select id="f_detail">' + "".join(f'<option{" selected" if x == c["detail"] else ""}>{x}</option>' for x in details) + '</select>')
        out = out.replace("<h4>법조치내역</h4>", '<button type="button" onclick="save1()">압류및추심 수정</button>\n<h4>법조치내역</h4>')
    return out


LOGIN = {"on": False}
MIXED = {}   # 법조치키 → 채권(A·B…) — 주소에 bk 가 있을 때만 봄


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, extra=None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/login":   # 시험: /login?on=1 이면 모든 화면이 로그인 화면 (로그인 풀림 흉내)
            LOGIN["on"] = q.get("on", ["0"])[0] == "1"
            return self._send(b"ok", "text/plain")
        if u.path == "/":   # 처음 주소: 로그인 전이면 로그인 화면 (브라우저 자동완성 흉내로 값이 미리 들어 있음)
            if LOGIN.get("home"):
                return self._send("<html><body><h3>대시보드</h3><p>로그인됨</p></body></html>".encode(), "text/html; charset=utf-8")
            return self._send(("<html><body><h3>관리 사이트</h3><form onsubmit='return false'><input name=id value=tester>"
                               "<input type=password name=pw value=x><button type=button onclick=\"fetch('/dologin').then(()=>location.reload())\">로그인</button>"
                               "</form></body></html>").encode(), "text/html; charset=utf-8")
        if u.path == "/dologin":
            LOGIN["home"] = True
            return self._send(b"ok", "text/plain")
        if u.path == "/logout":
            LOGIN["home"] = False
            return self._send(b"ok", "text/plain")
        if u.path == "/case" and LOGIN["on"]:
            return self._send("<html><body><h3>관리 사이트 로그인</h3><input name=id><input type=password name=pw></body></html>".encode(),
                              "text/html; charset=utf-8")
        if u.path == "/mixed":   # 시험: /mixed?key=1002&bk=B → 그 건은 B 채권에만 있음 (섞인 리스트)
            MIXED[q["key"][0]] = q["bk"][0]
            return self._send(b"ok", "text/plain")
        if u.path == "/case":
            key = q.get("key", ["1001"])[0]
            bk = q.get("bk", [None])[0]
            if bk and MIXED.get(key, "A") != bk:   # 이 채권에 없는 건 (실제 관리 사이트 모양은 모름 — 빈 화면으로 흉내)
                return self._send("<html><body><h3>조회된 자료가 없습니다</h3></body></html>".encode(), "text/html; charset=utf-8")
            return self._send(page(key).encode(), "text/html; charset=utf-8")
        if u.path.startswith("/f/"):
            _, _, key, what = u.path.split("/")
            c = CASES[key]
            if (key, what) in SCANNED_CACHE:  # 흐린 스캔본(글자층 없는 그림 PDF) — OCR 시험용, 시작할 때 미리 만듦
                data = SCANNED_CACHE[(key, what)]
            elif what == "chobon":
                data = chobon(c)
            elif what == "jeongbon":
                data = jeongbon(c)
            else:
                data = registry(list(dict.fromkeys(c["thirds"]))[int(what[3:])][0])
            if "dl" in q:
                if key == "1002" and what != "chobon":
                    return self._send(b"<html>error</html>", "application/octet-stream",
                                      {"Content-Disposition": "attachment; filename=f.pdf"})
                return self._send(data, "application/octet-stream", {"Content-Disposition": "attachment; filename=f.pdf"})
            return self._send(data, "application/pdf")
        self.send_error(404)


def _save3(self):
    import json
    q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
    key = q.get("key", [""])[0]
    rows = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"[]")
    c = CASES[key]
    th, reps = list(c["thirds"]), list(c.get("reps") or [""] * len(c["thirds"]))
    tot, n3 = _num(c["total"]), len(th)
    if not c.get("amts"):
        ratios = [100 // n3] * (n3 - 1) + [100 - 100 // n3 * (n3 - 1)]
        amts = [tot * x // 100 for x in ratios[:-1]]
        amts.append(tot - sum(amts) + c.get("apportion_off", 0))
        c["amts"] = amts
    for r in rows:
        i = r["i"]
        th[i] = ((r["name"] + ("|" + r["sogwan"] if r["sogwan"] else "")), r.get("kind") or th[i][1], r["addr"])
        reps[i] = r["rep"]
        if r.get("amt"):
            c["amts"][i] = _num(r["amt"])
    c["thirds"], c["reps"] = th, reps
    SAVES.append((key, rows))
    self._send("저장되었습니다".encode(), "text/plain; charset=utf-8")


def _save1(self):
    import json
    q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
    v = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
    c = CASES[q.get("key", [""])[0]]
    c["barcode"], c["court"], c["detail"] = v["barcode"], v["court"], v["detail"]
    self._send("수정되었습니다".encode(), "text/plain; charset=utf-8")


H.do_POST = lambda self: _save3(self) if self.path.startswith("/save3") else _save1(self) if self.path.startswith("/save1") else self.send_error(404)
SAVES = []

SCANNED_CACHE = {}


def _prepare_scans():
    import ocr_bench
    for (key, what), kind in SCANNED.items():
        c = CASES[key]
        src = chobon(c) if what == "chobon" else jeongbon(c)
        SCANNED_CACHE[(key, what)] = ocr_bench.image_pdf(src, kind, int(key))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    _prepare_scans()
    print(f"mock 전산: http://127.0.0.1:{port}/case?key=1001")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
