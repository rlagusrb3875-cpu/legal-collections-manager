# -*- coding: utf-8 -*-
"""통합 대시보드 화면 묶기: tools/tdb_src/* → app/ui/tdb.html (파일 하나)

  python3 tools/build_tdb_ui.py

조각
  ui4.html       틀 (화면 순서 · 오늘 할 일 · 그리기)
  common.css · css4.css     모양 (밝은 판 · 어두운 판)
  data.js        자료: 업무.db(종합관리 안) 또는 예시 자료 + 엔진
  charts.js      그림
  views_db.js    분석 › 4개 DB 표          view_link.js   자료 연결
  mod.js         업무 도구 화면(시연용) · 설정
  list4.js       목록 고르기 · 지우기(휴지통) · 되돌리기 · 엑셀
  home4.js       한눈에 · 왼쪽 메뉴 · 찾기
  app_glue.js    종합관리 연결 (api · 불러오기 · 메뉴 이동 · 실제 설정·저장 공간)
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tools", "tdb_src")
OUT = os.path.join(ROOT, "app", "ui", "tdb.html")


def rd(n):
    with open(os.path.join(SRC, n), encoding="utf-8") as f:
        return f.read()


def build():
    s = rd("ui4.html")
    parts = {"/*CSS*/": rd("common.css"), "/*CSS4*/": rd("css4.css"), "/*GEN*/": rd("data.js"), "/*CHARTS*/": rd("charts.js"),
             "/*UI1VIEWS*/": rd("views_db.js"), "/*UI2DATA*/": rd("view_link.js"), "/*MODS*/": rd("mod.js"), "/*LIST4*/": rd("list4.js"),
             "/*HOME4*/": rd("home4.js"), "/*GLUE*/": rd("app_glue.js")}
    for k, v in parts.items():
        if k not in s:
            raise SystemExit("틀에 자리가 없음: " + k)
        s = s.replace(k, v, 1)
    # 밖의 글꼴 주소는 쓰지 않음 (사내망) — 종합관리 글꼴 순서를 따름
    s = re.sub(r'<link rel="stylesheet" href="https://cdn\.jsdelivr\.net/[^"]+">\n?', "", s)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(s)
    return OUT, len(s)


if __name__ == "__main__":
    p, n = build()
    print(f"wrote {os.path.relpath(p, ROOT)} {n:,} bytes")
