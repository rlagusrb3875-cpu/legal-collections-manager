"""채권별 검수 양식 · 옛 세무서 이름 점검 (브라우저 없이 제3채무자 표를 바로 넣어 봄)
   python dev/test_book_forms.py"""
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["SEIZURE_DATA_DIR"] = tempfile.mkdtemp(prefix="sz_form_")
sys.path.insert(0, str(ROOT / "app" / "core"))
import engine as E  # noqa: E402

fails = []
ADDR = "대구 수성구 동대구로 366 (범어동, 대구광역공소청)"
CHO = {"주소": "대구광역시 수성구 동대구로 364 (범어동)"}
SCREEN = {"초본주소": "대구광역시 수성구 동대구로 364 (범어동)", "관할법원": "대구지방법원", "법조치세부": "예금+세무서"}


def run(thirds, forms=None, book=1, names=("A채권", "B채권"), sets=None):
    E.extract_third_table = lambda frame, cfg: thirds
    cfg = E.load_config()
    if sets is not None:
        cfg["form_sets"] = sets
    cfg.update(case_urls=[{"name": n, "tpl": ""} for n in names], case_url_i=book,
               book_forms=forms or {}, checks={"registry": False})
    rows = E.third_party_checks(None, None, dict(SCREEN), cfg, CHO)
    return {r["항목"]: r for r in rows}


def third(name, sogwan="", kind="세무서", addr=ADDR):
    return {"name": name, "sogwan": sogwan, "kind": kind, "rep": "", "address": addr}


def check(label, rows, item, want, note=""):
    r = rows.get(item, {})
    ok = r.get("결과") == want and note in (r.get("비고") or "")
    print(("  ok  " if ok else "  XX  ") + f"{label} → {item}: {r.get('결과')} ({r.get('비고')})")
    if not ok:
        fails.append(label)


print("① 기본 양식 (둘 다 허용) — 예전과 같음")
check("대한민국(소관:수성세무서)", run([third("대한민국(소관:수성세무서)")]), "관할세무서", E.OK)
check("대한민국(수성세무서)", run([third("대한민국(수성세무서)")]), "관할세무서", E.OK)

print("② B채권 = 대한민국(소관:{세무서}) 만")
B = {"B채권": {"tax_name": "대한민국(소관:{세무서})"}}
check("B채권에 소관 있음", run([third("대한민국(소관:수성세무서)")], B), "관할세무서", E.OK)
check("B채권에 소관 없음", run([third("대한민국(수성세무서)")], B), "관할세무서", E.NG, "이름 양식이 「B채권」과 다름 — 대한민국(소관:수성세무서) 처럼")
check("A채권은 기본 그대로", run([third("대한민국(수성세무서)")], B, book=0), "관할세무서", E.OK)

print("③ A채권 = 제3채무자명이 세무서 이름만")
A = {"A채권": {"tax_name": "{세무서}"}}
check("A채권에 수성세무서", run([third("수성세무서")], A, book=0), "관할세무서", E.OK)
check("A채권에 대한민국(…)", run([third("대한민국(소관:수성세무서)")], A, book=0), "관할세무서", E.NG, "수성세무서 처럼")
check("A채권 + 관할 아닌 세무서", run([third("서대구세무서")], A, book=0), "관할세무서", E.NG, "관할은 수성세무서")

print("④ 소관 칸 양식")
S = {"B채권": {"tax_sogwan": "소관:{세무서}"}}
check("소관 칸 「소관: 수성세무서」", run([third("대한민국(소관:수성세무서)", sogwan="소관: 수성세무서")], S), "관할세무서", E.OK)
check("소관 칸 「수성세무서」", run([third("대한민국(소관:수성세무서)", sogwan="수성세무서")], S), "관할세무서", E.NG, "소관 칸 양식이")
check("소관 칸 다른 세무서", run([third("대한민국(소관:수성세무서)", sogwan="소관:동대구세무서")], S), "관할세무서", E.NG, "이름의 세무서 다름")
check("소관 칸 보지 않음 (-)", run([third("대한민국(소관:수성세무서)", sogwan="아무거나")], {"B채권": {"tax_sogwan": "-"}}), "관할세무서", E.OK)

print("⑤ 공소청 양식")
P = {"기본": {"pros_name": "대한민국({공소청})"}}
check("대한민국(대구광역공소청)", run([third("대한민국(대구광역공소청)", kind="")], P), "공소청 관할", E.OK)
check("대한민국(소관:대구광역공소청) — 기본에서 막음", run([third("대한민국(소관:대구광역공소청)", kind="")], P), "공소청", E.NG, "대한민국(대구광역공소청) 처럼")

print("⑤-2 가온 · crm 정해진 양식 (실제 관리 사이트: 이름 칸 + 소관 칸)")
HB, CS = ("가온", "1101 채권"), ("1101 채권", "가온")
POST = "과학기술정보통신부 우정사업본부"
DJ = "대전 서구 둔산중로78번길 15 (둔산동, 대전광역공소청)"
def fixof(rows, item):
    return [(c["col"], c["pick"], c["new"]) for c in ((rows.get(item) or {}).get("fix") or {}).get("changes", [])]
r = run([third("대한민국", "수성세무서")], book=0, names=HB)
check("가온 세무서 「대한민국」+소관", r, "관할세무서", E.OK)
r = run([third("대한민국(소관:수성세무서)", "수성세무서")], book=0, names=HB)
check("가온 세무서 이름 칸에 소관까지", r, "관할세무서", E.NG, "이름 칸 양식이 「가온」과 다름 — 「대한민국」")
check("  → 이름 칸 「대한민국」으로 고침", {"x": {"결과": E.OK if ("name", "first", "대한민국") in fixof(r, "관할세무서") else E.NG}}, "x", E.OK)
r = run([third("대한민국", "수성세무서")], book=0, names=CS)
check("crm 세무서 이름 칸 「대한민국」만", r, "관할세무서", E.NG, "「대한민국(소관:수성세무서)」")
check("  → 이름 칸 「대한민국(소관:수성세무서)」로 고침", {"x": {"결과": E.OK if ("name", "first", "대한민국(소관:수성세무서)") in fixof(r, "관할세무서") else E.NG}}, "x", E.OK)
check("crm 세무서 바른 양식", run([third("대한민국(소관:수성세무서)", "수성세무서")], book=0, names=CS), "관할세무서", E.OK)
r = run([third("대한민국", POST, kind="예금")], book=0, names=CS)
check("crm 우체국 이름 칸 「대한민국」만", r, "공소청", E.NG, "이름 칸 양식이 「1101 채권」과 다름")
check("  → 「대한민국(대구광역공소청)」으로 고침", {"x": {"결과": E.OK if ("name", "first", "대한민국(대구광역공소청)") in fixof(r, "공소청") else E.NG}}, "x", E.OK)
check("crm 우체국 바른 양식", run([third("대한민국(대구광역공소청)", POST, kind="예금")], book=0, names=CS), "공소청", E.OK)
check("가온 우체국 「대한민국」", run([third("대한민국", POST, kind="예금")], book=0, names=HB), "공소청", E.OK)
r = run([third("대한민국", POST, kind="예금", addr=DJ)], book=0, names=HB)
check("가온 우체국 송달주소가 다른 공소청", r, "공소청 관할", E.NG, "관할은 대구광역공소청")
check("  → 송달주소 대구광역공소청으로 고침", {"x": {"결과": E.OK if any(c[0] == "addr" and "대구광역공소청" in c[2] for c in fixof(r, "공소청 관할")) else E.NG}}, "x", E.OK)
check("  관할 기준 = 초본 최종주소", {"x": {"결과": E.OK if "초본 최종주소" in (r.get("공소청 관할") or {}).get("검수기준", "") + str((r.get("공소청 관할") or {})) else E.NG}}, "x", E.OK)

print("⑤-3 양식 묶음을 설정에서 (새 채권 · 묶음 고르기 · 묶음 안 씀)")
NEW = {"우리": {"tax_name": "{세무서}", "pros_name": "{공소청}"}, **E.FORM_PRESETS}
r = run([third("수성세무서")], book=0, names=("우리 채권", "가온"), sets=NEW)
check("「우리」 묶음 = 이름에 「우리」 → 저절로", r, "관할세무서", E.OK)
r = run([third("대한민국(소관:수성세무서)", "수성세무서")], book=0, names=("우리 채권", "가온"), sets=NEW)
check("  「우리」 채권에 crm 모양 → 다름", r, "관할세무서", E.NG, "「우리 채권」과 다름")
r = run([third("대한민국", "수성세무서")], {"새 채권": {"set": "가온"}}, book=0, names=("새 채권", "x"), sets=NEW)
check("새 채권이 「가온」 묶음을 고름", r, "관할세무서", E.OK)
r = run([third("대한민국", "수성세무서")], {"1101 채권": {"set": "-"}}, book=0, names=("1101 채권", "x"))
check("묶음 안 씀 → 기본 양식으로 봄", r, "관할세무서", E.NG, "이름 칸 양식이")
r = run([third("대한민국", "수성세무서")], book=0, names=("1101 채권", "x"), sets={})
check("묶음을 모두 지움 → 기본", r, "관할세무서", E.NG, "이름 칸 양식이")
print("⑤-4 시·군법원 → 공소청")
for c, want in (("영암군법원", "광주광역공소청"), ("양구군법원", "춘천지방공소청"), ("남양주시법원", "의정부지방공소청"),
                ("서울북부지방법원", "서울광역공소청"), ("고성군법원", None), ("춘천지방법원 속초지원 고성군법원", "춘천지방공소청")):
    got = E.prosecution_for_court(c)
    check(f"{c} → {want}", {"x": {"결과": E.OK if got == want else E.NG, "비고": str(got)}}, "x", E.OK)

print("⑤-5 법조치세부 드롭다운 목록 (사진 12-10: 두 가지 묶음까지만)")
BANK, SEC = third("주식회사 국민은행", kind="예금"), third("유안타증권 주식회사", kind="증권")
SCREEN["법조치세부"] = "예금+세무서"
r = run([BANK, SEC, third("대한민국(소관:수성세무서)", "수성세무서")], book=0, names=CS)
check("예금+증권+세무서 = 목록에 없음 → 확인필요 · 고칠 값 없음", r, "법조치세부", E.CHK, "목록에 「예금+증권+세무서」 없음")
check("  고칠 값 없음", {"x": {"결과": E.OK if not fixof(r, "법조치세부") else E.NG}}, "x", E.OK)
SCREEN["법조치세부"] = "예금"
r = run([BANK, third("대한민국(소관:수성세무서)", "수성세무서")], book=0, names=CS)
check("예금 → 예금+세무서 (목록에 있음) 고침", {"x": {"결과": E.OK if ("field", "", "예금+세무서") in fixof(r, "법조치세부") else E.NG}}, "x", E.OK)
SCREEN["법조치세부"] = "예금+세무서"

print("⑥ 옛 세무서 이름")
E.SCREEN_BAK = SCREEN.copy()
SCREEN.update({"초본주소": "인천광역시 부평구 부평대로 1"}); CHO["주소"] = "인천광역시 부평구 부평대로 1"
r = run([third("대한민국(소관:북인천세무서)", addr="인천광역시 미추홀구 소성로163번길 49 (인천지방공소청)")])
check("북인천세무서", r, "관할세무서", E.NG, "2022년 4월부터 부평세무서")
r = run([third("대한민국(소관:부평세무서)", addr="인천광역시 미추홀구 소성로163번길 49 (인천지방공소청)")])
check("부평세무서", r, "관할세무서", E.OK)
check("옛 이름이 공소청 표에 없음", {"x": {"결과": E.OK if "북인천세무서" not in E.TAX_PROSECUTION and "남인천세무서" not in E.TAX_PROSECUTION else E.NG}}, "x", E.OK)

print(f"\n{'모두 통과' if not fails else f'실패 {len(fails)}개'}")
sys.exit(1 if fails else 0)
