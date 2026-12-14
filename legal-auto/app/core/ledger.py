# -*- coding: utf-8 -*-
"""검수원장 — 법조치키마다 「마지막 검수 결과」 한 줄 (문서\\압류추심검수\\검수원장.db, SQLite 파일 하나)

왜 따로 두나
  결과 폴더(결과\\<실행>\\results.json)는 실행마다 따로라, 「이 법조치키를 전에 정상으로 봤나」를 찾으려면
  모든 실행을 뒤져야 한다. 원장은 법조치키 하나에 한 줄만 두고(가장 최근 검수로 덮음), 목록을 넣을 때 바로 찾는다.

무엇을 적나 (개인정보 없이 키·결과만)
  법조치키 · 채무자키 · 결과(정상/불일치/확인필요/오류) · 그때 켠 검수 항목 · 검수 시각 · 걸린 초 · 실행 폴더
  · 「이미 정상」 = 결과가 정상이고, 그때 켠 검수 항목이 지금 켠 항목을 모두 포함할 때만 (항목을 더 켰으면 다시 봄)
  · 「판정 규칙 판」(engine.RULES)도 함께 적음: 규칙이 바뀐 판(일부금·안분·OCR 등)에서는 예전 「정상」을 믿지 않고 다시 봄.
    예전엔 v2.x 결과를 「모든 항목(*)」으로 채워, 그 건들이 새 판에서도 영영 건너뛰어졌음 (12-09)
  · 처음 만들 때 지금까지의 결과 폴더로 채움 (오래된 것부터 → 최근 것이 남음)
  · 나중에 결과 리스트를 내려보낼 때(채무자키·법조치키 + 결과)도 이 원장에서 바로 뽑을 수 있다
"""
import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
  lk TEXT PRIMARY KEY, dk TEXT, status TEXT, checks TEXT, at TEXT, sec REAL, run TEXT
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class Ledger:
    def __init__(self, path, rules=""):
        self.path = Path(path)
        self.rules = rules  # 판정 규칙 판 표식 (예: "규칙3.2") — put 때 함께 적고, ok_keys 는 같은 표식이 있는 정상만 믿음
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    def _mark(self, checks, old=False):
        checks = [c for c in checks if not str(c).startswith("규칙")]
        return checks + ([self.rules] if self.rules and not old else [])

    def put(self, res, run="", old=False):
        key = str(res.get("key") or "").strip()
        if not key:
            return
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO ledger VALUES (?,?,?,?,?,?,?)",
                            (key, str(res.get("debtor_key") or ""), res.get("status") or "", ",".join(self._mark(res.get("checks") or [], old)),
                             res.get("at") or "", float(res.get("sec") or 0), run))
            self.db.commit()

    def backfill(self, runs):
        """처음 한 번: 지금까지의 결과 폴더로 채움 (runs 는 최신순)"""
        with self.lock:
            if self.db.execute("SELECT v FROM meta WHERE k='backfill'").fetchone():
                return
        for p in reversed(list(runs)):
            try:
                d = json.loads((Path(p) / "results.json").read_text(encoding="utf-8"))
            except Exception:
                continue
            for r in d.get("results", []):
                if r.get("checks") is None:      # 예전 결과: 항목 기록이 없으면 전체로 본 것으로 (규칙 판 표식은 없음 → 다시 봄)
                    r = dict(r, checks=["*"])
                self.put(r, Path(p).name, old=True)
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('backfill', '1')")
            self.db.commit()

    def ok_keys(self, keys, want_checks):
        """keys 중 이미 정상인 것 (그때 검수 항목 ⊇ 지금 항목, 그리고 같은 판정 규칙 판)"""
        want = set(want_checks) | ({self.rules} if self.rules else set())
        out = []
        keys = [str(k) for k in keys]
        with self.lock:
            for i in range(0, len(keys), 500):
                part = keys[i:i + 500]
                q = "SELECT lk, checks FROM ledger WHERE status='정상' AND lk IN (%s)" % ",".join("?" * len(part))
                for lk, ch in self.db.execute(q, part):
                    had = set((ch or "").split(","))
                    if want <= had or ("*" in had and (not self.rules or self.rules in had)):
                        out.append(lk)
        order = {k: i for i, k in enumerate(keys)}
        return sorted(out, key=lambda k: order.get(k, 0))

    def get(self, lk):
        with self.lock:
            r = self.db.execute("SELECT lk, dk, status, checks, at, sec, run FROM ledger WHERE lk=?", (str(lk),)).fetchone()
        return dict(zip(("lk", "dk", "status", "checks", "at", "sec", "run"), r)) if r else None

    def avg_sec(self, n=200):
        """최근 n건 평균 걸린 초 (오류 빼고) — 예상 시간용"""
        with self.lock:
            r = self.db.execute("SELECT AVG(sec) FROM (SELECT sec FROM ledger WHERE sec > 0 AND status != '오류' "
                                "ORDER BY at DESC LIMIT ?)", (n,)).fetchone()
        return round(r[0], 1) if r and r[0] else 0

    def count(self):
        with self.lock:
            rows = self.db.execute("SELECT status, COUNT(*) FROM ledger GROUP BY status").fetchall()
        return dict(rows)

    def forget(self, keys):
        with self.lock:
            self.db.executemany("DELETE FROM ledger WHERE lk=?", [(str(k),) for k in keys])
            self.db.commit()
