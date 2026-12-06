# -*- coding: utf-8 -*-
"""포트폴리오 화면용 시연: 가짜 전산(dev/mock_server.py) 12건을 실제 엔진으로 검수한 뒤 통합 화면을 띄운다.

  python dev/demo_portfolio.py [포트]        → http://127.0.0.1:<포트>/index.html?mode=browser
  · 모든 이름·번호·서류는 지어낸 값 (mock_server 가 만든 PDF)
  · 크롬이 필요 (헤드리스로 가짜 전산을 연다)
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8782
TMP = Path(tempfile.mkdtemp(prefix="la_portfolio_"))
for k, v in {"LOCALAPPDATA": TMP / "local", "USERPROFILE": TMP / "home", "SEIZURE_DATA_DIR": TMP / "sz"}.items():
    os.environ[k] = str(v)
    Path(v).mkdir(parents=True, exist_ok=True)
CDP, MOCK = 9338, 8768
BASE = f"http://127.0.0.1:{MOCK}"
(TMP / "sz" / "config.json").write_text(json.dumps({"background_window": False, "batch_page_timeout": 8}), encoding="utf-8")
hub_json = {"books": [{"name": "1101 채권", "code": "1101", "tpl": BASE + "/case?key={법조치키}&ck={채무자키}", "img": ""},
                      {"name": "1102 채권", "code": "1102", "tpl": BASE + "/case?key={법조치키}&ck={채무자키}", "img": ""}],
            "book_i": 0, "cdp_port": CDP, "login_url": "", "auto_book": False}
(TMP / "local" / "LegalAuto").mkdir(parents=True)
(TMP / "local" / "LegalAuto" / "hub.json").write_text(json.dumps(hub_json, ensure_ascii=False), encoding="utf-8")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core"), str(ROOT / "dev")]
import openpyxl  # noqa: E402

names = ["홍길동", "김철수", "이영희", "박민수", "최지은", "정우진", "강하린", "조은비", "윤서준", "장미영", "임도윤", "한소영"]
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["고객번호", "대표계좌키", "법조치키", "채무자키", "매입정보", "접수유형", "채무자명", "결재상태", "청구금액"])
for i, nm in enumerate(names):
    ws.append([f"C{i + 1}", f"A{i + 1}", 1001 + i, 5512000 + i * 7, ["A카드 04차", "B카드 11차"][i % 2], "전자", nm, "승인요청", 1000000 + i * 123450])
ws.append(["C13", "A13", 1013, 5512091, "A카드 04차", "전자", "오반려", "반려", 1])   # 결재상태가 승인요청이 아니라 대상에서 빠짐
xl = TMP / "신청리스트_1205.xlsx"
wb.save(xl)

srv = subprocess.Popen([PY, str(ROOT / "dev/mock_server.py"), str(MOCK)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new',
                       f"--remote-debugging-port={CDP}", f"--user-data-dir={TMP / 'ch'}", "--no-first-run", "about:blank"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(120):
    try:
        urllib.request.urlopen(BASE + "/case?key=1001", timeout=1)
        urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version", timeout=1)
        break
    except Exception:
        time.sleep(0.25)

sys.argv = ["main", "--serve"]
import main as M  # noqa: E402

sz, po = M.SZ, M.PO
# 지급명령 계약서 보관함: 지어낸 계약서 두 개 (채권사 · 차수로 자동 짝)
import mock_portal as MP  # noqa: E402
(TMP / "계약서").mkdir()
for n in ("A카드 04차_자산양수도계약서.pdf", "B카드 11차_자산양수도계약서.pdf"):
    (TMP / "계약서" / n).write_bytes(MP.PDF)
po.vault_add([str(p) for p in (TMP / "계약서").iterdir()])
sz.load_list(str(xl))
po.load_list(str(xl))
print("압류추심 검수 중 (가짜 전산 12건)…", flush=True)
sz.start("list")
t0 = time.time()
while sz.run.get("running") and time.time() - t0 < 600:
    time.sleep(0.5)
print("검수 끝:", {s: sum(1 for r in sz.results if r.get("status") == s) for s in ("정상", "불일치", "확인필요", "오류")}, flush=True)
# 알림의 임시 폴더 경로 → 실제 프로그램과 같은 모양으로
tmp = str(TMP / "sz")
sz.log[:] = [(t, (m.replace(tmp, "문서\\압류추심검수").replace("/", "\\") if tmp in m else m), k) for t, m, k in sz.log]
# 검수가 끝났으니 채권 주소는 실제 프로그램과 같은 모양(예시 주소)으로 보여 줌
import hub as HB  # noqa: E402
M.HUB.cfg.update({"books": [HB.make_book("1101"), HB.make_book("1102")], "auto_book": True,
                  "login_url": "https://crm1101.example.com/"})
M.HUB.sync()
M.HUB.msg("시연용 자료 — 이름·번호·서류는 모두 지어낸 값입니다", "o")
try:
    M.run_browser(open_window=False, port=PORT)
finally:
    srv.terminate()
    ch.terminate()
