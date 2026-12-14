# -*- coding: utf-8 -*-
"""그림 PDF(OCR) 시험 — 실제 KCB 모양 가짜 PDF 를 그림으로 바꿔(150dpi · 110dpi 흐림) 글자 PDF 와 같은 값이 나오는지.
  .venv/bin/python dev/test_ocr.py"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app")); sys.path.insert(0, HERE)
import make_samples
from core import kcb_pdf, judge, names

tmp = tempfile.mkdtemp(prefix="cardt_ocr_")
make_samples.sample_kcb(tmp)
src = os.path.join(tmp, "K600006.pdf")
want = [(c["제3채무자"], c["카드종류"], c["개설일자"]) for c in judge.judge({"K600006.pdf": kcb_pdf.extract_cards(src)}, None, names.Matcher())["cards"]]
assert len(want) == 7, want
bad = 0
for dpi, blur in ((150, 0.6), (110, 1.0), (200, 0)):
    out = os.path.join(tmp, f"img_{dpi}.pdf")
    subprocess.check_call([sys.executable, os.path.join(HERE, "make_image_pdf.py"), src, out, str(dpi), str(blur)])
    r = kcb_pdf.extract_cards(out)
    cards = judge.judge({"K600006.pdf": r}, None, names.Matcher())["cards"]
    got = [(c["제3채무자"], c["카드종류"], c["개설일자"]) for c in cards]
    ok = r.get("ocr") and got == want
    for c in cards:
        if "OCR" in c["사유"]:
            print("   고침:", c["사유"].split(" · ")[-1])
    bad += not ok
    print("통과" if ok else "틀림", f"{dpi}dpi 흐림{blur}", "" if ok else got)
print("틀림 0" if not bad else f"틀림 {bad}")
sys.exit(1 if bad else 0)
