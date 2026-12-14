# -*- coding: utf-8 -*-
"""화면(HTML) ↔ 기능 연결. 화면은 api('이름', {인자}) 로 여기 메서드를 부른다.

자료 폴더 %LOCALAPPDATA%\\PayOrderUpload
  settings.json   설정
  vault.json      계약서 보관함 꼬리표 · 같은 회사 이름 · 사람이 고른 계약서
  계약서보관함\\    양수도계약서 PDF
  browser\\        작업용 브라우저 프로필 (관리 사이트 로그인 유지)
  오류기록.txt
작업 폴더 (설정, 기본 문서\\지급명령업로드)
  <날짜>\\<법조치키>_<채무자명>\\  자산양수도계약서.pdf · 채권양도통지서.pdf
  <날짜>\\_기록\\<법조치키>\\       화면 그림·구조 (문제 생겼을 때)
  <날짜>\\결과_<시각>.xlsx
"""
import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "core"))
import portal as H  # noqa: E402
import listfile  # noqa: E402
from vault import Vault  # noqa: E402
from workdb import WorkDB, DONE as WORK_DONE  # noqa: E402

APP_NAME = "지급명령 업로드"
VERSION = "1.0.5"

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "PayOrderUpload"
DOCS = Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents"

DEFAULTS = {
    "profiles": [
        {"name": "1101 채권", "img": "https://crm1101.example.com/collect/file?debtorId={채무자키}",
         "tpl": "https://crm1101.example.com/legal?debtorId={채무자키}&caseId={법조치키}"},
        {"name": "1102 채권", "img": "https://crm1102.example.com/collect/file?debtorId={채무자키}",
         "tpl": "https://crm1102.example.com/legal?debtorId={채무자키}&caseId={법조치키}"},
    ],
    "prof_i": 0,
    "work_dir": str(DOCS / "지급명령업로드"),
    "folder_fmt": "{법조치키}_{채무자명}",
    "up": {"c": "자산양수도계약서.pdf", "n": "채권양도통지서.pdf", "k": "채권계산서"},
    "gub": {"c": "양수도계약서", "n": "양도통지서", "k": "채권계산서"},
    "gub_opts": ["원인서류", "양수도계약서", "양도통지서", "서증", "채권계산서"],
    "notice_pat": "{채무자명}_1차 양도통지서.pdf",
    "appr": "승인요청",
    "cols": dict(listfile.DEFAULT_COLS),
    "cols_skip": [],            # 칸 직접 고르기에서 「없음」으로 둔 칸 — 다음부터 묻지 않음
    "test_mode": True,
    "conc": 1,
    "auto_down": True,
    "skip_dup": True,
    "amount_mode": "stop",      # 계산서 금액을 못 읽으면: stop(저장 안 함) | go(기록만)
    "verify": True,             # [저장] 뒤 화면을 다시 열어 3개가 있는지 확인
    "gap": 1.0,                 # 건 사이 쉬는 초
    "timeout": 20,
    "cdp_port": 9262,
    "browser_path": "",
    "login_url": "https://crm1101.example.com/",
    "theme": "light",
    "staff_col": "",            # 분석: 담당자 칸 이름 (비면 「담당자」·「계좌담당자」 처럼 「담당」이 든 칸을 자동으로)
}


def _jload(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _jsave(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)


def _safe(s):
    return re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(s or "")).strip(" .") or "_"


def _now():
    return time.strftime("%H:%M:%S")


ST_WAIT = {"st": "wait"}


class Bridge:
    def __init__(self):
        DATA.mkdir(parents=True, exist_ok=True)
        self.window = None
        self.mode = "app"
        self.last_poll = time.time()
        self.cfg = self._load_cfg()
        self.vault = Vault(DATA)
        self.lock = threading.RLock()
        self.rows = []            # 건 목록
        self.list_name = ""
        self.list_missing = []
        self.undo_buf = None
        self.rev = 0
        self.run = {"running": False, "paused": False, "stop": False, "tabs": [], "started": 0, "done_at": 0,
                    "ask": None, "result": ""}
        self._ask_ev = threading.Event()
        self._ask_ans = None
        self.msgs = []            # 화면 아래 알림 [(시각, 글, 종류)]
        self.hub = None           # 통합(법조치 자동화)에서: 채권·브라우저·한 번에 한 일
        self.work = WorkDB(DATA / "작업원장.db")   # 날짜를 넘어 쌓이는 작업 기록 → 분석 화면
        if not self.work.meta("backfilled"):
            try:
                n = self.work.backfill(self.cfg["work_dir"], listfile.split_info)
                self.work.meta("backfilled", n)
            except Exception:
                self._err("작업원장 채우기")

    # ------------------------------------------------------------ 공통
    def _load_cfg(self):
        c = copy.deepcopy(DEFAULTS)
        saved = _jload(DATA / "settings.json", {})
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(c.get(k), dict):
                c[k].update(v)
            else:
                c[k] = v
        return c

    def _bump(self):
        self.rev += 1

    def _msg(self, text, kind=""):
        self.msgs.append((_now(), str(text), kind))
        del self.msgs[:-300]
        self._bump()

    def _err(self, where):
        try:
            with open(DATA / "오류기록.txt", "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + where + "\n" + traceback.format_exc() + "\n")
        except Exception:
            pass

    def _prof(self):
        ps = self.cfg["profiles"]
        return ps[min(max(int(self.cfg.get("prof_i") or 0), 0), len(ps) - 1)]

    def _other_book_hint(self, r, e):
        """법조치 화면이 안 열려 실패한 건: 다른 채권 건인지 열어 보고 실패 이유에 적음 (리스트에 채권이 섞인 경우)
        지급명령은 파일을 올리는 일이라 다른 채권으로 저절로 올리지는 않음 — 채권을 바꿔 그 건만 다시"""
        if not self.hub or "파일 영역" not in str(e) or len(self.hub.cfg.get("books") or []) < 2:
            return
        try:
            p = self.hub.probe(r["lk"], r["dk"])
        except Exception:
            return
        if p.get("ok") is None or p["ok"] == self.hub.cfg.get("book_i"):
            return
        name = self.hub.cfg["books"][p["ok"]]["name"]
        hint = f"이 건은 「{name}」에서 열림 (리스트에 채권이 섞임) — 채권을 바꿔 이 건만 다시 하세요"
        self._log(r, "→ " + hint)
        for s in ("u", "n", "k"):
            if r[s]["st"] in ("skip", "fail") and str(e) in (r[s].get("why") or ""):
                self._set(r, s, **dict(r[s], why=f"{r[s]['why']} · {hint}"))
                break
        r["other_book"] = name

    def _day_dir(self):
        return Path(self.cfg["work_dir"]) / dt.date.today().isoformat()

    def _folder(self, r):
        name = (self.cfg["folder_fmt"].replace("{법조치키}", r["lk"]).replace("{채무자키}", r["dk"])
                .replace("{채무자명}", r.get("name") or ""))
        return self._day_dir() / _safe(name)

    def info(self, mode=None):
        if mode:
            self.mode = mode
        self.last_poll = time.time()
        return {"app": APP_NAME, "version": VERSION, "mode": self.mode, "data_dir": str(DATA), "merged": bool(self.hub),
                "cfg": self.cfg, "vault": self.vault.view(), "state": self.state(-1)}

    def ping(self):
        self.last_poll = time.time()
        return True

    def state(self, since=-1):
        """화면이 0.7초마다 부름. 바뀐 게 없으면 rev 만"""
        self.last_poll = time.time()
        if since == self.rev:
            return {"rev": self.rev}
        with self.lock:
            return {"rev": self.rev, "rows": self.rows, "list": self.list_name, "missing": self.list_missing,
                    "run": {k: v for k, v in self.run.items()}, "msgs": self.msgs[-60:],
                    "browser": H.browser_ready(int(self.cfg.get("cdp_port") or 9262)),
                    "day_dir": str(self._day_dir()), "can_undo": bool(self.undo_buf)}

    def open_path(self, path):
        if not path:
            return False
        p = Path(path)
        if not p.exists():
            raise ValueError("아직 만들어지지 않은 폴더입니다")
        if sys.platform == "win32":
            os.startfile(str(p))  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True

    def open_folder(self, lk=None):
        if lk:
            r = self._row(lk)
            return self.open_path(self._folder(r))
        d = self._day_dir()
        d.mkdir(parents=True, exist_ok=True)
        return self.open_path(d)

    def open_data_dir(self):
        return self.open_path(DATA)

    # ------------------------------------------------------------ 설정
    def save_settings(self, cfg):
        cfg = dict(cfg or {})
        if self.hub:   # 통합: 채권·브라우저는 공통 설정에서
            if "prof_i" in cfg:
                self.hub.set_book(cfg.pop("prof_i"))
            for k in ("profiles", "cdp_port", "browser_path", "login_url"):
                cfg.pop(k, None)
        with self.lock:
            for k, v in (cfg or {}).items():
                if k in DEFAULTS:
                    self.cfg[k] = v
            self.cfg["conc"] = max(1, min(3, int(self.cfg.get("conc") or 1)))
            _jsave(DATA / "settings.json", self.cfg)
            if self.rows and not self.run["running"]:
                self._precheck()
            self._bump()
        return self.cfg

    def reset_settings(self):
        self.cfg = copy.deepcopy(DEFAULTS)
        _jsave(DATA / "settings.json", self.cfg)
        self._bump()
        return self.cfg

    # ------------------------------------------------------------ 리스트
    def pick_list(self):
        path = self._dialog_open(("엑셀 파일 (*.xlsx;*.xls;*.csv)", "모든 파일 (*.*)"))
        if not path:
            return None
        return self.load_list(path[0])

    def _dialog_open(self, types, multiple=False):
        if not self.window:
            raise RuntimeError("파일 고르기는 앱 창에서만 됩니다 — 파일을 끌어다 놓아 주세요")
        import webview
        return self.window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=multiple, file_types=types)

    def load_list(self, path, header_row=None, idx=None):
        """칸을 못 찾거나 빠진 칸이 있으면 need_map 으로 돌려주고, 화면에서 사람이 고른 idx 로 다시 부른다"""
        if self.run["running"]:
            raise RuntimeError("돌아가는 중에는 리스트를 바꿀 수 없습니다")
        cols = self.cfg.get("cols")
        if idx is None:
            try:
                res = listfile.load(path, cols)
            except ValueError:
                res = None
            skip = set(self.cfg.get("cols_skip") or [])
            if res is None or any(k not in res["used"] and k not in skip for k in ("lk", "dk", "name", "info", "appr")):
                ins = listfile.inspect(path, cols)
                return {"need_map": True, "path": str(path), "name": Path(path).name, **ins,
                        "fields": listfile.FIELDS}
        else:
            res = listfile.load(path, cols, header_row=header_row, idx=idx)
            # 고른 머리글 이름을 기억 → 다음에 같은 모양 리스트는 바로 열림
            c = dict(self.cfg.get("cols") or {})
            for k, name in res["used"].items():
                if not name:
                    continue
                prev = c.get(k) or []
                prev = prev if isinstance(prev, list) else [prev]
                if name not in prev:
                    c[k] = prev + [name]
            self.cfg["cols"] = c
            sk = set(self.cfg.get("cols_skip") or [])
            for k, v in (idx or {}).items():
                if v is None or int(v) < 0:
                    sk.add(k)
                else:
                    sk.discard(k)
            self.cfg["cols_skip"] = sorted(sk)
            _jsave(DATA / "settings.json", self.cfg)
        rows = []
        seen = set()
        for it in res["items"]:
            if not it["lk"] or it["lk"] in seen:
                continue
            seen.add(it["lk"])
            rows.append({**it, "c": dict(ST_WAIT), "n": dict(ST_WAIT), "k": dict(ST_WAIT), "u": dict(ST_WAIT),
                         "x": None, "m": [], "c_fix": None, "log": [], "tab": None})
        with self.lock:
            self.rows = rows
            self.list_name = Path(path).name
            self.list_missing = res["missing_cols"]
            self.undo_buf = None
            self._precheck()
            self._resume_from_disk()
            self._bump()
        na = sum(1 for r in rows if r["x"] and r["x"]["kind"] == "na")
        dup = [r for r in rows if r["x"] and r["x"]["kind"] == "dup"]
        return {"n": len(rows), "na": na, "dup": [{"lk": r["lk"], "dk": r["dk"], "name": r["name"]} for r in dup],
                "missing": res["missing_cols"], "need_fill": sum(1 for r in rows if r["m"] and not r["x"])}

    def edit_row(self, lk, field, value):
        """리스트에 없거나 틀린 값을 건마다 직접 넣기"""
        if field not in ("name", "info", "appr", "amt"):
            raise ValueError("고칠 수 없는 칸입니다")
        if self.run["running"]:
            raise RuntimeError("돌아가는 중에는 고칠 수 없습니다")
        with self.lock:
            r = self._row(lk)
            v = str(value or "").strip()
            if field == "amt":
                r["amt"] = listfile._amount(v)
            else:
                r[field] = v
            if field == "info":
                r["co"], r["rd"] = listfile.split_info(v)
            self._log(r, f"직접 입력: {dict(name='채무자명', info='매입정보', appr='결재상태', amt='청구금액')[field]} = {v or '(빈칸)'}")
            for s_ in ("n", "k", "u"):
                if r[s_]["st"] in ("chk", "fail", "skip"):
                    r[s_] = dict(ST_WAIT)
            self._rematch()
        return True

    def set_contract(self, lk, f=None):
        """이 건만 계약서를 직접 정하기 (f 비우면 자동 매칭으로)"""
        with self.lock:
            r = self._row(lk)
            if f and not self.vault.path(f).exists():
                raise ValueError("보관함에 없는 파일입니다")
            r["c_fix"] = f or None
            self._log(r, f"계약서 직접 지정: {f}" if f else "계약서 직접 지정 해제 → 자동 매칭")
            self._rematch()
        return True

    def _precheck(self):
        want = (self.cfg.get("appr") or "").strip()
        for r in self.rows:
            if r["x"] and r["x"]["kind"] in ("na", "dup"):
                r["x"] = None
            r.setdefault("m", [])
            r.setdefault("c_fix", None)
            r["m"] = [lab for k, lab in (("name", "채무자명"),) if not (r.get(k) or "").strip()]
            if want and r.get("appr") is not None and (r.get("appr") or "").strip() != want:
                r["x"] = {"kind": "na", "why": f"결재상태 「{r.get('appr') or '빈칸'}」 — {want} 건만 진행"}
        groups = {}
        for r in self.rows:
            if not r["x"]:
                groups.setdefault(r["dk"], []).append(r)
        for dk, rs in groups.items():
            if len(rs) > 1:
                lks = ", ".join(x["lk"] for x in rs)
                for r in rs:
                    r["x"] = {"kind": "dup", "why": f"채무자키 {dk}에 법조치키가 {len(rs)}건 ({lks}) — 법조치 중복이라 "
                                                    "실행·업로드하지 않음. 신청 리스트를 고친 뒤 다시 넣어 주세요"}
        for r in self.rows:
            if r["c"]["st"] != "run" and r.get("c_fix") and self.vault.path(r["c_fix"]).exists():
                r["c"] = {"st": "ok", "file": r["c_fix"], "why": "이 건만 직접 정함", "kind": "manual", "cand": []}
            elif r["c"]["st"] != "run":
                m = self.vault.match(r["co"], r["rd"])
                r["c"] = {"st": m["st"], "file": m.get("file"), "why": m["why"], "kind": m.get("kind"),
                          "cand": m.get("cand", [])}

    def _resume_from_disk(self):
        """같은 날 다시 넣으면 이미 받은 통지서는 다시 받지 않게"""
        for r in self.rows:
            f = self._folder(r) / self.cfg["up"]["n"]
            if f.exists() and f.stat().st_size > 200 and r["n"]["st"] == "wait":
                r["n"] = {"st": "ok", "file": f.name, "why": "오늘 받아 둔 파일"}

    def _row(self, lk):
        r = next((x for x in self.rows if x["lk"] == lk), None)
        if not r:
            raise ValueError("목록에 없는 법조치키입니다")
        return r

    def delete_rows(self, lks, files=False):
        if self.run["running"]:
            raise RuntimeError("돌아가는 중에는 지울 수 없습니다 — 멈춘 뒤 지우세요")
        lks = set(lks or [])
        with self.lock:
            self.undo_buf = list(self.rows)
            gone = [r for r in self.rows if r["lk"] in lks]
            self.rows = [r for r in self.rows if r["lk"] not in lks]
            moved = 0
            if files:
                for r in gone:
                    moved += self._trash(self._folder(r))
            self._bump()
        return {"n": len(gone), "files": moved}

    def undo(self):
        with self.lock:
            if self.undo_buf is not None:
                self.rows = self.undo_buf
                self.undo_buf = None
                self._bump()
        return True

    def reset(self, files=False):
        if self.run["running"]:
            self.stop()
            for _ in range(100):
                if not self.run["running"]:
                    break
                time.sleep(0.1)
        with self.lock:
            moved = self._trash(self._day_dir()) if files else 0
            self.rows, self.list_name, self.list_missing, self.undo_buf = [], "", [], None
            self.run.update({"result": "", "tabs": [], "ask": None})
            self._bump()
        return {"files": moved}

    def _trash(self, path):
        """휴지통으로 (실패하면 지우지 않고 그대로 둠)"""
        p = Path(path)
        if not p.exists():
            return 0
        if sys.platform == "win32":
            ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
                  "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($env:PO_TRASH,'OnlyErrorDialogs','SendToRecycleBin')")
            try:
                subprocess.run(["powershell", "-NoProfile", "-Command", ps], env={**os.environ, "PO_TRASH": str(p)},
                               creationflags=0x08000000, timeout=60)
            except Exception:
                return 0
        else:
            dest = Path.home() / ".Trash" / f"{p.name}_{int(time.time())}"
            shutil.move(str(p), str(dest))
        return 0 if p.exists() else 1

    # ------------------------------------------------------------ 보관함
    def vault_view(self):
        return self.vault.view()

    def vault_pick(self):
        paths = self._dialog_open(("PDF (*.pdf)",), multiple=True)
        if not paths:
            return None
        return self.vault_add(list(paths))

    def vault_add(self, paths):
        r = self.vault.add(paths)
        self._rematch()
        return r

    def vault_tags(self, f, co, rd):
        self.vault.set_tags(f, co, rd)
        self._rematch()
        return True

    def vault_remove(self, f):
        self.vault.remove(f)
        self._rematch()
        return True

    def vault_open(self, f=None):
        return self.open_path(self.vault.path(f) if f else self.vault.dir)

    def alias_add(self, a, b):
        self.vault.add_alias(a, b)
        self._rematch()
        return True

    def alias_remove(self, i):
        self.vault.remove_alias(int(i))
        self._rematch()
        return True

    def pick_contract(self, lk, f):
        r = self._row(lk)
        self.vault.set_manual(r["co"], r["rd"], f)
        self._rematch()
        return True

    def _rematch(self):
        with self.lock:
            for r in self.rows:
                if r["c"]["st"] != "run":
                    r["c"] = dict(ST_WAIT)
            if self.rows:
                self._precheck()
            self._bump()

    # ------------------------------------------------------------ 브라우저
    def browser_open(self):
        return H.launch_browser(self.cfg, DATA / "browser")

    def diagnose(self, lk=None):
        if self.run["running"]:
            raise RuntimeError("돌아가는 중에는 진단할 수 없습니다")
        r = self._row(lk) if lk else next((x for x in self.rows if not x["x"]), None)
        if not r:
            raise ValueError("리스트를 먼저 넣으세요 (진단에 쓸 건 하나가 필요)")
        b = H.connect(self.cfg)
        out = self._day_dir() / "_진단" / time.strftime("%H%M%S")
        try:
            res = H.diagnose(b, {**self.cfg, "prof": self._prof()}, r, out)
        finally:
            b.close()
        return {"dir": str(out), "res": res}

    # ------------------------------------------------------------ 실행
    def start(self, lks=None, retry=False):
        if self.run["running"]:
            raise RuntimeError("이미 돌아가는 중입니다")
        if not self.rows:
            raise RuntimeError("신청 리스트를 먼저 넣으세요")
        if self.hub:
            self.hub.guard("po")
        b = H.connect(self.cfg)  # 연결 안 되면 여기서 바로 알림
        with self.lock:
            todo = []
            for r in self.rows:
                if r["x"]:
                    continue
                if lks and r["lk"] not in lks:
                    continue
                if r["u"]["st"] in ("ok", "dup"):
                    continue
                if retry or lks:
                    for s in ("n", "k", "u"):
                        if r[s]["st"] in ("fail", "chk", "skip", "hold"):
                            r[s] = dict(ST_WAIT)
                todo.append(r)
            if not todo:
                b.close()
                raise RuntimeError("진행할 건이 없습니다 (모두 끝났거나 빠진 건)")
            if self.hub:
                try:
                    self.hub.ensure_book("po", todo[0]["lk"], todo[0]["dk"])   # 채권이 맞는지 첫 건으로
                except Exception:
                    b.close()
                    raise
            self.run.update({"running": True, "paused": False, "stop": False, "started": time.time(), "done_at": 0,
                             "tabs": [], "ask": None, "result": "", "total": len(todo)})
            self._bump()
        threading.Thread(target=self._run, args=(b, todo), daemon=True).start()
        return {"n": len(todo)}

    def pause(self, on=True):
        self.run["paused"] = bool(on)
        self._bump()
        return self.run["paused"]

    def stop(self):
        self.run["stop"] = True
        self.run["paused"] = False
        self._ask_ans = "stop"
        self._ask_ev.set()
        self._bump()
        return True

    def answer(self, ans):
        """시험 모드 질문에 대한 답: save | skip | save_all | stop"""
        self._ask_ans = ans
        self._ask_ev.set()
        return True

    def _wait_pause(self):
        while self.run["paused"] and not self.run["stop"]:
            time.sleep(0.2)
        if self.run["stop"]:
            raise _Stopped()

    def _keep_awake(self, on):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
        except Exception:
            pass

    def _run(self, browser, todo):
        cfg = {**self.cfg, "prof": self._prof()}
        test = bool(cfg.get("test_mode"))
        n_tabs = 1 if test else max(1, min(3, int(cfg.get("conc") or 1)))
        n_tabs = min(n_tabs, len(todo))
        rec = self._day_dir() / "_기록"
        queue = list(todo)
        qlock = threading.Lock()
        self.save_all = False
        self.err_streak = 0
        self._keep_awake(True)
        self._msg(f"시작 — {len(todo)}건 · 탭 {n_tabs}개{' · 시험 모드(저장 전에 물어봄)' if test else ''}")

        def worker(no):
            w = None
            tab = {"no": no, "lk": None, "step": "준비"}
            with self.lock:
                self.run["tabs"].append(tab)
            try:
                w = H.Worker(browser, cfg, self._msg, rec)
                while True:
                    if self.run["stop"]:
                        break
                    # 느려지면 탭 줄이기: 실패가 이어지면 번호 큰 탭부터 쉼
                    if cfg.get("auto_down") and no > 1 and self.err_streak >= 3 * no:
                        tab.update(lk=None, step="쉼 (전산이 느려 탭을 줄임)")
                        self._bump()
                        break
                    with qlock:
                        if not queue:
                            break
                        r = queue.pop(0)
                    tab.update(lk=r["lk"], step="시작")
                    r["tab"] = no
                    self._bump()
                    cfg["prof"] = self._prof()   # 자동 판별로 채권이 바뀌었을 수 있음
                    self._one(w, r, cfg, tab, test)
                    self._record(r)
                    while r.pop("_login", False) and self.hub and not self.run["stop"]:
                        # 로그인이 풀림: 멈추고 기다렸다가, 로그인되면 그 건을 처음부터 다시
                        tab.update(step="로그인 기다림")
                        self.run["login"] = True
                        self._bump()
                        try:
                            ok = self.hub.wait_login("po", w.page, cancel=lambda: self.run["stop"],
                                                     url=H.fill(cfg["prof"]["tpl"], r))
                        finally:
                            self.run["login"] = False
                        if not ok:
                            self.run["stop"] = True
                            break
                        for s_ in ("n", "k", "u"):
                            if r[s_]["st"] in ("fail", "chk", "skip", "hold", "run"):
                                r[s_] = dict(ST_WAIT)
                        self._log(r, "다시 로그인됨 — 이 건 처음부터 다시")
                        self._one(w, r, cfg, tab, test)
                        self._record(r)
                    if cfg.get("gap"):
                        time.sleep(float(cfg["gap"]))
            except _Stopped:
                pass
            except Exception as ex:
                self._err("worker")
                self._msg(f"탭{no} 오류로 멈춤: {ex}", "fail")
            finally:
                tab.update(lk=None, step="끝")
                if w:
                    w.close()
                self._bump()

        try:
            ths = [threading.Thread(target=worker, args=(i + 1,), daemon=True) for i in range(n_tabs)]
            for t in ths:
                t.start()
                time.sleep(0.4)
            for t in ths:
                t.join()
        finally:
            try:
                browser.close()
            except Exception:
                pass
            self._keep_awake(False)
            with self.lock:
                for r in todo:
                    for s in ("n", "k", "u"):
                        if r[s]["st"] == "run":
                            r[s] = dict(ST_WAIT)
                self.run.update({"running": False, "paused": False, "ask": None, "done_at": time.time(),
                                 "tabs": []})
            for r in list(todo) + [x for x in self.rows if x.get("x")]:   # 대상 아님·중복 제외도 그날 기록으로
                self._record(r)
            try:
                path = self.export_results()
                self.run["result"] = path
                self._msg(("멈춤" if self.run["stop"] else "끝") + f" — 결과 엑셀: {Path(path).name}", "ok")
            except Exception as ex:
                self._err("export")
                self._msg(f"결과 엑셀을 저장하지 못함: {ex}", "fail")
            self._bump()

    def _record(self, r):
        """작업 원장에 이 건 한 줄 (같은 날 같은 법조치키는 덮어씀). 손대지 않은 건(대기·준비됨)은 적지 않음"""
        st = status_of(r)
        if st in ("wait", "ready", "run"):
            return
        try:
            docs = (3 - len(r.get("rev") or [])) if r["u"]["st"] == "ok" else 0
            self.work.put({"day": dt.date.today().isoformat(), "lk": r["lk"], "dk": r["dk"], "st": st,
                           "info": r.get("info") or "", "co": r.get("co") or "", "rd": r.get("rd") or "",
                           "appr": r.get("appr") or "", "amt": r.get("amt"), "book": self._prof().get("name", ""),
                           "docs": docs, "sec": (r.get("t") or {}).get("all"), "who": _who(),
                           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "raw": r.get("raw") or {}, "src": "app"})
        except Exception:
            self._err("작업원장 적기")

    # ------------------------------------------------------------ 분석 (작업량 일·주·월 · 칸별)
    def stats_data(self, start=None, end=None):
        """분석 화면 원자료 — 원장 줄 그대로 (모으기는 화면에서: 단위·분류 칸을 바꿀 때마다 다시 부르지 않게)"""
        rows = self.work.rows(start, end)
        cols = {}
        for r in rows:
            for k, v in (r.get("raw") or {}).items():
                if v not in (None, ""):
                    cols.setdefault(k, set()).add(v)
        # 나눠 볼 만한 칸: 값 종류가 2개 이상, 건수의 절반 이하 (법조치키처럼 건마다 다른 칸은 뺌)
        n = max(1, len(rows))
        pick = [k for k, vs in cols.items() if 1 <= len(vs) <= max(30, n // 2) and k not in ("법조치키", "채무자키")]
        return {"rows": rows, "cols": pick, "all_cols": sorted(cols), "first": rows[0]["day"] if rows else None,
                "last": rows[-1]["day"] if rows else None, "done": list(WORK_DONE)}

    def stats_export(self, title, head, body):
        """분석 화면에서 지금 보는 표를 엑셀로 (그날 작업 폴더)"""
        import openpyxl
        from openpyxl.styles import Font
        d = self._day_dir()
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"분석_{time.strftime('%H%M%S')}.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "분석"
        ws.append([title])
        ws["A1"].font = Font(bold=True)
        ws.append(head)
        for c in ws[2]:
            c.font = Font(bold=True)
        for row in body:
            ws.append(row)
        ws.freeze_panes = "B3"
        for i in range(len(head)):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = 22 if i == 0 else 12
        wb.save(path)
        self.open_path(path)
        return str(path)

    def _set(self, r, step, **st):
        r[step] = st
        self._bump()

    def _log(self, r, text):
        r["log"].append([_now(), text])
        self._bump()

    def _one(self, w, r, cfg, tab, test):
        """한 건: ① 계약서 복사 → ② 통지서 받기 → 법조치 화면에서 이미 있는 파일 확인
        → 통지서·계약서 올리고 [저장] → 마지막에 채권계산서 생성·저장 → 구분 → [저장]"""
        up, gub = cfg["up"], cfg["gub"]
        folder = self._folder(r)
        folder.mkdir(parents=True, exist_ok=True)
        t_row = time.time()
        r["t"] = {"t0": round(t_row, 1)}   # t0: 화면 표에서 진행 중 건의 걸린 시간을 올리려고
        r["rev"] = []
        r["_asked"] = False
        took = lambda k, t0: _took(r, k, t0)  # noqa: E731
        defer = {}   # 관리 사이트에 이미 그 파일이 있으면 넘어가도 되는 문제
        try:
            self._wait_pause()
            if r.get("m"):
                raise H.StepError(", ".join(r["m"]) + " 없음 — 상세 창에서 직접 넣어 주세요", "chk")
            # ① 계약서 복사
            dst_c = folder / up["c"]
            if r["c"]["st"] != "ok":
                defer["c"] = H.StepError("계약서를 보관함에서 정하지 못함 — " + (r["c"].get("why") or ""), "chk")
            else:
                src = self.vault.path(r["c"]["file"])
                if not src.exists():
                    defer["c"] = H.StepError(f"보관함에 「{r['c']['file']}」 파일이 없음", "chk")
                elif not dst_c.exists() or dst_c.stat().st_size != src.stat().st_size:
                    shutil.copyfile(src, dst_c)
                    self._log(r, f"① 보관함 계약서 복사: {r['c']['file']} → {up['c']}")
            # ② 통지서
            dst_n = folder / up["n"]
            if r["n"]["st"] != "ok" or not dst_n.exists():
                tab["step"] = "② 통지서"
                self._set(r, "n", st="run")
                t0 = time.time()
                try:
                    said = w.notice(r, folder, up["n"])
                except H.StepError as e:
                    self._set(r, "n", st="fail" if e.kind != "chk" else "chk", why=str(e))
                    took("n", t0)
                    defer["n"] = e
                else:
                    self._set(r, "n", st="ok", file=up["n"])
                    self._log(r, "② " + said + took("n", t0))
            self._wait_pause()
            # 법조치 화면: 이미 올라간 파일은 건너뛰고 수기검수로 표시
            tab["step"] = "법조치 화면"
            self._bump()
            t0 = time.time()
            files = w.open_legal(r)
            took("open", t0)
            have = lambda n: any(H.norm(H.stem(f["name"])) == H.norm(H.stem(n)) for f in files)  # noqa: E731
            pre = [s for s in ("n", "c", "k") if have(up[s]) and (cfg.get("skip_dup", True) or s == "k")]
            r["rev"] = pre
            if pre:
                self._log(r, "관리 사이트에 이미 있어 건너뜀 → 수기검수: " + ", ".join(up[s] for s in pre))
            for s, e in defer.items():
                if s in pre:
                    if s == "n":
                        self._set(r, "n", st="dup", why="관리 사이트에 이미 있음 — 수기검수")
                    continue
                raise e
            if "k" in pre:
                self._set(r, "k", st="dup", why="관리 사이트에 이미 있음 — 수기검수")
            if len(pre) == 3:
                self._set(r, "u", st="dup", why="세 파일 모두 관리 사이트에 이미 있어 올리지 않음 — 수기검수")
                self.err_streak = 0
                return
            # ③ 통지서 → 계약서 올리고 [저장]
            need = [s for s in ("n", "c") if s not in pre]
            self._set(r, "u", st="run")
            if need:
                tab["step"] = "③ 통지서·계약서 올리기"
                self._bump()
                t0 = time.time()
                self._log(r, "③ " + w.add_files(r, [folder / up[s] for s in need]))
                self._log(r, "③ " + w.set_gub(r, [(up[s], gub[s]) for s in need]))
                if not self._save(w, r, test, tab):
                    return
                self._log(r, "③ 통지서·계약서 올림" + took("u", t0))
            self._wait_pause()
            # ④ 채권계산서 (마지막)
            if "k" not in pre:
                tab["step"] = "④ 계산서"
                self._set(r, "k", st="run")
                t0 = time.time()
                try:
                    said = w.calc(r, up["k"], cfg.get("amount_mode") or "stop")
                    self._log(r, "④ " + said)
                    self._log(r, "④ " + w.set_gub(r, [(up["k"], gub["k"])]))
                    if not self._save(w, r, test, tab):
                        self._set(r, "k", st="ok", why="계산서는 생성·저장됨, 파일구분 [저장]은 안 누름")
                        return
                except H.StepError as e:
                    self._set(r, "k", st="fail" if e.kind != "chk" else "chk", why=str(e))
                    took("k", t0)
                    raise
                self._set(r, "k", st="ok")
                self._log(r, "④ 채권계산서 올림" + took("k", t0))
            if cfg.get("verify"):
                missing = w.verify(r, [up[s] for s in ("n", "c", "k")], {up[s]: gub[s] for s in ("n", "c", "k") if s not in pre})
                if missing:
                    raise H.StepError(f"[저장] 뒤 다시 열어 보니 {', '.join(missing)} 가 없거나 다름", "fail")
                self._log(r, "⑤ 다시 열어 세 파일이 목록에 있고 파일구분이 맞는 것 확인")
            self._set(r, "u", st="ok", why=("수기검수: " + ", ".join(up[s] for s in pre) + " 는 이미 있어 건너뜀") if pre else "")
            self.err_streak = 0
        except H.StepError as e:
            self._log(r, f"⛔ {e}")
            if r["u"]["st"] in ("run", "wait"):
                self._set(r, "u", st="skip", why=str(e) if r["n"]["st"] != "fail" and r["k"]["st"] != "fail" else "앞 단계 실패로 올리지 않음")
            if e.kind == "login" and self.hub and self.hub.cfg.get("login_wait", True):
                r["_login"] = True
            elif e.kind == "login":
                self._msg(str(e), "fail")
                self.run["stop"] = True
            else:
                self.err_streak += 1
                self._other_book_hint(r, e)
        except _Stopped:
            raise
        except Exception as ex:
            self._err(f"one {r['lk']}")
            self._log(r, f"⛔ 예기치 못한 오류: {ex}")
            for s in ("n", "k", "u"):
                if r[s]["st"] == "run":
                    self._set(r, s, st="fail", why=f"오류: {ex}")
            if r["u"]["st"] == "wait":
                self._set(r, "u", st="skip", why="오류로 올리지 않음")
            self.err_streak += 1
            try:
                w.dump(r, "오류")
            except Exception:
                pass
        finally:
            r.pop("_asked", None)
            r["t"]["all"] = round(time.time() - t_row, 1)
            r["t"]["at"] = time.time()
            parts = [f"{lab} {_dur(r['t'][k])}" for k, lab in (("n", "통지서"), ("open", "화면 열기"), ("u", "통지서·계약서 올리기"),
                                                                 ("k", "계산서")) if r["t"].get(k)]
            self._log(r, f"⏱ 이 건 {_dur(r['t']['all'])}" + (f" ({' · '.join(parts)})" if parts else ""))

    def _save(self, w, r, test, tab):
        """[저장] — 시험 모드면 건마다 처음 [저장] 전에 물어봄. 건너뛰면 False"""
        if test and not self.save_all and not r.get("_asked"):
            r["_asked"] = True
            w.page.bring_to_front()
            w.shot(r, "저장전")
            ans = self._ask(r)
            if ans == "skip":
                self._set(r, "u", st="skip", why="시험 모드에서 사람이 건너뜀 ([저장] 안 누름)")
                self._log(r, "건너뜀 — [저장] 안 누름 (화면에 넣은 파일은 저장되지 않음)")
                return False
            if ans == "stop":
                self._set(r, "u", st="skip", why="시험을 끝내 [저장] 안 누름")
                raise _Stopped()
            if ans == "save_all":
                self.save_all = True
            self._set(r, "u", st="run")
        step = tab.get("step", "")
        tab["step"] = step.split(" ")[0] + " 저장"
        self._bump()
        t0 = time.time()
        said = w.final_save(r)
        self._log(r, "[저장] 누름" + (f" — 알림: {said}" if said else "") + f" ({_dur(time.time() - t0)})")
        tab["step"] = step
        return True

    def _ask(self, r):
        self._ask_ev.clear()
        self._ask_ans = None
        self._set(r, "u", st="hold", why="시험 모드 — [저장] 직전에 멈춤")
        with self.lock:
            self.run["ask"] = {"lk": r["lk"], "name": r.get("name"), "url": H.fill(self._prof()["tpl"], r)}
        self._msg(f"{r['lk']} — 관리 사이트 창을 확인하고 「저장」 또는 「건너뛰기」를 누르세요", "ask")
        while not self._ask_ev.wait(0.5):
            if self.run["stop"]:
                break
        with self.lock:
            self.run["ask"] = None
        self._bump()
        return self._ask_ans or "stop"

    # ------------------------------------------------------------ 결과 엑셀
    def export_results(self):
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        d = self._day_dir()
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"결과_{time.strftime('%H%M%S')}.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "결과"
        head = ["상태", "법조치키", "채무자키", "채무자명", "매입정보", "결재상태", "청구금액",
                "계약서", "통지서", "계산서", "올리기", "메모", "걸린 시간", "처리 기록"]
        up = self.cfg.get("up") or DEFAULTS["up"]
        ws.append(head)
        for r in self.rows:
            st = status_of(r)
            rev = "수기검수: " + ", ".join(up[s] for s in r["rev"]) + " 는 이미 있어 건너뜀" if r.get("rev") else ""
            memo = rev or (r["x"] or {}).get("why") or next((r[s].get("why") for s in ("c", "n", "k", "u")
                                                     if r[s]["st"] in ("fail", "chk", "skip", "dup") and r[s].get("why")), "")
            ws.append([ST_LABEL.get(st, st), r["lk"], r["dk"], r.get("name"), r.get("info"), r.get("appr"), r.get("amt"),
                       ST_FILE.get(r["c"]["st"], ""), ST_FILE.get(r["n"]["st"], ""), ST_FILE.get(r["k"]["st"], ""),
                       ST_FILE.get(r["u"]["st"], ""), memo, _dur((r.get("t") or {}).get("all")) if (r.get("t") or {}).get("all") else "",
                       "\n".join(f"{t} {m}" for t, m in r["log"])])
        fills = {"저장 끝": "E8F4EC", "실패": "FBEDED", "확인필요": "FBF1DC", "중복 제외": "FBEDED", "대상 아님": "F0F0ED",
                 "저장 대기": "E8EEFB", "이미 올라감": "E8F4EC", "수기검수": "FBF1DC"}
        for row in ws.iter_rows(min_row=2):
            c = row[0]
            if c.value in fills:
                c.fill = PatternFill("solid", fgColor=fills[c.value])
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=cell.column in (12, 14))
            row[6].number_format = "#,##0"
        for c in ws[1]:
            c.font = Font(bold=True)
        widths = [11, 13, 12, 10, 18, 10, 12, 8, 8, 8, 8, 50, 11, 80]
        for i, wdt in enumerate(widths):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = wdt
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
        wb.save(path)
        return str(path)

    def save_results(self):
        p = self.export_results()
        self.open_path(Path(p).parent)
        return p


class _Stopped(Exception):
    pass


def _who():
    try:
        import getpass
        return getpass.getuser()
    except Exception:
        return ""


def _dur(sec):
    sec = int(round(sec or 0))
    if sec < 60:
        return f"{sec}초"
    if sec < 3600:
        return f"{sec // 60}분 {sec % 60}초" if sec % 60 else f"{sec // 60}분"
    return f"{sec // 3600}시간 {sec % 3600 // 60}분"


def _took(r, k, t0):
    r["t"][k] = round(time.time() - t0, 1)
    return f" ({_dur(r['t'][k])})"


ST_LABEL = {"out": "중복 제외", "na": "대상 아님", "run": "진행 중", "done": "저장 끝", "dup": "이미 올라감", "rev": "수기검수",
            "hold": "저장 대기", "fail": "실패", "fix": "확인필요", "skip": "건너뜀", "ready": "준비됨", "wait": "대기"}
ST_FILE = {"ok": "○", "fail": "실패", "chk": "확인", "skip": "안 함", "dup": "이미 있음", "hold": "대기", "run": "…", "wait": ""}


def status_of(r):
    if r["x"]:
        return "na" if r["x"]["kind"] == "na" else "out"
    if any(r[s]["st"] == "run" for s in ("n", "k", "u")):
        return "run"
    if r.get("rev") and r["u"]["st"] in ("ok", "dup"):
        return "rev"
    if r.get("m") and r["u"]["st"] not in ("ok", "dup"):
        return "fix"
    u = r["u"]["st"]
    if u == "ok":
        return "done"
    if u == "dup":
        return "dup"
    if u == "hold":
        return "hold"
    if r["n"]["st"] == "fail" or r["k"]["st"] == "fail":
        return "fail"
    if r["c"]["st"] == "chk" or r["n"]["st"] == "chk" or r["k"]["st"] == "chk":
        return "fix"
    if u == "skip":
        return "skip"
    return "ready"
