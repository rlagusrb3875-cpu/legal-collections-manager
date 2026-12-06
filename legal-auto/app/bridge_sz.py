# -*- coding: utf-8 -*-
"""화면(HTML) ↔ 검수 엔진 연결. 화면은 api('이름', {인자}) 로 여기 메서드를 부른다.

자료 폴더 (기본: 문서\\압류추심검수)
  config.json      엔진 설정 (판정 기준·실행·OCR·브라우저)
  reference.json   사용자 추가 기준표
  ui.json          화면 설정 (색·글자·표)
  결과\\<실행>\\     일괄검수결과.xlsx · results.json · 텍스트\\
"""
import datetime as dt
import io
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
import engine as E  # noqa: E402
import ledger as L  # noqa: E402

APP_NAME = "압류추심 검수"
VERSION = "2.4.0"
E.VERSION = VERSION

ROUGH_SEC = 35     # 돌린 기록이 없을 때 예상 시간에 쓰는 건당 초 (대략)
UI_DEFAULT = {"theme": "light", "start": "console", "font": "13.5", "density": "9", "per": "20",
              "defFilter": "전체", "cols": {"dkey": True, "who": True, "time": True, "act": True},
              "autoOpen": False, "saveText": True, "keep": "0", "retry": True,
              "skipOk": True}   # 검수원장에 이미 「정상」인 건은 목록을 넣을 때 빼기
STAGES = ["화면", "초본", "정본", "제3채무자·등기부", "판정·저장"]


def _now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _jload(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _jsave(p, data):
    p = Path(p)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)


class _Tee(io.TextIOBase):
    """엔진의 print → 실행 로그"""

    def __init__(self, sink):
        self.sink, self.buf = sink, ""

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                self.sink(line)
        return len(s)


def _is_login(page):
    try:
        import portal as H
        return H.is_login(page)
    except Exception:
        return False


class Bridge:
    def __init__(self):
        self.window = None
        self.mode = "app"
        self.last_poll = time.time()
        self.data = E.BASE_DIR
        self.out_root = self.data / "결과"
        self.out_root.mkdir(exist_ok=True)
        self.ui = self._load_ui()
        self.lock = threading.Lock()
        self.log = []          # [(시각, 글, 종류)]
        self.run = None        # 지금 하는 검수 상태
        self.list_path, self.list_items = None, []
        self.list_kind, self.list_raw = "url", []   # raw = 원래 신청 리스트 (법조치키·채무자키로 주소를 만듦)
        self.ws = None         # 지금 보는 실행 폴더
        self.results = []      # 지금 보는 실행의 결과
        self.rev = 0
        self.hub = None        # 통합(법조치 자동화)에서: 채권·브라우저·한 번에 한 일
        self.list_na, self.list_ok = [], []    # 결재상태로 빠진 건 / 검수원장에 이미 정상인 건
        self._prune_old()
        self.ledger = L.Ledger(self.data / "검수원장.db")
        self.ledger.backfill(self._runs())
        last = self._runs()
        if last:
            self._open_ws(last[0])

    # ------------------------------------------------------------ 공통
    def _load_ui(self):
        u = json.loads(json.dumps(UI_DEFAULT))
        saved = _jload(self.data / "ui.json", {})
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(u.get(k), dict):
                u[k].update(v)
            else:
                u[k] = v
        return u

    def _log(self, text, kind=""):
        self.log.append((time.strftime("%H:%M:%S"), E.mask_rrn(str(text)), kind))
        del self.log[:-2000]

    def info(self, mode=None):
        if mode:
            self.mode = mode
        self.last_poll = time.time()
        cfg = E.load_config()
        return {"app": APP_NAME, "version": VERSION, "mode": self.mode, "data_dir": str(self.data),
                "merged": bool(self.hub), "ui": self.ui, "cfg": self._cfg_view(cfg), "list": self._list_view(),
                "browser": self.browser_status(), "ws": self._ws_view(), "refs": self._refs(),
                "checks": [{"id": c[0], "name": c[1], "group": c[2], "docs": list(c[3])} for c in E.CHECKS]}

    def ping(self):
        self.last_poll = time.time()
        return True

    def open_path(self, path):
        if not path:
            return False
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True

    def open_data_dir(self):
        return self.open_path(self.data)

    # ------------------------------------------------------------ 브라우저
    def browser_status(self):
        cfg = E.load_config()
        return {"ready": E.browser_ready(cfg), "port": cfg["cdp_port"]}

    def browser_open(self):
        msg = E.launch_browser(E.load_config())
        self._log(msg)
        return msg

    def open_case(self, key):
        """결과의 전산 화면을 작업용 브라우저에서 열기"""
        r = self._find(key)
        if not r or not r.get("url"):
            raise RuntimeError("이 건의 전산 주소가 없습니다.")
        b = E.connect_browser(E.load_config())
        try:
            b.conn.send("Target.createTarget", {"url": r["url"]})
        finally:
            b.close()
        return True

    def open_text(self, key, doc):
        if not self.ws:
            raise RuntimeError("결과 폴더가 없습니다.")
        safe = re.sub(r'[\\/:*?"<>|]', "_", key)
        p = self.ws / "텍스트" / f"{safe}_{doc}.txt"
        if not p.exists():
            raise RuntimeError(f"{doc} 추출 글자 파일이 없습니다. (설정 › 결과 저장 › 추출 텍스트 저장)")
        return self.open_path(p)

    # ------------------------------------------------------------ 목록 엑셀
    def choose_list(self):
        path = None
        if self.window:
            import webview
            r = self.window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=("엑셀 목록 파일 (*.xlsx;*.xls;*.xlsm;*.csv;*.htm;*.html)", "모든 파일 (*.*)"))
            path = r[0] if r else None
        if not path:
            return self._list_view()
        return self.load_list(path)

    def load_list(self, path):
        if self.run and self.run.get("running"):
            raise RuntimeError("검수 중에는 목록을 바꿀 수 없습니다.")
        cfg = E.load_config()
        book, tpl = E.case_url(cfg)
        items = E.read_batch_list(path, tpl, cfg.get("appr") or "")
        info = dict(E.LIST_INFO)
        if not items:
            if info.get("na"):
                raise RuntimeError(f"결재상태가 「{info.get('appr')}」인 건이 없습니다 (다른 상태 {len(info['na'])}건). "
                                   "설정 → 결재상태 기준을 확인하세요.")
            raise RuntimeError("목록에 검수할 행이 없습니다. (법조치키와, URL 또는 채무자키가 있는 행)")
        self.list_path, self.list_items = str(path), items
        self.list_kind, self.list_raw = info.get("kind", "url"), list(info.get("rows") or [])
        self.list_na = list(info.get("na") or [])
        self.list_note = {"skipped": info.get("skipped", 0), "dups": info.get("dups", 0), "appr": info.get("appr", "")}
        self._mark_ok()
        how = f"원래 신청 리스트 → 「{book}」 주소로 만듦" if self.list_kind == "raw" else "URL 목록"
        extra = [f"결재상태 「{info.get('appr')}」 아닌 {len(self.list_na)}건 뺌" if self.list_na else "",
                 f"채무자키 없는 {self.list_note['skipped']}건 뺌" if self.list_note["skipped"] else "",
                 f"같은 법조치키 {self.list_note['dups']}건 한 번만" if self.list_note["dups"] else "",
                 f"이미 정상 {len(self.list_ok)}건 건너뜀" if self.list_ok and self.ui.get("skipOk", True) else ""]
        self._log(f"목록 불러옴: {os.path.basename(path)} · {len(items)}건 · {how}" + "".join(" · " + x for x in extra if x))
        return self._list_view()

    def _raw_items(self):
        """원래 신청 리스트: 지금 고른 채권 주소 틀로 다시 만듦 (목록을 넣은 뒤 채권을 바꿔도 맞게)"""
        _, tpl = E.case_url(E.load_config())
        return [(k, E.fill_case_url(tpl, k, d)) for k, d in self.list_raw]

    def _mark_ok(self):
        """검수원장에서 이미 「정상」(지금 켠 검수 항목을 모두 봤던) 건"""
        on = E.checks_on(E.load_config())
        want = [c for c in E.CHECK_IDS if on[c]]
        self.list_ok = self.ledger.ok_keys([k for k, _ in self.list_items], want)

    def _todo(self):
        """이번에 검수할 건 (이미 정상인 건 빼기 켜져 있으면 뺌)"""
        items = self._raw_items() if self.list_kind == "raw" else list(self.list_items)
        if self.ui.get("skipOk", True) and self.list_ok:
            ok = set(self.list_ok)
            items = [(k, u) for k, u in items if k not in ok]
        return items

    def set_skip_ok(self, on=True):
        self.ui["skipOk"] = bool(on)
        _jsave(self.data / "ui.json", self.ui)
        return self._list_view()

    def book_changed(self):
        """통합: 채권을 바꾸면 신청 리스트 주소를 다시 만듦"""
        if self.list_kind == "raw" and self.list_raw:
            self.list_items = self._raw_items()
        self.rev += 1

    def set_case_url(self, i):
        """위 막대의 채권(1101/1102) 고르기"""
        if self.hub:
            self.hub.set_book(i)
            return {"list": self._list_view(), "cfg": self._cfg_view(E.load_config())}
        user = _jload(E.CONFIG_PATH, {})
        user["case_url_i"] = int(i)
        _jsave(E.CONFIG_PATH, user)
        if self.list_kind == "raw":
            self.list_items = self._raw_items()
            self._log(f"채권 바꿈: 「{E.case_url(E.load_config())[0]}」 주소로 {len(self.list_items)}건")
        return {"list": self._list_view(), "cfg": self._cfg_view(E.load_config())}

    def _list_view(self):
        if not self.list_path:
            return None
        note = getattr(self, "list_note", {}) or {}
        self._mark_ok()      # 검수 항목을 바꿨을 수 있어 매번 다시
        todo = self._todo()
        avg = self.ledger.avg_sec()
        rough = not avg            # 아직 돌린 기록이 없으면 건당 35초로 대략 (처음이라 대략)
        avg = avg or ROUGH_SEC
        dk = dict(self.list_raw)
        return {"name": os.path.basename(self.list_path), "path": self.list_path, "count": len(self.list_items),
                "todo": len(todo), "kind": self.list_kind,
                "book": E.case_url(E.load_config())[0] if self.list_kind == "raw" else "",
                "skipped": note.get("skipped", 0), "dups": note.get("dups", 0),
                "na": len(self.list_na), "appr": note.get("appr", ""), "na_rows": self.list_na[:200],
                "ok": len(self.list_ok), "skip_ok": bool(self.ui.get("skipOk", True)),
                "avg": avg, "rough": rough, "eta": round(avg * len(todo)),
                "preview": [{"key": k, "dkey": dk.get(k, ""), "url": u} for k, u in todo[:6]],
                "sample": self.list_items[0][1] if self.list_items else ""}

    # ------------------------------------------------------------ 실행 폴더
    def _runs(self):
        return sorted([p for p in self.out_root.iterdir() if p.is_dir() and (p / "results.json").exists()],
                      key=lambda p: p.name, reverse=True)

    def _open_ws(self, path):
        self.ws = Path(path)
        d = _jload(self.ws / "results.json", {})
        self.results = d.get("results", [])
        self.ws_meta = d.get("meta", {})
        self.rev += 1

    def _new_ws(self, label):
        name = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        ws = self.out_root / name
        ws.mkdir(parents=True, exist_ok=True)
        self.ws, self.results, self.rev = ws, [], self.rev + 1
        self.ws_meta = {"실행시각": _now(), "목록": label, "버전": VERSION}
        self._save_ws()
        return ws

    def _save_ws(self):
        if not self.ws:
            return
        _jsave(self.ws / "results.json", {"meta": self.ws_meta, "results": self.results})

    def _write_xlsx(self):
        if not self.ws:
            return None
        xlsx = self.ws / "일괄검수결과.xlsx"
        raw = [r for r in self.results]
        meta = dict(self.ws_meta, **{"대상 건수": len(raw)})
        try:
            E.write_report(raw, xlsx, meta)
        except PermissionError:
            self._log("결과 엑셀이 열려 있어 저장하지 못했습니다. 엑셀을 닫으면 다음 건에서 다시 저장합니다.", "w")
        return xlsx

    def _ws_view(self):
        if not self.ws:
            return None
        return {"id": self.ws.name, "path": str(self.ws), "meta": self.ws_meta,
                "xlsx": str(self.ws / "일괄검수결과.xlsx") if (self.ws / "일괄검수결과.xlsx").exists() else None}

    def _find(self, key):
        return next((r for r in self.results if r.get("key") == key), None)

    # ------------------------------------------------------------ 결과를 화면용으로
    def _view(self, r):
        ng, chk = [], []
        for row in r.get("rows", []):
            if row["결과"] in (E.NG, E.CHK):
                lab = E.short_err(E.item_label(row))
                (ng if row["결과"] == E.NG else chk).append(lab)
        p = r.get("partial") or {}
        if p.get("flag"):
            chk.append(E.PARTIAL_CLAIM_RESULT)
        order = lambda xs: sorted(dict.fromkeys(xs), key=lambda x: (0, int(x[0])) if re.match(r"^\d\. ", x) else (1, x))
        groups = {}
        for row in r.get("rows", []):
            lab = E.item_label(row)
            g = next((n for n, items in E.REPORT_GROUPS if lab in items or row["항목"] in items), "기타")
            groups.setdefault(g, []).append({
                "item": lab, "doc": row.get("비교문서", ""), "screen": E.mask_rrn(E.fmt(row.get("전산값"))),
                "docv": E.mask_rrn(E.fmt(row.get("문서값"))), "res": row["결과"], "note": E.mask_rrn(row.get("비고") or "")})
        docs = r.get("docs") or {}
        return {"docs": docs, "scan": any("ocr" in v.lower() for v in docs.values()),
                "rescued": any("OCR보정" in v and "보완:없음" not in v.split("OCR보정")[-1] for v in docs.values()),
                "prev": r.get("prev_status") or "",
                "key": r.get("key"), "url": r.get("url"), "debtor_key": r.get("debtor_key") or "",
                "name": E.mask_rrn(r.get("name") or ""),
                "status": r.get("status"), "error": E.mask_rrn(r.get("error") or ""),
                "ng": order(ng), "chk": order(chk), "summary": E.issue_summary(r),
                "partial": {"flag": bool(p.get("flag")), "diff": p.get("diff"), "sum": p.get("신청합계"), "total": p.get("총청구금액")},
                "time": r.get("time") or {}, "sec": r.get("sec") or 0, "done": bool(r.get("done")), "memo": r.get("memo", ""),
                "at": r.get("at", ""),
                "checks": self._checks_label({c: c in r["checks"] for c in E.CHECK_IDS}) if r.get("checks") else "전체",
                "groups": [{"name": n, "items": groups[n]} for n, _ in E.REPORT_GROUPS if n in groups] +
                ([{"name": "기타", "items": groups["기타"]}] if "기타" in groups else [])}

    def results_view(self):
        return {"rev": self.rev, "ws": self._ws_view(), "rows": [self._view(r) for r in self.results]}

    # ------------------------------------------------------------ 검수 실행
    def start(self, kind="list", keys=None):
        """kind: list(목록 전체, 새 실행) / keys(지정 건 재검수) / problems(문제 건 재검수) / single(지금 브라우저 화면 1건)"""
        with self.lock:
            if self.run and self.run["running"]:
                raise RuntimeError("이미 검수 중입니다.")
            cfg = E.load_config()
            on = E.checks_on(cfg)
            if not any(on.values()):
                raise RuntimeError("켜진 검수 항목이 없습니다. [검수 항목]에서 하나 이상 켜세요.")
            if not E.browser_ready(cfg):
                raise RuntimeError("작업용 브라우저가 연결되지 않았습니다. [작업용 브라우저 열기]로 연 크롬에서 전산에 로그인하세요.")
            if self.hub:
                self.hub.guard("sz")
            if kind == "list":
                if not self.list_items:
                    raise RuntimeError("먼저 [엑셀 선택]으로 검수 목록을 고르세요.")
                if self.hub and self.list_kind == "raw" and self.list_raw:
                    lk0 = (self._todo() or self.list_items)[0][0]
                    self.hub.ensure_book("sz", lk0, dict(self.list_raw).get(lk0, ""))   # 채권이 맞는지 첫 건으로
                self._mark_ok()
                items = self._todo()
                if not items:
                    raise RuntimeError(f"목록 {len(self.list_items)}건이 모두 검수원장에 이미 「정상」입니다. "
                                       "다시 보려면 목록 옆 「이미 정상 건 빼기」를 끄세요.")
                self._new_ws(os.path.basename(self.list_path))
            elif kind in ("keys", "problems"):
                if kind == "problems":
                    keys = [r["key"] for r in self.results if r.get("status") != "정상"]
                items = [(r["key"], r["url"]) for r in self.results if r.get("key") in set(keys or []) and r.get("url")]
                if not items:
                    raise RuntimeError("다시 검수할 건이 없습니다.")
            elif kind == "single":
                items = None
                if not self.ws:
                    self._new_ws("현재 화면")
            else:
                raise RuntimeError(kind)
            self.ws_meta["검수 항목"] = self._checks_label(on)
            if cfg.get("registry_exclude") and on.get("registry"):
                self.ws_meta["등기부 검수 제외"] = ", ".join(cfg["registry_exclude"])
            else:
                self.ws_meta.pop("등기부 검수 제외", None)
            self._save_ws()
            E.CANCEL = threading.Event()
            self.run = {"running": True, "kind": kind, "i": 0, "n": len(items) if items else 1, "key": "",
                        "t0": time.time(), "case_t0": time.time(), "done": 0, "stopped": False}
        threading.Thread(target=self._worker, args=(kind, items, cfg), daemon=True).start()
        return True

    def stop(self):
        if self.run and self.run["running"] and E.CANCEL:
            E.CANCEL.set()
            self.run["stopped"] = True
            self._log("중지 요청 — 지금 건을 마치고 멈춥니다.", "w")
        return True

    def _on_progress(self, i, n, key):
        self.run.update(i=i, n=n, key=key, case_t0=time.time())

    def _checks_label(self, on):
        if all(on.values()):
            return "전체"
        return ", ".join(c[1].split(" (")[0] for c in E.CHECKS if on[c[0]])

    def _on_result(self, res):
        on = E.checks_on(E.load_config())
        res["checks"] = [c for c in E.CHECK_IDS if on[c]]
        res["status"] = E.result_status(res)
        res["time"] = {k: round(v, 1) for k, v in E.TIMING.items()}
        res["time"]["화면"] = round(res.get("_t_screen", 0) or 0, 1)
        res["sec"] = round(time.time() - self.run["case_t0"], 1)
        res["at"] = _now()
        old = self._find(res.get("key"))
        if old:
            res["memo"] = old.get("memo", "")
            if old.get("status") and old.get("status") != res["status"]:
                res["prev_status"] = old["status"]
            if not res.get("debtor_key") and old.get("debtor_key"):  # 다시 검수할 때 목록 엑셀 값이 없으면 지난 값 유지
                res["debtor_key"] = old["debtor_key"]
            self.results[self.results.index(old)] = res
        else:
            self.results.append(res)
        self.run["done"] += 1
        self.rev += 1
        self._save_ws()
        self._write_xlsx()
        try:
            self.ledger.put(res, self.ws.name if self.ws else "")
        except Exception:
            self._log("검수원장에 적지 못함 (결과 엑셀은 저장됨)", "w")

    def _worker(self, kind, items, cfg):
        old_out = sys.stdout
        sys.stdout = _Tee(lambda line: self._log(line, "e" if "오류" in line else ""))
        label = {"list": "검수", "keys": "선택 건 재검수", "problems": "문제 건 재검수", "single": "현재 화면 검수"}[kind]
        self._log(f"{label} 시작 ({self.run['n']}건)", "o")
        try:
            if kind == "single":
                self._single(cfg)
            else:
                self._batch(items, cfg)
                errs = [r for r in self.results if r.get("status") == "오류" and r.get("key") in {k for k, _ in items}]
                if self.ui.get("retry") and errs and not E.CANCEL.is_set():
                    self._log(f"오류 {len(errs)}건 한 번 더 시도", "w")
                    self.run.update(n=self.run["n"] + len(errs))
                    self._batch([(r["key"], r["url"]) for r in errs], cfg)
            if not self.ui.get("saveText", True):
                shutil.rmtree(self.ws / "텍스트", ignore_errors=True)
            self._log(f"{label} {'중지' if self.run.get('stopped') else '완료'} · 결과: {self.ws / '일괄검수결과.xlsx'}", "o")
            if self.ui.get("autoOpen") and (self.ws / "일괄검수결과.xlsx").exists():
                self.open_path(self.ws / "일괄검수결과.xlsx")
        except Exception as e:
            self._log(f"[오류] {e}", "e")
            self.run["error"] = str(e)
            try:
                with open(self.data / "오류기록.txt", "a", encoding="utf-8") as f:
                    f.write(f"[{_now()}] {traceback.format_exc()}\n")
            except Exception:
                pass
        finally:
            sys.stdout = old_out
            self.run["running"] = False
            self.run["t1"] = time.time()
            self.rev += 1

    def _batch(self, items, cfg):
        # 엔진은 건마다 자기 결과만으로 엑셀을 쓰므로, 화면 쪽에서 실행 전체로 다시 쓴다 (on_result 가 그 뒤에 불림)
        orig = E.check_loaded_page

        def timed(page, key, cfg_, txt_dir, res, fb="case"):
            try:
                t = orig(page, key, cfg_, txt_dir, res, fb)
            except Exception:
                # 로그인이 풀려 화면이 안 뜬 것이면: 멈추고 기다렸다가 로그인되면 그 건부터 다시
                if not self.hub or not _is_login(page):
                    raise
                self._log("관리 사이트 로그인이 풀림 — 다시 로그인하면 이 건부터 이어서 합니다", "e")
                self.run["login"] = True
                try:
                    ok = self.hub.wait_login("sz", page, cancel=lambda: E.CANCEL is not None and E.CANCEL.is_set(),
                                            url=res.get("url"))
                finally:
                    self.run["login"] = False
                if not ok:
                    raise
                page.goto(res["url"], wait_until="domcontentloaded", timeout=cfg_["batch_page_timeout"] * 1000)
                t = orig(page, key, cfg_, txt_dir, res, fb)
            res["_t_screen"] = t
            return t
        E.check_loaded_page = timed
        try:
            E.run_batch(self.list_path or "", cfg, self.ws, True, items=items,
                        on_progress=self._on_progress, on_result=self._on_result)
        finally:
            E.check_loaded_page = orig
        self._write_xlsx()

    def _single(self, cfg):
        b = E.connect_browser(cfg)
        try:
            hits = E.find_target_frame(b, cfg["page_keyword"])
            page, frame = hits[0]
            key = E.current_case_key(page, frame)
            self.run.update(i=1, n=1, key=key or "", case_t0=time.time())
            res = {"key": key, "url": page.url, "rows": [], "status": "오류"}
            E.TIMING.clear()
            try:
                res["_t_screen"] = E.check_loaded_page(page, key, cfg, self.ws / "텍스트", res)
            except Exception as e:
                res["error"] = str(e).splitlines()[0][:300]
            self._on_result(res)
            self._log(f"  {res.get('key')} {res['status']}")
        finally:
            b.close()

    def summary(self):
        """첫 화면 카드용"""
        rs = self.results
        cnt = {s: sum(1 for r in rs if r.get("status") == s) for s in ("정상", E.NG, E.CHK, "오류")}
        secs = [r.get("sec") or 0 for r in rs if r.get("sec")]
        r = self.run or {}
        avg = (sum(secs) / len(secs)) if secs else self.ledger.avg_sec()
        rough = not avg
        avg = avg or ROUGH_SEC
        left = max(0, r.get("n", 0) - r.get("done", 0)) if r.get("running") else 0
        return {"n": len(rs), "ok": cnt["정상"], "ng": cnt[E.NG], "chk": cnt[E.CHK], "err": cnt["오류"],
                "total_sec": round(sum(secs)), "avg": round(avg or 0, 1), "running": bool(r.get("running")),
                "done": r.get("done", 0), "of": r.get("n", 0), "left": left, "eta": round(left * avg), "rough": rough,
                "elapsed": round((r.get("t1") or time.time()) - r["t0"]) if r else 0,
                "at": (self.ws_meta or {}).get("실행시각", "") if self.ws else "",
                "list": self._list_view(), "ledger": self.ledger.count()}

    def poll(self, log_from=0):
        self.last_poll = time.time()
        r = self.run or {}
        stage = ""
        if r.get("running"):
            done = list(E.TIMING.keys())
            stage = next((s for s in STAGES[1:] if s not in done), "판정·저장") if done else "화면"
            if not done and time.time() - r.get("case_t0", 0) > 1 and r.get("i"):
                stage = "화면"
        return {"running": bool(r.get("running")), "kind": r.get("kind"), "i": r.get("i", 0), "n": r.get("n", 0),
                "done": r.get("done", 0), "key": r.get("key", ""), "stage": stage, "stopped": r.get("stopped", False),
                "error": r.get("error"), "login": bool(r.get("login")), "elapsed": round((r.get("t1") or time.time()) - r["t0"], 1) if r else 0,
                "rev": self.rev, "log": self.log[log_from:], "log_n": len(self.log)}

    # ------------------------------------------------------------ 결과 고치기
    def set_done(self, keys, done=True):
        for r in self.results:
            if r.get("key") in set(keys):
                r["done"] = bool(done)
        self.rev += 1
        self._save_ws()
        self._write_xlsx()
        return True

    def set_memo(self, key, memo):
        r = self._find(key)
        if r:
            r["memo"] = memo
            self._save_ws()
            self._write_xlsx()
        return True

    def delete_results(self, keys):
        keys = set(keys)
        removed = [r for r in self.results if r.get("key") in keys]
        self.results = [r for r in self.results if r.get("key") not in keys]
        self.rev += 1
        self._save_ws()
        self._write_xlsx()
        return {"removed": removed}

    def restore_results(self, removed):
        have = {r.get("key") for r in self.results}
        self.results += [r for r in removed if r.get("key") not in have]
        self.rev += 1
        self._save_ws()
        self._write_xlsx()
        return True

    def reset_results(self):
        """표 비우기 — 결과 폴더(엑셀)는 그대로 둔다"""
        if self.run and self.run.get("running"):
            raise RuntimeError("검수 중에는 비울 수 없습니다.")
        self.ws, self.results, self.ws_meta = None, [], {}
        self.rev += 1
        return True

    def reset_memos(self):
        for p in self._runs():
            d = _jload(p / "results.json", {})
            for r in d.get("results", []):
                r.pop("memo", None)
                r.pop("done", None)
            _jsave(p / "results.json", d)
        for r in self.results:
            r.pop("memo", None)
            r.pop("done", None)
        self.rev += 1
        return True

    # ------------------------------------------------------------ 실행 기록
    def history(self):
        out = []
        for p in self._runs():
            d = _jload(p / "results.json", {})
            rs, meta = d.get("results", []), d.get("meta", {})
            cnt = {s: sum(1 for r in rs if r.get("status") == s) for s in ("정상", E.NG, E.CHK, "오류")}
            out.append({"id": p.name, "at": meta.get("실행시각", p.name), "list": meta.get("목록", ""), "n": len(rs),
                        "ok": cnt["정상"], "ng": cnt[E.NG], "chk": cnt[E.CHK], "err": cnt["오류"],
                        "sec": round(sum(r.get("sec") or 0 for r in rs)), "current": self.ws is not None and p.name == self.ws.name})
        return out

    def open_history(self, rid):
        if self.run and self.run.get("running"):
            raise RuntimeError("검수 중에는 다른 기록을 열 수 없습니다.")
        p = self.out_root / rid
        if not (p / "results.json").exists():
            raise RuntimeError("기록을 찾지 못했습니다.")
        self._open_ws(p)
        return True

    def delete_history(self, ids):
        if self.run and self.run.get("running"):
            raise RuntimeError("검수 중에는 지울 수 없습니다.")
        for rid in ids:
            p = (self.out_root / rid).resolve()
            if p.parent == self.out_root.resolve() and p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
                if self.ws and self.ws.name == rid:
                    self.ws, self.results, self.ws_meta = None, [], {}
        self.rev += 1
        return True

    def _prune_old(self):
        days = int(self.ui.get("keep") or 0)
        if days <= 0:
            return
        limit = dt.datetime.now() - dt.timedelta(days=days)
        for p in self.out_root.iterdir():
            try:
                if p.is_dir() and dt.datetime.strptime(p.name[:15], "%Y%m%d_%H%M%S") < limit:
                    shutil.rmtree(p, ignore_errors=True)
            except ValueError:
                pass

    # ------------------------------------------------------------ 설정
    CFG_KEYS = ["checks", "partial_claim_threshold", "background_window", "batch_page_timeout", "batch_pause_sec",
                "ocr_engine", "ocr_threshold", "ocr_dpi", "ocr_retry", "ocr_deskew", "registry_exclude", "cdp_port", "browser_path", "login_url",
                "case_urls", "case_url_i", "appr"]

    def _cfg_view(self, cfg):
        v = {k: cfg.get(k) for k in self.CFG_KEYS}
        v["checks"] = E.checks_on(cfg)
        return v

    def save_settings(self, ui=None, cfg=None):
        if ui:
            for k, v in ui.items():
                self.ui[k] = v
            _jsave(self.data / "ui.json", self.ui)
        if cfg:
            user = _jload(E.CONFIG_PATH, {})
            for k, v in cfg.items():
                if k in self.CFG_KEYS:
                    user[k] = v
            _jsave(E.CONFIG_PATH, user)
        return {"ui": self.ui, "cfg": self._cfg_view(E.load_config())}

    def default_settings(self):
        self.ui = json.loads(json.dumps(UI_DEFAULT))
        _jsave(self.data / "ui.json", self.ui)
        user = _jload(E.CONFIG_PATH, {})
        for k in self.CFG_KEYS:
            if k == "checks":
                user.pop("checks", None)
            else:
                user[k] = E.DEFAULT_CONFIG[k]
        _jsave(E.CONFIG_PATH, user)
        return {"ui": self.ui, "cfg": self._cfg_view(E.load_config())}

    def export_settings(self):
        return json.dumps({"config": _jload(E.CONFIG_PATH, {}), "reference": _jload(E.REFERENCE_PATH, {}), "ui": self.ui},
                          ensure_ascii=False, indent=2)

    def import_settings(self, text):
        d = json.loads(text)
        if "config" in d:
            _jsave(E.CONFIG_PATH, d["config"])
        if "reference" in d:
            _jsave(E.REFERENCE_PATH, d["reference"])
        if "ui" in d:
            self.ui.update(d["ui"])
            _jsave(self.data / "ui.json", self.ui)
        return True

    def open_config(self, which="config"):
        E.load_config()
        E.load_reference()
        return self.open_path(E.CONFIG_PATH if which == "config" else E.REFERENCE_PATH)

    def _refs(self):
        cfg = E.load_config()
        ref = E.load_reference()
        n = lambda name: len(getattr(E, name, {}) or {})
        return {"court": n("COURT_JURISDICTION"), "pros": n("PROSECUTION_ADDR"), "tax": n("TAX_PROSECUTION"),
                "court_pros": n("COURT_PROSECUTION"), "court_map": len(cfg.get("court_map") or {}),
                "pros_add": len(ref.get("prosecution_addresses") or {}), "tax_map": len(ref.get("tax_office_map") or {})}
