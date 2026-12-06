# -*- coding: utf-8 -*-
"""시안 화면 촬영 (개발용): 시험용 헤드리스 크롬(9333)으로 http://127.0.0.1:8778 (launch.json seizure-ui-v3) 을 찍는다. (v2.2 부터 ui_v3 가 정식 화면 app/ui)
  .venv/bin/python dev/shots.py r1        → dev/shots/r1_*.png
"""
import base64
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "core"))
import cdp  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else "shot"
OUT = os.path.join(HERE, "shots")
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:8778/index.html?mode=browser#"


def open_js(k):
    return f"""const td = document.querySelector('#tb tr[data-k="{k}"] td[data-c="1"]');
td.dispatchEvent(new MouseEvent('mousedown', {{bubbles: true}})); document.dispatchEvent(new MouseEvent('mouseup'));
td.click(); await new Promise(r => setTimeout(r, 800));"""


SCENES = [
    ("1_검수화면", "console", None, 1440, 900),
    ("2_상세", "console", open_js("1003"), 1440, 900),
    ("3_상세_조치완료", "console", open_js("1004") + "document.querySelector('#dBody').scrollTop = 1e9; await new Promise(r => setTimeout(r, 300));", 1440, 900),
    ("4_좁은창_상세", "console", open_js("1002"), 1280, 800),
    ("5_분석", "analysis", None, 1440, 900),
    ("7_등기부제외", "console", open_js("1003") + "document.querySelectorAll('#dBody details').forEach(d => d.open = true); await new Promise(r => setTimeout(r, 200)); const ea = document.querySelector('.excl-acts'); ea && ea.scrollIntoView({block: 'center'}); await new Promise(r => setTimeout(r, 300));", 1440, 900),
    ("8_검수항목펼침", "console", "document.querySelector('#btnChecks').click(); await new Promise(r => setTimeout(r, 400));", 1440, 900),
    ("9_설정_검수항목", "settings", "const el = document.getElementById('s-checks'); el.scrollIntoView({block: 'start'}); await new Promise(r => setTimeout(r, 300));", 1440, 900),
    ("10_검수시작메뉴", "console", "document.querySelector('#btnMore').click(); await new Promise(r => setTimeout(r, 400));", 1440, 900),
    ("11_실행기록", "history", None, 1440, 900),
    ("6_어둡게", "console", "document.documentElement.dataset.theme = 'dark'; await new Promise(r => setTimeout(r, 300));" + open_js("1006"), 1440, 900),
]
only = set(sys.argv[2:])

b = cdp.connect(9333)
ctx = b.contexts[0]
for name, hash_, js, w, h in SCENES:
    if only and name.split("_")[0] not in only:
        continue
    pg = ctx.new_page()
    pg.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
    pg.goto(BASE + hash_, wait_until="load")
    time.sleep(2)
    if js:
        pg.evaluate("async () => {" + js + "}")
        time.sleep(0.8)
    data = pg.send("Page.captureScreenshot", {"format": "png"})["data"]
    open(os.path.join(OUT, f"{TAG}_{name}.png"), "wb").write(base64.b64decode(data))
    pg.close()
    print("saved", f"{TAG}_{name}")
b.close()
