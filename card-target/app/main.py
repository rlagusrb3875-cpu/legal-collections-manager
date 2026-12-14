# -*- coding: utf-8 -*-
"""카드 압류대상 추출 — 시작 파일.

  1) 앱 창 모드 (기본): pywebview (Windows는 Edge WebView2) 자기 창 하나
  2) 브라우저 모드 (예비): 창을 못 띄우면 원본처럼 기본 브라우저로 연다. --browser 로 강제 가능
  --self-test : 바탕화면에 「카드압류대상추출_자가진단.txt」
"""
import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (HERE, os.path.join(ROOT, "lib")):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

APP_NAME = "카드압류대상추출"
VERSION = "1.2.0"
APP_ID = "kadeu"     # 화면 이름표 — web/index.html 의 data-app-id 와 같아야 함
APP_PORT = 42081    # 주소 번호 칸 42081~42089 (case-manager 와 같은 포트 칸 규칙)
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "CardTarget")
ERROR_LOG = os.path.join(DATA_DIR, "오류기록.txt")


def _log_error(msg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg.rstrip() + "\n")
    except OSError:
        pass


def _stamp():
    try:
        with open(os.path.join(HERE, "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or VERSION
    except OSError:
        return VERSION


def start_server():
    """로컬 서버를 자기 칸 번호로 띄운다 (127.0.0.1 전용)."""
    from http.server import ThreadingHTTPServer
    import ports
    import server

    port = ports.pick(APP_PORT, _log_error)
    if port is None:
        raise RuntimeError(f"주소 번호 {APP_PORT}~{APP_PORT + ports.BAND - 1} 이 모두 사용 중")
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}/"


def _check_screen(window):
    """창에 뜬 화면이 정말 이 프로그램 화면인지 (번호가 겹쳐 남의 화면이 뜨는 일 방지)"""
    import ports
    try:
        got = window.evaluate_js(ports.CHECK_JS)
    except Exception:
        return
    if got != APP_ID and not getattr(window, "_wrong_screen", False):
        window._wrong_screen = True
        _log_error(f"다른 프로그램 화면이 떴음 (이름표 {got!r}) — 막음")
        window.load_html(ports.wrong_screen_html(APP_NAME))


def _clear_old_cache(storage):
    """판이 바뀌면 앱 창의 캐시만 비운다 — 저장한 작업(IndexedDB)·열 지정 기억은 그대로"""
    import shutil
    mark = os.path.join(DATA_DIR, "webview_version.txt")
    stamp = _stamp()
    try:
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == stamp:
                return
    except OSError:
        pass
    left = False
    for sub in ("Cache", "Code Cache", "Service Worker"):
        d = os.path.join(storage, "EBWebView", "Default", sub)
        shutil.rmtree(d, ignore_errors=True)
        left = left or os.path.exists(d)
    if left:
        return
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(mark, "w", encoding="utf-8") as f:
            f.write(stamp)
    except OSError:
        pass


def run_app():
    import webview

    _, url = start_server()
    # 엑셀 받기(결과·원자료 양식)는 「다른 이름으로 저장」 창으로
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    window = webview.create_window(
        "카드 압류대상 추출", url=url,
        width=1320, height=880, min_size=(1000, 680), background_color="#F4F6FA", text_select=True)
    window.events.loaded += lambda: _check_screen(window)
    storage = os.path.join(DATA_DIR, "webview")
    _clear_old_cache(storage)
    gui = "edgechromium" if sys.platform == "win32" else None  # 구형 IE 화면 방지 — 없으면 예외 → 브라우저 모드
    webview.start(gui=gui, private_mode=False, storage_path=storage, debug="--debug" in sys.argv,
                  icon=os.path.join(HERE, "app.ico"))


def run_browser():
    """예비: 원본처럼 기본 브라우저로 연다. 브라우저 탭을 닫아도 서버는 남으므로 창 닫기 안내를 띄운다."""
    import webbrowser
    httpd, url = start_server()
    webbrowser.open(url)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, "앱 창을 띄우지 못해 인터넷 브라우저로 열었습니다.\n\n다 쓰셨으면 이 창의 [확인]을 눌러 프로그램을 끝내 주세요.",
                APP_NAME, 0x40)
            return
        except Exception:
            pass
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        httpd.shutdown()


def self_test():
    lines = [f"{APP_NAME} 자가진단  {time.strftime('%Y-%m-%d %H:%M:%S')}", f"판: {_stamp()}",
             f"파이썬: {sys.version.split()[0]}  ({sys.executable})", f"자료 폴더: {DATA_DIR}"]

    def check(name, fn):
        try:
            r = fn()
            lines.append(f"[정상] {name}" + (f" — {r}" if r else ""))
        except Exception as e:
            lines.append(f"[문제] {name} — {type(e).__name__}: {e}")

    check("화면 서버", lambda: __import__("server") and None)
    check("PDF 부품(pypdfium2)", lambda: getattr(__import__("pypdfium2"), "PdfDocument") and None)
    check("엑셀 부품(openpyxl)", lambda: __import__("openpyxl").__version__)

    def ocr_check():
        from core import ocr
        if not ocr.available():
            raise RuntimeError("RapidOCR 또는 모델 없음 — 그림 PDF 를 못 읽음")
        ocr._engine()
        return "모델 2개 준비됨"
    check("그림 PDF 읽기(RapidOCR)", ocr_check)
    check("창 부품(pywebview)", lambda: getattr(__import__("webview"), "__version__", "") or None)

    def webview2():
        if sys.platform != "win32":
            return "Windows 아님"
        import winreg
        keys = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}")]
        for hive, key in keys:
            try:
                with winreg.OpenKey(hive, key) as k:
                    return "판 " + winreg.QueryValueEx(k, "pv")[0]
            except OSError:
                continue
        raise RuntimeError("Edge WebView2 런타임을 찾지 못함 (브라우저 모드로 열립니다)")
    check("Edge WebView2", webview2)

    def port():
        import ports
        p = ports.pick(APP_PORT)
        if p is None:
            raise RuntimeError(f"{APP_PORT}~{APP_PORT + ports.BAND - 1} 모두 사용 중")
        return f"{p} 사용 가능"
    check("주소 번호", port)

    try:
        with open(ERROR_LOG, encoding="utf-8") as f:
            tail = f.read().splitlines()[-30:]
        lines += ["", "— 오류기록 마지막 30줄 —", *tail]
    except OSError:
        pass
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    out = os.path.join(desktop if os.path.isdir(desktop) else DATA_DIR, f"{APP_NAME}_자가진단.txt")
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\r\n".join(lines) + "\r\n")
    print(out)


def main():
    if "--self-test" in sys.argv:
        self_test()
        return 0
    if "--browser" not in sys.argv:
        try:
            run_app()
            return 0
        except Exception:
            _log_error("앱 창을 띄우지 못함 → 브라우저 모드\n" + traceback.format_exc())
    try:
        run_browser()
        return 0
    except Exception:
        _log_error("시작 실패\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
