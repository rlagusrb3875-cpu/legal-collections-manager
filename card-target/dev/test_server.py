# -*- coding: utf-8 -*-
"""서버 개인정보 처리 시험: 디스크에 안 남김 · 이 PC 주소만 · 지우기 · 긴 숫자 가림.  .venv/bin/python dev/test_server.py"""
import glob, os, sys, tempfile, threading, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app")); sys.path.insert(0, HERE)
os.environ["CARDT_DATA_DIR"] = tempfile.mkdtemp(prefix="cardtest_data_")
old = tempfile.mkdtemp(prefix="cardt_")                         # 예전 판이 남긴 사본 흉내
open(os.path.join(old, "x.pdf"), "wb").write(b"%PDF")
import make_samples
src = tempfile.mkdtemp(prefix="cardtest_src_"); make_samples.sample_kcb(src)
import server                                                  # 가져올 때 예전 사본을 지움
from http.server import ThreadingHTTPServer
assert not os.path.exists(old), "예전 cardt_ 폴더가 안 지워짐"
httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler); port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"
tmpdir = tempfile.gettempdir()
before = set(os.listdir(tmpdir))

def req(path, data=None, headers=None):
    r = urllib.request.Request(base + path, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(r) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

pdf = open(os.path.join(src, "K600006.pdf"), "rb").read()
assert req("/api/pdf?name=K600006.pdf", pdf)[0] == 200
code, x = req("/api/result.xlsx"); assert code == 200 and x[:2] == b"PK"
assert req("/api/template.xlsx")[0] == 200
code, t = req("/api/pdftext?name=K600006.pdf"); assert code == 200
after = set(os.listdir(tmpdir))
new = [n for n in after - before if "cardt" in n.lower() or n.lower().endswith((".pdf", ".xlsx"))]
assert not new, f"임시폴더에 남은 것: {new}"
assert not glob.glob(os.path.join(tmpdir, "cardt_*"))
# 다른 주소 · 다른 사이트에서 온 요청은 막음
assert req("/api/state", headers={"Host": "evil.example"})[0] == 403
assert req("/api/clear", b"", {"Origin": "http://evil.example"})[0] == 403
# 지우기
assert req("/api/clear", b"")[0] == 200
assert server.STATE["pdfs"] == {} and server.STATE["pdf_bytes"] == {}
assert req("/api/pdftext?name=K600006.pdf")[0] == 404
# 긴 숫자 가림 (날짜 8자리는 그대로)
m = server.mask_numbers("900101-1234567 / 9001011234567 / 110-123-456789 / 010-1234-5678 / 20260310 / 2025-03-10")
assert "1234567" not in m and "456789" not in m and "5678" not in m and "20260310" in m and "2025-03-10" in m, m
print("서버 시험 통과")
httpd.shutdown()
