# -*- coding: utf-8 -*-
"""시험용 가짜 KCB 신용정보 PDF 만들기 (실제 양식을 받기 전 — 이름·번호는 모두 가짜).

  .venv/bin/python dev/make_samples.py <나갈 폴더>
모양 A: 머리글 「기관1 | 기관2 | 카드종류 | 개설일자 | 최근사용일자」, 두 쪽에 걸침, 앞뒤로 다른 표
모양 B: 머리글 2줄(「기관」 아래 「업권 | 기관명」), 날짜 2024.03.15, 기관 이름 줄바꿈
모양 C: 카드 개설정보 표는 있으나 내역 없음
모양 D: 머리글 없이 줄만 (모양으로 나누기 시험)
"""
import os
import sys

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT = next((p for p in ("/System/Library/Fonts/Supplemental/AppleGothic.ttf",          # macOS
                          r"C:\Windows\Fonts\malgun.ttf",                              # Windows
                          "/usr/share/fonts/truetype/nanum/NanumGothic.ttf")            # Linux (fonts-nanum)
              if os.path.exists(p)), None)
if not _FONT:
    raise SystemExit("한글 글꼴을 찾지 못했어요 (Linux: sudo apt-get install fonts-nanum)")
pdfmetrics.registerFont(TTFont("KR", _FONT))
W, H = A4


class Doc:
    def __init__(self, path, key):
        self.c = canvas.Canvas(path, pagesize=A4)
        self.key, self.page, self.y = key, 1, 0
        self._head()

    def _head(self):
        self.c.setFont("KR", 9)
        self.c.drawString(40, H - 30, f"신용정보조회서   채무자키 {self.key}   조회일 2026-12-10")
        self.c.drawRightString(W - 40, 30, f"페이지 {self.page}")
        self.y = H - 70

    def new_page(self):
        self.c.showPage()
        self.page += 1
        self._head()

    def text(self, x, s, size=10):
        if self.y < 60:
            self.new_page()
        self.c.setFont("KR", size)
        self.c.drawString(x, self.y, s)

    def row(self, xs, vals, size=9, gap=16):
        if self.y < 60:
            self.new_page()
        self.c.setFont("KR", size)
        for x, v in zip(xs, vals):
            self.c.drawString(x, self.y, v)
        self.y -= gap

    def title(self, s):
        self.y -= 8
        self.text(40, s, 12)
        self.y -= 22

    def save(self):
        self.c.save()


def other_tables(d):
    d.title("1. 대출정보")
    d.row([40, 160, 300, 420], ["기관명", "대출종류", "대출일자", "금액"])
    d.row([40, 160, 300, 420], ["가나저축은행", "신용대출", "2021-05-03", "3,000,000"])
    d.title("2. 연체정보")
    d.row([40, 160, 300], ["기관명", "등록사유", "등록일자"])
    d.row([40, 160, 300], ["다라캐피탈", "연체", "2022-01-14"])


def sample_a(out):
    d = Doc(os.path.join(out, "A100001.pdf"), "A100001")
    other_tables(d)
    d.title("3. 카드 개설정보")
    xs = [40, 130, 250, 340, 440]
    d.row(xs, ["기관1", "기관2", "카드종류", "개설일자", "최근사용일자"])
    cards = [("카드사", "신한카드", "신용", "2019-02-11", "2026-10-01"),
             ("카드사", "삼성카드", "신용", "2024-06-20", "2026-11-03"),
             ("은행", "농협은행", "체크", "2025-08-05", "2026-11-30"),
             ("카드사", "현대카드", "신용", "2026-02-15", "2026-11-20"),
             ("카드사", "케이비국민카드", "체크", "2023-01-09", ""),
             ("카드사", "신한카드", "체크", "2026-03-02", "2026-12-01")]
    for _ in range(9):   # 쪽을 넘기게 앞에 다른 줄을 채움
        d.row([40], [" "])
    d.y = 110   # 카드 줄이 다음 쪽으로 넘어가게
    for c in cards:
        d.row(xs, list(c))
    d.title("4. 신용조회정보")
    d.row([40, 160], ["조회기관", "조회일자"])
    d.row([40, 160], ["마바신용정보", "2026-11-11"])
    d.save()


def sample_b(out):
    d = Doc(os.path.join(out, "B200002.pdf"), "B200002")
    other_tables(d)
    d.title("■ 카드개설정보")
    d.row([60, 220, 340, 440], ["기관", "", "카드종류", "개설일자"], gap=12)
    d.row([40, 120], ["업권", "기관명"])
    d.row([40, 120, 340, 440], ["카드", "우리카드", "신용카드", "2024.03.15"])
    d.row([40, 120, 340, 440], ["은행", "아이엠뱅크(구", "체크카드", "2025.11.02"], gap=11)
    d.row([120], ["대구은행)"])
    d.row([40, 120, 340, 440], ["카드", "비씨카드", "신용카드", "2026.01.20"])
    d.title("■ 채무보증정보")
    d.row([40], ["해당 없음"])
    d.save()


def sample_c(out):
    d = Doc(os.path.join(out, "C300003.pdf"), "C300003")
    other_tables(d)
    d.title("3. 카드 개설정보")
    d.row([40, 130, 250, 340], ["기관1", "기관2", "카드종류", "개설일자"])
    d.row([40], ["조회된 내역이 없습니다."])
    d.title("4. 신용조회정보")
    d.save()


def sample_d(out):
    d = Doc(os.path.join(out, "D400004.pdf"), "D400004")
    d.title("카드 개설 내역")
    d.row([40, 130, 250, 340], ["1", "카드사", "롯데카드", "20250707"])
    d.row([40, 130, 250, 340, 420], ["2", "카드사", "하나카드", "체크", "2026-04-01"])
    d.title("5. 기타정보")
    d.save()


def sample_kcb(out):
    """실제 KCB 화면 사진(2026-12-11) 모양: 칸 가운데 정렬, 기관2 빈 칸, 8자리 날짜, 뒤에 대출·보증 개설정보와 월별 표"""
    d = Doc(os.path.join(out, "K600006.pdf"), "K600006")
    d.title("신용정보")
    d.title("카드개설정보")
    cx = [105, 250, 390, 510]   # 칸 가운데 (쪽 폭 595 안)
    def crow(vals, size=9):
        if d.y < 60:
            d.new_page()
        d.c.setFont("KR", size)
        for x, v in zip(cx, vals):
            if v:
                d.c.drawCentredString(x, d.y, v)
        d.y -= 15
    crow(["기 관 1", "기 관 2", "카 드 종 류", "개 설 일 자"])
    for r in [("농협은행(카드)", "동부산농협", "체크카드", "20260310"), ("우정정보관리원(카드)", "", "체크카드", "20250826"),
              ("케이뱅크(카드)", "", "체크카드", "20250404"), ("신한카드", "", "체크카드", "20250213"),
              ("카카오뱅크(카드)", "", "체크카드", "20240509"), ("새마을금고(카드)", "기장새마을금고", "체크카드", "20230411"),
              ("수협은행(카드)", "기장수협", "체크카드", "20171031")]:
        crow(list(r))
    d.title("대출개설정보")
    d.row([60, 180, 300, 400, 480, 540], ["기관1", "기관2", "개설일자", "대출금액(단위:천원)", "대출종류", "보증/담보/신용"])
    d.title("보증 개설정보")
    d.row([40, 120, 220, 320, 420], ["기관명", "보증약정일자", "보증한도금액(단위:천원)", "보증대상금액", "보증종류"])
    d.title("정보")
    d.row([150, 250, 300], ["년/월", "2025", "2026"])
    d.row([150, 250, 300, 350], ["신용카드수", "0", "0", "0"])
    d.save()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    for f in (sample_a, sample_b, sample_c, sample_d, sample_kcb):
        f(out)
    with open(os.path.join(out, "E500005.pdf"), "wb") as fh:
        c = canvas.Canvas(fh, pagesize=A4)
        c.rect(50, 50, 200, 200)
        c.save()
    print("만듦:", out)
