"""관할 세무서 표(app/core/tax_offices.json) 점검 — 국세청 원문 사본(dev/nts_tax_area.json)과 대조 + 주소 사례
   python dev/test_tax_offices.py"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app" / "core"))
import engine as E  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok  " if cond else "  XX  ") + msg)
    if not cond:
        fails.append(msg)


spec = json.loads((ROOT / "app/core/tax_offices.json").read_text(encoding="utf-8"))["offices"]
def expand(t):
    """원문의 묶음 표기 풀기: 남대문로1·3·4·5가 → 남대문로1가 남대문로3가 …"""
    return t + " ".join(f"{m.group(1)}{n}가" for m in re.finditer(r"([가-힣]+?)(\d+(?:[·,]\d+)+)가", t)
                        for n in re.split(r"[·,]", m.group(2)))


src = {r["세무관서"]: expand(re.sub(r"\s", "", r["관할구역"]))
       for r in json.loads((ROOT / "dev/nts_tax_area.json").read_text(encoding="utf-8"))["rows"] if r["세무관서"].endswith("세무서")}

print("① 국세청 원문의 세무서 = 표의 세무서")
check(set(src) == set(spec), f"원문 {len(src)}곳 · 표 {len(spec)}곳"
      + (f" — 원문에만: {sorted(set(src) - set(spec))}" if set(src) - set(spec) else "")
      + (f" — 표에만: {sorted(set(spec) - set(src))}" if set(spec) - set(src) else ""))

print("② 표의 칸마다 시군구·동 이름이 그 세무서 원문에 있음")
# 원문에 없는 이름이지만 일부러 넣은 것: 옛 행정구역 이름 · 시 단위로만 적힌 옛 주소 · 행정동 이름
ALIAS = {"인천 서구", "인천 중구", "인천 동구", "인천 남구", "경북 군위군", "세종 세종시", "제주 제주시", "제주 서귀포시"}  # 제주: 원문 「제주특별자치도 전체」
ALIAS_DONG = {("구리세무서", "양정"), ("남대문세무서", "회현"), ("중부세무서", "광희"), ("중부세무서", "남산"),
              ("중부세무서", "인현"), ("중부세무서", "장충"), ("중부세무서", "필"), ("중부세무서", "명"), ("중부세무서", "충무로"),
              ("동화성세무서", "동탄"), ("동화성세무서", "병점"), ("동화성세무서", "기안"), ("동화성세무서", "배양")}
bad = []
for office, areas in spec.items():
    t = src.get(office, "")
    for area in areas:
        key, _, dongs = area.partition(":")
        key = key.strip()
        if key in ALIAS:
            continue
        last = key.split()[-1]
        if last not in t and last[:-1] not in t:
            bad.append(f"{office}: {key}")
        for d in dongs.split():
            if d != "*" and d not in t and d.replace("가", "") not in t and (office, d) not in ALIAS_DONG:
                bad.append(f"{office}: {key} {d}")
check(not bad, "원문에 없는 칸: " + (", ".join(bad) if bad else "없음"))

print("③ 공소청 기준표(소관 세무서별 공소청)와 세무서 이름 대조")
pros = set(E.TAX_PROSECUTION)
only_pros, only_nts = sorted(pros - set(spec)), sorted(set(spec) - pros)
print(f"      공소청 표에만: {only_pros or '없음'} / 국세청 표에만: {only_nts or '없음'}")
check(not only_nts, "국세청 세무서는 모두 공소청 기준표에 있음")

print("④ 법원 관할표의 시군구가 모두 세무서 표에서 찾아짐")
miss = []
for area in E.COURT_MAP:
    r = E.tax_office_for(area)
    if not (r["office"] or r["cands"]):
        miss.append(area)
check(not miss, f"법원 관할표 {len(E.COURT_MAP)}곳 중 못 찾은 곳: {miss or '없음'}")

print("⑤ 주소 사례")
CASES = [
    ("대구광역시 수성구 동대구로 364", "수성세무서"),
    ("부산광역시 해운대구 센텀중앙로 79", "해운대세무서"),
    ("서울특별시 강남구 테헤란로 152 (역삼동, 강남파이낸스센터)", "역삼세무서"),
    ("서울특별시 강남구 압구정로 165 (압구정동)", "강남세무서"),
    ("서울특별시 강남구 개포로 100 (개포동)", "삼성세무서"),
    ("서울 강남구 역삼1동 123-4", "역삼세무서"),
    ("서울특별시 서초구 신반포로 270 (반포동)", "반포세무서"),
    ("서울특별시 서초구 반포본동 1-1", "반포세무서"),
    ("서울특별시 서초구 서초대로 1 (서초동)", "서초세무서"),
    ("서울특별시 송파구 올림픽로 300 (신천동)", "잠실세무서"),
    ("서울특별시 중구 을지로 100 (을지로2가)", "남대문세무서"),
    ("서울특별시 중구 퇴계로 101 (충무로1가)", "중부세무서"),
    ("서울특별시 영등포구 신길로 1 (신길동)", "동작세무서"),
    ("서울특별시 도봉구 창동 1-1", "노원세무서"),
    ("경기도 수원시 권선구 권선로 1 (권선동)", "동수원세무서"),
    ("경기도 수원시 권선구 세권로 1 (세류동)", "수원세무서"),
    ("경기도 화성시 동탄구 동탄대로 1", "동화성세무서"),
    ("경기도 화성특례시 만세구 향남읍 1", "화성세무서"),
    ("경기도 화성시 봉담읍 와우리 1", "화성세무서"),
    ("경기도 부천시 원미구 중동로 1 (중동)", "부천세무서"),
    ("경기도 부천시 소사구 소사로 1", "남부천세무서"),
    ("경기도 남양주시 다산1동 1", "구리세무서"),
    ("경기도 남양주시 화도읍 1", "남양주세무서"),
    ("인천광역시 서구 청라동 1", "서인천세무서"),
    ("인천광역시 서해구 1", "서인천세무서"),
    ("인천광역시 강화군 강화읍 1", "김포세무서"),
    ("강원특별자치도 평창군 진부면 1", "강릉세무서"),
    ("강원특별자치도 평창군 봉평면 1", "원주세무서"),
    ("강원특별자치도 평창군 평창읍 1", "영월세무서"),
    ("강원특별자치도 철원군 철원읍 1", "포천세무서"),
    ("세종특별자치시 한누리대로 1", "세종세무서"),
    ("충청북도 청주시 상당구 상당로 1", "동청주세무서"),
    ("전남광주통합특별시 영암군 삼호읍 1", "목포세무서"),
    ("전남광주통합특별시 영암군 영암읍 1", "나주세무서"),
    ("전남광주통합특별시 광산구 1", "광산세무서"),
    ("전라남도 영광군 영광읍 1", "광산세무서"),
    ("전북특별자치도 장수군 장계면 1", "북전주세무서"),
    ("대구광역시 달서구 월성동 1", "남대구세무서"),
    ("대구광역시 달서구 두류동 1", "서대구세무서"),
    ("대구광역시 군위군 군위읍 1", "안동세무서"),
    ("울산광역시 울주군 언양읍 1", "동울산세무서"),
    ("울산광역시 울주군 온산읍 1", "울산세무서"),
    ("경상남도 창원시 마산합포구 1", "마산세무서"),
    ("경상남도 고성군 고성읍 1", "통영세무서"),
    ("강원특별자치도 고성군 간성읍 1", "속초세무서"),
    ("제주특별자치도 서귀포시 1", "제주세무서"),
    ("강원특별자치도 양구군 양구읍 1", "춘천세무서"),
]
for addr, want in CASES:
    r = E.tax_office_for(addr)
    check(r["office"] == want, f"{addr} → {r['office'] or '후보 ' + '·'.join(r['cands'])} (기대 {want})")

print("⑥ 동이 없어도 도로명·건물번호로 하나 (행정안전부 도로명주소 DB → road_dong.json)")
for addr, want in [("서울특별시 강남구 테헤란로 152", "역삼세무서"),          # 강남파이낸스센터 = 역삼동
                   ("서울 강남구 테헤란로 521", "삼성세무서"),               # 삼성동
                   ("서울 강남구 압구정로 165", "강남세무서"),               # 청담동 쪽
                   ("서울 강남구 테헤란로 7길 22", "역삼세무서"),            # 「7길」 띄어 씀
                   ("서울 송파구 올림픽로 300", "잠실세무서"),
                   ("대구광역시 달서구 월배로 200", "남대구세무서"),
                   ("경기도 남양주시 다산중앙로 100", "구리세무서")]:
    r = E.tax_office_for(addr)
    check(r["office"] == want, f"{addr} → {r['office'] or '후보 ' + '·'.join(r['cands'])} (도로명 → {r.get('road')}, 기대 {want})")
for tbl_key, tbl in E.ROAD_DONG.items():   # 표의 동이 모두 세무서 하나로 풀리는지 (길마다 하나만 봄)
    bad = [rd for rd, d in list(tbl.items())[:400]
           if not E.tax_office_for(f"{tbl_key} {d if isinstance(d, str) else next(iter(d.values()))}")["office"]]
    check(not bad, f"{tbl_key}: 도로명 표의 동이 세무서로 풀림 (안 풀린 길 {len(bad)}개 {bad[:3]})")

r = E.tax_office_for("서울특별시 중구 퇴계로 100 (충무로2가)")   # 퇴계로 100 은 회현동2가(남대문) — 적힌 동(중부)과 다름
check(r["office"] is None and set(r["cands"]) == {"남대문세무서", "중부세무서"} and r.get("conflict"),
      f"적힌 동 ↔ 도로명 동이 다른 세무서 → 후보만 {r['cands']}")

print("⑥-2 도로명도 동도 모르면 후보만")
for addr, want in [("서울특별시 강남구 없는로 1", {"강남세무서", "역삼세무서", "삼성세무서"}),
                   ("충청북도 청주시 1", {"동청주세무서", "청주세무서"}),
                   ("경기도 고양시 1", {"고양세무서", "동고양세무서"})]:
    r = E.tax_office_for(addr)
    check(r["office"] is None and set(r["cands"]) == want, f"{addr} → 후보 {r['cands']}")

print("⑦ 판정 (제3채무자 세무서 ↔ 주소)")
J = [
    ("서대구세무서", "대구광역시 수성구 동대구로 364", None, E.NG),        # 예전엔 「정상」으로 통과
    ("서부산세무서", "부산광역시 해운대구 센텀중앙로 79", None, E.NG),     # 예전엔 「정상」으로 통과
    ("수성세무서", "대구광역시 수성구 동대구로 364", None, E.OK),
    ("역삼세무서", "서울특별시 강남구 테헤란로 152", None, E.OK),          # 도로명으로 역삼동 → 일치 (예전엔 후보만 → 확인필요)
    ("강남세무서", "서울특별시 강남구 테헤란로 152", None, E.NG),          # 도로명으로 역삼동 → 강남세무서 아님
    ("역삼세무서", "서울특별시 강남구 없는로 1", None, E.CHK),             # 동·도로명 모름 → 후보 안 → 확인필요
    ("서초세무서", "서울특별시 강남구 없는로 1", None, E.NG),              # 후보에도 없음
    ("수성세무서", None, "대구 수성구 동대구로 364", E.OK),                 # 초본 주소 없음 → 전산 초본주소
    ("수성세무서", "대구광역시 수성구 1", "대구 북구 1", E.CHK),            # 두 주소의 관할이 다름
]
for inner, cho, scr, want in J:
    res, note, basis, exp = E.judge_tax_office(inner, cho, scr)
    check(res == want, f"{inner} / 초본 {cho} / 전산 {scr} → {res} ({basis}: {note})")

print(f"\n{'모두 통과' if not fails else f'실패 {len(fails)}개'}")
sys.exit(1 if fails else 0)
