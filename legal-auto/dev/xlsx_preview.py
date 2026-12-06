# -*- coding: utf-8 -*-
"""결과 엑셀 미리보기 그림 (개발용): 시트마다 칸 값·채우기 색·글자색·굵기·너비·병합을 HTML 표로 그려 헤드리스 크롬(9333)으로 찍는다.
  .venv/bin/python dev/xlsx_preview.py 결과.xlsx 출력_접두어
"""
import base64
import html
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "core"))
import cdp  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

src, prefix = sys.argv[1], sys.argv[2]
wb = load_workbook(src)


def color(c):
    try:
        v = c.rgb if c is not None else None
        return "#" + v[-6:] if isinstance(v, str) and len(v) >= 6 and v not in ("00000000",) else None
    except Exception:
        return None


def sheet_html(ws):
    merged = {}
    skip = set()
    for rng in ws.merged_cells.ranges:
        merged[(rng.min_row, rng.min_col)] = (rng.max_row - rng.min_row + 1, rng.max_col - rng.min_col + 1)
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                if (r, c) != (rng.min_row, rng.min_col):
                    skip.add((r, c))
    cols = ws.max_column
    widths = [(ws.column_dimensions[get_column_letter(i)].width or 9) * 7.2 for i in range(1, cols + 1)]
    out = [f"<table><colgroup><col style='width:36px'>" + "".join(f"<col style='width:{w:.0f}px'>" for w in widths) + "</colgroup>"]
    out.append("<tr><th></th>" + "".join(f"<th>{get_column_letter(i)}</th>" for i in range(1, cols + 1)) + "</tr>")
    for r in range(1, ws.max_row + 1):
        h = ws.row_dimensions[r].height
        out.append(f"<tr style='height:{(h or 18) * 1.33:.0f}px'><th>{r}</th>")
        for c in range(1, cols + 1):
            if (r, c) in skip:
                continue
            cell = ws.cell(r, c)
            st = []
            bg = color(cell.fill.fgColor) if cell.fill and cell.fill.fill_type == "solid" else None
            if bg:
                st.append(f"background:{bg}")
            fc = color(cell.font.color) if cell.font and cell.font.color else None
            if fc:
                st.append(f"color:{fc}")
            if cell.font and cell.font.b:
                st.append("font-weight:700")
            if cell.font and cell.font.sz:
                st.append(f"font-size:{cell.font.sz * 1.25:.0f}px")
            al = cell.alignment
            if al is not None:
                if al.horizontal:
                    st.append(f"text-align:{al.horizontal}")
                st.append(f"vertical-align:{'top' if al.vertical == 'top' else 'middle'}")
            if cell.border and cell.border.left and cell.border.left.style:
                st.append("border:1px solid #D9DEE7")
            span = merged.get((r, c))
            attrs = f" rowspan={span[0]} colspan={span[1]}" if span else ""
            v = "" if cell.value is None else html.escape(str(cell.value)).replace("\n", "<br>")
            if cell.hyperlink:
                v = f"<u style='color:#2563EB'>{v}</u>"
            out.append(f"<td{attrs} style='{';'.join(st)}'>{v}</td>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


b = cdp.connect(9333)
ctx = b.contexts[0]
for ws in wb.worksheets:
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;font-family:'Apple SD Gothic Neo','Malgun Gothic',sans-serif;background:#fff}}
.tabs{{display:flex;gap:2px;padding:6px 8px 0;background:#E8EAED;font-size:13px}}
.tabs span{{padding:5px 14px;background:#F6F7F9;border-radius:6px 6px 0 0;color:#555}}
.tabs span.on{{background:#fff;color:#1E7B34;font-weight:700}}
table{{border-collapse:collapse;table-layout:fixed}}
th{{background:#F1F3F5;color:#777;font-weight:400;font-size:11px;border:1px solid #E3E5E8}}
td{{padding:3px 6px;font-size:13px;overflow:hidden;white-space:normal;line-height:1.35}}
</style></head><body><div class="tabs">{''.join(f"<span class='{'on' if s.title == ws.title else ''}'>{s.title}</span>" for s in wb.worksheets)}</div>{sheet_html(ws)}</body></html>"""
    tmp = os.path.join(tempfile.gettempdir(), f"xlsx_prev_{ws.title}.html")
    open(tmp, "w", encoding="utf-8").write(page)
    pg = ctx.new_page()
    pg.send("Emulation.setDeviceMetricsOverride", {"width": 1600, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
    pg.goto("file://" + tmp, wait_until="load")
    time.sleep(0.8)
    hgt = pg.evaluate("() => document.body.scrollHeight")
    pg.send("Emulation.setDeviceMetricsOverride", {"width": 1600, "height": min(int(hgt) + 10, 4000), "deviceScaleFactor": 1, "mobile": False})
    time.sleep(0.3)
    data = pg.send("Page.captureScreenshot", {"format": "png"})["data"]
    out = f"{prefix}_{ws.title}.png"
    open(out, "wb").write(base64.b64decode(data))
    pg.close()
    print("saved", out)
b.close()
