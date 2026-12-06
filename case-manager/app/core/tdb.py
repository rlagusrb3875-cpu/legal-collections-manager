# -*- coding: utf-8 -*-
"""통합 DB — 채권 폴더마다 업무.db (SQLite) 하나.

  채권 상태 DB   debtor · state_event        (회수 분석 원자료로 맞추고, 바뀌면 「바뀐 기록」)
  업무 이력 DB   work                        (통합 대시보드에서 잰 시간 · 직접 적은 시간)
  의사결정 DB    decision                    (대시보드에서 남긴 결정 + 원자료의 지난 법조치 「옮겨 옴」)
  성과 DB        payment · cost · closure    (원자료 입금 · 법 비용 · 종료)
  휴지통        trash                        (지운 것 30일 · 되돌리기)

원칙
  · 지우지 않고 쌓는다 — 지우기는 deleted 표시 + 휴지통, 30일 뒤 또는 「완전히 지우기」 때만 실제로 지움
  · 날짜는 1970-01-01 부터 날수(정수), 업무 시작은 분(정수) — 작고 빠르게 (tools/tdb_bench.py 의 줄인 설계)
  · 쓰기는 이 모듈 하나로만 (WAL + 잠금), 백업은 VACUUM INTO
"""
import datetime as dt
import json
import os
import shutil
import sqlite3
import threading
import time

SCHEMA_VER = 1
EPOCH = dt.date(1970, 1, 1)
WINDOW = {"부동산 경매": 400}  # 결정 뒤 이 날수 안의 입금을 그 결정 덕분으로 셈 (나머지 180일)
STAGES = ["준비", "독촉", "소송", "확정", "집행", "회생·파산", "종결"]
ACTS = ["급여 압류추심", "예금 압류추심", "부동산 경매", "지급명령", "재산조회", "분납 약정", "보류"]
COST_DEFAULT = {"급여 압류추심": 62000, "예금 압류추심": 58000, "부동산 경매": 1450000, "지급명령": 35000, "재산조회": 31000, "분납 약정": 8000, "보류": 0}
SETTINGS_DEFAULT = {"wage": 600, "window": 180, "window_auction": 400, "idle_min": 5, "warn_mb": 300, "keep_days": 30, "costs": COST_DEFAULT}
PTYPES = ["급여 압류", "예금 압류", "배당", "본인변제", "분납"]

DDL = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS debtor(
  dkey TEXT PRIMARY KEY, name TEXT, staff TEXT, port TEXT, age TEXT, sex TEXT,
  orig INTEGER, bal INTEGER, stage INTEGER, sihyo INTEGER, job INTEGER, dep INTEGER, home INTEGER, call INTEGER, updated INTEGER);
CREATE INDEX IF NOT EXISTS ix_debtor_staff ON debtor(staff, stage);
CREATE TABLE IF NOT EXISTS state_event(id INTEGER PRIMARY KEY, day INTEGER NOT NULL, dkey TEXT NOT NULL, item TEXT, v_from TEXT, v_to TEXT, src TEXT);
CREATE INDEX IF NOT EXISTS ix_ev ON state_event(dkey, day);
CREATE TABLE IF NOT EXISTS decision(
  id INTEGER PRIMARY KEY, day INTEGER NOT NULL, dkey TEXT NOT NULL, staff TEXT, rec TEXT, rec_ev INTEGER, pick TEXT, follow INTEGER,
  why TEXT, memo TEXT, basis TEXT, engine_ver TEXT, src TEXT, legal_key TEXT, cost INTEGER DEFAULT 0, created TEXT, deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_dec ON decision(dkey, day);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dec_legal ON decision(legal_key) WHERE legal_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS work(
  id INTEGER PRIMARY KEY, at INTEGER NOT NULL, minutes INTEGER, staff TEXT, dkey TEXT, kind TEXT, auto INTEGER, fixed INTEGER DEFAULT 0,
  decision_id INTEGER, deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_work ON work(dkey, at);
CREATE INDEX IF NOT EXISTS ix_work_at ON work(at);
CREATE TABLE IF NOT EXISTS work_day(day INTEGER, staff TEXT, kind TEXT, n INTEGER, minutes INTEGER, PRIMARY KEY(day, staff, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS payment(id INTEGER PRIMARY KEY, day INTEGER NOT NULL, dkey TEXT NOT NULL, amount INTEGER, kind TEXT, raw_kind TEXT,
  legal_key TEXT, decision_id INTEGER, link TEXT);
CREATE INDEX IF NOT EXISTS ix_pay ON payment(dkey, day);
CREATE TABLE IF NOT EXISTS cost(id INTEGER PRIMARY KEY, day INTEGER NOT NULL, dkey TEXT, decision_id INTEGER, item TEXT, amount INTEGER, real INTEGER, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS closure(dkey TEXT PRIMARY KEY, day INTEGER, why TEXT, got INTEGER, src TEXT);
CREATE TABLE IF NOT EXISTS trash(id TEXT PRIMARY KEY, at TEXT, by TEXT, kind TEXT, label TEXT, links TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT, by TEXT, what TEXT);
"""


def today_day():
    return (dt.date.today() - EPOCH).days


def now_s():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def pay_type(raw, legal_type):
    """원자료 입금구분 + 이어진 법조치 → 대시보드 입금 유형 5가지"""
    if raw == "추심금":
        return "급여 압류" if legal_type == "급여 압류추심" else "예금 압류"
    if raw in ("배당금", "공탁금"):
        return "배당"
    if raw == "약정분납":
        return "분납"
    return "본인변제"


def act_pick(legal_type):
    """원자료 법조치 종류 → 엔진이 고르는 조치 이름"""
    if legal_type in ("급여 압류추심",):
        return "급여 압류추심"
    if legal_type.endswith("압류추심"):
        return "예금 압류추심"
    if legal_type.endswith("경매"):
        return "부동산 경매"
    if legal_type in ("지급명령", "소송"):
        return "지급명령"
    if legal_type in ("재산조회", "재산명시"):
        return "재산조회"
    return None


class TDB:
    def __init__(self, root):
        self.root = os.path.join(root, "tdb")
        self.path = os.path.join(self.root, "업무.db")
        self.lock = threading.RLock()
        self._con = None

    # ------------------------------------------------------------ 연결 · 표
    def con(self):
        if self._con is None:
            os.makedirs(self.root, exist_ok=True)
            c = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=15000")
            c.executescript(DDL)
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if v < SCHEMA_VER:
                c.execute(f"PRAGMA user_version={SCHEMA_VER}")
            c.commit()
            self._con = c
        return self._con

    def close(self):
        with self.lock:
            if self._con is not None:
                try:
                    self._con.close()
                finally:
                    self._con = None

    def meta(self, k, default=None):
        r = self.con().execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_meta(self, k, v):
        self.con().execute("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))

    def settings(self):
        s = dict(SETTINGS_DEFAULT)
        s.update(self.meta("settings", {}) or {})
        c = dict(COST_DEFAULT)
        c.update(s.get("costs") or {})
        s["costs"] = c
        return s

    def save_settings(self, upd):
        with self.lock:
            s = self.settings()
            for k in ("wage", "window", "window_auction", "idle_min", "warn_mb", "keep_days"):
                if k in upd:
                    s[k] = max(0, int(upd[k]))
            if isinstance(upd.get("costs"), dict):
                s["costs"].update({k: max(0, int(v)) for k, v in upd["costs"].items() if k in COST_DEFAULT})
            self.set_meta("settings", s)
            self.set_meta("engine_ver", (self.meta("engine_ver", 1) or 1) + 1)
            self.con().commit()
            return s

    def audit(self, by, what):
        self.con().execute("INSERT INTO audit(at,by,what) VALUES(?,?,?)", (now_s(), by or "", what))

    # ------------------------------------------------------------ 원자료로 맞추기
    def sync_recovery(self, blob, rehab_open=(), rehab_closed=(), force=False):
        """회수 분석에 넣은 원자료(JSON 글자) → debtor · payment · 옮겨 온 결정. 바뀐 잔액·단계는 state_event 로 남김.
        rehab_open: 진행 중인 회생·파산 채무자키 · rehab_closed: 폐지된 채무자키"""
        if not blob:
            return {"synced": False, "why": "원자료 없음"}
        stamp = str(hash(blob[:2000] + blob[-2000:] + str(len(blob))))
        with self.lock:
            c = self.con()
            if not force and self.meta("rc_stamp") == stamp:
                return {"synced": False, "why": "바뀐 것 없음"}
            t0 = time.time()
            data = json.loads(blob)
            asof = int(data.get("asof") or today_day())
            D, A, L, P, PK = data.get("D") or [], data.get("A") or [], data.get("L") or [], data.get("P") or [], data.get("PK") or []
            s = self.settings()
            first = c.execute("SELECT COUNT(*) FROM debtor").fetchone()[0] == 0
            # 계좌 → 채무자별 잔액·원금·시효
            bal, orig, sihyo = [0] * len(D), [0] * len(D), [None] * len(D)
            for a in A:
                i = a[1]
                bal[i] += int(a[2] or 0)
                orig[i] += int(a[3] or a[2] or 0)
                if a[5] is not None:
                    sihyo[i] = a[5] if sihyo[i] is None else min(sihyo[i], a[5])
            # 법조치 → 단계 · 재산 단서
            stage = [0] * len(D)
            flags = [[0, 0, 0] for _ in D]
            ltype = {}
            for x in L:
                i, typ, ap, conf, cite = x[1], x[3], x[6], x[7], x[8]
                third = (x[12] if len(x) > 12 else "") or ""
                ltype[x[0]] = typ
                if typ.endswith("압류추심") or typ.endswith("경매"):
                    st = 4 if (cite is not None or (x[11] if len(x) > 11 else 0)) else 2
                elif typ in ("지급명령", "소송"):
                    st = 3 if conf is not None else 2
                else:
                    st = 1
                stage[i] = max(stage[i], st)
                if typ == "급여 압류추심" or "급여" in third:
                    flags[i][0] = 1
                if typ in ("예금 압류추심", "증권 압류추심") or "예금" in third:
                    flags[i][1] = 1
                if typ.endswith("경매") or "부동산" in third:
                    flags[i][2] = 1
            paid = [0] * len(D)
            for p in P:
                paid[p[0]] += int(p[2] or 0)
                if stage[p[0]] == 0:
                    stage[p[0]] = 1
            ro, rc = set(rehab_open), set(rehab_closed)
            old = {r[0]: r for r in c.execute("SELECT dkey,bal,stage,staff FROM debtor")}
            closed = {r[0] for r in c.execute("SELECT dkey FROM closure")}
            ev, up = [], []
            for i, d in enumerate(D):
                k = d[0]
                st = stage[i]
                if k in ro and k not in rc:
                    st = 5
                if bal[i] <= 0 and (orig[i] > 0 or paid[i] > 0):
                    st = 6
                if k in closed:
                    st = 6
                o = old.get(k)
                staff = d[2] or (o[3] if o else "")
                if o and not first:
                    if int(o[1] or 0) != bal[i]:
                        ev.append((asof, k, "잔액", str(o[1]), str(bal[i]), "원자료"))
                    if int(o[2] or 0) != st:
                        ev.append((asof, k, "단계", STAGES[int(o[2] or 0)], STAGES[st], "원자료"))
                up.append((k, d[1], staff, d[3], d[4], d[5], orig[i], bal[i], st, sihyo[i], flags[i][0], flags[i][1], flags[i][2], 0, asof))
            c.executemany("""INSERT INTO debtor(dkey,name,staff,port,age,sex,orig,bal,stage,sihyo,job,dep,home,call,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(dkey) DO UPDATE SET name=excluded.name, staff=CASE WHEN excluded.staff<>'' THEN excluded.staff ELSE debtor.staff END,
                port=excluded.port, age=excluded.age, sex=excluded.sex, orig=excluded.orig, bal=excluded.bal, stage=excluded.stage, sihyo=excluded.sihyo,
                job=excluded.job, dep=excluded.dep, home=excluded.home, updated=excluded.updated""", up)
            c.executemany("INSERT INTO state_event(day,dkey,item,v_from,v_to,src) VALUES(?,?,?,?,?,?)", ev)
            # 지난 법조치 → 결정 「옮겨 옴」 (엔진이 첫날부터 배울 수 있게). 법조치키로 한 번만.
            have = {r[0] for r in c.execute("SELECT legal_key FROM decision WHERE legal_key IS NOT NULL")}
            mv = []
            for x in L:
                pk = act_pick(x[3])
                if not pk or x[0] in have:
                    continue
                d = D[x[1]]
                mv.append((x[6], d[0], x[10] or d[2], None, None, pk, None, "", "", json.dumps({"stage": STAGES[stage[x[1]]]}, ensure_ascii=False), "원자료",
                           "옮겨 옴", x[0], s["costs"].get(pk, 0), now_s()))
            c.executemany("""INSERT INTO decision(day,dkey,staff,rec,rec_ev,pick,follow,why,memo,basis,engine_ver,src,legal_key,cost,created)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", mv)
            # 입금은 원자료가 기준 — 원자료 입금만 지우고 다시 넣음 (직접 이은 연결은 날짜·금액·채무자로 되살림)
            keep = {(r[0], r[1], r[2]): (r[3], r[4]) for r in c.execute("SELECT dkey,day,amount,decision_id,link FROM payment WHERE link='직접'")}
            c.execute("DELETE FROM payment")
            prow = []
            for p in P:
                d = D[p[0]]
                lk = L[p[5]][0] if (p[5] is not None and p[5] >= 0 and p[5] < len(L)) else None
                raw = PK[p[3]] if 0 <= p[3] < len(PK) else "기타"
                kd = keep.get((d[0], p[1], int(p[2] or 0)))
                prow.append((p[1], d[0], int(p[2] or 0), pay_type(raw, ltype.get(lk, "")), raw, lk, kd[0] if kd else None, kd[1] if kd else None))
            c.executemany("INSERT INTO payment(day,dkey,amount,kind,raw_kind,legal_key,decision_id,link) VALUES(?,?,?,?,?,?,?,?)", prow)
            self._link_payments(asof)
            # 잔액 0 → 종료 (완제)
            for i, d in enumerate(D):
                if bal[i] <= 0 and paid[i] > 0:
                    c.execute("INSERT OR IGNORE INTO closure(dkey,day,why,got,src) VALUES(?,?,?,?,?)", (d[0], asof, "완제", paid[i], "원자료"))
            self.set_meta("rc_stamp", stamp)
            self.set_meta("asof", asof)
            self.set_meta("synced_at", now_s())
            c.commit()
            return {"synced": True, "debtors": len(D), "payments": len(P), "moved": len(mv), "events": len(ev), "sec": round(time.time() - t0, 2)}

    def _link_payments(self, asof):
        """입금 ↔ 결정 저절로 잇기: ① 같은 법조치키 ② 같은 채무자 · 결정 뒤 기간 안 · 유형이 맞으면"""
        c = self.con()
        s = self.settings()
        c.execute("""UPDATE payment SET decision_id=(SELECT d.id FROM decision d WHERE d.legal_key=payment.legal_key AND d.deleted=0), link='법조치키'
                     WHERE link IS NULL AND legal_key IS NOT NULL AND EXISTS(SELECT 1 FROM decision d WHERE d.legal_key=payment.legal_key AND d.deleted=0)""")
        match = {"급여 압류": ("급여 압류추심",), "예금 압류": ("예금 압류추심",), "배당": ("부동산 경매",), "분납": ("분납 약정",), "본인변제": ("분납 약정",)}
        decs = {}
        for r in c.execute("SELECT id,dkey,day,pick FROM decision WHERE deleted=0 AND src='결정' ORDER BY day DESC"):
            decs.setdefault(r[1], []).append(r)
        upd = []
        for pid, dkey, day, kind in c.execute("SELECT id,dkey,day,kind FROM payment WHERE decision_id IS NULL"):
            for d in decs.get(dkey, []):
                win = s["window_auction"] if d[3] == "부동산 경매" else s["window"]
                if d[2] <= day <= d[2] + win and d[3] in match.get(kind, ()):
                    upd.append((d[0], pid))
                    break
        c.executemany("UPDATE payment SET decision_id=?, link='저절로' WHERE id=?", upd)

    # ------------------------------------------------------------ 화면으로 넘기기
    def load(self):
        """대시보드가 쓰는 모든 줄 (작은 배열 모양). 4만 명 · 몇 년 치도 몇 MB."""
        with self.lock:
            c = self.con()
            s = self.settings()
            q = lambda sql, a=(): [list(r) for r in c.execute(sql, a)]
            out = {
                "asof": self.meta("asof", today_day()), "synced_at": self.meta("synced_at"), "settings": s, "engine_ver": self.meta("engine_ver", 1),
                "D": q("SELECT dkey,name,staff,port,age,sex,orig,bal,stage,sihyo,job,dep,home,call FROM debtor"),
                "EV": q("SELECT day,dkey,item,v_from,v_to,src FROM state_event ORDER BY day DESC, id DESC LIMIT 200000"),
                "DEC": q("SELECT id,day,dkey,staff,rec,rec_ev,pick,follow,why,memo,basis,src,cost FROM decision WHERE deleted=0"),
                "W": q("SELECT id,at,minutes,staff,dkey,kind,auto,fixed,decision_id FROM work WHERE deleted=0"),
                "WD": q("SELECT day,staff,kind,n,minutes FROM work_day"),
                "P": q("SELECT id,day,dkey,amount,kind,decision_id,link FROM payment"),
                "C": q("SELECT id,day,dkey,decision_id,item,amount,real FROM cost WHERE deleted=0"),
                "CL": q("SELECT dkey,day,why,got FROM closure"),
                "TR": q("SELECT id,at,by,kind,label,links FROM trash ORDER BY at DESC"),
            }
            return out

    # ------------------------------------------------------------ 쓰기
    def decide(self, d, by):
        """오늘 할 일에서 남긴 결정 (+ 법 비용 추정). 돌려줌: 새 결정 번호"""
        with self.lock:
            c = self.con()
            s = self.settings()
            pick = d["pick"]
            day = int(d.get("day") or today_day())
            cur = c.execute("""INSERT INTO decision(day,dkey,staff,rec,rec_ev,pick,follow,why,memo,basis,engine_ver,src,cost,created)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (day, d["dkey"], d.get("staff") or by, d.get("rec"), int(d.get("rec_ev") or 0), pick,
                                                         1 if d.get("follow") else 0, d.get("why") or "", d.get("memo") or "",
                                                         json.dumps(d.get("basis") or {}, ensure_ascii=False), str(self.meta("engine_ver", 1)), "결정",
                                                         s["costs"].get(pick, 0), now_s()))
            did = cur.lastrowid
            if s["costs"].get(pick, 0):
                c.execute("INSERT INTO cost(day,dkey,decision_id,item,amount,real) VALUES(?,?,?,?,?,0)", (day, d["dkey"], did, pick + " 법 비용", s["costs"][pick]))
            self.audit(by, f"결정 {did} {d['dkey']} {pick}")
            c.commit()
            return did

    def work_add(self, w, by):
        with self.lock:
            c = self.con()
            at = int(w.get("at") or int(time.time() // 60))
            cur = c.execute("INSERT INTO work(at,minutes,staff,dkey,kind,auto,decision_id) VALUES(?,?,?,?,?,?,?)",
                            (at, max(1, int(w.get("minutes") or 1)), w.get("staff") or by, w.get("dkey"), w.get("kind") or "업무", 1 if w.get("auto", True) else 0,
                             w.get("decision_id")))
            c.commit()
            return cur.lastrowid

    def work_edit(self, wid, minutes, by):
        with self.lock:
            c = self.con()
            r = c.execute("SELECT minutes FROM work WHERE id=?", (wid,)).fetchone()
            if not r:
                raise ValueError("그 업무를 찾을 수 없어요")
            c.execute("UPDATE work SET minutes=?, auto=0, fixed=1 WHERE id=?", (max(1, min(600, int(minutes))), wid))
            self.audit(by, f"업무 {wid} 시간 {r[0]}분 → {minutes}분")
            c.commit()
            return True

    def assign(self, keys, staff, by):
        with self.lock:
            c = self.con()
            old = [list(r) for r in c.execute(f"SELECT dkey,staff FROM debtor WHERE dkey IN ({','.join('?' * len(keys))})", keys)] if keys else []
            c.executemany("UPDATE debtor SET staff=? WHERE dkey=?", [(staff, k) for k in keys])
            self.audit(by, f"담당 바꾸기 {len(keys)}명 → {staff}")
            c.commit()
            return old

    def unassign(self, old, by):
        with self.lock:
            self.con().executemany("UPDATE debtor SET staff=? WHERE dkey=?", [(s, k) for k, s in old])
            self.con().commit()
            return True

    def close_debtors(self, keys, why, by):
        with self.lock:
            c = self.con()
            day = self.meta("asof", today_day())
            back = []
            for k in keys:
                r = c.execute("SELECT stage,bal,orig FROM debtor WHERE dkey=?", (k,)).fetchone()
                if not r or r[0] == 6:
                    continue
                got = c.execute("SELECT COALESCE(SUM(amount),0) FROM payment WHERE dkey=?", (k,)).fetchone()[0]
                back.append([k, r[0]])
                c.execute("UPDATE debtor SET stage=6 WHERE dkey=?", (k,))
                c.execute("INSERT OR REPLACE INTO closure(dkey,day,why,got,src) VALUES(?,?,?,?,'직접')", (k, day, why, got))
                c.execute("INSERT INTO state_event(day,dkey,item,v_from,v_to,src) VALUES(?,?,?,?,?,'직접')", (day, k, "단계", STAGES[r[0]], "종결"))
            self.audit(by, f"종결 처리 {len(back)}명 ({why})")
            c.commit()
            return back

    def unclose(self, back, by):
        with self.lock:
            c = self.con()
            for k, st in back:
                c.execute("UPDATE debtor SET stage=? WHERE dkey=?", (st, k))
                c.execute("DELETE FROM closure WHERE dkey=? AND src='직접'", (k,))
                c.execute("DELETE FROM state_event WHERE id=(SELECT MAX(id) FROM state_event WHERE dkey=? AND v_to='종결' AND src='직접')", (k,))
            self.audit(by, f"종결 되돌림 {len(back)}명")
            c.commit()
            return True

    # ------------------------------------------------------------ 지우기 · 휴지통
    def delete(self, kind, ids, by, label=""):
        """kind: 결정 · 업무. 지운 것은 deleted=1 + 휴지통 한 줄. 결정을 지우면 업무·입금 연결은 끊고(남김) 법 비용은 같이 지움."""
        ids = [int(i) for i in ids]
        if not ids:
            return None
        with self.lock:
            c = self.con()
            ph = ",".join("?" * len(ids))
            payload = {"kind": kind, "ids": ids}
            if kind == "결정":
                payload["work"] = [r[0] for r in c.execute(f"SELECT id FROM work WHERE decision_id IN ({ph})", ids)]
                payload["pay"] = [[r[0], r[1], r[2]] for r in c.execute(f"SELECT id,decision_id,link FROM payment WHERE decision_id IN ({ph})", ids)]
                payload["cost"] = [r[0] for r in c.execute(f"SELECT id FROM cost WHERE decision_id IN ({ph}) AND deleted=0", ids)]
                payload["work_link"] = [[r[0], r[1]] for r in c.execute(f"SELECT id,decision_id FROM work WHERE decision_id IN ({ph})", ids)]
                c.execute(f"UPDATE decision SET deleted=1 WHERE id IN ({ph})", ids)
                c.execute(f"UPDATE work SET decision_id=NULL WHERE decision_id IN ({ph})", ids)
                c.execute(f"UPDATE payment SET decision_id=NULL, link=NULL WHERE decision_id IN ({ph})", ids)
                if payload["cost"]:
                    c.execute(f"UPDATE cost SET deleted=1 WHERE id IN ({','.join('?' * len(payload['cost']))})", payload["cost"])
                links = f"업무 {len(payload['work'])} · 입금 {len(payload['pay'])} 연결 끊음 · 비용 {len(payload['cost'])}"
            elif kind == "업무":
                c.execute(f"UPDATE work SET deleted=1 WHERE id IN ({ph})", ids)
                m = c.execute(f"SELECT COALESCE(SUM(minutes),0) FROM work WHERE id IN ({ph})", ids).fetchone()[0]
                links = f"{m}분 · 인건비에서 뺌"
            else:
                raise ValueError("지울 수 없는 종류: " + kind)
            tid = "T%d%03d" % (int(time.time() * 1000), len(ids) % 1000)
            c.execute("INSERT INTO trash(id,at,by,kind,label,links,payload) VALUES(?,?,?,?,?,?,?)",
                      (tid, now_s(), by or "", kind, label or f"{kind} {len(ids)}건", links, json.dumps(payload)))
            self.audit(by, f"지움 {kind} {len(ids)}건 → 휴지통 {tid}")
            c.commit()
            return {"id": tid, "links": links}

    def restore(self, tid, by):
        with self.lock:
            c = self.con()
            r = c.execute("SELECT payload,kind,label FROM trash WHERE id=?", (tid,)).fetchone()
            if not r:
                raise ValueError("휴지통에 없어요 (이미 되돌렸거나 완전히 지움)")
            p = json.loads(r[0])
            ids = p["ids"]
            ph = ",".join("?" * len(ids))
            if p["kind"] == "결정":
                c.execute(f"UPDATE decision SET deleted=0 WHERE id IN ({ph})", ids)
                c.executemany("UPDATE work SET decision_id=? WHERE id=?", [(d, w) for w, d in p.get("work_link", [])])
                c.executemany("UPDATE payment SET decision_id=?, link=? WHERE id=?", [(d, l, i) for i, d, l in p.get("pay", [])])
                if p.get("cost"):
                    c.execute(f"UPDATE cost SET deleted=0 WHERE id IN ({','.join('?' * len(p['cost']))})", p["cost"])
            elif p["kind"] == "업무":
                c.execute(f"UPDATE work SET deleted=0 WHERE id IN ({ph})", ids)
            c.execute("DELETE FROM trash WHERE id=?", (tid,))
            self.audit(by, f"되돌림 {r[1]} 「{r[2]}」")
            c.commit()
            return True

    def purge(self, tid, by):
        with self.lock:
            c = self.con()
            r = c.execute("SELECT payload,kind,label FROM trash WHERE id=?", (tid,)).fetchone()
            if not r:
                return False
            p = json.loads(r[0])
            ids = p["ids"]
            ph = ",".join("?" * len(ids))
            if p["kind"] == "결정":
                c.execute(f"DELETE FROM decision WHERE id IN ({ph}) AND deleted=1", ids)
                if p.get("cost"):
                    c.execute(f"DELETE FROM cost WHERE id IN ({','.join('?' * len(p['cost']))}) AND deleted=1", p["cost"])
            elif p["kind"] == "업무":
                c.execute(f"DELETE FROM work WHERE id IN ({ph}) AND deleted=1", ids)
            c.execute("DELETE FROM trash WHERE id=?", (tid,))
            self.audit(by, f"완전히 지움 {r[1]} 「{r[2]}」")
            c.commit()
            return True

    def purge_old(self, days=None):
        days = days if days is not None else self.settings()["keep_days"]
        lim = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        n = 0
        for (tid,) in list(self.con().execute("SELECT id FROM trash WHERE at<?", (lim,))):
            n += 1 if self.purge(tid, "자동(보관 기간 지남)") else 0
        return n

    # ------------------------------------------------------------ 저장 공간 · 안정성
    def backup(self, keep=(7, 4, 12)):
        """하루 한 번 통째 복사 (VACUUM INTO). 7일치 + 4주치 + 12달치만 남김."""
        with self.lock:
            bdir = os.path.join(self.root, "backup")
            os.makedirs(bdir, exist_ok=True)
            day = dt.date.today()
            p = os.path.join(bdir, f"업무_{day:%Y%m%d}.db")
            t0 = time.time()
            if os.path.exists(p):
                os.remove(p)
            self.con().execute("VACUUM INTO ?", (p,))
            files = sorted(f for f in os.listdir(bdir) if f.startswith("업무_") and f.endswith(".db"))
            keepset = set(files[-keep[0]:])
            weeks, months = {}, {}
            for f in files:
                d = dt.datetime.strptime(f[3:11], "%Y%m%d").date()
                weeks.setdefault(d.isocalendar()[:2], f)
                months.setdefault((d.year, d.month), f)
            keepset |= set(sorted(weeks.values())[-keep[1]:]) | set(sorted(months.values())[-keep[2]:])
            for f in files:
                if f not in keepset:
                    try:
                        os.remove(os.path.join(bdir, f))
                    except OSError:
                        pass
            self.set_meta("last_backup", {"at": now_s(), "sec": round(time.time() - t0, 2), "file": os.path.basename(p)})
            self.con().commit()
            return self.meta("last_backup")

    def check(self, full=False):
        with self.lock:
            t0 = time.time()
            r = self.con().execute("PRAGMA integrity_check" if full else "PRAGMA quick_check").fetchone()[0]
            res = {"ok": r == "ok", "msg": r, "sec": round(time.time() - t0, 2), "at": now_s(), "full": full}
            self.set_meta("last_check_full" if full else "last_check", res)
            self.con().commit()
            return res

    def storage(self):
        def size(p):
            return os.path.getsize(p) if os.path.exists(p) else 0
        main = size(self.path) + size(self.path + "-wal")
        bdir = os.path.join(self.root, "backup")
        backs = sorted(f for f in os.listdir(bdir)) if os.path.isdir(bdir) else []
        arch = sorted(f for f in os.listdir(self.root) if f.startswith("업무_보관_")) if os.path.isdir(self.root) else []
        try:
            free = shutil.disk_usage(self.root).free
        except Exception:
            free = None
        c = self.con()
        rows = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("debtor", "state_event", "decision", "work", "payment", "cost", "trash")}
        return {"main": main, "archives": [[f, size(os.path.join(self.root, f))] for f in arch], "backups": len(backs),
                "backup_size": sum(size(os.path.join(bdir, f)) for f in backs), "free": free, "rows": rows,
                "last_backup": self.meta("last_backup"), "last_check": self.meta("last_check"), "last_check_full": self.meta("last_check_full"),
                "warn_mb": self.settings()["warn_mb"], "path": self.path}

    def daily(self):
        """프로그램을 열 때 한 번: 빠른 점검 · 하루 한 번 백업 · 휴지통 정리 · 주 1회 전체 점검"""
        out = {}
        try:
            out["check"] = self.check(False)
            lb = self.meta("last_backup") or {}
            if not str(lb.get("at", "")).startswith(dt.date.today().isoformat()):
                out["backup"] = self.backup()
            out["purged"] = self.purge_old()
            lf = self.meta("last_check_full") or {}
            if not lf or (dt.datetime.now() - dt.datetime.strptime(lf["at"], "%Y-%m-%d %H:%M:%S")).days >= 7:
                out["full"] = self.check(True)
        except Exception as e:  # 점검이 실패해도 프로그램은 열려야 함
            out["error"] = str(e)
        return out
