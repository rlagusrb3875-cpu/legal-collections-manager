# -*- coding: utf-8 -*-
"""통합 대시보드 — 화면(tdb/index.html)에서 부르는 tdb_* 메서드. 자료는 채권 폴더 tdb/업무.db (core/tdb.py).

tdb_info · tdb_load            상태 알려 주기 · 모든 줄 넘기기 (원자료가 바뀌었으면 먼저 맞춤)
tdb_sync                       회수 분석 원자료로 다시 맞추기
tdb_decide · tdb_work_add      결정 남기기 · 업무 시간 남기기
tdb_work_edit                  걸린 시간 고치기
tdb_delete · tdb_restore · tdb_purge     지우기(휴지통) · 되돌리기 · 완전히 지우기
tdb_assign · tdb_unassign · tdb_close · tdb_unclose   담당 바꾸기 · 종결 처리 (+ 되돌리기)
tdb_settings · tdb_settings_save                       기준값 (인건비 · 결과 기간 · 조치별 비용)
tdb_storage · tdb_backup · tdb_check                   저장 공간 · 지금 백업 · 점검
tdb_export                     표 → 엑셀 (내보내기 폴더)
"""
import os

from core import excel
from core.tdb import TDB


class TdbMixin:
    @property
    def tdb(self):
        root = self.store.root
        if getattr(self, "_tdb", None) is None or self._tdb.root != os.path.join(root, "tdb"):
            if getattr(self, "_tdb", None) is not None:
                self._tdb.close()
            self._tdb = TDB(root)
            self._tdb_daily = None
        return self._tdb

    def _tdb_me(self):
        return self.store.settings.get("me") or os.environ.get("USERNAME", "") or "나"

    def _tdb_rehab(self):
        """회생·파산 관리 → (진행 중 채무자키, 폐지된 채무자키)"""
        op, cl = set(), set()
        try:
            for r in self.legal.data["rehab"].values():
                d = self.legal.debtors.get(r.get("did") or "") or {}
                k = str(d.get("key") or "").strip()
                if not k:
                    continue
                ev = ""
                try:
                    ev = (self._rstatus(r) or {}).get("event") or ""
                except Exception:
                    pass
                if "폐지" in ev:
                    cl.add(k)
                elif not r.get("closed"):
                    op.add(k)
        except Exception:
            pass
        return op, cl

    def tdb_sync(self, force=False):
        if not self.rc.has():
            return {"synced": False, "why": "회수 분석에 넣은 원자료가 없어요"}
        op, cl = self._tdb_rehab()
        return self.tdb.sync_recovery(self.rc.blob(), op, cl, force=bool(force))

    def tdb_info(self):
        t = self.tdb
        if getattr(self, "_tdb_daily", None) is None:
            self._tdb_daily = t.daily()
        lc = self._legal_counts() if hasattr(self, "_legal_counts") else {}
        dv = self._dv_counts() if hasattr(self, "_dv_counts") else {}
        n = t.con().execute("SELECT COUNT(*) FROM debtor").fetchone()[0]
        return {"demo": bool(getattr(self, "demo", False)), "book": self.book, "has": n > 0, "rc_has": self.rc.has(), "me": self._tdb_me(),
                "staff": sorted({r[0] for r in t.con().execute("SELECT DISTINCT staff FROM debtor WHERE staff<>''")}),
                "daily": self._tdb_daily, "ext": {"dlv": lc.get("dlv", 0), "rehab": lc.get("rehab", 0), "dv": dv}, "export_dir": self.export_dir()}

    def tdb_load(self):
        sync = self.tdb_sync() if self.rc.has() else None
        out = self.tdb.load()
        out["sync"] = sync
        return out

    def tdb_decide(self, d):
        return self.tdb.decide(d, self._tdb_me())

    def tdb_work_add(self, w):
        return self.tdb.work_add(w, self._tdb_me())

    def tdb_work_edit(self, wid, minutes):
        return self.tdb.work_edit(int(wid), int(minutes), self._tdb_me())

    def tdb_delete(self, kind, ids, label=""):
        return self.tdb.delete(kind, ids, self._tdb_me(), label)

    def tdb_restore(self, tid):
        return self.tdb.restore(tid, self._tdb_me())

    def tdb_purge(self, tid):
        return self.tdb.purge(tid, self._tdb_me())

    def tdb_assign(self, keys, staff):
        return self.tdb.assign(list(keys or []), staff, self._tdb_me())

    def tdb_unassign(self, old):
        return self.tdb.unassign(old, self._tdb_me())

    def tdb_close(self, keys, why):
        return self.tdb.close_debtors(list(keys or []), why or "그 밖", self._tdb_me())

    def tdb_unclose(self, back):
        return self.tdb.unclose(back, self._tdb_me())

    def tdb_settings(self):
        return self.tdb.settings()

    def tdb_settings_save(self, upd):
        return self.tdb.save_settings(upd or {})

    def tdb_storage(self):
        return self.tdb.storage()

    def tdb_backup(self):
        return self.tdb.backup()

    def tdb_check(self, full=False):
        return self.tdb.check(bool(full))

    def tdb_export(self, name, head, rows):
        """표 → 엑셀 (회수 분석 표 내보내기와 같은 방식, 내보내기 폴더)"""
        return self.rc_save_table(name or "통합DB", head, rows)
