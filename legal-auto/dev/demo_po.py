# -*- coding: utf-8 -*-
"""화면 시험: 가짜 관리 사이트 + 헤드리스 크롬 + 실제 화면 서버(--serve)
  .venv/bin/python dev/demo.py [화면포트]   → http://127.0.0.1:포트/index.html?mode=browser
"""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="po_demo_"))
os.environ["LOCALAPPDATA"] = str(TMP / "local")
os.environ["USERPROFILE"] = str(TMP / "home")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core"), str(ROOT / "dev")]
import mock_portal as M  # noqa: E402
import openpyxl  # noqa: E402

UIPORT = int(sys.argv[1]) if len(sys.argv) > 1 else 42061
PORT, CDP = 18766, 9364
people = [("168561", "1234567", "김민수", "A카드 04차", "승인요청", 3030978),
          ("168562", "1234568", "이서연", "A카드 06차", "승인요청", 2100000),
          ("168563", "1234569", "박지훈", "(주)B카드 11차", "승인요청", 1500500),
          ("168564", "1234570", "최유진", "C카드 5차", "승인요청", 990000),
          ("168565", "1234571", "정하늘", "A카드 04차", "승인요청", 1234000),
          ("168566", "1234572", "강도윤", "A카드 04차", "승인요청", 4000000),
          ("168567", "1234573", "조수아", "A카드 04차", "반려", 1000000),
          ("168568", "1234574", "윤서준", "A카드 04차", "승인요청", 1100000),
          ("168569", "1234574", "윤서준", "A카드 06차", "승인요청", 1100000),
          ("168570", "1234575", "장예린", "B카드 11차", "승인요청", 2222222)]
fx = {"debtors": {}, "cases": {}}
for lk, dk, nm, info, ap, amt in people:
    files = [f"{nm}_1차 양도통지서.pdf", f"{nm}_2차 양도통지서.pdf"] if lk != "168565" else [f"{nm}_2차 양도통지서.pdf"]
    fx["debtors"][dk] = {"name": nm, "files": files}
    fx["cases"][lk] = {"amt": amt, "calc_amt": amt + (10000 if lk == "168566" else 0)}
fx["custom"] = True   # 실제 관리 사이트 모양 (MUI 드롭다운 · 겹친 계산서 창)
fx["cases"]["168562"]["files"] = [["위임서류.pdf", "위임서류"], ["채권양도통지서.pdf", "양도통지서"]]   # 이미 올라간 통지서 → 수기검수
M.serve(PORT, fx)
xl = TMP / "신청리스트_1203.xlsx"
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["고객번호", "대표계좌키", "법조치키", "채무자키", "매입정보", "접수유형", "채무자명", "결재상태", "청구금액"])
for lk, dk, nm, info, ap, amt in people:
    ws.append(["C1", "A1", int(lk), int(dk), info, "전자", nm, ap, amt])
wb.save(xl)
cdir = TMP / "계약서원본"
cdir.mkdir()
for n in ("A카드 04차_자산양수도계약서.pdf", "A카드 06차_자산양수도계약서.pdf", "B카드 11차 자산양수도계약서.pdf"):
    (cdir / n).write_bytes(M.PDF)
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={CDP}", f"--user-data-dir={TMP/'chrome'}",
                  "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version", timeout=1)
        break
    except Exception:
        time.sleep(0.25)
import main  # noqa: E402
base = f"http://127.0.0.1:{PORT}"
main.bridge.save_settings({"profiles": [{"name": "가짜 관리 사이트", "img": base + "/collect/file?debtorId={채무자키}",
                                         "tpl": base + "/legal?debtorId={채무자키}&caseId={법조치키}"}],
                           "prof_i": 0, "cdp_port": CDP, "gap": 0.3, "timeout": 8, "work_dir": str(TMP / "작업")})
# 머리글이 다르고 서식이 깨진 리스트 (칸 직접 고르기 시험)
import zipfile
odd = TMP / "odd.xlsx"
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["지급명령 신청리스트 (2026-12-03)"])
ws.append([])
ws.append(["번호", "법조치 키", "채무자번호", "고객명", "매입사/차수", "결재 상태"])
for i, (lk, dk, nm, info, ap, amt) in enumerate(people):
    ws.append([i + 1, lk, dk, "" if lk == "168562" else nm, info, ap])
wb.save(odd)
bad = TMP / "신청리스트_서식깨짐.xlsx"
with zipfile.ZipFile(odd) as zi, zipfile.ZipFile(bad, "w") as zo:
    for n in zi.namelist():
        zo.writestr(n, b"<styleSheet><cellStyles><cellStyle name='court'/>" if n == "xl/styles.xml" else zi.read(n))
print("ODD", bad, flush=True)
print("LIST", xl, flush=True)
print("CONTRACTS", cdir, flush=True)
main.run_browser(open_window=False, port=UIPORT)
