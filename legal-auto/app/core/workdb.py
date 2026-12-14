# -*- coding: utf-8 -*-
"""지급명령 작업 원장 — 날짜마다 법조치키 한 줄 (%LOCALAPPDATA%\\PayOrderUpload\\작업원장.db, SQLite 파일 하나)

왜 따로 두나
  지급명령은 그날 폴더와 결과 엑셀만 남아, 「이번 주가 지난주보다 얼마나 했나」 · 「매입정보·담당자별로 몇 건」을
  보려면 날짜를 넘어 쌓인 기록이 있어야 한다 (사용자 요청 12-10: 일·주·월 작업량 비교 + 칸별 분석).

무엇을 적나
  작업일 · 법조치키 · 채무자키 · 결과(저장 끝/수기검수/이미 올라감/실패/확인필요/대상 아님/중복 제외 …)
  · 매입정보(채권사·차수) · 결재상태 · 청구금액 · 채권 · 올린 서류 수 · 걸린 초 · 작업한 PC 사용자
  · 리스트의 모든 칸(raw) — 담당자 같은 칸으로도 나눠 보려고. 채무자 이름·주민번호·주소·전화 칸은 적지 않는다.
  같은 날 같은 법조치키를 다시 돌리면 그 줄을 덮는다 (다른 날이면 따로 한 줄).
  처음 만들 때 지난 작업 폴더의 결과 엑셀(결과_*.xlsx, 날짜마다 마지막 것)로 채운다.
"""
import json
import re
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS work (
  day TEXT, lk TEXT, dk TEXT, st TEXT, info TEXT, co TEXT, rd TEXT, appr TEXT, amt INTEGER,
  book TEXT, docs INTEGER, sec REAL, who TEXT, at TEXT, raw TEXT, src TEXT,
  PRIMARY KEY (day, lk)
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""
# 개인정보 칸은 원장에 남기지 않음 (분석에 쓸 일도 없음)
PRIVATE = re.compile(r"채무자명|성명|이름|주민|생년|전화|휴대|연락처|주소|이메일|계좌번호")
# 결과 엑셀 「상태」 글 → 상태 코드 (bridge_po.ST_LABEL 의 반대)
LABEL_ST = {"중복 제외": "out", "대상 아님": "na", "진행 중": "run", "저장 끝": "done", "이미 올라감": "dup", "수기검수": "rev",
            "저장 대기": "hold", "실패": "fail", "확인필요": "fix", "건너뜀": "skip", "준비됨": "ready", "대기": "wait"}
DONE = ("done", "rev", "dup")   # 처리한 건 (저장까지 끝남)


def clean_raw(raw):
    return {k: v for k, v in (raw or {}).items() if k and not PRIVATE.search(k)}


def _secs(s):
    """'3분 20초' · '45초' · '1시간 2분' → 초"""
    if s in (None, ""):
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = 0
    for n, u in re.findall(r"(\d+)\s*(시간|분|초)", str(s)):
        t += int(n) * {"시간": 3600, "분": 60, "초": 1}[u]
    return float(t) if t else None


class WorkDB:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    def put(self, rec):
        """rec: day, lk 필수. 나머지는 없으면 빈 값"""
        cols = ("day", "lk", "dk", "st", "info", "co", "rd", "appr", "amt", "book", "docs", "sec", "who", "at", "raw", "src")
        v = dict(rec)
        v["raw"] = json.dumps(clean_raw(v.get("raw")), ensure_ascii=False)
        with self.lock:
            self.db.execute(f"INSERT OR REPLACE INTO work ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            [v.get(c) for c in cols])
            self.db.commit()

    def put_many(self, recs):
        for r in recs:
            self.put(r)

    def rows(self, start=None, end=None):
        q, a = "SELECT day,lk,dk,st,info,co,rd,appr,amt,book,docs,sec,who,raw FROM work", []
        if start or end:
            q += " WHERE day >= ? AND day <= ?"
            a = [start or "0000-00-00", end or "9999-99-99"]
        with self.lock:
            out = self.db.execute(q + " ORDER BY day, lk", a).fetchall()
        keys = ("day", "lk", "dk", "st", "info", "co", "rd", "appr", "amt", "book", "docs", "sec", "who", "raw")
        res = []
        for t in out:
            d = dict(zip(keys, t))
            try:
                d["raw"] = json.loads(d["raw"] or "{}")
            except Exception:
                d["raw"] = {}
            res.append(d)
        return res

    def count(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM work").fetchone()[0]

    def meta(self, k, v=None):
        with self.lock:
            if v is None:
                r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
                return r[0] if r else None
            self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, str(v)))
            self.db.commit()

    def backfill(self, work_dir, split_info=None):
        """지난 작업 폴더(YYYY-MM-DD)의 결과 엑셀로 채움. 원장에 이미 있는 날은 건드리지 않는다. → 채운 줄 수"""
        import openpyxl
        wd = Path(work_dir)
        if not wd.is_dir():
            return 0
        have = {d for (d,) in self.db.execute("SELECT DISTINCT day FROM work").fetchall()}
        n = 0
        for d in sorted(p for p in wd.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)):
            if d.name in have:
                continue
            xs = sorted(d.glob("결과_*.xlsx"))
            if not xs:
                continue
            try:
                ws = openpyxl.load_workbook(xs[-1], read_only=True, data_only=True).active
                it = ws.iter_rows(values_only=True)
                head = [str(h or "").strip() for h in next(it)]
            except Exception:
                continue
            col = {h: i for i, h in enumerate(head)}
            if "법조치키" not in col:
                continue
            g = lambda row, h: (row[col[h]] if h in col and col[h] < len(row) else None)  # noqa: E731
            for row in it:
                lk = g(row, "법조치키")
                if lk in (None, ""):
                    continue
                info = str(g(row, "매입정보") or "")
                co, rd = split_info(info) if split_info else (info, "")
                st = LABEL_ST.get(str(g(row, "상태") or "").strip(), "")
                amt = g(row, "청구금액")
                self.put({"day": d.name, "lk": str(lk).split(".")[0], "dk": str(g(row, "채무자키") or "").split(".")[0],
                          "st": st, "info": info, "co": co, "rd": rd, "appr": str(g(row, "결재상태") or ""),
                          "amt": int(amt) if isinstance(amt, (int, float)) else None,
                          "docs": 3 if st == "done" else None, "sec": _secs(g(row, "걸린 시간")),
                          "at": d.name, "raw": {}, "src": xs[-1].name})
                n += 1
        return n
