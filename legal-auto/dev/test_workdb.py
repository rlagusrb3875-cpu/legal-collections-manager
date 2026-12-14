# -*- coding: utf-8 -*-
"""지급명령 작업 원장(workdb) — 적기 · 같은 날 덮어쓰기 · 개인정보 칸 빼기 · 지난 결과 엑셀로 채우기 · 분석 자료"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
os.environ["LOCALAPPDATA"] = str(TMP / "local")
os.environ["USERPROFILE"] = str(TMP / "home")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core")]
import openpyxl  # noqa: E402
import listfile  # noqa: E402
from workdb import WorkDB  # noqa: E402

ok = True


def chk(name, cond, extra=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "NG  ") + name, extra if not cond else "")


db = WorkDB(TMP / "w.db")
db.put({"day": "2026-12-01", "lk": "1", "st": "done", "info": "A카드 04차", "raw": {"담당자": "김", "채무자명": "홍길동", "주민등록번호": "x"}})
db.put({"day": "2026-12-01", "lk": "1", "st": "rev", "info": "A카드 04차", "raw": {"담당자": "김"}})
db.put({"day": "2026-12-02", "lk": "1", "st": "done", "raw": {}})
rs = db.rows()
chk("같은 날 같은 법조치키는 덮어씀, 다른 날은 따로", len(rs) == 2 and rs[0]["st"] == "rev", rs)
db.put({"day": "2026-12-03", "lk": "9", "st": "done", "raw": {"담당자": "김", "채무자명": "홍길동", "주민등록번호": "900101-1", "주소": "서울"}})
chk("개인정보 칸(채무자명·주민·주소)은 적지 않음", db.rows("2026-12-03", "2026-12-03")[0]["raw"] == {"담당자": "김"})
chk("기간으로 꺼내기", [r["day"] for r in db.rows("2026-12-02", "2026-12-31")] == ["2026-12-02", "2026-12-03"])

# 지난 작업 폴더의 결과 엑셀로 채우기 (bridge_po.export_results 와 같은 머리글)
wd = TMP / "work"
for day, sts in (("2026-11-28", ["저장 끝", "수기검수", "대상 아님"]), ("2026-11-29", ["저장 끝"])):
    (wd / day).mkdir(parents=True)
    for k, name in enumerate(("결과_090000.xlsx", "결과_180000.xlsx")):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["상태", "법조치키", "채무자키", "채무자명", "매입정보", "결재상태", "청구금액", "계약서", "통지서", "계산서", "올리기", "메모", "걸린 시간", "처리 기록"])
        for i, st in enumerate(sts if k else sts[:1]):
            ws.append([st, 1000 + i, 2000 + i, "홍길동", "B카드 11차", "승인요청", 1234567, "", "", "", "", "", "1분 5초", ""])
        wb.save(wd / day / name)
(wd / "2026-11-30").mkdir()   # 결과 엑셀이 없는 날
db2 = WorkDB(TMP / "w2.db")
n = db2.backfill(wd, listfile.split_info)
rs = db2.rows()
chk("날마다 마지막 결과 엑셀로 채움", n == 4 and len(rs) == 4, (n, rs))
r = rs[0]
chk("상태·매입정보(채권사·차수)·금액·걸린 시간 읽음",
    r["st"] == "done" and r["co"] == "B카드" and r["rd"] == "11" and r["amt"] == 1234567 and r["sec"] == 65, r)
chk("다시 채워도 이미 있는 날은 그대로", db2.backfill(wd, listfile.split_info) == 0)

# bridge: 건 기록 · 분석 자료
import bridge_po as B  # noqa: E402
br = B.Bridge()
row = {"lk": "77", "dk": "88", "name": "홍길동", "info": "C카드 5차", "co": "C카드", "rd": "5", "appr": "승인요청", "amt": 500000,
       "raw": {"담당자": "이", "채무자명": "홍길동", "접수유형": "전자"}, "c": {"st": "ok"}, "n": {"st": "ok"}, "k": {"st": "ok"},
       "u": {"st": "ok"}, "x": None, "m": [], "rev": ["k"], "t": {"all": 40.0}, "log": []}
br._record(row)
br._record(dict(row, lk="78", u={"st": "wait"}, n={"st": "wait"}, k={"st": "wait"}))   # 손대지 않은 건은 안 적음
sd = br.stats_data()
got = [x for x in sd["rows"] if x["lk"] in ("77", "78")]
chk("저장 끝난 건 한 줄 (수기검수 1개 → 올린 서류 2)", len(got) == 1 and got[0]["st"] == "rev" and got[0]["docs"] == 2 and got[0]["sec"] == 40.0, got)
chk("나눠 볼 칸에 담당자·접수유형, 채무자명은 없음", "담당자" in sd["cols"] and "접수유형" in sd["cols"] and "채무자명" not in sd["cols"], sd["cols"])
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["법조치키", "채무자키", "채무자명", "매입정보", "결재상태", "담당자"])
ws.append([1, 2, "홍", "A카드 04차", "승인요청", "김현규"])
wb.save(TMP / "l.xlsx")
it = listfile.load(TMP / "l.xlsx")["items"][0]
chk("리스트의 모든 칸을 raw 로 (담당자 포함)", it["raw"].get("담당자") == "김현규", it["raw"])

br.save_settings({"staff_col": "계좌담당자"})
chk("담당자 칸 직접 고른 것 저장 (staff_col)", br.cfg.get("staff_col") == "계좌담당자" and "all_cols" in br.stats_data())

print("\n전체:", "통과" if ok else "실패")
sys.exit(0 if ok else 1)
