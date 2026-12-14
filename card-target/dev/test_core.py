# -*- coding: utf-8 -*-
"""가짜 PDF + 가짜 원자료로 읽기·판정·엑셀까지 시험.  .venv/bin/python dev/test_core.py"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import make_samples
from core import kcb_pdf, seizure, judge, names, report
from openpyxl import Workbook

tmp = tempfile.mkdtemp(prefix="cardtest_")
for f in (make_samples.sample_a, make_samples.sample_b, make_samples.sample_c, make_samples.sample_d, make_samples.sample_kcb):
    f(tmp)
open(os.path.join(tmp, "E500005.pdf"), "wb").write(open(os.path.join(tmp, "A100001.pdf"), "rb").read()[:300])  # 깨진 PDF

raw = os.path.join(tmp, "raw.xlsx")
seizure.make_template(raw)
from openpyxl import load_workbook
wb = load_workbook(raw); ws = wb["압류추심 원자료"]
for r in [("A100001", "2025-03-10", "신한카드 주식회사"), ("A100001", "2025.03.10", "주식회사 케이비국민카드 (대표이사 김가나)"),
          ("A100001", 20250901, "삼성카드 주식회사, 주식회사 국민은행"),
          ("B200002", "2025-11-02", "주식회사 대구은행"), ("C300003", "2024-01-01", "현대카드"),
          ("Z900009", "", "빠진 날짜"), ("D400004", "", "없음"),
          # 실제 KCB 모양 (K600006)
          ("K600006", "2025-06-01", "동부산농업협동조합"), ("K600006", "2025-06-01", "신한카드 주식회사"),
          ("K600006", "2025-06-01", "주식회사 케이뱅크"), ("K600006", "2025-06-01", "기장새마을금고"),
          ("K600006", "2025-06-01", "농협은행 주식회사"), ("K600006", "2024-01-01", "기장수산업협동조합"),
          ("K600006", "2025-09-01", "대한민국(소관: 부산세무서)"),
          ("K600006", "2026-05-01", "농협은행 주식회사")]:     # 동부산농협(지역농협) 카드 뒤 기관1만 신청
    ws.append(list(r))
wb.save(raw)

pdfs = {f: kcb_pdf.extract_cards(os.path.join(tmp, f)) for f in sorted(os.listdir(tmp)) if f.endswith(".pdf")}
sz = seizure.read_seizures(raw)
res = judge.judge(pdfs, sz, names.Matcher())
N, H, C = judge.NEW, judge.HAS, judge.CHECK
want = {
    ("A100001", "신한카드", "2019-02-11"): H, ("A100001", "삼성카드", "2024-06-20"): H,
    ("A100001", "농협은행", "2025-08-05"): N, ("A100001", "현대카드", "2026-02-15"): N,
    ("A100001", "케이비국민카드", "2023-01-09"): H, ("A100001", "신한카드", "2026-03-02"): N,
    ("B200002", "우리카드", "2024-03-15"): N, ("B200002", "아이엠뱅크", "2025-11-02"): C,   # 같은 날 신청
    ("B200002", "비씨카드", "2026-01-20"): N,
    ("D400004", "롯데카드", "2025-07-07"): N, ("D400004", "하나카드", "2026-04-01"): N,   # 원자료 「없음」 줄
    ("K600006", "동부산농협", "2026-03-10"): N,   # 지역농협(기관2)이 제3채무자 — 뒤 신청에 농협은행만
    ("K600006", "우체국", "2025-08-26"): N,     # 세무서 「대한민국」은 우체국 아님
    ("K600006", "케이뱅크", "2025-04-04"): H, ("K600006", "신한카드", "2025-02-13"): H,
    ("K600006", "카카오뱅크", "2024-05-09"): N, ("K600006", "기장새마을금고", "2023-04-11"): H,
    ("K600006", "기장수협", "2017-10-31"): H,   # 신청서 「기장수산업협동조합」 = 기장수협
}
got = {(c["채무자키"], c["제3채무자"], c["개설일자"]): c for c in res["cards"]}
bad = 0
for k, v in want.items():
    c = got.get(k)
    ok = c and c["판정"] == v
    bad += not ok
    print("통과" if ok else "틀림", k, v, "→", c and (c["판정"], c["사유"], c["확인"]))
extra = set(got) - set(want)
if extra:
    bad += 1; print("더 읽힘:", extra)
assert got[("B200002", "아이엠뱅크", "2025-11-02")]["비고"] == "같은 날 신청 있음"
k = got[("K600006", "동부산농협", "2026-03-10")]
assert k["비고"] == "기존 신청은 농협은행만" and k["기존 신청일"] == "" and k["기관1"] == "농협은행(카드)", k
assert not any("동부산농협" in u["기관 이름"] for u in res["unknown_names"])
import copy
sz5 = copy.deepcopy(sz); sz5["apps"]["K600006"].append({"신청일자": "2026-06-01", "제3채무자": ["동부산농업협동조합"], "사건번호": ""})
k5 = {(c["채무자키"], c["제3채무자"], c["개설일자"]): c for c in judge.judge(pdfs, sz5, names.Matcher())["cards"]}[("K600006", "동부산농협", "2026-03-10")]
assert k5["검토 구분"] == H and k5["기존 신청일"] == "2026-06-01", k5
assert got[("K600006", "케이뱅크", "2025-04-04")]["기존 신청일"] == "2025-06-01"
assert all(c["검토 구분"] == c["판정"] for c in res["cards"])
assert not any("신청가능" in str(v) or "집행완료" in str(v) for c in res["cards"] for v in c.values())
assert judge.is_local_coop("남동농협") and judge.is_local_coop("기장새마을금고") and judge.is_local_coop("기장수산업협동조합")
assert not any(judge.is_local_coop(x) for x in ("농협은행", "새마을금고", "새마을금고중앙회", "수협은행", "신협", "MG새마을금고"))
# ② 원자료 누락 ≠ 이력 없음
r2 = judge.judge(pdfs, dict(sz, none=[]), names.Matcher())
d2 = [c for c in r2["cards"] if c["채무자키"] == "D400004"]
assert d2 and all(c["검토 구분"] == C and "원자료에 채무자 없음" in c["비고"] for c in d2)
r3 = judge.judge(pdfs, dict(sz, bad_keys=["A100001"]), names.Matcher())
assert all(c["검토 구분"] == C and "원자료 일부 못 읽음" in c["비고"] for c in r3["cards"] if c["채무자키"] == "A100001")
r4 = judge.judge(pdfs, None, names.Matcher())
assert r4["cards"] and all(c["검토 구분"] == C and c["비고"].startswith("원자료 없음") for c in r4["cards"])
assert sz["none"] == ["D400004"] and "Z900009" in sz["bad_keys"]
# 메모리(바이트)로 읽어도 같음
assert kcb_pdf.extract_cards(open(os.path.join(tmp, "K600006.pdf"), "rb").read())["rows"] == pdfs["K600006.pdf"]["rows"]
assert seizure.read_seizures("raw.xlsx", open(raw, "rb").read())["apps"] == sz["apps"]
m = names.Matcher()
assert m.key("대한민국") == m.key("우정정보관리원(카드)") == m.key("대한민국(소관:우정사업본부)") == "우체국"
assert m.key("대한민국(소관: 부산세무서)") != "우체국" and m.key("대한민국(부산광역공소청)") != "우체국"
print("확인 필요:", res["checks"], sz["problems"])
assert any("E500005" in c["내용"] for c in res["checks"]) and sz["problems"]
print("통계:", res["stats"])
out = os.path.join(tmp, "결과.xlsx")
report.write(out, res, sz["apps"], sz["problems"])
wbo = load_workbook(out)
assert wbo.sheetnames == ["결과", "압류 신청 내역", "확인 필요", "읽는 법"]
assert [c.value for c in wbo["결과"][1]][:4] == ["채무자키", "제3채무자", "기관1", "기관2"]
assert [c.value for c in wbo["결과"][1]][6:8] == ["검토 구분", "기존 신청일"]
print("엑셀:", out)
print("틀림 0" if not bad else f"틀림 {bad}")
sys.exit(1 if bad else 0)
