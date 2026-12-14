# -*- coding: utf-8 -*-
"""포트폴리오 화면용 시연: 가짜 신용정보 PDF 5건 + 가짜 압류 원자료를 넣은 상태로 화면을 띄운다.

  python dev/demo_portfolio.py [포트]        → http://127.0.0.1:<포트>/
  · 모든 이름·번호는 지어낸 값 (dev/make_samples.py 가 만든 PDF)
"""
import os
import sys
import tempfile
import threading
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
os.environ.setdefault("CARDT_DATA_DIR", tempfile.mkdtemp(prefix="cardt_demo_data_"))

import make_samples  # noqa: E402
from core import seizure  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
tmp = tempfile.mkdtemp(prefix="cardt_demo_")
for f in (make_samples.sample_a, make_samples.sample_b, make_samples.sample_d, make_samples.sample_kcb):
    f(tmp)

raw = os.path.join(tmp, "압류추심_원자료.xlsx")
seizure.make_template(raw)
wb = load_workbook(raw)
ws = wb["압류추심 원자료"]
for r in [("A100001", "2025-03-10", "신한카드 주식회사"), ("A100001", "2025.03.10", "주식회사 케이비국민카드 (대표이사 김가나)"),
          ("A100001", 20250901, "삼성카드 주식회사, 주식회사 국민은행"),
          ("B200002", "2025-11-02", "주식회사 대구은행"), ("D400004", "", "없음"),
          ("K600006", "2025-06-01", "동부산농업협동조합"), ("K600006", "2025-06-01", "신한카드 주식회사"),
          ("K600006", "2025-06-01", "주식회사 케이뱅크"), ("K600006", "2025-06-01", "기장새마을금고"),
          ("K600006", "2026-05-01", "농협은행 주식회사")]:
    ws.append(list(r))
wb.save(raw)

httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{PORT}"


def post(path, data):
    req = urllib.request.Request(base + path, data=data, method="POST", headers={"Origin": base})
    with urllib.request.urlopen(req) as r:
        return r.status


for name in sorted(os.listdir(tmp)):
    if name.endswith(".pdf"):
        post("/api/pdf?name=" + urllib.request.quote(name), open(os.path.join(tmp, name), "rb").read())
post("/api/raw?name=" + urllib.request.quote(os.path.basename(raw)), open(raw, "rb").read())
print(f"시연 준비 끝 → {base}/   (끝내려면 Ctrl+C)", flush=True)
try:
    threading.Event().wait()
except KeyboardInterrupt:
    pass
