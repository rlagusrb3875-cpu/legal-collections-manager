# -*- coding: utf-8 -*-
"""화면 보기용: 임시 폴더 자료로 통합 화면 서버만 띄움 (실제 자료 폴더는 건드리지 않음)

  python dev/demo_hub.py <임시폴더> [포트]
  → http://127.0.0.1:<포트>/index.html?mode=browser
지어낸 신청 리스트를 두 일에 넣어 두고, 압류추심은 지난 결과 몇 건을 검수원장에 넣어 둔다.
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
try:
    sz.load_list(str(xl))
except Exception as ex:
    print("압류추심 목록:", ex)
try:
    po.load_list(str(xl))
except Exception as ex:
    print("지급명령 목록:", ex)
M.HUB.msg("시연용 자료 — 지어낸 이름·번호입니다", "o")
M.run_browser(open_window=False, port=PORT)
