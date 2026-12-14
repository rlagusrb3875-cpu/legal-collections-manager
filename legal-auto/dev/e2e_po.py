# -*- coding: utf-8 -*-
"""끝까지 시험: 가짜 관리 사이트 + 헤드리스 크롬 + 실제 엔진(bridge)

  .venv/bin/python dev/e2e.py [탭 수] [test]
결과를 출력하고, 가짜 관리 사이트에 실제로 저장된 파일·구분을 확인한다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="po_e2e_"))
os.environ["LOCALAPPDATA"] = str(TMP / "local")
os.environ["USERPROFILE"] = str(TMP / "home")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core"), str(ROOT / "dev")]

import mock_portal as M  # noqa: E402
import openpyxl  # noqa: E402

PORT = 18765
CDP = 9363
CONC = int(sys.argv[1]) if len(sys.argv) > 1 else 1
TEST = "test" in sys.argv
CUSTOM = "mui" in sys.argv      # 실제 관리 사이트처럼 끌어올리는 드롭다운
FADE = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("fade=")), 1500 if "fade" in sys.argv else 0)   # 고른 목록이 닫히는 동안 남아 눌림 (양도통지서가 양수도계약서로 저장되던 일 재현)

# ---- 가짜 자료
people = [("168561", "1234567", "김민수", "A카드 04차", "승인요청", 3030978),
          ("168562", "1234568", "이서연", "A카드 06차", "승인요청", 2100000),
          ("168563", "1234569", "박지훈", "(주)B카드 11차", "승인요청", 1500500),
          ("168564", "1234570", "최유진", "C카드 5차", "승인요청", 990000),      # 계약서 없음 → 확인필요
          ("168565", "1234571", "정하늘", "A카드 04차", "승인요청", 1234000),    # 통지서 없음 → 실패
          ("168566", "1234572", "강도윤", "A카드 04차", "승인요청", 4000000),    # 계산서 금액 달라도 그냥 저장
          ("168567", "1234573", "조수아", "A카드 04차", "반려", 1000000),        # 대상 아님
          ("168568", "1234574", "윤서준", "A카드 04차", "승인요청", 1100000),    # 중복
          ("168569", "1234574", "윤서준", "A카드 06차", "승인요청", 1100000),    # 중복
          ("168570", "1234575", "장예린", "B카드 11차", "승인요청", 2222222)]
fx = {"debtors": {}, "cases": {}, "custom": CUSTOM, "fade": FADE}
for lk, dk, nm, info, ap, amt in people:
    files = [f"{nm}_1차 양도통지서.pdf", f"{nm}_2차 양도통지서.pdf", "기타서류.pdf"]
    if lk == "168565":
        files = [f"{nm}_2차 양도통지서.pdf"]
    fx["debtors"][dk] = {"name": nm, "files": files}
    fx["cases"][lk] = {"amt": amt, "calc_amt": amt + (10000 if lk == "168566" else 0)}
# 이미 올라간 파일: 168562 통지서, 168563 계산서 → 그 파일만 건너뛰고 수기검수
PRE = {"168562": ["채권양도통지서.pdf", "양도통지서"], "168563": ["채권계산서.pdf", "채권계산서"]}
for lk, f in PRE.items():
    fx["cases"][lk]["files"] = [["위임서류.pdf", "위임서류"], ["초본.pdf", "초본"], f]
srv = M.serve(PORT, fx)

xl = TMP / "신청리스트.xlsx"
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["고객번호", "대표계좌키", "법조치키", "채무자키", "매입정보", "접수유형", "채무자명", "결재상태", "청구금액"])
for lk, dk, nm, info, ap, amt in people:
    ws.append(["C1", "A1", int(lk), int(dk), info, "전자", nm, ap, amt])
wb.save(xl)

contracts = TMP / "계약서원본"
contracts.mkdir()
for n in ("A카드 04차_자산양수도계약서.pdf", "A카드 06차_자산양수도계약서.pdf", "B카드 11차 자산양수도계약서.pdf"):
    (contracts / n).write_bytes(M.PDF)

# ---- 크롬
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
chrome = CHROME
prof = TMP / "chrome"
proc = subprocess.Popen([chrome, *CHROME_EXTRA, "--headless=new", f"--remote-debugging-port={CDP}", f"--user-data-dir={prof}",
                         "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version", timeout=1)
        break
    except Exception:
        time.sleep(0.25)

import bridge_po as B  # noqa: E402
from hub import DATA as HUB_DATA, Hub  # noqa: E402

base = f"http://127.0.0.1:{PORT}"
# 통합과 같게: 채권·브라우저는 공통(hub)에서. 첫 채권은 틀린 주소 → 시작할 때 첫 건을 열어 보고 맞는 채권으로
HUB_DATA.mkdir(parents=True, exist_ok=True)
(HUB_DATA / "hub.json").write_text(json.dumps({"books": [
    {"name": "틀린 채권", "tpl": base + "/nothing?debtorId={채무자키}&caseId={법조치키}", "img": base + "/nothing"},
    {"name": "시험", "img": base + "/collect/file?debtorId={채무자키}",
     "tpl": base + "/legal?debtorId={채무자키}&caseId={법조치키}"}], "book_i": 0, "cdp_port": CDP,
    "login_url": ""}, ensure_ascii=False), encoding="utf-8")
br = B.Bridge()
hub = Hub(None, br)
br.hub = hub
hub.sync()
br.save_settings({"test_mode": TEST, "conc": CONC, "gap": 0, "timeout": 8,
                  "work_dir": str(TMP / "작업")})
print("보관함:", br.vault_add([str(p) for p in contracts.iterdir()]))
print("리스트:", br.load_list(str(xl)))
# 「B카드」와 「(주)B카드」는 같은 이름으로 맞아야 함
t0 = time.time()
print("시작:", br.start())
print("채권 자동 판별:", hub.book()["name"], "OK" if hub.book()["name"] == "시험" else "XX")
answered = 0
while br.run["running"]:
    if TEST and br.run.get("ask"):
        answered += 1
        br.answer("save" if answered == 1 else "save_all")
    time.sleep(0.3)
print(f"걸린 시간 {time.time()-t0:.1f}초 (탭 {CONC})")

ok = hub.book()["name"] == "시험"
expect = {"168561": "done", "168562": "rev", "168563": "rev", "168564": "fix", "168565": "fail",
          "168566": "done", "168567": "na", "168568": "out", "168569": "out", "168570": "done"}
for r in br.rows:
    st = B.status_of(r)
    flag = "OK " if expect[r["lk"]] == st else "XX "
    ok &= expect[r["lk"]] == st
    why = (r["x"] or {}).get("why") or next((r[s].get("why") for s in "cnku" if r[s].get("why") and r[s]["st"] != "ok"), "")
    print(flag, r["lk"], st, "|", why[:110])
    if flag == "XX ":
        for t, m in r["log"]:
            print("      ", t, m)

state = json.loads(urllib.request.urlopen(base + "/state").read())
for lk in ("168561", "168562", "168563", "168566", "168570"):
    fs = {f["name"]: (f["gub"], f["saved"]) for f in state[lk]["files"]}
    want = {"자산양수도계약서.pdf": ("양수도계약서", True), "채권양도통지서.pdf": ("양도통지서", True),
            "채권계산서.pdf": ("채권계산서", True)}
    good = all(fs.get(k) == v for k, v in want.items())
    order = [f["name"] for f in state[lk]["files"] if f["name"] in want]
    good &= order == ["채권양도통지서.pdf", "자산양수도계약서.pdf", "채권계산서.pdf"] or lk in PRE
    good &= len([f for f in state[lk]["files"] if f["name"] in want]) == 3   # 두 번 올리지 않음
    ok &= good
    print("관리 사이트", lk, "OK " if good else "XX ", order if lk not in PRE else "", fs)
for r in br.rows:
    if r["lk"] in PRE:
        print("   수기검수", r["lk"], r.get("rev"), "|", r["log"][-1][1])
for lk in ("168564", "168565", "168567", "168568"):
    names = [f["name"] for f in state[lk]["files"]]
    good = "자산양수도계약서.pdf" not in names
    ok &= good
    print("관리 사이트(안 올라가야 함)", lk, "OK " if good else "XX ", names)
print("결과 엑셀:", br.run.get("result"))
print("알림 끝:", br.msgs[-3:])
for r in br.rows:
    if r["lk"] == "168561":
        for t, m in r["log"]:
            print("   ", t, m)
# 다시 돌리면 이미 올라간 건은 건너뛰기
if not TEST:
    for r in br.rows:
        if r["lk"] == "168561":
            r["u"] = {"st": "wait"}
    br.start(lks=["168561"])
    while br.run["running"]:
        time.sleep(0.2)
    r = next(r for r in br.rows if r["lk"] == "168561")
    print("다시 돌림 168561:", B.status_of(r), r["log"][-2][1])
    ok &= B.status_of(r) == "rev"
    print("시간:", {r["lk"]: r.get("t") and r["t"].get("all") for r in br.rows if r.get("t")})
print("\n전체:", "통과" if ok else "실패")
proc.terminate()
srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
