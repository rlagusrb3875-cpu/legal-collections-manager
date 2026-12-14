# -*- coding: utf-8 -*-
"""크롬/엣지 원격 디버깅(CDP) 연결 — 파이썬 기본 기능만 사용 (Playwright 대체).

엔진이 쓰던 Playwright 기능만 같은 이름으로 흉내 낸다.
  browser = connect(port)                  browser.contexts[0] → ctx
  ctx.pages / ctx.new_page() / ctx.on("response", fn) / ctx.remove_listener / ctx.expect_page()
  page.url / page.frames / page.goto() / page.wait_for_timeout(ms) / page.close() / page.is_closed()
  page.expect_download() / page.wait_for_load_state() / page.evaluate()
  frame.evaluate(js, arg) / frame.content() / frame.click_text(row_selector, regex)
  browser.new_browser_cdp_session().send(method, params)
"""
import base64
import json
import os
import re
import shutil
import socket
import struct
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


class CDPError(RuntimeError):
    pass


# ─────────────────────────────────────────────────────────────
# 웹소켓 (RFC 6455, 클라이언트 쪽만)
# ─────────────────────────────────────────────────────────────
class _WebSocket:
    def __init__(self, url, timeout=10):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (("?" + u.query) if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("웹소켓 연결이 끊김")
            head += chunk
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise CDPError(f"웹소켓 연결 거부: {status.decode(errors='ignore')}")
        self._buf = head.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(None)
        self._wlock = threading.Lock()

    def _read(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise EOFError
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_frame(self, opcode, payload):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        if n:
            ints = int.from_bytes(payload, "little") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "little")
            payload = ints.to_bytes(n, "little")
        with self._wlock:
            self.sock.sendall(head + mask + payload)

    def send(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def recv(self):
        parts = []
        while True:
            b0, b1 = self._read(2)
            fin, op, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                raise EOFError
            if op == 0x9:
                self._send_frame(0xA, data)
                continue
            if op == 0xA:
                continue
            parts.append(data)
            if fin:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────
# 연결
# ─────────────────────────────────────────────────────────────
class _Conn:
    def __init__(self, ws_url):
        self.ws = _WebSocket(ws_url)
        self._id = 0
        self._lock = threading.Lock()
        self._wait = {}
        self._handlers = []  # fn(method, params, session_id)
        self.closed = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            while True:
                msg = json.loads(self.ws.recv())
                if "id" in msg:
                    w = self._wait.pop(msg["id"], None)
                    if w:
                        w[1].append(msg)
                        w[0].set()
                    continue
                for h in list(self._handlers):
                    try:
                        h(msg.get("method"), msg.get("params") or {}, msg.get("sessionId"))
                    except Exception:
                        pass
        except Exception:
            pass
        self.closed = True
        for ev, box in list(self._wait.values()):
            box.append({"error": {"message": "브라우저 연결이 끊김"}})
            ev.set()

    def send(self, method, params=None, session=None, timeout=30, wait=True):
        if self.closed:
            raise CDPError("브라우저 연결이 끊김")
        with self._lock:
            self._id += 1
            mid = self._id
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        ev, box = threading.Event(), []
        if wait:
            self._wait[mid] = (ev, box)
        self.ws.send(json.dumps(msg))
        if not wait:
            return None
        if not ev.wait(timeout):
            self._wait.pop(mid, None)
            raise CDPError(f"{method}: 응답 시간 초과({timeout}초)")
        r = box[0]
        if "error" in r:
            raise CDPError(f"{method}: {r['error'].get('message')}")
        return r.get("result") or {}


def _version(port, timeout=2):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def connect(port):
    return Browser(_version(port)["webSocketDebuggerUrl"])


# ─────────────────────────────────────────────────────────────
# 브라우저 / 컨텍스트 / 페이지 / 프레임
# ─────────────────────────────────────────────────────────────
class _CdpSession:
    def __init__(self, conn):
        self._c = conn

    def send(self, method, params=None):
        return self._c.send(method, params)


class Browser:
    def __init__(self, ws_url):
        self.conn = _Conn(ws_url)
        self._targets = {}   # targetId → targetInfo
        self._sessions = {}  # targetId → sessionId
        self._pages = {}     # targetId → Page
        self._attach_lock = threading.Lock()
        self._resp_listeners = []
        self._downloads = {}  # guid → {"state", "path"}
        self._oop = {}        # 다른 주소에서 온 내장 창(iframe) sessionId → 그 창을 품은 Page
        self.conn._handlers.append(self._on_event)
        self.conn.send("Target.setDiscoverTargets", {"discover": True})
        for t in self.conn.send("Target.getTargets").get("targetInfos", []):
            self._targets[t["targetId"]] = t
        self.contexts = [Context(self)]

    # 이벤트 (읽기 스레드에서 실행 — 응답을 기다리는 명령 금지)
    def _on_event(self, method, p, sid):
        if method in ("Target.targetCreated", "Target.targetInfoChanged"):
            t = p["targetInfo"]
            self._targets[t["targetId"]] = t
        elif method == "Target.targetDestroyed":
            self._targets.pop(p["targetId"], None)
            self._sessions.pop(p["targetId"], None)
        elif method == "Target.detachedFromTarget":
            for k, v in list(self._sessions.items()):
                if v == p.get("sessionId"):
                    self._sessions.pop(k, None)
            par = self._oop.pop(p.get("sessionId"), None)
            if par:
                for k, v in list(par._oop.items()):
                    if v == p.get("sessionId"):
                        par._oop.pop(k, None)
        elif method == "Target.attachedToTarget":
            # 팝업(새 창): 멈춘 상태로 붙음 → 응답 가로채기를 켜고 바로 진행시킨다
            t, s = p["targetInfo"], p["sessionId"]
            if t.get("type") == "iframe" and sid:
                # 다른 주소의 내장 창(OOPIF): 품은 탭에 붙여 두면 frames 에서 같이 보임
                par = next((pg for tid, pg in self._pages.items() if self._sessions.get(tid) == sid), None) or self._oop.get(sid)
                if par:
                    par._oop[t["targetId"]] = s
                    self._oop[s] = par
                    for m in ("Runtime.enable", "Page.enable"):
                        self.conn.send(m, session=s, wait=False)
                    self.conn.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True},
                                   session=s, wait=False)
            elif t.get("type") == "page" and t["targetId"] not in self._sessions:
                self._sessions[t["targetId"]] = s
                self._targets.setdefault(t["targetId"], t)
                self.page(t["targetId"])
                for m in ("Runtime.enable", "Page.enable"):
                    self.conn.send(m, session=s, wait=False)
                self.conn.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True},
                               session=s, wait=False)
                if self._resp_listeners:
                    self.conn.send("Network.enable", session=s, wait=False)
            if p.get("waitingForDebugger"):
                self.conn.send("Runtime.runIfWaitingForDebugger", session=s, wait=False)
        elif method == "Browser.downloadWillBegin":
            self._downloads[p["guid"]] = {"state": "inProgress", "name": p.get("suggestedFilename")}
        elif method == "Browser.downloadProgress":
            d = self._downloads.setdefault(p["guid"], {})
            d["state"] = p.get("state")
        if sid:
            pg = next((pg for tid, pg in self._pages.items() if self._sessions.get(tid) == sid), None)
            if pg:
                pg._on_event(method, p)
            elif sid in self._oop and method == "Page.javascriptDialogOpening":
                # 내장 창 안의 알림창도 바로 「확인」, 글은 품은 탭에 기록
                self._oop[sid].dialogs.append((p.get("type", ""), p.get("message", "")))
                self.conn.send("Page.handleJavaScriptDialog", {"accept": True}, session=sid, wait=False)
            if method == "Network.responseReceived" and self._resp_listeners:
                r = p.get("response") or {}
                resp = Response(self, sid, p.get("requestId"), r)
                for fn in list(self._resp_listeners):
                    threading.Thread(target=fn, args=(resp,), daemon=True).start()

    def session_for(self, tid):
        with self._attach_lock:
            s = self._sessions.get(tid)
            if s:
                return s
            s = self.conn.send("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
            self._sessions[tid] = s
        for m in ("Runtime.enable", "Page.enable"):
            self.conn.send(m, session=s)
        try:
            self.conn.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}, session=s)
        except Exception:
            pass
        if self._resp_listeners:
            self.conn.send("Network.enable", session=s)
        return s

    def page(self, tid):
        pg = self._pages.get(tid)
        if pg is None:
            pg = self._pages[tid] = Page(self, tid)
        return pg

    def page_targets(self):
        return [t for t in self._targets.values()
                if t.get("type") == "page" and not t.get("url", "").startswith(("devtools://", "chrome-extension://"))]

    def new_browser_cdp_session(self):
        return _CdpSession(self.conn)

    def close(self):
        self.conn.ws.close()


class Response:
    def __init__(self, browser, sid, rid, r):
        self._b, self._sid, self._rid = browser, sid, rid
        self.url = r.get("url", "")
        self.status = r.get("status")
        self.headers = {k.lower(): v for k, v in (r.get("headers") or {}).items()}
        self.request = type("Req", (), {"method": (r.get("requestHeaders") or {}).get(":method", "GET")})()

    def body(self):
        # 본문이 다 받아질 때까지 잠깐 재시도
        last = None
        for _ in range(20):
            try:
                r = self._b.conn.send("Network.getResponseBody", {"requestId": self._rid}, session=self._sid, timeout=15)
                return base64.b64decode(r["body"]) if r.get("base64Encoded") else r.get("body", "").encode("latin-1", "ignore")
            except CDPError as e:
                last = e
                time.sleep(0.2)
        raise last


class _Waiter:
    def __init__(self, fn):
        self._fn = fn

    def __enter__(self):
        self._start = self._fn("start")
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            self.value = self._fn("wait", self._start)
        else:
            self._fn("abort", self._start)
        return False


class Context:
    def __init__(self, browser):
        self.browser = browser

    @property
    def pages(self):
        return [self.browser.page(t["targetId"]) for t in self.browser.page_targets()]

    def new_page(self):
        tid = self.browser.conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.browser._targets.setdefault(tid, {"targetId": tid, "type": "page", "url": "about:blank"})
        return self.browser.page(tid)

    def on(self, event, fn):
        if event != "response":
            raise ValueError(event)
        b = self.browser
        first = not b._resp_listeners
        b._resp_listeners.append(fn)
        if first:
            for tid, s in list(b._sessions.items()):
                try:
                    b.conn.send("Network.enable", session=s, timeout=5)
                except Exception:
                    pass
            try:  # 새 창(팝업)은 멈춘 채로 붙여서, 첫 응답부터 가로챈다
                b.conn.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True})
            except Exception:
                pass

    def remove_listener(self, event, fn):
        b = self.browser
        if fn in b._resp_listeners:
            b._resp_listeners.remove(fn)
        if not b._resp_listeners:
            try:
                b.conn.send("Target.setAutoAttach", {"autoAttach": False, "waitForDebuggerOnStart": False, "flatten": True})
            except Exception:
                pass
            for tid, s in list(b._sessions.items()):
                try:
                    b.conn.send("Network.disable", session=s, timeout=5)
                except Exception:
                    pass

    def expect_page(self, timeout=30000):
        b = self.browser

        def fn(stage, start=None):
            if stage == "start":
                return {t["targetId"] for t in b.page_targets()}
            if stage == "abort":
                return None
            end = time.time() + timeout / 1000
            while time.time() < end:
                new = [t for t in b.page_targets() if t["targetId"] not in start]
                if new:
                    pg = b.page(new[0]["targetId"])
                    try:
                        b.session_for(pg.target_id)
                    except Exception:
                        pass
                    return pg
                time.sleep(0.1)
            raise CDPError(f"새 창이 {timeout // 1000}초 안에 열리지 않음")
        return _Waiter(fn)


class Page:
    def __init__(self, browser, tid):
        self.browser, self.target_id = browser, tid
        self.context = browser.contexts[0] if getattr(browser, "contexts", None) else None
        self._ctx = {}  # frameId → 기본 실행 컨텍스트 id
        self._dcl = threading.Event()
        self._load = threading.Event()
        self.dialogs = []                 # 자동으로 확인을 누른 알림창 글
        self._chooser = None              # 가로챈 파일 선택 창의 backendNodeId
        self._chooser_ev = threading.Event()
        self._oop = {}                    # 다른 주소의 내장 창: frameId(=targetId) → sessionId

    def __hash__(self):
        return hash(self.target_id)

    def __eq__(self, other):
        return isinstance(other, Page) and other.target_id == self.target_id

    def _on_event(self, method, p):
        if method == "Runtime.executionContextCreated":
            c = p["context"]
            aux = c.get("auxData") or {}
            if aux.get("isDefault") and aux.get("frameId"):
                self._ctx[aux["frameId"]] = c["id"]
        elif method == "Runtime.executionContextDestroyed":
            for k, v in list(self._ctx.items()):
                if v == p.get("executionContextId"):
                    self._ctx.pop(k, None)
        elif method == "Runtime.executionContextsCleared":
            self._ctx.clear()
        elif method == "Page.domContentEventFired":
            self._dcl.set()
        elif method == "Page.loadEventFired":
            self._dcl.set()
            self._load.set()
        elif method == "Page.javascriptDialogOpening":
            # alert/confirm 은 페이지를 멈추므로 바로 「확인」 — 글은 기록해 둔다
            self.dialogs.append((p.get("type", ""), p.get("message", "")))
            sid = self.browser._sessions.get(self.target_id)
            if sid:
                self.browser.conn.send("Page.handleJavaScriptDialog", {"accept": True}, session=sid, wait=False)
        elif method == "Page.fileChooserOpened":
            self._chooser = p.get("backendNodeId")
            self._chooser_ev.set()

    @property
    def _s(self):
        return self.browser.session_for(self.target_id)

    def send(self, method, params=None, timeout=30):
        return self.browser.conn.send(method, params, session=self._s, timeout=timeout)

    @property
    def url(self):
        t = self.browser._targets.get(self.target_id)
        return (t or {}).get("url", "")

    def is_closed(self):
        return self.target_id not in self.browser._targets or self.browser.conn.closed

    def close(self):
        try:
            self.browser.conn.send("Target.closeTarget", {"targetId": self.target_id}, timeout=5)
        except Exception:
            pass
        self.browser._targets.pop(self.target_id, None)
        self.browser._pages.pop(self.target_id, None)

    # ---- 이 프로그램에서 더한 것 (지급명령 업로드)
    def screenshot(self, path):
        import base64 as _b
        r = self.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, timeout=20)
        Path(path).write_bytes(_b.b64decode(r["data"]))

    def bring_to_front(self):
        try:
            self.send("Page.bringToFront", timeout=5)
        except Exception:
            pass

    def files_by_chooser(self, click, files, timeout=12):
        """click() 으로 파일 선택 창이 뜨게 하고, 창 대신 files 를 넣는다 (OS 창은 뜨지 않음)"""
        self._chooser, self._chooser_ev = None, threading.Event()
        self.send("Page.setInterceptFileChooserDialog", {"enabled": True})
        try:
            click()
            if not self._chooser_ev.wait(timeout):
                return False
            self.send("DOM.setFileInputFiles", {"files": [str(f) for f in files], "backendNodeId": self._chooser})
            return True
        finally:
            try:
                self.send("Page.setInterceptFileChooserDialog", {"enabled": False}, timeout=5)
            except Exception:
                pass

    def popups(self):
        """이 탭이 연 창(팝업) 목록"""
        return [self.browser.page(t["targetId"]) for t in self.browser.page_targets()
                if t.get("openerId") == self.target_id]

    def wait_popup(self, before, timeout=15):
        """before(이전 팝업 id 모음)에 없던 새 팝업. 없으면 None"""
        end = time.time() + timeout
        while time.time() < end:
            for pg in self.popups():
                if pg.target_id not in before:
                    try:
                        self.browser.session_for(pg.target_id)
                    except Exception:
                        pass
                    return pg
            time.sleep(0.15)
        return None

    def wait_for_timeout(self, ms):
        time.sleep(ms / 1000)

    @property
    def frames(self):
        try:
            tree = self.send("Page.getFrameTree", timeout=10)["frameTree"]
        except Exception:
            return []
        out = []

        def walk(node):
            f = node["frame"]
            if f["id"] in self._oop:
                out.extend(self._oop_frames(f["id"], f.get("url", "")))
            else:
                out.append(Frame(self, f["id"], f.get("url", "")))
            for ch in node.get("childFrames") or []:
                walk(ch)
        walk(tree)
        seen = {f.owner for f in out if f.owner}
        for fid, sid in list(self._oop.items()):   # 나무에 안 보이는 내장 창도 빠짐없이
            if fid not in seen and sid not in {f.sid for f in out}:
                out.extend(self._oop_frames(fid, ""))
        return out

    def _oop_frames(self, fid, url):
        """다른 주소의 내장 창과 그 안의 프레임들 (자기 세션으로 실행)"""
        sid = self._oop.get(fid)
        out = [Frame(self, None, url, sid=sid, owner=fid)]
        try:
            tree = self.browser.conn.send("Page.getFrameTree", session=sid, timeout=10)["frameTree"]
        except Exception:
            return out

        def walk(node, top):
            f = node["frame"]
            if not top:
                if f["id"] in self._oop:
                    out.extend(self._oop_frames(f["id"], f.get("url", "")))
                    return
            for ch in node.get("childFrames") or []:
                walk(ch, False)
        walk(tree, True)
        return out

    def frame_offset(self, owner):
        """내장 창의 화면 위치 (진짜 마우스 좌표에 더함)"""
        try:
            self.send("DOM.enable", timeout=10)
            r = self.send("DOM.getFrameOwner", {"frameId": owner}, timeout=10)
            q = self.send("DOM.getBoxModel", {"backendNodeId": r["backendNodeId"]}, timeout=10)["model"]["content"]
            return q[0], q[1]
        except Exception:
            return 0.0, 0.0

    @property
    def main_frame(self):
        fr = self.frames
        return fr[0] if fr else Frame(self, None, self.url)

    def evaluate(self, js, arg=None):
        return self.main_frame.evaluate(js, arg)

    def goto(self, url, wait_until="domcontentloaded", timeout=30000):
        self._dcl.clear()
        self._load.clear()
        r = self.send("Page.navigate", {"url": url}, timeout=timeout / 1000)
        if r.get("errorText"):
            raise CDPError(f"페이지 열기 실패: {r['errorText']}")
        ev = self._load if wait_until == "load" else self._dcl
        if r.get("loaderId") and not ev.wait(timeout / 1000):
            raise CDPError(f"페이지가 {timeout // 1000}초 안에 열리지 않음")

    def wait_for_load_state(self, state="load", timeout=30000):
        end = time.time() + timeout / 1000
        while time.time() < end:
            try:
                rs = self.evaluate("() => document.readyState")
                if rs == "complete" or (state == "domcontentloaded" and rs == "interactive"):
                    return
            except Exception:
                pass
            time.sleep(0.2)

    def expect_download(self, timeout=30000):
        b = self.browser

        def fn(stage, start=None):
            if stage == "start":
                DL_LOCK.acquire()
                try:
                    tmp = tempfile.mkdtemp(prefix="sc_dl_")
                    b._downloads.clear()
                    b.conn.send("Browser.setDownloadBehavior",
                                {"behavior": "allowAndName", "downloadPath": tmp, "eventsEnabled": True})
                except BaseException:
                    DL_LOCK.release()
                    raise
                return tmp
            try:
                if stage == "abort":
                    return None
                end = time.time() + timeout / 1000
                while time.time() < end:
                    for guid, d in list(b._downloads.items()):
                        if d.get("state") == "completed":
                            return Download(Path(start) / guid, d.get("name"), start)
                        if d.get("state") == "canceled":
                            raise CDPError("다운로드가 취소됨")
                    time.sleep(0.1)
                raise CDPError(f"다운로드가 {timeout // 1000}초 안에 끝나지 않음")
            finally:
                try:
                    b.conn.send("Browser.setDownloadBehavior", {"behavior": "default"}, timeout=5)
                except Exception:
                    pass
                if stage == "abort":
                    shutil.rmtree(start, ignore_errors=True)
                DL_LOCK.release()
        return _Waiter(fn)


DL_LOCK = threading.Lock()   # Browser.setDownloadBehavior 는 브라우저 전체 설정 → 여러 탭이 동시에 받으면 섞임. 한 번에 하나씩


class Download:
    def __init__(self, path, name, tmp):
        self.path, self.suggested_filename, self._tmp = Path(path), name, tmp

    def save_as(self, dest):
        for _ in range(20):  # 파일 쓰기가 끝날 때까지
            if self.path.exists():
                break
            time.sleep(0.1)
        shutil.copyfile(self.path, dest)
        shutil.rmtree(self._tmp, ignore_errors=True)


class Frame:
    def __init__(self, page, frame_id, url, sid=None, owner=None):
        self.page, self.id, self.url = page, frame_id, url
        self.sid, self.owner = sid, owner   # 다른 주소의 내장 창이면 그 세션 · 품은 iframe 의 frameId

    def _send(self, method, params, timeout=30):
        if self.sid:
            return self.page.browser.conn.send(method, params, session=self.sid, timeout=timeout)
        return self.page.send(method, params, timeout=timeout)

    def offset(self):
        return self.page.frame_offset(self.owner) if self.owner else (0.0, 0.0)

    def evaluate(self, js, arg=None, timeout=60):
        js = js.strip()
        expr = f"({js})({json.dumps(arg, ensure_ascii=False)})" if re.match(r"^(async\s*)?(\(|\w+\s*=>|function)", js) else js
        params = {"expression": expr, "returnByValue": True, "awaitPromise": True, "userGesture": True}
        if self.id is not None and not self.sid:
            cid = self.page._ctx.get(self.id)
            if cid is None:  # 아직 컨텍스트 이벤트를 못 받은 프레임 → 격리 세계 대신 잠깐 대기
                for _ in range(20):
                    time.sleep(0.05)
                    cid = self.page._ctx.get(self.id)
                    if cid is not None:
                        break
            if cid is None:
                raise CDPError("프레임 실행 환경을 찾지 못함")
            params["contextId"] = cid
        r = self._send("Runtime.evaluate", params, timeout=timeout)
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            msg = ((d.get("exception") or {}).get("description") or d.get("text") or "스크립트 오류").splitlines()[0]
            raise CDPError(msg)
        return (r.get("result") or {}).get("value")

    def set_files(self, js_find, files):
        """js_find(문자열 식)로 찾은 input[type=file] 에 파일을 넣는다 (change 이벤트도 일어남)"""
        params = {"expression": js_find, "returnByValue": False}
        if self.id is not None and not self.sid and self.page._ctx.get(self.id) is not None:
            params["contextId"] = self.page._ctx[self.id]
        r = self._send("Runtime.evaluate", params)
        oid = (r.get("result") or {}).get("objectId")
        if not oid:
            return False
        self._send("DOM.setFileInputFiles", {"files": [str(f) for f in files], "objectId": oid})
        return True

    def content(self):
        return self.evaluate("() => document.documentElement ? document.documentElement.outerHTML : ''")

    def click_text(self, row_selector, pattern):
        """row_selector 안의 버튼/링크 중 글자가 pattern(정규식)에 맞는 마지막 것을 누른다."""
        ok = self.evaluate(r"""
([sel, pat]) => {
  const row = document.querySelector(sel);
  if (!row) return false;
  const re = new RegExp(pat);
  const els = [...row.querySelectorAll('button, a')].filter(e => re.test(e.innerText || e.textContent || ''));
  if (!els.length) return false;
  els[els.length - 1].click();
  return true;
}""", [row_selector, pattern])
        if not ok:
            raise CDPError(f"'{pattern}' 버튼을 찾지 못함")
