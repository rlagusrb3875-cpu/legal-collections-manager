# -*- coding: utf-8 -*-
"""결과 엑셀 — 시트 4개 (v1.2.0: 자료로 확인되는 범위만 표현)
  결과           : 카드 한 장마다 채무자키 · 제3채무자 · 기관1 · 기관2(KCB 그대로) · 카드종류 · 개설일자 · 검토 구분 · 기존 신청일 · 비고
                   검토 구분 = 추가 검토 대상 / 기존 신청이력 있음 / 확인 필요
  압류 신청 내역  : 넣은 원자료를 신청 단위로 (채무자키 · 신청일자 · 제3채무자)
  확인 필요      : 못 읽은 PDF · 원자료 건너뛴 줄 · 이름표에 없는 기관 이름
  읽는 법        : 검토 구분 뜻과 이 결과로 알 수 없는 것
"""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD_FILL = PatternFill("solid", fgColor="1F3A68")
CHECK_FILL = PatternFill("solid", fgColor="FFF4D6")


def _sheet(wb, title, heads, rows, widths, first=False, mark=None):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(heads)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        ws.append([r.get(h, "") for h in heads])
        if mark and mark(r):
            for c in ws[ws.max_row]:
                c.fill = CHECK_FILL
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if heads[c.column - 1] == "채무자키":
                c.number_format = "@"
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions
    return ws


ORDER = {"추가 검토 대상": 0, "확인 필요": 1, "기존 신청이력 있음": 2}
COLOR = {"추가 검토 대상": "2D4CA3", "확인 필요": "9A6200", "기존 신청이력 있음": "8B93A3"}
GUIDE = [
    "결과 읽는 법",
    "",
    "검토 구분",
    "  추가 검토 대상 — 원자료에 이 채무자가 있고, 카드 개설일자 뒤에 그 기관으로 낸 압류 신청이 원자료에 없음",
    "  기존 신청이력 있음 — 개설일자 뒤에 그 기관을 제3채무자로 넣은 신청이 원자료에 있음 (「기존 신청일」 칸)",
    "  확인 필요 — 자료만으로 정할 수 없음. 「비고」에 까닭",
    "      원자료 없음 / 원자료에 채무자 없음 / 원자료 일부 못 읽음",
    "      같은 날 신청 있음 / 개설 월만 있음 / OCR 이름 고침 / OCR 확인",
    "",
    "이 결과로 알 수 없는 것",
    "  · 「기존 신청이력 있음」은 신청한 기록이 있다는 뜻일 뿐, 실제 집행이 끝났다는 뜻이 아닙니다.",
    "  · 카드 개설정보만으로는 예금 잔액이나 집행 가능성을 알 수 없습니다.",
    "  · 기관 이름 맞춤은 검토를 돕는 수단입니다. 제3채무자의 법적 동일성은 담당자가 확인합니다.",
    "",
    "제3채무자",
    "  · 기관2가 비어 있으면 기관1(농협은행 · 신한카드 …)이 제3채무자입니다.",
    "  · 기관2가 지역농협 · 개별 새마을금고 · 단위 신협 · 지역 수협이면 기관2가 제3채무자입니다.",
    "    압류 대상은 카드에 연결된 예금 계좌이고, 그 계좌는 별도 법인인 기관2에 있기 때문입니다.",
    "    이때는 기관2 이름으로 낸 신청만 기존 신청으로 봅니다. 기관1(농협은행 등)만 넣은 신청은 「기존 신청은 ○○만」으로 적고 추가 검토 대상에 둡니다.",
    "  · 원자료에 없는 채무자는 이력이 없는 것인지 자료가 빠진 것인지 알 수 없어 「확인 필요」로 둡니다.",
    "    신청한 적 없는 채무자는 원자료에 채무자키와 제3채무자 「없음」 줄을 넣어 주세요.",
]


def write(path, result, seizure, raw_problems=(), has_raw=True):
    wb = Workbook()
    # 제3채무자 = 신청서에 쓸 이름 (이름표 대표 이름 · 지역 조합 · 금고면 기관2), 기관1 · 기관2 = KCB 그대로
    rows = sorted(result["cards"], key=lambda c: (c["채무자키"], ORDER.get(c["검토 구분"], 9), c["개설일자"]))
    ws = _sheet(wb, "결과",
                ["채무자키", "제3채무자", "기관1", "기관2", "카드종류", "개설일자", "검토 구분", "기존 신청일", "비고"],
                rows, (14, 18, 20, 18, 12, 12, 18, 12, 30), first=True, mark=lambda r: r.get("검토 구분") == "확인 필요")
    for row in ws.iter_rows(min_row=2):
        row[1].font = Font(bold=True)
        c = row[6]
        c.font = Font(bold=True, color=COLOR.get(c.value, "333333"))
    app_rows = []
    for key in sorted(seizure or {}):
        for a in seizure[key]:
            app_rows.append({"채무자키": key, "신청일자": a["신청일자"], "제3채무자 수": len(a["제3채무자"]),
                             "제3채무자": ", ".join(a["제3채무자"]), "사건번호": a.get("사건번호", "")})
    _sheet(wb, "압류 신청 내역", ["채무자키", "신청일자", "제3채무자 수", "제3채무자", "사건번호"], app_rows, (14, 12, 10, 70, 22))
    chk = [{"구분": c["구분"], "채무자키": c["채무자키"], "내용": c["내용"]} for c in result["checks"]]
    chk += [{"구분": "원자료", "채무자키": "", "내용": p} for p in raw_problems]
    chk += [{"구분": "이름표", "채무자키": u["채무자키 예"],
             "내용": f"「{u['기관 이름']}」 이름표에 없음 ({u['건수']}명) — 제3채무자 이름이 글자까지 같아야 맞춤. 다르게 쓰면 이름표에 추가"}
            for u in result["unknown_names"]]
    if not has_raw:
        chk.insert(0, {"구분": "원자료", "채무자키": "", "내용": "압류추심 원자료를 넣지 않아 모든 카드가 「확인 필요」입니다"})
    _sheet(wb, "확인 필요", ["구분", "채무자키", "내용"], chk, (10, 16, 90))
    g = wb.create_sheet("읽는 법")
    for line in GUIDE:
        g.append([line])
    g["A1"].font = Font(bold=True, size=13)
    g.column_dimensions["A"].width = 120
    wb.save(path)
