"""도로명주소 DB → app/core/road_dong.json (동마다 세무서가 갈리는 시군구만)

받는 곳: 주소기반산업지원서비스 (business.juso.go.kr) → 주소정보 자료제공 → 주소정보 다운로드
        → 「도로명주소 한글」 → 월별 → 「YYYYMM_도로명주소 한글_전체분.zip」 (행정안전부, 약 90MB)
쓰는 법: ../seizure_app/.venv/bin/python dev/build_road_dong.py <받은 zip 경로>

zip 안 rnaddrkor_*.txt (CP949, | 구분):
  0 관리번호 | 1 법정동코드 | 2 시도 | 3 시군구 | 4 법정읍면동 | 5 법정리 | 6 산 | 7 지번본번 | 8 지번부번 |
  9 도로명코드 | 10 도로명 | 11 지하 | 12 건물본번 | 13 건물부번 | 14 행정동코드 | 15 행정동명 | 16 우편번호 | …

만드는 표: {'시도 시군구[ 구]': {'도로명': '동' 또는 {'본번[-부번]': '동'}}}
  - 그 길의 건물이 모두 같은 세무서면 길 이름 → 동 하나 (작게)
  - 길이 두 세무서에 걸치면 건물번호마다
  - '동' 은 「법정동 행정동」 (tax_office_for 가 둘 중 표에 있는 이름으로 고름)
"""
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "core"))
import engine as E  # noqa: E402


def main(zpath):
    split = {k for k, v in E.TAX_TABLE.items() if isinstance(v, dict)}
    found = defaultdict(lambda: defaultdict(dict))      # key → 도로명 → 번호 → 동
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if n.startswith("rnaddrkor_") and n.endswith(".txt")]
        for n in names:
            for raw in z.read(n).decode("cp949", errors="replace").splitlines():
                f = raw.split("|")
                if len(f) < 16:
                    continue
                sido = E.short_sido(f[2]).split()[0] if E.short_sido(f[2]) else f[2]
                sgg = f[3].replace("특례시", "시")
                parts = sgg.split()
                sidos = ("전남", "광주") if sido == "전남광주" else (sido,)   # 전남광주통합특별시 → 표는 옛 시도 이름
                # 구 칸 + 시 칸 둘 다 (주소에 구를 빼고 쓴 「경기 부천시 ○○로 12」도 찾게)
                keys = [f"{s} {sgg}" for s in sidos] + ([f"{s} {parts[0]}" for s in sidos] if len(parts) > 1 else [])
                no = f[12] + (f"-{f[13]}" if f[13] not in ("", "0") else "")
                dong = " ".join(dict.fromkeys(x for x in (f[4], f[15]) if x))
                for key in (k for k in keys if k in split):
                    found[key][f[10]][no] = dong
    out, stat = {}, {}
    for key, roads in sorted(found.items()):
        sido, _, sgg = key.partition(" ")
        tbl = {}
        for road, nos in roads.items():
            office = lambda d: E.tax_office_for(f"{key} {d}")["office"]
            offs = {no: office(d) for no, d in nos.items()}
            nos = {no: d for no, d in nos.items() if offs[no]}   # 그 칸 표로 세무서가 안 풀리는 동은 뺌 (사람이)
            if not nos:
                continue
            if len({offs[no] for no in nos}) == 1:
                tbl[road] = next(iter(nos.values()))
            else:
                tbl[road] = dict(sorted(nos.items(), key=lambda kv: [int(x) for x in kv[0].split("-")]))
        out[key] = tbl
        stat[key] = (len(tbl), sum(isinstance(v, dict) for v in tbl.values()))
    dst = ROOT / "app" / "core" / "road_dong.json"
    dst.write_text(json.dumps({"_기준": f"행정안전부 도로명주소 한글 전체분 ({Path(zpath).name})",
                               "_형식": "시군구 → 도로명 → 「법정동 행정동」 (길이 두 세무서에 걸치면 건물번호마다)",
                               "roads": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for k, (a, b) in stat.items():
        print(f"{k}: 길 {a} (건물번호마다 {b})")
    miss = split - set(out)
    print("표에 없는 시군구:", sorted(miss) or "없음")
    print(dst, f"{dst.stat().st_size / 1e6:.1f}MB")


if __name__ == "__main__":
    main(sys.argv[1])
