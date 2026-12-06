# -*- coding: utf-8 -*-
"""통합 DB(업무.db) 부하 시험 — 회사 규모로 여러 해 쌓였을 때 크기·속도·백업을 잰다.

  python3 tools/tdb_bench.py <폴더> [해수=5] [채무자=40000] [담당=10]

가짜 자료만 만든다. 표 설계(DDL)는 통합DB_구성안의 네 DB와 같다.
"""
import os
import random
import sqlite3
import sys
import time
import datetime as dt

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
CREATE TABLE debtor(
  id INTEGER PRIMARY KEY, book TEXT NOT NULL, dkey TEXT NOT NULL UNIQUE, name TEXT, age TEXT, sex TEXT,
  staff TEXT, orig INTEGER, bal INTEGER, stage INTEGER, sihyo TEXT, job INTEGER, dep INTEGER, home INTEGER,
  best_act TEXT, best_ev INTEGER, updated TEXT);
CREATE INDEX ix_debtor_staff_ev ON debtor(staff, best_ev DESC);
CREATE INDEX ix_debtor_stage ON debtor(stage);
CREATE INDEX ix_debtor_bal ON debtor(bal DESC, id);
CREATE TABLE state_event(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, debtor_id INTEGER NOT NULL REFERENCES debtor(id),
  item TEXT, v_from TEXT, v_to TEXT, src TEXT);
CREATE INDEX ix_ev_debtor ON state_event(debtor_id, at);
CREATE INDEX ix_ev_at ON state_event(at);
CREATE TABLE month_snap(
  ym TEXT NOT NULL, debtor_id INTEGER NOT NULL, bal INTEGER, stage INTEGER,
  PRIMARY KEY(ym, debtor_id)) WITHOUT ROWID;
CREATE TABLE decision(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, debtor_id INTEGER NOT NULL REFERENCES debtor(id), staff TEXT,
  basis TEXT, rec TEXT, rec_ev INTEGER, engine_ver TEXT, pick TEXT, why TEXT, status TEXT, result_on TEXT);
CREATE INDEX ix_dec_debtor ON decision(debtor_id, at);
CREATE INDEX ix_dec_result ON decision(result_on, pick);
CREATE TABLE work(
  id INTEGER PRIMARY KEY, started TEXT NOT NULL, minutes INTEGER, staff TEXT, debtor_id INTEGER, kind TEXT,
  auto INTEGER, decision_id INTEGER);
CREATE INDEX ix_work_debtor ON work(debtor_id, started);
CREATE INDEX ix_work_started ON work(started, kind);
CREATE INDEX ix_work_dec ON work(decision_id);
CREATE TABLE payment(
  id INTEGER PRIMARY KEY, paid_on TEXT NOT NULL, debtor_id INTEGER NOT NULL, amount INTEGER, kind TEXT,
  decision_id INTEGER, linked_by TEXT);
CREATE INDEX ix_pay_debtor ON payment(debtor_id, paid_on);
CREATE INDEX ix_pay_on ON payment(paid_on, kind);
CREATE INDEX ix_pay_dec ON payment(decision_id);
CREATE TABLE cost(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, debtor_id INTEGER, decision_id INTEGER, item TEXT, amount INTEGER, real INTEGER);
CREATE INDEX ix_cost_dec ON cost(decision_id);
CREATE INDEX ix_cost_at ON cost(at);
CREATE TABLE closure(debtor_id INTEGER PRIMARY KEY, at TEXT, why TEXT, got INTEGER, spent INTEGER);
"""

ACTS = ["급여 압류추심", "예금 압류추심", "부동산 경매", "지급명령", "재산조회", "분납 약정", "보류"]
KINDS = ["서류 작성", "사건 조회", "판단 검토", "송달 보정", "전화", "입금 확인"]
PKIND = ["본인변제", "급여 압류", "예금 압류", "배당", "분납"]


def build(path, years=5, n=40000, staff_n=10, seed=7):
    rnd = random.Random(seed)
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.executescript(DDL)
    staff = [f"담당{i+1:02d}" for i in range(staff_n)]
    end = dt.date(2026, 11, 25)
    start = end - dt.timedelta(days=365 * years)
    days = (end - start).days
    d = lambda k: (start + dt.timedelta(days=k)).isoformat()
    t0 = time.perf_counter()
    rows = []
    for i in range(n):
        orig = int(rnd.uniform(2e6, 1.2e8)) // 10000 * 10000
        rows.append((i + 1, "A" if i % 3 else "B", f"D{100000+i}", "가*나", rnd.choice(["30대", "40대", "50대", "60대 이상"]),
                     rnd.choice("남여"), staff[i % staff_n], orig, orig, rnd.randint(0, 6), d(days + rnd.randint(100, 3000)),
                     rnd.random() < .42, rnd.random() < .6, rnd.random() < .12, rnd.choice(ACTS), rnd.randint(-100000, 15000000), d(days)))
    con.executemany("INSERT INTO debtor VALUES(" + ",".join("?" * 17) + ")", rows)
    months = years * 12
    counts = dict(ev=0, snap=0, dec=0, work=0, pay=0, cost=0)
    did = wid = 0
    for m in range(months):
        base = m * days // months
        span = max(1, days // months)
        ym = (start + dt.timedelta(days=base)).strftime("%Y-%m")
        # 달마다 사진: 관리 중(약 90%)만
        snap = [(ym, i, rnd.randint(0, 10**8), rnd.randint(0, 6)) for i in range(1, n + 1) if rnd.random() < .9]
        con.executemany("INSERT INTO month_snap VALUES(?,?,?,?)", snap)
        counts["snap"] += len(snap)
        # 결정: 담당 1명이 하루 약 14건
        decs, works, pays, costs, evs = [], [], [], [], []
        for _ in range(staff_n * 14 * 21 // 1):
            did += 1
            k = base + rnd.randrange(span)
            deb = rnd.randint(1, n)
            pick = rnd.choice(ACTS)
            decs.append((did, d(k), deb, staff[deb % staff_n], '{"bal":12340000,"stage":"소송","job":1}', rnd.choice(ACTS),
                         rnd.randint(-50000, 9000000), "v1", pick, "추천대로", "끝" if m < months - 6 else "실행", d(k + 180)))
            if pick != "보류":
                costs.append((None, d(k + 1), deb, did, pick + " 법 비용", rnd.choice([31000, 35000, 58000, 62000, 1450000]), 1))
        # 업무: 담당 1명이 하루 약 120건
        for _ in range(staff_n * 120 * 21):
            wid += 1
            k = base + rnd.randrange(span)
            works.append((wid, d(k) + f" {rnd.randint(9,18):02d}:{rnd.randint(0,59):02d}", rnd.randint(1, 45), rnd.choice(staff),
                          rnd.randint(1, n), rnd.choice(KINDS), rnd.random() < .9, rnd.randint(max(1, did - 3000), did) if rnd.random() < .7 else None))
        # 입금: 채무자 15%가 매달
        for i in range(1, n + 1):
            if rnd.random() < .15:
                k = base + rnd.randrange(span)
                amt = rnd.randint(1, 300) * 10000
                pays.append((None, d(k), i, amt, rnd.choice(PKIND), rnd.randint(max(1, did - 3000), did) if rnd.random() < .6 else None, "저절로"))
                evs.append((None, d(k), i, "잔액", "12,340,000", "12,000,000", "원자료"))
        for _ in range(n // 12):
            k = base + rnd.randrange(span)
            evs.append((None, d(k), rnd.randint(1, n), "단계", "소송", "확정", "사건 조회"))
        con.executemany("INSERT INTO decision VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", decs)
        con.executemany("INSERT INTO work VALUES(?,?,?,?,?,?,?,?)", works)
        con.executemany("INSERT INTO payment VALUES(?,?,?,?,?,?,?)", pays)
        con.executemany("INSERT INTO cost VALUES(?,?,?,?,?,?,?)", costs)
        con.executemany("INSERT INTO state_event VALUES(?,?,?,?,?,?,?)", evs)
        con.commit()
        counts["dec"] += len(decs); counts["work"] += len(works); counts["pay"] += len(pays); counts["cost"] += len(costs); counts["ev"] += len(evs)
    con.execute("ANALYZE")
    con.commit()
    build_s = time.perf_counter() - t0
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()
    return counts, build_s


QUERIES = {
    "한눈에: 12개월 달별 회수": "SELECT substr(paid_on,1,7) m, kind, SUM(amount) FROM payment WHERE paid_on>=date('2026-11-25','-12 months') GROUP BY m, kind",
    "한눈에: 단계별 사람·잔액": "SELECT stage, COUNT(*), SUM(bal) FROM debtor GROUP BY stage",
    "한눈에: 1년째 멈춘 사람(단계별)": "SELECT d.stage, COUNT(*) FROM debtor d JOIN month_snap s ON s.debtor_id=d.id AND s.ym=strftime('%Y-%m','2026-11-25','-12 months') WHERE s.stage=d.stage GROUP BY d.stage",
    "한눈에: 30일 업무 시간(종류별)": "SELECT kind, COUNT(*), SUM(minutes) FROM work WHERE started>=date('2026-11-25','-30 days') GROUP BY kind",
    "오늘 할 일: 내 목록 30명": "SELECT id,dkey,best_act,best_ev FROM debtor WHERE staff='담당03' AND stage<5 ORDER BY best_ev DESC LIMIT 30",
    "채무자 한 장: 네 DB 기록 50개": """SELECT * FROM (
        SELECT at t,'상태' k,item FROM state_event WHERE debtor_id=12345
        UNION ALL SELECT started,'업무',kind FROM work WHERE debtor_id=12345
        UNION ALL SELECT at,'결정',pick FROM decision WHERE debtor_id=12345
        UNION ALL SELECT paid_on,'입금',kind FROM payment WHERE debtor_id=12345) ORDER BY t DESC LIMIT 50""",
    "분석 표: 잔액 순 200줄 (뒤쪽 쪽)": "SELECT id,dkey,bal FROM debtor WHERE (bal,id) < (5000000, 999999) ORDER BY bal DESC, id DESC LIMIT 200",
    "엔진: 조치별 결과 배우기(전 기간)": """SELECT d.pick, COUNT(*), SUM(IFNULL(p.got,0)>0), AVG(IFNULL(p.got,0)-IFNULL(c.cost,0)-IFNULL(w.m,0)*600)
        FROM decision d
        LEFT JOIN (SELECT decision_id, SUM(amount) got FROM payment WHERE decision_id IS NOT NULL GROUP BY decision_id) p ON p.decision_id=d.id
        LEFT JOIN (SELECT decision_id, SUM(amount) cost FROM cost GROUP BY decision_id) c ON c.decision_id=d.id
        LEFT JOIN (SELECT decision_id, SUM(minutes) m FROM work WHERE decision_id IS NOT NULL GROUP BY decision_id) w ON w.decision_id=d.id
        WHERE d.result_on<='2026-11-25' GROUP BY d.pick""",
}


def bench(path):
    con = sqlite3.connect(path)
    res = {}
    for name, sql in QUERIES.items():
        ts = []
        for _ in range(3):
            t = time.perf_counter(); con.execute(sql).fetchall(); ts.append(time.perf_counter() - t)
        res[name] = min(ts)
    t = time.perf_counter(); ok = con.execute("PRAGMA quick_check").fetchone()[0]; res["quick_check (켤 때)"] = time.perf_counter() - t
    t = time.perf_counter(); con.execute("PRAGMA integrity_check").fetchone(); res["integrity_check (주 1회)"] = time.perf_counter() - t
    bk = path + ".backup"
    if os.path.exists(bk):
        os.remove(bk)
    t = time.perf_counter(); con.execute("VACUUM INTO ?", (bk,)); res["백업 (VACUUM INTO)"] = time.perf_counter() - t
    rows = {tb: con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0] for tb in
            ["debtor", "state_event", "month_snap", "decision", "work", "payment", "cost"]}
    sizes = {}
    try:
        for name, sz in con.execute("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name ORDER BY 2 DESC"):
            sizes[name] = sz
    except sqlite3.OperationalError:
        pass
    con.close()
    return res, rows, os.path.getsize(path), os.path.getsize(bk), sizes, ok


# ---------------------------------------------------------------- 줄인 설계 (권장)
#  · 글자 대신 코드(업무 종류·조치·출처) · 날짜는 정수(2000-01-01부터 날수, 업무는 분)
#  · 달마다 사진은 바뀐 사람만 · 결정에 비용·인건비·회수 합을 같이 둠 (엔진이 업무 표를 안 읽음)
#  · 최근 24개월만 본 파일(업무.db), 그 전은 해마다 보관 파일(업무_보관_YYYY.db)
DDL_OPT = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
CREATE TABLE code(id INTEGER PRIMARY KEY, grp TEXT, name TEXT, UNIQUE(grp,name));
CREATE TABLE debtor(
  id INTEGER PRIMARY KEY, book INTEGER, dkey TEXT NOT NULL UNIQUE, name TEXT, age INTEGER, sex INTEGER,
  staff INTEGER, orig INTEGER, bal INTEGER, stage INTEGER, sihyo INTEGER, flags INTEGER, best_act INTEGER, best_ev INTEGER, updated INTEGER);
CREATE INDEX ix_debtor_staff_ev ON debtor(staff, best_ev DESC);
CREATE INDEX ix_debtor_bal ON debtor(bal DESC, id);
CREATE TABLE state_event(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, debtor_id INTEGER NOT NULL, item INTEGER, v_from INTEGER, v_to INTEGER, src INTEGER);
CREATE INDEX ix_ev_debtor ON state_event(debtor_id, at);
CREATE TABLE month_snap(ym INTEGER NOT NULL, debtor_id INTEGER NOT NULL, bal INTEGER, stage INTEGER, PRIMARY KEY(debtor_id, ym)) WITHOUT ROWID;
CREATE TABLE decision(
  id INTEGER PRIMARY KEY, at INTEGER NOT NULL, debtor_id INTEGER NOT NULL, staff INTEGER, basis TEXT, rec INTEGER, rec_ev INTEGER,
  engine_ver INTEGER, pick INTEGER, why INTEGER, status INTEGER, result_on INTEGER, got INTEGER DEFAULT 0, cost INTEGER DEFAULT 0, labor_min INTEGER DEFAULT 0);
CREATE INDEX ix_dec_debtor ON decision(debtor_id, at);
CREATE INDEX ix_dec_result ON decision(result_on, pick);
CREATE TABLE work(id INTEGER PRIMARY KEY, started INTEGER NOT NULL, minutes INTEGER, staff INTEGER, debtor_id INTEGER, kind INTEGER, auto INTEGER, decision_id INTEGER);
CREATE INDEX ix_work_debtor ON work(debtor_id, started);
CREATE INDEX ix_work_started ON work(started);
CREATE TABLE work_day(day INTEGER, staff INTEGER, kind INTEGER, n INTEGER, minutes INTEGER, PRIMARY KEY(day, staff, kind)) WITHOUT ROWID;
CREATE TABLE payment(id INTEGER PRIMARY KEY, paid_on INTEGER NOT NULL, debtor_id INTEGER NOT NULL, amount INTEGER, kind INTEGER, decision_id INTEGER, linked_by INTEGER);
CREATE INDEX ix_pay_debtor ON payment(debtor_id, paid_on);
CREATE INDEX ix_pay_on ON payment(paid_on);
CREATE TABLE cost(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, debtor_id INTEGER, decision_id INTEGER, item INTEGER, amount INTEGER, real INTEGER);
CREATE INDEX ix_cost_at ON cost(at);
CREATE TABLE closure(debtor_id INTEGER PRIMARY KEY, at INTEGER, why INTEGER, got INTEGER, spent INTEGER);
"""
EPOCH = dt.date(2000, 1, 1)


def build_opt(path, years=5, n=40000, staff_n=10, seed=7):
    rnd = random.Random(seed)
    for f in (path, path + "-wal", path + "-shm"):
        if os.path.exists(f):
            os.remove(f)
    con = sqlite3.connect(path)
    con.executescript(DDL_OPT)
    end = dt.date(2026, 11, 25)
    start = end - dt.timedelta(days=365 * years)
    s0 = (start - EPOCH).days
    days = (end - start).days
    t0 = time.perf_counter()
    con.executemany("INSERT INTO debtor VALUES(" + ",".join("?" * 15) + ")",
                    [(i + 1, i % 3, f"D{100000+i}", "가*나", rnd.randint(3, 6), rnd.randint(0, 1), i % staff_n,
                      o, o, rnd.randint(0, 6), s0 + days + rnd.randint(100, 3000), rnd.randint(0, 7), rnd.randint(0, 6), rnd.randint(-100000, 15000000), s0 + days)
                     for i, o in ((i, int(rnd.uniform(2e6, 1.2e8)) // 10000 * 10000) for i in range(n))])
    months = years * 12
    did = 0
    for m in range(months):
        base = s0 + m * days // months
        span = max(1, days // months)
        ym = (start.year * 12 + start.month - 1) + m
        # 바뀐 사람만 (약 25%)
        con.executemany("INSERT INTO month_snap VALUES(?,?,?,?)",
                        [(ym, i, rnd.randint(0, 10**8), rnd.randint(0, 6)) for i in range(1, n + 1) if (m == 0 or rnd.random() < .25)])
        decs, works, pays, costs, evs = [], [], [], [], []
        for _ in range(staff_n * 14 * 21):
            did += 1
            k = base + rnd.randrange(span)
            deb = rnd.randint(1, n)
            pick = rnd.randrange(7)
            c = rnd.choice([0, 31000, 35000, 58000, 62000, 1450000])
            decs.append((did, k, deb, deb % staff_n, '{"bal":12340000,"stage":2,"f":5}', rnd.randrange(7), rnd.randint(-50000, 9000000),
                         1, pick, rnd.randrange(6), 3 if m < months - 6 else 2, k + 180, rnd.randint(0, 3000000) if rnd.random() < .4 else 0, c, rnd.randint(5, 90)))
            if c:
                costs.append((None, k + 1, deb, did, pick, c, 1))
        for _ in range(staff_n * 120 * 21):
            k = base + rnd.randrange(span)
            works.append((None, k * 1440 + rnd.randint(540, 1080), rnd.randint(1, 45), rnd.randrange(staff_n), rnd.randint(1, n), rnd.randrange(6), 1,
                          rnd.randint(max(1, did - 3000), did) if rnd.random() < .7 else None))
        for i in range(1, n + 1):
            if rnd.random() < .15:
                k = base + rnd.randrange(span)
                pays.append((None, k, i, rnd.randint(1, 300) * 10000, rnd.randrange(5), rnd.randint(max(1, did - 3000), did) if rnd.random() < .6 else None, 0))
                evs.append((None, k, i, 1, 12340000, 12000000, 0))
        for _ in range(n // 12):
            evs.append((None, base + rnd.randrange(span), rnd.randint(1, n), 0, 2, 3, 1))
        con.executemany("INSERT INTO decision VALUES(" + ",".join("?" * 15) + ")", decs)
        con.executemany("INSERT INTO work VALUES(?,?,?,?,?,?,?,?)", works)
        con.executemany("INSERT INTO payment VALUES(?,?,?,?,?,?,?)", pays)
        con.executemany("INSERT INTO cost VALUES(?,?,?,?,?,?,?)", costs)
        con.executemany("INSERT INTO state_event VALUES(?,?,?,?,?,?,?)", evs)
        con.commit()
    con.execute("ANALYZE"); con.commit()
    build_s = time.perf_counter() - t0
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    full = os.path.getsize(path)
    # 보관 나누기: 24개월보다 오래된 줄 → 해마다 보관 파일, 업무는 날마다 합계만 본 파일에 남김
    t = time.perf_counter()
    cut = (end - EPOCH).days - 730
    arch = []
    for y in range(start.year, end.year + 1):
        a0, a1 = (dt.date(y, 1, 1) - EPOCH).days, (dt.date(y + 1, 1, 1) - EPOCH).days
        if a0 >= cut:
            break
        a1 = min(a1, cut)
        ap = path.replace(".db", f"_보관_{y}.db")
        for f in (ap, ap + "-wal", ap + "-shm"):
            if os.path.exists(f):
                os.remove(f)
        con.execute("ATTACH ? AS ar", (ap,))
        for tb, col, mul in [("state_event", "at", 1), ("decision", "at", 1), ("payment", "paid_on", 1), ("cost", "at", 1), ("work", "started", 1440)]:
            con.execute(f"CREATE TABLE IF NOT EXISTS ar.{tb} AS SELECT * FROM main.{tb} WHERE 0")
            con.execute(f"INSERT INTO ar.{tb} SELECT * FROM main.{tb} WHERE {col}>=? AND {col}<?", (a0 * mul, a1 * mul))
        con.execute("INSERT OR REPLACE INTO main.work_day SELECT started/1440, staff, kind, COUNT(*), SUM(minutes) FROM main.work WHERE started>=? AND started<? GROUP BY 1,2,3", (a0 * 1440, a1 * 1440))
        for tb, col, mul in [("state_event", "at", 1), ("payment", "paid_on", 1), ("cost", "at", 1), ("work", "started", 1440)]:
            con.execute(f"DELETE FROM main.{tb} WHERE {col}>=? AND {col}<?", (a0 * mul, a1 * mul))
        con.commit()
        con.execute("DETACH ar")
        arch.append(ap)
    # 결정은 엔진이 배워야 하니 본 파일에 남김 (회수·비용·인건비 합을 같이 들고 있음)
    snapcut = (end.year * 12 + end.month - 1) - 24
    con.execute("DELETE FROM month_snap WHERE ym<? AND ym%3<>0", (snapcut,))  # 2년 지난 사진은 분기만
    con.commit()
    con.execute("VACUUM")
    con.close()
    arch_s = time.perf_counter() - t
    return full, build_s, arch_s, arch


QUERIES_OPT = {
    "한눈에: 12개월 달별 회수": "SELECT paid_on/31, kind, SUM(amount) FROM payment WHERE paid_on>=(SELECT MAX(paid_on)-365 FROM payment) GROUP BY 1,2",
    "한눈에: 단계별 사람·잔액": "SELECT stage, COUNT(*), SUM(bal) FROM debtor GROUP BY stage",
    "한눈에: 30일 업무 시간(종류별)": "SELECT kind, COUNT(*), SUM(minutes) FROM work WHERE started>=(SELECT MAX(started)-30*1440 FROM work) GROUP BY kind",
    "오늘 할 일: 내 목록 30명": "SELECT id,dkey,best_act,best_ev FROM debtor WHERE staff=3 AND stage<5 ORDER BY best_ev DESC LIMIT 30",
    "채무자 한 장: 네 DB 기록 50개": """SELECT * FROM (SELECT at*1440 t,0 FROM state_event WHERE debtor_id=12345 UNION ALL SELECT started,1 FROM work WHERE debtor_id=12345
        UNION ALL SELECT at*1440,2 FROM decision WHERE debtor_id=12345 UNION ALL SELECT paid_on*1440,3 FROM payment WHERE debtor_id=12345) ORDER BY t DESC LIMIT 50""",
    "엔진: 조치별 결과 배우기(전 기간)": "SELECT pick, COUNT(*), SUM(got>0), AVG(got-cost-labor_min*600) FROM decision WHERE result_on<=(SELECT MAX(at) FROM decision) GROUP BY pick",
    "생산성: 5년 업무 시간(날 합계+최근)": "SELECT kind, SUM(m) FROM (SELECT kind, SUM(minutes) m FROM work_day GROUP BY kind UNION ALL SELECT kind, SUM(minutes) FROM work GROUP BY kind) GROUP BY kind",
}


def bench_opt(path):
    con = sqlite3.connect(path)
    res = {}
    for name, sql in QUERIES_OPT.items():
        ts = []
        for _ in range(3):
            t = time.perf_counter(); con.execute(sql).fetchall(); ts.append(time.perf_counter() - t)
        res[name] = min(ts)
    t = time.perf_counter(); con.execute("PRAGMA quick_check").fetchone(); res["quick_check (켤 때)"] = time.perf_counter() - t
    t = time.perf_counter(); con.execute("PRAGMA integrity_check").fetchone(); res["integrity_check (주 1회)"] = time.perf_counter() - t
    bk = path + ".backup"
    if os.path.exists(bk):
        os.remove(bk)
    t = time.perf_counter(); con.execute("VACUUM INTO ?", (bk,)); res["백업 (VACUUM INTO)"] = time.perf_counter() - t
    rows = {tb: con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0] for tb in ["debtor", "state_event", "month_snap", "decision", "work", "work_day", "payment", "cost"]}
    con.close()
    return res, rows, os.path.getsize(path)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    years = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 40000
    staff_n = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    os.makedirs(out, exist_ok=True)
    if "--opt" in sys.argv:
        p = os.path.join(out, f"업무opt_{years}년_{n}명.db")
        full, build_s, arch_s, arch = build_opt(p, years, n, staff_n)
        res, rows, size = bench_opt(p)
        print(f"# 줄인 설계 · {years}년 · 채무자 {n:,}명 · 담당 {staff_n}명 · sqlite {sqlite3.sqlite_version}")
        print(f"만들기 {build_s:.1f}초 · 나누기 전 {full/1e6:.0f}MB → 본 파일 {size/1e6:.0f}MB (나누기 {arch_s:.1f}초)")
        for a in arch:
            print(f"  보관 {os.path.basename(a)} {os.path.getsize(a)/1e6:.0f}MB")
        for k, v in rows.items():
            print(f"  줄수 {k:12s} {v:>12,}")
        for k, v in res.items():
            print(f"  {k:28s} {v*1000:9.1f} ms")
        sys.exit(0)
    p = os.path.join(out, f"업무_{years}년_{n}명.db")
    counts, build_s = build(p, years, n, staff_n)
    res, rows, size, bsize, sizes, ok = bench(p)
    print(f"# {years}년 · 채무자 {n:,}명 · 담당 {staff_n}명 · sqlite {sqlite3.sqlite_version}")
    print(f"만들기 {build_s:.1f}초 · 파일 {size/1e6:.0f}MB · 백업 파일 {bsize/1e6:.0f}MB · quick_check {ok}")
    for k, v in rows.items():
        print(f"  줄수 {k:12s} {v:>12,}")
    for k, v in list(sizes.items())[:12]:
        print(f"  크기 {k:22s} {v/1e6:8.1f}MB")
    for k, v in res.items():
        print(f"  {k:28s} {v*1000:9.1f} ms")
