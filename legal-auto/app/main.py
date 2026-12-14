# -*- coding: utf-8 -*-
"""법조치 자동화 — 시작 파일 (압류추심 검수 + 지급명령 업로드를 한 창에)

  기본        : 앱 창 (Windows 는 Edge WebView2), 주소 번호 42071~42079 칸
  --browser   : 앱 창을 못 띄울 때 예비 — 내 PC 안(127.0.0.1)에서만 열리는 화면을 Edge 로
  --serve     : 창 없이 화면 서버만 (개발·시험용)  [--port 번호]
  --self-test : 바탕화면에 자가 진단 TXT

화면 → 기능 호출 이름: 「sz.이름」 압류추심 · 「po.이름」 지급명령 · 「hub.이름」 공통
자료 폴더는 예전 그대로: 문서\\압류추심검수 · %LOCALAPPDATA%\\PayOrderUpload, 공통 설정만 %LOCALAPPDATA%\\LegalAuto
"""
import json
import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(HERE, "core"), HERE, os.path.join(ROOT, "lib")):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

APP_NAME = "법조치 자동화"
VERSION = "3.7.2"
APP_ID = "beopjochi"   # 화면 이름표 — ui/index.html 의 data-app-id 와 같아야 함
APP_PORT = 42071       # 주소 번호 칸 42071~42079
UI_DIR = os.path.join(HERE, "ui")

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import ports  # noqa: E402
from hub import DATA, Hub  # noqa: E402


def _log_error(msg):
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "오류기록.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass


def build():
    """두 일의 기능을 만들고 공통(hub)에 묶는다"""
    import bridge_po
    import bridge_sz
    import engine as E

    sz, po = bridge_sz.Bridge(), bridge_po.Bridge()
    hub = Hub(sz, po)
    sz.hub = po.hub = hub

    # 압류추심 엔진: 채권 주소·브라우저 설정을 공통에서
    orig_load = E.load_config

    def load_config():
        cfg = orig_load()
        cfg["case_urls"] = [{"name": b["name"], "tpl": b["tpl"]} for b in hub.cfg["books"]]
        cfg["case_url_i"] = hub.cfg["book_i"]
        cfg.update(hub.browser_cfg())
        return cfg
    E.load_config = load_config
    E.launch_browser = lambda cfg: hub.browser_open()
    po.browser_open = hub.browser_open if hasattr(po, "browser_open") else None
    hub.sync()
    return hub, sz, po


HUB, SZ, PO = build()
TARGETS = {"sz": SZ, "po": PO, "hub": HUB}
VERSIONS = {"sz": __import__("bridge_sz").VERSION, "po": __import__("bridge_po").VERSION}


def dispatch(name, args):
    """화면에서 온 호출 하나를 처리. {ok, data|error}"""
    pre, _, fn_name = (name or "").partition(".")
    obj = TARGETS.get(pre)
    if obj is None or not fn_name or fn_name.startswith("_") or not callable(getattr(obj, fn_name, None)):
        return {"ok": False, "error": f"알 수 없는 기능: {name}"}
    try:
        fn = getattr(obj, fn_name)
        data = fn(**(args or {})) if isinstance(args, dict) else fn(*(args or []))
        return {"ok": True, "data": data}
    except Exception as ex:
        _log_error(f"{name}: {traceback.format_exc()}")
        return {"ok": False, "error": str(ex) or ex.__class__.__name__}


def _hub_about():
    return {"app": APP_NAME, "version": VERSION, "versions": VERSIONS}


HUB.about = _hub_about


class JsApi:
    def call(self, name, args=None):
        return dispatch(name, args)


# ---------------------------------------------------------------- 앱 창
def _check_screen(window):
    try:
        got = window.evaluate_js(ports.CHECK_JS)
    except Exception:
        return
    if got != APP_ID and not getattr(window, "_wrong_screen", False):
        window._wrong_screen = True
        _log_error(f"다른 프로그램 화면이 떴음 (이름표 {got!r}) — 막음")
        window.load_html(ports.wrong_screen_html(APP_NAME))


def _bind_drop(window):
    """파일을 창에 끌어다 놓으면: PDF → 계약서 보관함, 엑셀 → 지금 보는 일의 신청 리스트"""
    try:
        from webview.dom import DOMEventHandler
    except Exception:
        return

    def on_drop(e):
        try:
            files = [f.get("pywebviewFullPath") for f in (e.get("dataTransfer") or {}).get("files", [])]
            files = [f for f in files if f]
            if not files:
                return
            pdfs = [f for f in files if f.lower().endswith(".pdf")]
            lists = [f for f in files if f.lower().endswith((".xlsx", ".xls", ".csv", ".xlsm"))]
            app = window.evaluate_js("window.hubCurrentApp ? window.hubCurrentApp() : 'po'") or "po"
            res = {"app": app}
            if pdfs:
                res["vault"] = dispatch("po.vault_add", {"paths": pdfs})
            if lists:
                res["list"] = dispatch(f"{app}.load_list", {"path": lists[0]})
            window.evaluate_js(f"window.hubDropped && window.hubDropped({json.dumps(res, ensure_ascii=False, default=str)})")
        except Exception:
            _log_error("drop: " + traceback.format_exc())

    try:
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
    except Exception:
        _log_error("drop bind: " + traceback.format_exc())


def _clear_old_cache(storage):
    import shutil
    mark = os.path.join(DATA, "webview_version.txt")
    try:
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == VERSION:
                return
    except OSError:
        pass
    for sub in ("Cache", "Code Cache", "Service Worker"):
        shutil.rmtree(os.path.join(storage, "EBWebView", "Default", sub), ignore_errors=True)
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(mark, "w", encoding="utf-8") as f:
            f.write(VERSION)
    except OSError:
        pass


def run_app():
    import webview
    port = ports.pick(APP_PORT, _log_error)
    if port is None:
        raise RuntimeError(f"주소 번호 {APP_PORT}~{APP_PORT + ports.BAND - 1} 이 모두 사용 중")
    window = webview.create_window(
        f"{APP_NAME} {VERSION}", url=os.path.join(UI_DIR, "index.html"), js_api=JsApi(),
        width=1480, height=940, min_size=(1100, 680), background_color="#F3F5F9", text_select=True)
    SZ.window = PO.window = window

    def loaded():
        _check_screen(window)
        _bind_drop(window)
    window.events.loaded += loaded
    storage = os.path.join(DATA, "webview")
    _clear_old_cache(storage)
    gui = "edgechromium" if sys.platform == "win32" else None
    webview.start(gui=gui, private_mode=False, storage_path=storage, http_port=port,
                  debug="--debug" in sys.argv, icon=os.path.join(HERE, "app.ico"))
    try:
        SZ._flush()   # 창을 닫을 때 밀린 결과 저장(엑셀·results.json)을 끝까지
    except Exception:
        pass


# ---------------------------------------------------------------- 브라우저 모드 (예비·개발)
def run_browser(open_window=True, port=None):
    import mimetypes
    import webbrowser
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import unquote, urlparse

    class Hd(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = unquote(urlparse(self.path).path).lstrip("/") or "index.html"
            full = os.path.normpath(os.path.join(UI_DIR, path))
            if not full.startswith(UI_DIR) or not os.path.isfile(full):
                return self._send(404, b"not found", "text/plain")
            with open(full, "rb") as f:
                body = f.read()
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, body, ctype)

        def do_POST(self):
            if self.path != "/api":
                return self._send(404, b"", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) or b"{}")
            res = dispatch(req.get("name", ""), req.get("args"))
            self._send(200, json.dumps(res, ensure_ascii=False, default=str).encode("utf-8"), "application/json")

    if port is None:
        port = ports.pick(APP_PORT, _log_error)
        if port is None:
            raise RuntimeError("주소 번호 칸이 모두 사용 중")
    srv = ThreadingHTTPServer(("127.0.0.1", port), Hd)
    url = f"http://127.0.0.1:{port}/index.html?mode=browser"
    print("화면 주소:", url, flush=True)
    if open_window:
        opened = False
        if sys.platform == "win32":
            import subprocess
            for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
                if os.path.exists(exe):
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1480,940"])
                    opened = True
                    break
        if not opened:
            webbrowser.open(url)

        def watchdog():  # 화면을 닫으면 스스로 종료 — 돌아가는 중이면 끝날 때까지 기다림
            while True:
                time.sleep(5)
                last = max(SZ.last_poll, PO.last_poll)
                if not HUB.running() and time.time() - last > 25:
                    os._exit(0)
        SZ.last_poll = PO.last_poll = time.time() + 30
        threading.Thread(target=watchdog, daemon=True).start()
    srv.serve_forever()


# ---------------------------------------------------------------- 자가 진단
def self_test():
    lines = [f"{APP_NAME} {VERSION} 자가 진단 ({time.strftime('%Y-%m-%d %H:%M')})",
             f"  압류추심 검수 {VERSIONS['sz']} · 지급명령 업로드 {VERSIONS['po']}",
             f"Python {sys.version.split()[0]} / {sys.platform}", f"위치: {ROOT}", f"공통 설정: {DATA}",
             f"압류추심 자료: {SZ.data}", f"지급명령 자료: {__import__('bridge_po').DATA}", ""]
    for mod in ("openpyxl", "PIL", "pypdfium2", "webview", "clr", "sqlite3", "winocr"):
        try:
            m = __import__(mod)
            lines.append(f"[정상] {mod} {getattr(m, '__version__', '')}")
        except Exception as ex:
            lines.append(f"[{'참고' if mod == 'winocr' else '문제'}] {mod}: {ex}")
    p = ports.pick(APP_PORT)
    lines.append(f"[{'정상' if p else '문제'}] 화면 주소 번호: {p or '42071~42079 모두 사용 중'}")
    ok = HUB.browser_ready()
    lines.append(f"[{'정상' if ok else '참고'}] 작업용 브라우저(포트 {HUB.cfg['cdp_port']}): {'열려 있음' if ok else '아직 열지 않음'}")
    lines.append(f"[정상] 채권: {', '.join(b['name'] for b in HUB.cfg['books'])}")
    lines.append(f"[정상] 검수원장: {sum(SZ.ledger.count().values())}건")
    desk = os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Desktop")
    out = os.path.join(desk if os.path.isdir(desk) else str(DATA), "법조치자동화_자가진단.txt")
    try:
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception:
        pass
    print("\n".join(lines))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    elif "--browser" in sys.argv or "--serve" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else None
        run_browser(open_window="--serve" not in sys.argv, port=port)
    else:
        try:
            run_app()
        except Exception:
            _log_error("앱 창을 열지 못해 브라우저 모드로 전환: " + traceback.format_exc())
            run_browser()
