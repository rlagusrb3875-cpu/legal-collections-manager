# -*- coding: utf-8 -*-
"""법조치 자동화 — 두 일(압류추심 검수 · 지급명령 업로드)이 같이 쓰는 것

  · 채권 목록 (관리 사이트 전산 주소 틀) — 대시보드에서 고르고 더하고, 주소는 평소 잠금
  · 작업용 브라우저 하나 (연결 번호·프로필 하나, 관리 사이트 로그인 한 번)
  · 한 번에 한 일만 브라우저를 씀 + 「끝나면 바로 시작」 대기
  · 채권 자동 판별 (첫 건을 열어 보고 맞는 채권으로)
  · 첫 화면 요약 (두 일 숫자·걸린 시간·최근 알림)

자료: %LOCALAPPDATA%\\LegalAuto\\hub.json  (두 일의 자료 폴더는 예전 자리 그대로)
"""
import copy
import json
import os
import re
import threading
import time
from pathlib import Path

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "LegalAuto"
HOST = "https://crm{code}.example.com"
TPL = HOST + "/legal?debtorId={{채무자키}}&caseId={{법조치키}}"
IMG = HOST + "/collect/file?debtorId={{채무자키}}"


def make_book(code, name=""):
    code = re.sub(r"\D", "", str(code or ""))
    if not code:
        raise ValueError("전산 번호(예: 1103)를 넣어 주세요")
    return {"name": (name or "").strip() or f"{code} 채권", "code": code,
            "tpl": TPL.format(code=code), "img": IMG.format(code=code)}


# 주소 모양이 다른 채권 (crm번호 가 없는 본 주소). 현업 확인: 「가온 https://crm.example.com/」
# 법조치·이미지 화면 경로는 crm 채권과 같음 (현업 확인)
GAON = {"name": "가온", "code": "", "login": "https://crm.example.com/",
          "tpl": "https://crm.example.com/legal?debtorId={채무자키}&caseId={법조치키}",
          "img": "https://crm.example.com/collect/file?debtorId={채무자키}"}
SEED = {"가온": GAON}   # 이미 쓰던 PC 에도 한 번만 넣음 (지우면 다시 안 넣음 — 설정 seeded 에 적어 둠)


PO_ROUGH_SEC = 30   # 지급명령: 올린 기록이 없을 때 예상 시간에 쓰는 건당 초 (대략)

DEFAULTS = {
    "books": [make_book("1101"), make_book("1102"), dict(GAON)],
    "book_i": 0,
    "seeded": list(SEED),      # 새 판에서 보탠 기본 채권 중 이미 넣은 것
    "auto_book": True,         # 시작할 때 첫 건을 열어 보고 채권이 맞는지 확인 (틀리면 맞는 채권으로)
    "cdp_port": 9262,          # 예전 두 번호(압류추심 9222 · 지급명령 9262) → 하나로
    "browser_path": "",
    "login_url": "https://crm1101.example.com/",   # 채권 주소를 모를 때만 씀 (평소엔 지금 채권의 처음 주소)
    "book_open": True,         # 채권을 고르면 작업용 브라우저에 그 채권 주소를 열고 로그인 단추를 누름 (아이디·비밀번호는 브라우저 저장값)
    "start": "home",           # 켤 때: home(첫 화면) | last(마지막에 쓰던 화면)
    "last": "home",
    "login_wait": True,        # 로그인이 풀리면 멈추고 기다렸다가 로그인되면 이어서
    "nav_fold": [],            # 왼쪽 메뉴에서 접어 둔 묶음 (sz · po · common)
    "side_narrow": False,      # 왼쪽 메뉴를 아이콘만 보이게 좁힘
    "theme": "light",          # 화면 색: light(밝게) | dark(어둡게) — 통합 틀 · 압류추심 · 지급명령 모두
}
APP_LABEL = {"sz": "압류추심 검수", "po": "지급명령 업로드"}


def _ro(word):
    """「…」(으)로 — 받침 있으면 「으로」, 없거나 ㄹ 받침이면 「로」"""
    w = str(word or "").strip()
    c = w[-1:] or "가"
    if "가" <= c <= "힣":
        jong = (ord(c) - 0xAC00) % 28
        return "로" if jong in (0, 8) else "으로"
    return "으로" if c in "013678" else "로"


def _jload(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _jsave(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# 열어 본 화면이 그 건인지 / 로그인 화면인지 (모든 프레임)
JS_PROBE = r"""(lk) => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const login = [...document.querySelectorAll('input[type=password]')].some(vis);
  const text = document.body ? document.body.innerText : '';
  const vals = [...document.querySelectorAll('input,textarea')].map(e => e.value || '').join(' ');
  return {login, has: text.includes(lk) || vals.includes(lk), len: text.length};
}"""


class Hub:
    def __init__(self, sz=None, po=None):
        self.sz, self.po = sz, po
        self.cfg = self._load()
        self.lock = threading.RLock()
        self.queued = None          # {"app": "sz", "args": {...}, "at": 시각}
        self.msgs = []              # [(시각, 글, 종류)]
        self.login = {}             # 로그인 기다리는 중: {"app": .., "since": ..}
        self.opening = threading.Lock()  # 채권 주소 열기 (한 번에 하나)
        threading.Thread(target=self._watch, daemon=True).start()

    # ------------------------------------------------------------ 설정
    def _load(self):
        c = copy.deepcopy(DEFAULTS)
        saved = _jload(DATA / "hub.json", {})
        for k, v in saved.items():
            if k in c:
                c[k] = v
        if not c["books"]:
            c["books"] = copy.deepcopy(DEFAULTS["books"])
        if "seeded" not in saved and saved:
            c["seeded"] = []
        import portal as H
        from urllib.parse import urlsplit
        hosts = {urlsplit(H.book_home(b) or "").netloc for b in c["books"]}
        for name, b in SEED.items():
            if name not in c["seeded"]:
                if urlsplit(b["login"]).netloc not in hosts and all(x["name"] != name for x in c["books"]):
                    c["books"].append(dict(b))
                c["seeded"].append(name)
        c["book_i"] = min(max(int(c.get("book_i") or 0), 0), len(c["books"]) - 1)
        return c

    def _save(self):
        _jsave(DATA / "hub.json", self.cfg)

    def msg(self, text, kind="", app=""):
        self.msgs.append((time.strftime("%H:%M:%S"), str(text), kind, app))
        del self.msgs[:-200]

    def info(self):
        return {"cfg": self.cfg, "running": self.running(), "queued": self.queued, "login": self.login,
                "browser": self.browser_ready()}

    def save(self, cfg):
        for k, v in (cfg or {}).items():
            if k in DEFAULTS and k not in ("books", "book_i"):
                self.cfg[k] = v
        self.cfg["cdp_port"] = int(self.cfg.get("cdp_port") or 9262)
        self._save()
        self.sync()
        return self.info()

    def set_last(self, view):
        if view != self.cfg.get("last"):
            self.cfg["last"] = str(view)[:40]
            self._save()
        return True

    # ------------------------------------------------------------ 채권
    def book(self):
        bs = self.cfg["books"]
        return bs[min(max(int(self.cfg.get("book_i") or 0), 0), len(bs) - 1)]

    def books(self):
        return {"books": self.cfg["books"], "book_i": self.cfg["book_i"]}

    def set_book(self, i, why=""):
        i = int(i)
        if not 0 <= i < len(self.cfg["books"]):
            raise ValueError("없는 채권입니다")
        if self.running():
            raise RuntimeError("돌아가는 중에는 채권을 바꿀 수 없어요. 끝나거나 멈춘 뒤 바꿔 주세요.")
        changed = i != self.cfg["book_i"]
        self.cfg["book_i"] = i
        self._save()
        self.sync()
        if changed:
            self.msg(f"채권 → 「{self.book()['name']}」" + (f" ({why})" if why else ""), "o")
        if self.cfg.get("book_open", True) and not why:   # 사람이 고른 때만 (자동 판별로 바뀐 때는 일이 곧 브라우저를 씀)
            threading.Thread(target=self._open_book_quiet, daemon=True).start()
        return self.books()

    def _open_book_quiet(self):
        try:
            self.open_book()
        except Exception as ex:
            self.msg(f"채권 주소 열기 못 함: {ex}", "fail")

    def open_book(self, i=None):
        """작업용 브라우저에 채권의 처음 주소를 열고, 로그인 화면이면 로그인 단추를 누름.
        탭: 같은 주소의 탭이 있으면 그 탭 → 다른 채권 탭이면 그 탭을 이 주소로 → 빈 탭 → 새 탭"""
        import portal as H
        from urllib.parse import urlsplit
        b = self.book() if i is None else self.cfg["books"][int(i)]
        url = H.book_home(b) or self.cfg.get("login_url") or ""
        if not url:
            raise ValueError(f"「{b['name']}」의 주소를 모릅니다 — 공통 설정 › 채권에서 주소를 넣어 주세요")
        if self.running():
            raise RuntimeError("일이 돌아가는 중이라 작업용 브라우저를 건드리지 않았어요")
        if not self.opening.acquire(blocking=False):
            return "이미 여는 중"
        try:
            if not self.browser_ready():
                prof = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "PayOrderUpload" / "browser"
                prof.mkdir(parents=True, exist_ok=True)
                H.launch_browser(dict(self.browser_cfg(), login_url=url), prof)
                time.sleep(2.0)
            br = H.connect(self.browser_cfg())
            try:
                host = urlsplit(url).netloc
                books = {urlsplit(H.book_home(x) or "").netloc for x in self.cfg["books"]} - {""}
                pages = list(br.contexts[0].pages)
                hostof = lambda p: urlsplit(p.url or "").netloc
                page = next((p for p in pages if hostof(p) == host), None)   # 같은 채권 탭은 옮기지 않음 (일하던 화면 그대로)
                if page is None:
                    page = next((p for p in pages if hostof(p) in books), None) \
                        or next((p for p in pages if (p.url or "") in ("", "about:blank") or (p.url or "").startswith(("chrome://newtab", "edge://newtab"))), None) \
                        or br.contexts[0].new_page()
                    page.goto(url, wait_until="load", timeout=30000)
                    time.sleep(1.0)
                try:
                    page.bring_to_front()
                except Exception:
                    pass
                st, note = H.auto_login(page)
                self.msg(f"「{b['name']}」 {url} — {note}", "o" if st in ("done", "already") else "w")
                return note
            finally:
                br.close()
        finally:
            self.opening.release()

    def add_book(self, code="", name="", tpl="", img=""):
        """전산 번호만 넣으면 주소는 알아서. 주소가 다른 채권은 tpl·img 를 직접"""
        if tpl:
            if "{법조치키}" not in tpl:
                raise ValueError("주소에 {법조치키} 자리가 있어야 합니다")
            b = {"name": (name or "").strip() or "새 채권", "code": re.sub(r"\D", "", code or ""), "tpl": tpl.strip(),
                 "img": (img or "").strip()}
        else:
            b = make_book(code, name)
        if any(x["name"] == b["name"] for x in self.cfg["books"]):
            raise ValueError(f"「{b['name']}」은 이미 있습니다")
        self.cfg["books"].append(b)
        self._save()
        self.sync()
        self.msg(f"채권 추가: 「{b['name']}」", "o")
        return self.books()

    def edit_book(self, i, name=None, tpl=None, img=None, code=None, login=None):
        b = self.cfg["books"][int(i)]
        old_name = b["name"]
        if code is not None and str(code).strip() and str(code) != b.get("code"):
            nb = make_book(code, name if name is not None else "")
            b.update(code=nb["code"], tpl=nb["tpl"], img=nb["img"])
            if name is None and re.fullmatch(r"\d+ 채권", b["name"]):
                b["name"] = nb["name"]
        if name is not None and name.strip():
            b["name"] = name.strip()
        if tpl is not None:
            if "{법조치키}" not in tpl:
                raise ValueError("법조치 화면 주소에 {법조치키} 자리가 있어야 합니다")
            b["tpl"] = tpl.strip()
        if img is not None:
            b["img"] = img.strip()
        if login is not None:   # 처음 주소(로그인 화면) — 비우면 법조치 주소 앞부분
            b["login"] = login.strip()
        if b["name"] != old_name and self.sz is not None and hasattr(self.sz, "rename_book_form"):
            self.sz.rename_book_form(old_name, b["name"])  # 채권별 검수 양식도 새 이름으로
        self._save()
        self.sync()
        return self.books()

    def del_book(self, i):
        i = int(i)
        if len(self.cfg["books"]) <= 1:
            raise ValueError("채권은 하나 이상 있어야 합니다")
        if self.running():
            raise RuntimeError("돌아가는 중에는 지울 수 없어요")
        gone = self.cfg["books"].pop(i)
        if self.cfg["book_i"] >= len(self.cfg["books"]) or self.cfg["book_i"] == i:
            self.cfg["book_i"] = 0
        elif self.cfg["book_i"] > i:
            self.cfg["book_i"] -= 1
        self._save()
        self.sync()
        self.msg(f"채권 지움: 「{gone['name']}」", "w")
        return self.books()

    def reset_books(self):
        self.cfg["books"] = copy.deepcopy(DEFAULTS["books"])
        self.cfg["book_i"] = 0
        self._save()
        self.sync()
        return self.books()

    def sync(self):
        """두 일에 지금 채권·브라우저 설정을 넣어 줌"""
        if self.po:
            c = self.po.cfg
            c["profiles"] = [{"name": b["name"], "img": b.get("img") or "", "tpl": b["tpl"]} for b in self.cfg["books"]]
            c["prof_i"] = self.cfg["book_i"]
            for k in ("cdp_port", "browser_path"):
                c[k] = self.cfg[k]
            c["login_url"] = self.book_url()
            try:
                self.po._bump()
            except Exception:
                pass
        if self.sz:
            try:
                self.sz.book_changed()
            except Exception:
                pass

    # ------------------------------------------------------------ 브라우저 (하나)
    def book_url(self):
        import portal as H
        return H.book_home(self.book()) or self.cfg.get("login_url") or ""

    def browser_cfg(self):
        return {"cdp_port": self.cfg["cdp_port"], "browser_path": self.cfg["browser_path"],
                "login_url": self.book_url()}

    def browser_ready(self):
        import portal as H
        return H.browser_ready(int(self.cfg["cdp_port"]))

    def browser_open(self):
        import portal as H
        prof = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "PayOrderUpload" / "browser"
        prof.mkdir(parents=True, exist_ok=True)
        m = H.launch_browser(self.browser_cfg(), prof)
        self.msg(m)
        return m

    # ------------------------------------------------------------ 한 번에 한 일
    def running(self):
        if self.sz and self.sz.run and self.sz.run.get("running"):
            return "sz"
        if self.po and self.po.run.get("running"):
            return "po"
        return ""

    def guard(self, app):
        """app 이 시작해도 되는지 — 다른 일이 브라우저를 쓰는 중이면 막음"""
        r = self.running()
        if r and r != app:
            raise RuntimeError(f"{APP_LABEL[r]}가 작업용 브라우저를 쓰는 중이라 시작할 수 없어요. "
                               f"끝나거나 멈추면 열립니다 (「끝나면 바로 시작」을 누르면 이어서 자동 시작).")

    def queue(self, app, args=None):
        if not self.running():
            raise RuntimeError("지금 돌아가는 일이 없어요 — 바로 시작하세요")
        if self.running() == app:
            raise RuntimeError("이미 이 일이 돌아가는 중입니다")
        self.queued = {"app": app, "args": args or {}, "at": time.strftime("%H:%M")}
        self.msg(f"{APP_LABEL[self.running()]}가 끝나면 {APP_LABEL[app]} 자동 시작", "o", app)
        return self.queued

    def unqueue(self):
        self.queued = None
        return True

    def _watch(self):
        while True:
            time.sleep(1.0)
            q = self.queued
            if not q or self.running():
                continue
            self.queued = None
            b = self.sz if q["app"] == "sz" else self.po
            try:
                time.sleep(1.5)  # 앞 일이 브라우저 탭을 닫을 틈
                b.start(**q["args"])
                self.msg(f"{APP_LABEL[q['app']]} 이어서 시작", "o", q["app"])
            except Exception as ex:
                self.msg(f"{APP_LABEL[q['app']]} 이어서 시작하지 못함: {ex}", "fail", q["app"])

    # ------------------------------------------------------------ 로그인 풀림
    def wait_login(self, app, page, cancel=lambda: False, timeout=3600, url=None):
        """page 가 로그인 화면이면: 알림을 띄우고, 다시 로그인될 때까지 기다림.
        로그인은 다른 탭에서 할 수도 있으므로, 10초마다 따로 연 확인용 탭에서 url 을 열어 봄
        (사람이 글을 치고 있을 수 있는 작업 탭은 건드리지 않음).
        True = 로그인됨(그 건부터 다시) / False = 멈춤·시간 초과"""
        import portal as H
        if not H.is_login(page):
            return True
        if not self.cfg.get("login_wait", True):
            return False
        url = url or getattr(page, "url", "")
        self.login = {"app": app, "since": time.strftime("%H:%M:%S")}
        self.msg("관리 사이트 로그인이 풀렸습니다 — 작업용 브라우저에서 다시 로그인하면 그 건부터 이어서 합니다", "fail", app)
        try:
            t0, last_probe = time.time(), time.time()
            while time.time() - t0 < timeout:
                if cancel():
                    return False
                time.sleep(2.0)
                try:
                    if not H.is_login(page):
                        break
                except Exception:
                    pass
                if url and time.time() - last_probe > 10:
                    last_probe = time.time()
                    if self._probe_logged_in(url):
                        break
            else:
                return False
            self.msg("다시 로그인됨 — 이어서 진행", "o", app)
            time.sleep(1.0)
            return True
        finally:
            self.login = {}

    def _probe_logged_in(self, url):
        import portal as H
        try:
            b = H.connect(self.browser_cfg())
        except Exception:
            return False
        p = None
        try:
            p = b.contexts[0].new_page()
            p.goto(url, wait_until="domcontentloaded", timeout=15000)
            time.sleep(2.0)
            return not H.is_login(p)
        except Exception:
            return False
        finally:
            try:
                if p:
                    p.close()
            except Exception:
                pass
            b.close()

    # ------------------------------------------------------------ 채권 자동 판별
    def probe(self, lk, dk, timeout=12):
        """첫 건(법조치키·채무자키)을 채권마다 열어 봐서 맞는 채권 찾기.
        돌려줌: {"ok": i | None, "login": [i...], "tried": [(이름, 결과)]}"""
        import portal as H
        b = H.connect(self.browser_cfg())
        order = [self.cfg["book_i"]] + [i for i in range(len(self.cfg["books"])) if i != self.cfg["book_i"]]
        out = {"ok": None, "login": [], "tried": []}
        page = None
        try:
            page = b.contexts[0].new_page()
            for i in order:
                bk = self.cfg["books"][i]
                url = bk["tpl"].replace("{법조치키}", str(lk)).replace("{채무자키}", str(dk))
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                except Exception as ex:
                    out["tried"].append((bk["name"], f"안 열림 ({str(ex)[:60]})"))
                    continue
                res, t0 = "없음", time.time()
                while time.time() - t0 < timeout:
                    got = []
                    for fr in page.frames:
                        try:
                            got.append(fr.evaluate(JS_PROBE, str(lk), timeout=5) or {})
                        except Exception:
                            pass
                    if any(g.get("has") for g in got):
                        res = "맞음"
                        break
                    if any(g.get("login") for g in got):
                        res = "로그인 필요"
                        break
                    time.sleep(0.5)
                out["tried"].append((bk["name"], res))
                if res == "맞음":
                    out["ok"] = i
                    break
                if res == "로그인 필요":
                    out["login"].append(i)
        finally:
            try:
                if page:
                    page.close()
            except Exception:
                pass
            b.close()
        return out

    def ensure_book(self, app, lk, dk):
        """시작 전에: 지금 채권으로 첫 건이 열리는지. 아니면 맞는 채권으로 바꾸거나, 알려 주고 막음"""
        if not self.cfg.get("auto_book", True) or not lk:
            return
        cur = self.book()["name"]
        r = self.probe(lk, dk)
        if r["ok"] == self.cfg["book_i"]:
            return
        if r["ok"] is not None:
            nb = self.cfg["books"][r["ok"]]["name"]
            self.cfg["book_i"] = r["ok"]
            self._save()
            self.sync()
            self.msg(f"첫 건({lk})이 「{cur}」에서 안 열리고 「{nb}」에서 열려 채권을 「{nb}」{_ro(nb)} 바꿨습니다", "w", app)
            return
        tried = " · ".join(f"{n} {x}" for n, x in r["tried"])
        if r["login"] and r["login"][0] == self.cfg["book_i"]:
            raise RuntimeError(f"관리 사이트 로그인이 필요합니다 — 작업용 브라우저에서 「{cur}」 전산에 로그인한 뒤 다시 시작하세요.")
        if r["login"]:
            names = ", ".join(self.cfg["books"][i]["name"] for i in r["login"])
            raise RuntimeError(f"첫 건({lk})이 「{cur}」에서 열리지 않았습니다. {names} 쪽일 수 있는데 로그인이 안 되어 있어요 "
                               f"— 작업용 브라우저에서 로그인하고 다시 시작하세요. ({tried})")
        raise RuntimeError(f"첫 건({lk})이 어느 채권에서도 열리지 않았습니다 ({tried}). "
                           f"채권 목록·신청 리스트를 확인하세요. 그래도 진행하려면 설정 → 「시작 전 채권 확인」을 끄세요.")

    # ------------------------------------------------------------ 첫 화면
    def home(self):
        out = {"running": self.running(), "queued": self.queued, "login": self.login, "browser": self.browser_ready(),
               "book": self.book()["name"], "sz": self.sz.summary() if self.sz else None,
               "po": self.po_summary() if self.po else None}
        feed = [(t, m, k, a or "") for t, m, k, a in self.msgs]
        if self.sz:
            feed += [(t, m, k, "sz") for t, m, k in self.sz.log[-400:] if k in ("o", "e", "w")][-15:]
        if self.po:
            feed += [(t, m, k, "po") for t, m, k in self.po.msgs[-30:]]
        feed.sort(key=lambda x: x[0], reverse=True)
        out["feed"] = feed[:14]
        return out

    def po_summary(self):
        import bridge_po as B
        p = self.po
        rows = list(p.rows)
        cnt = {}
        for r in rows:
            st = B.status_of(r)
            cnt[st] = cnt.get(st, 0) + 1
        alls = [r["t"]["all"] for r in rows if r.get("t") and r["t"].get("all")]
        rough = not alls           # 아직 올린 기록이 없으면 건당 30초로 대략
        avg = sum(alls) / len(alls) if alls else PO_ROUGH_SEC
        run = p.run
        todo = sum(1 for r in rows if B.status_of(r) in ("ready", "run"))   # 아직 안 올린 건
        left = todo if run.get("running") else 0
        el = (time.time() - run["started"]) if run.get("running") and run.get("started") else 0
        c_chk = sum(1 for r in rows if not r.get("x") and (r.get("c") or {}).get("st") == "chk")
        return {"list": p.list_name, "n": len(rows), "cnt": cnt, "c_chk": c_chk, "avg": round(avg, 1), "left": left,
                "todo": todo, "rough": rough, "eta": round((left if run.get("running") else todo) * avg), "elapsed": round(el), "running": bool(run.get("running")),
                "paused": bool(run.get("paused")), "tabs": len(run.get("tabs") or []),
                "ran": any(r.get("t") for r in rows), "stopped": bool(run.get("stop"))}
