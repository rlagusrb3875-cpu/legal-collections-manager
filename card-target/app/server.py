# -*- coding: utf-8 -*-
"""카드 압류대상 추출 — 화면용 로컬 서버 (127.0.0.1 전용).

GET  /                    화면
GET  /api/state           지금 넣은 PDF·원자료·결과 요약
POST /api/pdf?name=…      PDF 한 개 (본문 = 파일 그대로) → 읽은 카드
POST /api/pdf/clear       넣은 PDF 모두 지우기
POST /api/raw?name=…      압류추심 원자료 엑셀/CSV
POST /api/raw/clear
POST /api/clear           넣은 자료 모두 지우기
GET  /api/template.xlsx   원자료 양식
GET  /api/result          판정 결과(JSON)
GET  /api/result.xlsx     결과 엑셀
GET  /api/names           기관 이름표 글     POST /api/names (본문 = 글) 저장
GET  /api/pdftext?name=…  그 PDF 글자를 줄·칸 그대로 (양식 맞출 때 확인용, 주민번호·계좌 같은 긴 숫자는 가림)

개인정보 (v1.2.0, 검토 의견 반영)
  · 넣은 PDF · 원자료 · 결과 엑셀은 디스크(임시폴더)에 쓰지 않고 이 프로그램 메모리에서만 다룬다.
    「지우기」 · 「처음부터」를 누르거나 프로그램을 끄면 사라진다. 결과 엑셀은 사용자가 저장한 곳에만 남는다.
  · 예전 판(v1.1.x 이하)이 임시폴더에 남긴 cardt_* 폴더는 시작할 때 지운다.
  · 127.0.0.1 에서만 받고, 주소(Host)가 이 PC 가 아니거나 다른 사이트에서 온 요청은 막는다.
  · 디스크에 남는 것은 기관 이름표(직접 더한 줄)와 오류기록뿐 — 개인정보 없음.
"""
import glob
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

from core import judge, kcb_pdf, names, report, seizure

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
DATA_DIR = os.environ.get("CARDT_DATA_DIR") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "CardTarget")
NAMES_FILE = os.path.join(DATA_DIR, "기관이름표.txt")
MAX_BODY = 60 * 1024 * 1024

LOCK = threading.Lock()
STATE = {"pdfs": {}, "pdf_bytes": {}, "raw": None, "raw_name": "", "raw_error": ""}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


def purge_old_temp():
    """예전 판이 임시폴더에 남긴 PDF · 원자료 사본(cardt_*) 지우기"""
    n = 0
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "cardt_*")):
        try:
            shutil.rmtree(d) if os.path.isdir(d) else os.remove(d)
            n += 1
        except OSError:
            pass
    return n


purge_old_temp()

_LONG_NUM = re.compile(r"\d{6}\s*-\s*\d{7}|(?<!\d)\d{10,}(?!\d)|\d{2,6}-\d{2,6}-\d{4,8}")


def mask_numbers(text):
    """주민번호 · 계좌 · 전화처럼 긴 숫자는 가림 (날짜 8자리는 그대로)"""
    return _LONG_NUM.sub(lambda m: re.sub(r"\d", "*", m.group()), text)


def clear_all():
    with LOCK:
        STATE["pdfs"].clear()
        STATE["pdf_bytes"].clear()
        STATE["raw"], STATE["raw_name"], STATE["raw_error"] = None, "", ""


def user_names():
    """사용자가 더한 줄만 (기본 이름표와 같은 줄 · 예전 판 기본값 줄은 뺌)"""
    try:
        with open(NAMES_FILE, encoding="utf-8") as f:
            return names.user_lines(f.read())
    except OSError:
        return ""


def names_text():
    """화면에 보일 이름표 = 기본 이름표 + 사용자가 더한 줄"""
    u = user_names()
    return names.DEFAULT_TABLE + (("\n# ---- 직접 더한 이름 ----\n" + u + "\n") if u else "")


def matcher():
    # 기본 이름표 + 사용자 줄 (새 판에서 기본 이름이 바뀌어도 반영 — 같은 이름은 사용자 줄이 이김)
    return names.Matcher(names_text())


def compute():
    with LOCK:
        pdfs = dict(STATE["pdfs"])
        raw = STATE["raw"]
    return judge.judge(pdfs, raw, matcher())


def summary():
    with LOCK:
        files = []
        for fn, r in sorted(STATE["pdfs"].items()):
            files.append({"name": fn, "key": judge.debtor_key_of(fn), "cards": len(r.get("rows", [])),
                          "problem": r.get("problem"), "pages": r.get("pages"), "header": r.get("header", ""),
                          "ocr": bool(r.get("ocr"))})
        raw = STATE["raw"]
        rs = None
        if raw:
            rs = {"name": STATE["raw_name"], "debtors": len(raw["apps"]), "lines": raw["lines"],
                  "apps": sum(len(v) for v in raw["apps"].values()), "none": len(raw.get("none", [])),
                  "problems": raw["problems"][:50],
                  "problem_count": len(raw["problems"]), "sheet": raw.get("sheet", "")}
        return {"files": files, "raw": rs, "raw_error": STATE["raw_error"]}


class Handler(BaseHTTPRequestHandler):
    server_version = "CardTarget"

    def log_message(self, *a):
        pass

    # ---- 보내기
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _xlsx(self, write, filename):
        """엑셀을 메모리에서 만들어 바로 보냄 (디스크에 안 남김)"""
        buf = io.BytesIO()
        write(buf)
        data = buf.getvalue()
        q = urllib.parse.quote(filename)
        self._send(200, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   {"Content-Disposition": f"attachment; filename=\"result.xlsx\"; filename*=UTF-8''{q}"})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("파일이 너무 큽니다 (60MB 넘음)")
        return self.rfile.read(n)

    def _allowed(self):
        """이 PC 의 이 프로그램 화면에서 온 요청만 (다른 사이트 · 다른 주소로 들어온 요청 막기)"""
        port = self.server.server_address[1]
        ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if (self.headers.get("Host") or "") not in ok:
            return False
        org = self.headers.get("Origin")
        return not org or org in {"http://" + h for h in ok} or org == "null"

    def _q(self):
        return urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

    # ---- 받기
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if not self._allowed():
            return self._send(403, {"error": "허용되지 않은 요청"})
        try:
            if path == "/api/state":
                return self._send(200, summary())
            if path == "/api/result":
                return self._send(200, compute())
            if path == "/api/result.xlsx":
                res = compute()
                with LOCK:
                    raw = STATE["raw"]
                return self._xlsx(lambda f: report.write(f, res, raw["apps"] if raw else {}, raw["problems"] if raw else [],
                                                         raw is not None),
                                  f"카드압류대상_{time.strftime('%Y%m%d_%H%M')}.xlsx")
            if path == "/api/template.xlsx":
                return self._xlsx(seizure.make_template, "압류추심_원자료_양식.xlsx")
            if path == "/api/names":
                m = names.Matcher(names_text())
                return self._send(200, {"text": names_text(), "bad": m.bad, "default": names.DEFAULT_TABLE})
            if path == "/api/pdftext":
                name = self._q().get("name", [""])[0]
                with LOCK:
                    data = STATE["pdf_bytes"].get(name)
                if not data:
                    return self._send(404, {"error": "그 PDF가 없습니다"})
                return self._send(200, mask_numbers(kcb_pdf.dump_text(data)), "text/plain; charset=utf-8")
            return self._static(path)
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self._allowed():
            return self._send(403, {"error": "허용되지 않은 요청"})
        try:
            if path == "/api/pdf":
                name = os.path.basename(self._q().get("name", ["file.pdf"])[0])
                data = self._body()     # 디스크에 쓰지 않고 메모리에서 바로 읽음
                r = kcb_pdf.extract_cards(data)
                with LOCK:
                    STATE["pdfs"][name] = r
                    STATE["pdf_bytes"][name] = data
                return self._send(200, {"name": name, "key": judge.debtor_key_of(name), "cards": len(r["rows"]),
                                        "problem": r["problem"], "rows": r["rows"]})
            if path == "/api/pdf/clear":
                with LOCK:
                    STATE["pdfs"].clear()
                    STATE["pdf_bytes"].clear()
                return self._send(200, {"ok": True})
            if path == "/api/raw":
                name = os.path.basename(self._q().get("name", ["raw.xlsx"])[0])
                data = self._body()
                if not os.path.splitext(name)[1]:
                    name += ".xlsx"
                try:
                    r = seizure.read_seizures(name, data)
                except Exception as e:
                    with LOCK:
                        STATE["raw"], STATE["raw_name"], STATE["raw_error"] = None, name, str(e)
                    return self._send(400, {"error": str(e)})
                with LOCK:
                    STATE["raw"], STATE["raw_name"], STATE["raw_error"] = r, name, ""
                return self._send(200, summary()["raw"])
            if path == "/api/clear":
                clear_all()
                return self._send(200, {"ok": True})
            if path == "/api/raw/clear":
                with LOCK:
                    STATE["raw"], STATE["raw_name"], STATE["raw_error"] = None, "", ""
                return self._send(200, {"ok": True})
            if path == "/api/names":
                text = self._body().decode("utf-8")
                m = names.Matcher(text)
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(NAMES_FILE, "w", encoding="utf-8") as f:
                    f.write(names.user_lines(text.replace("# ---- 직접 더한 이름 ----", "")))
                return self._send(200, {"ok": True, "bad": m.bad})
            return self._send(404, {"error": "없는 주소"})
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
        if not full.startswith(WEB) or not os.path.isfile(full):
            return self._send(404, "없음", "text/plain; charset=utf-8")
        with open(full, "rb") as f:
            data = f.read()
        return self._send(200, data, TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))


if __name__ == "__main__":   # 개발용: python app/server.py --port 8791
    import sys
    from http.server import ThreadingHTTPServer
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 42081
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"http://127.0.0.1:{port}/")
    httpd.serve_forever()
