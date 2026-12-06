# -*- coding: utf-8 -*-
"""통합 DB(core/tdb.py) 점검 — 원자료 맞추기 · 결정 · 지우기/되돌리기 · 백업·점검"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from core import tdb as T  # noqa: E402


def blob(bal2=500000, extra_pay=False):
    """작은 원자료: 채무자 3명 · 계좌 3 · 법조치 3 · 입금 3"""
    asof = 20000
    D = [["K1", "가*나", "김", "A", "40대", "남"], ["K2", "다*라", "이", "A", "50대", "여"], ["K3", "마*바", "김", "B", "30대", "남"]]
    A = [["A1", 0, 1000000, 1200000, 0, 21000], ["A2", 1, bal2, 800000, 0, 20100], ["A3", 2, 0, 300000, 0, None]]
    L = [["L1", 0, 0, "지급명령", "서울", "2020차전1", 19000, 19040, None, None, "김", 0, ""],
         ["L2", 1, 1, "급여 압류추심", "서울", "2020타채1", 19500, None, 19507, None, "이", 0, "급여"],
         ["L3", 2, 2, "예금 압류추심", "서울", "2020타채2", 19600, None, 19605, None, "김", 0, "예금"]]
    P = [[1, 19550, 100000, 0, -1, 1, 1], [2, 19620, 300000, 0, -1, 2, 2], [0, 19990, 50000, 3, -1, -1, 0]]
    if extra_pay:
        P.append([1, 19999, 20000, 4, -1, -1, 1])
    return json.dumps({"asof": asof, "D": D, "A": A, "L": L, "P": P, "PK": ["추심금", "배당금", "공탁금", "본인변제", "약정분납"]})


class TestTDB(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = T.TDB(self.dir)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_sync_stage_payments_moved(self):
        r = self.db.sync_recovery(blob(), rehab_open=["K1"])
        self.assertTrue(r["synced"])
        out = self.db.load()
        st = {d[0]: d[8] for d in out["D"]}
        self.assertEqual(st["K1"], 5)          # 회생 진행 중
        self.assertEqual(st["K2"], 4)          # 급여 압류추심 인용 → 집행
        self.assertEqual(st["K3"], 6)          # 잔액 0 + 입금 → 종결
        self.assertEqual(len(out["P"]), 3)
        kinds = sorted(p[4] for p in out["P"])
        self.assertEqual(kinds, ["급여 압류", "본인변제", "예금 압류"])
        self.assertEqual(len(out["DEC"]), 3)   # 지난 법조치 → 옮겨 온 결정
        linked = [p for p in out["P"] if p[5]]
        self.assertEqual(len(linked), 2)       # 법조치키로 이어짐
        self.assertEqual(len(out["CL"]), 1)
        self.assertFalse(self.db.sync_recovery(blob())["synced"])  # 같은 자료 → 건너뜀

    def test_change_makes_events(self):
        self.db.sync_recovery(blob())
        self.db.sync_recovery(blob(bal2=400000, extra_pay=True))
        ev = self.db.load()["EV"]
        self.assertTrue(any(e[1] == "K2" and e[2] == "잔액" and e[3] == "500000" and e[4] == "400000" for e in ev))

    def test_decide_work_delete_restore(self):
        self.db.sync_recovery(blob())
        did = self.db.decide({"dkey": "K2", "pick": "급여 압류추심", "rec": "급여 압류추심", "rec_ev": 100, "follow": True, "staff": "이"}, "이")
        wid = self.db.work_add({"dkey": "K2", "kind": "서류 작성", "minutes": 20, "decision_id": did}, "이")
        self.db.work_edit(wid, 25, "이")
        out = self.db.load()
        self.assertEqual([w[2] for w in out["W"] if w[0] == wid], [25])
        self.assertEqual(len([c for c in out["C"] if c[3] == did]), 1)  # 법 비용 추정
        t = self.db.delete("결정", [did], "이", "K2 급여")
        out = self.db.load()
        self.assertFalse(any(d[0] == did for d in out["DEC"]))
        self.assertEqual([w[8] for w in out["W"] if w[0] == wid], [None])  # 업무는 남고 연결만 끊김
        self.assertEqual(len(out["TR"]), 1)
        self.db.restore(t["id"], "이")
        out = self.db.load()
        self.assertTrue(any(d[0] == did for d in out["DEC"]))
        self.assertEqual([w[8] for w in out["W"] if w[0] == wid], [did])
        self.assertEqual(len(out["TR"]), 0)
        t = self.db.delete("업무", [wid], "이")
        self.assertTrue(self.db.purge(t["id"], "이"))
        self.assertEqual(self.db.con().execute("SELECT COUNT(*) FROM work").fetchone()[0], 0)

    def test_assign_close_and_back(self):
        self.db.sync_recovery(blob())
        old = self.db.assign(["K1", "K2"], "박", "팀장")
        self.assertEqual({d[2] for d in self.db.load()["D"] if d[0] in ("K1", "K2")}, {"박"})
        self.db.unassign(old, "팀장")
        back = self.db.close_debtors(["K2"], "화해 완료", "팀장")
        self.assertEqual({d[0]: d[8] for d in self.db.load()["D"]}["K2"], 6)
        self.db.unclose(back, "팀장")
        self.assertEqual({d[0]: d[8] for d in self.db.load()["D"]}["K2"], 4)

    def test_backup_check_storage(self):
        self.db.sync_recovery(blob())
        b = self.db.backup()
        self.assertTrue(os.path.exists(os.path.join(self.db.root, "backup", b["file"])))
        self.assertTrue(self.db.check(True)["ok"])
        s = self.db.storage()
        self.assertGreater(s["main"], 0)
        self.assertEqual(s["rows"]["debtor"], 3)
        d = self.db.daily()
        self.assertNotIn("error", d)

    def test_settings_bumps_engine(self):
        v = self.db.meta("engine_ver", 1)
        s = self.db.save_settings({"wage": 700, "costs": {"지급명령": 40000}})
        self.assertEqual(s["wage"], 700)
        self.assertEqual(s["costs"]["지급명령"], 40000)
        self.assertEqual(self.db.meta("engine_ver"), v + 1)


if __name__ == "__main__":
    unittest.main()
