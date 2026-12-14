# -*- coding: utf-8 -*-
"""화면 보기용: 임시 폴더 자료로 통합 화면 서버만 띄움 (실제 자료 폴더는 건드리지 않음)

  python dev/demo_hub.py <임시폴더> [포트]
  → http://127.0.0.1:<포트>/index.html?mode=browser
지어낸 신청 리스트를 두 일에 넣어 두고, 압류추심은 지난 결과 몇 건을 검수원장에 넣어 둔다.
압류추심 결과에는 흐린 스캔본을 실제 엔진(RapidOCR + OCR 다시 보기)으로 검수한 시안 6건을 넣는다 (dev/demo_ocr.py).
"""
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/la_demo").resolve()
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8781
for k, v in {"LOCALAPPDATA": TMP / "local", "USERPROFILE": TMP / "home", "SEIZURE_DATA_DIR": TMP / "sz"}.items():
    os.environ[k] = str(v)
    Path(v).mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core")]
sys.argv = ["main", "--serve"]

import openpyxl  # noqa: E402

xl = TMP / "신청리스트_1205.xlsx"
if not xl.exists():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["고객번호", "대표계좌키", "법조치키", "채무자키", "매입정보", "접수유형", "채무자명", "결재상태", "청구금액"])
    names = ["김민수", "이서연", "박지훈", "최유진", "정하늘", "강도윤", "조수아", "윤서준", "장예린", "임도현", "한지우", "오세린"]
    random.seed(5)
    for i, nm in enumerate(names):
        ws.append([f"C{i}", f"A{i}", 168550 + i, 14040000 + i * 7, random.choice(["A카드 04차", "B카드 11차", "C카드 5차"]),
                   "전자", nm, "반려" if i in (6, 9) else "승인요청", 1000000 + i * 123450])
    wb.save(xl)

import main as M  # noqa: E402

sz, po = M.SZ, M.PO
# 지난 검수 몇 건 → 검수원장 (정상 3건은 다음 목록에서 건너뜀)
for i, st in enumerate(["정상", "정상", "정상", "불일치"]):
    sz.ledger.put({"key": str(168550 + i), "debtor_key": str(14040000 + i * 7), "status": st, "checks": ["*"],
                   "at": f"2026-12-04 10:{10 + i}:00", "sec": 31 + i * 3}, "demo")
# 시안: 흐린 스캔본을 실제 엔진으로 검수한 결과 묶음 (원문 조각·신뢰도·다시 읽은 값이 보임)
if "--no-ocr" not in os.environ.get("DEMO_FLAGS", ""):
    sys.path.insert(0, str(ROOT / "dev"))
    import engine as E  # noqa: E402
    import demo_ocr  # noqa: E402
    mark = TMP / "ocr_ws.txt"
    if mark.exists() and Path(mark.read_text(encoding="utf-8")).exists():
        sz._open_ws(mark.read_text(encoding="utf-8"))
    else:
        rs = demo_ocr.build(E.load_config(), TMP / "ocr_demo.json")
        ws = sz._new_ws("시안 — 흐린 스캔본 OCR 다시 보기 (지어낸 값)")
        sz.results = rs
        sz._save_ws()
        sz._write_xlsx()
        mark.write_text(str(ws), encoding="utf-8")
# 시안: 전산 바로 고치기 — 가짜 관리 사이트(dev/mock_server.py, 포트+1)를 같이 띄워 실제로 고쳐짐
#   2001 = 관할세무서 소관 서대구세무서 → 수성세무서, 2002 = 공소청 송달주소 (둘 다 실제 관리 사이트 모양 표, 지어낸 값)
#   2003 = 위변조바코드·관할법원·법조치세부(「압류및추심 수정」) + 압류구분·안분금액(「제3채무자 저장」)
#   [작업용 브라우저] 로 연 크롬에서 칸이 바뀌고 「제3채무자 저장」 → 다시 열어 확인 → 다시 검수까지 됨
import subprocess  # noqa: E402
import atexit  # noqa: E402
import fixer as F  # noqa: E402
MOCK = PORT + 1
_mock = subprocess.Popen([sys.executable, str(ROOT / "dev" / "mock_server.py"), str(MOCK)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
atexit.register(_mock.terminate)
sz.results = [r for r in sz.results if r.get("key") not in ("168561", "168562", "2001", "2002", "2003")]
def _res(key, dk, name, item, sv, dv, note, fx):
    row = {"항목": item, "전산값": sv, "비교문서": "기준표", "문서값": dv, "결과": "불일치", "비고": note, "fix": fx}
    return {"key": key, "url": f"http://127.0.0.1:{MOCK}/case?key={key}", "debtor_key": dk, "name": name, "status": "불일치",
            "rows": [{"항목": "법조치키", "전산값": key, "비교문서": "엑셀", "문서값": key, "결과": "일치", "비고": ""}, row],
            "checks": ["*"], "at": "2026-12-09 16:20:00", "sec": 34}
sz.results += [
    _res("2001", "D014007", "서지호", "관할세무서", "서대구세무서", "수성세무서", "대구 수성구 관할은 수성세무서",
         {"what": "관할세무서", "why": "초본 최종주소 → 수성세무서", "sig": ["대한민국", "서대구세무서", "대구시 수성구 동대구로 366 (대구광역공소청)"], "nth": 0,
          "changes": [{"col": "name", "pick": "last", "old": "서대구세무서", "new": "수성세무서"}]}),
    _res("2002", "D014014", "문가영", "공소청 주소", "대구시 수성구 동대구로 363 (대구광역공소청)", "대구 수성구 동대구로 366 (범어동, 대구광역공소청)",
         "대구광역공소청 송달주소와 다름",
         {"what": "공소청 주소", "why": "공소청 기준표 — 대구광역공소청", "sig": ["대한민국", "과학기술정보통신부 우정사업본부", "대구시 수성구 동대구로 363 (대구광역공소청)"], "nth": 0,
          "changes": [{"col": "addr", "pick": "last", "old": "대구시 수성구 동대구로 363 (대구광역공소청)", "new": "대구 수성구 동대구로 366 (범어동, 대구광역공소청)"}]}),
]
_r3 = _res("2003", "D014021", "배수지", "위변조바코드", "4002-5102-6202-7392", "4002-5102-6202-7302", "15번째 글자 하나 다름: 전산 「9」 · 정본 「0」",
           {"what": "위변조바코드", "why": "집행문 번호", "sig": ["", "", ""], "nth": 0,
            "changes": [{"col": "field", "label": "위변조바코드", "pick": "", "old": "4002-5102-6202-7392", "new": "4002-5102-6202-7302"}]})
_S3 = ["대한민국", "수성세무서", "대구시 수성구 동대구로 366 (대구광역공소청)"]
_r3["rows"] += [
    {"항목": "관할법원", "전산값": "서울남부지방법원", "비교문서": "관할표", "문서값": "대구지방법원", "결과": "불일치", "비고": "대구 수성구 기준",
     "fix": {"what": "관할법원", "why": "전산 초본주소 대구 수성구 기준", "sig": ["", "", ""], "nth": 0,
             "changes": [{"col": "field", "label": "관할법원", "pick": "", "old": "서울남부지방법원", "new": "대구지방법원"}]}},
    {"항목": "법조치세부", "전산값": "예금", "비교문서": "제3채무자 압류구분", "문서값": "예금", "결과": "불일치",
     "비고": "이름으로 보면 압류구분이 다름: 대한민국(수성세무서) 예금→세무서",
     "fix": {"what": "법조치세부·압류구분", "why": "제3채무자 이름으로 압류구분 → 법조치세부는 그 압류구분을 합친 것", "sig": ["", "", ""], "nth": 0,
             "changes": [{"col": "kind", "pick": "first", "old": "예금", "new": "세무서", "sig": _S3, "nth": 0, "row": "대한민국(수성세무서)"},
                         {"col": "field", "label": "법조치세부", "pick": "", "old": "예금", "new": "예금+세무서"}]}},
    {"항목": "안분금액 합계", "전산값": "5,498,999 (2곳, 비율 합 100%)", "비교문서": "전산 총청구금액", "문서값": "5,499,000", "결과": "불일치",
     "비고": "안분금액 합계가 총청구금액과 -1원 다름",
     "fix": {"what": "안분금액", "why": "총청구금액 × 안분비율 반올림, 끝 줄은 나머지", "sig": ["", "", ""], "nth": 0,
             "changes": [{"col": "amt", "pick": "last", "old": "2,749,499", "new": "2,749,500", "sig": _S3, "nth": 0, "row": "대한민국(수성세무서)"}]}},
]
sz.results.append(_r3)
sz._save_ws()
# 시안에선 고치는 탭이 보이게 (검수용 창 최소화 끔)
import engine as E  # noqa: E402
_c = json.loads(E.CONFIG_PATH.read_text(encoding="utf-8")) if E.CONFIG_PATH.exists() else {}
_c["background_window"] = False
E.CONFIG_PATH.write_text(json.dumps(_c, ensure_ascii=False, indent=2), encoding="utf-8")
if not F.load_log():
    fx = {"what": "관할세무서", "sig": ["대한민국", "북인천세무서", ""], "changes": []}
    ch = {"col": "name", "pick": "last", "old": "북인천세무서", "new": "부평세무서"}
    ch2 = {"col": "addr", "pick": "last", "old": "인천 미추홀구 소성로 163번길 49 (인천지방공소청)", "new": "인천광역시 미추홀구 소성로163번길 49 (학익동, 인천지방공소청)"}
    F.add_log(F.log_entries("168540", "14039880", [{"fx": fx, "ch": ch, "result": "고침", "note": "다시 열어 확인"},
                                                  {"fx": fx, "ch": ch2, "result": "고침", "note": "다시 열어 확인"}]))
    F.add_log(F.log_entries("168543", "14039901", [{"fx": dict(fx, what="공소청 주소"), "ch": ch2, "result": "건너뜀",
                                                    "note": "지금 값이 검수 때와 다름 (지금 「인천광역시 미추홀구 소성로163번길 49」)"}]))
try:
    sz.load_list(str(xl))
except Exception as ex:
    print("압류추심 목록:", ex)
try:
    po.load_list(str(xl))
except Exception as ex:
    print("지급명령 목록:", ex)
# 시안: 지급명령 작업량 분석 — 지난 5달 작업 원장 (지어낸 값, 주말 쉼, 담당자·접수유형 칸 포함)
if not po.work.meta("demo"):
    import datetime as _dt
    rnd = random.Random(11)
    infos = ["A카드 04차", "A카드 05차", "B카드 11차", "C카드 5차", "D캐피탈 1차", "E은행 2차"]
    staff = ["김현규", "이서연", "박도윤"]
    day = _dt.date.today() - _dt.timedelta(days=150)
    lk = 150000
    while day <= _dt.date.today():
        if day.weekday() < 5:
            n = max(0, int(rnd.gauss(26 + (day - _dt.date.today()).days * -0.0 + (8 if day.month == 12 else 0), 9)))
            for _ in range(n):
                lk += 1
                st = rnd.choices(["done", "rev", "dup", "fail", "fix", "na", "out"], [70, 6, 4, 4, 6, 7, 3])[0]
                info = rnd.choices(infos, [30, 15, 20, 15, 12, 8])[0]
                co, rd = info.rsplit(" ", 1)
                po.work.put({"day": day.isoformat(), "lk": str(lk), "dk": str(14000000 + lk), "st": st, "info": info, "co": co,
                             "rd": rd.rstrip("차").lstrip("0"), "appr": "승인요청" if st != "na" else "반려",
                             "amt": rnd.randint(30, 900) * 10000, "book": rnd.choice(["1101 채권", "1102 채권"]),
                             "docs": 3 if st == "done" else 2 if st == "rev" else 0, "sec": rnd.gauss(34, 6) if st not in ("na", "out") else 0,
                             "who": "hyungyu", "at": day.isoformat(), "src": "demo",
                             "raw": {("계좌담당자" if day.month < 10 else "담당자"): rnd.choices(staff, [5, 3, 2])[0], "접수유형": rnd.choices(["전자", "종이"], [8, 2])[0]}})
        day += _dt.timedelta(days=1)
    po.work.meta("demo", 1)
M.HUB.msg("시연용 자료 — 지어낸 이름·번호입니다", "o")
M.run_browser(open_window=False, port=PORT)
