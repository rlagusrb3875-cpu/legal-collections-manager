# -*- coding: utf-8 -*-
"""글자 PDF → 그림만 있는 PDF (OCR 시험용).  python dev/make_image_pdf.py 원본.pdf 나갈.pdf [dpi] [흐림]"""
import sys
import pypdfium2 as pdfium
from PIL import ImageFilter

src, dst = sys.argv[1], sys.argv[2]
dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 150
blur = float(sys.argv[4]) if len(sys.argv) > 4 else 0
pdf = pdfium.PdfDocument(src)
imgs = []
for p in pdf:
    im = p.render(scale=dpi / 72).to_pil().convert("RGB")
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    imgs.append(im)
imgs[0].save(dst, save_all=True, append_images=imgs[1:], resolution=dpi)
