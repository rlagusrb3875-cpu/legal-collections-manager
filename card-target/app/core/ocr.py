# -*- coding: utf-8 -*-
"""그림으로 된 PDF 읽기 — RapidOCR (PP-OCRv5 한국어, ONNX). 법조치 자동화(legal_auto)와 같은 모델 · 같은 설정.

모델 두 개는 exe 안(app/core/ocr_models)에 넣어 인터넷 없이 돈다. 개발 PC 는 build/cache/ocr_models.
글자 방향 판별(cls)은 끈다 (합본에서 줄을 통째로 빠뜨리는 일이 있었음).
"""
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIRS = (os.path.join(HERE, "ocr_models"),
              os.path.join(HERE, "..", "..", "build", "cache", "ocr_models"))
REC_MODEL = "korean_PP-OCRv5_rec_mobile.onnx"
DET_MODEL = ("PP-OCRv6_det_small.onnx", "PP-OCRv6", "small")
SCALE = 3.0          # PDF 1pt → 3px (약 216dpi) — 작은 표 글자도 읽히게
_TL = threading.local()


def available():
    try:
        import rapidocr  # noqa: F401
        return any(os.path.exists(os.path.join(d, REC_MODEL)) for d in MODEL_DIRS)
    except Exception:
        return False


def _engine():
    if getattr(_TL, "rapid", None) is None:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
        ver = {v.value: v for v in OCRVersion}
        typ = {v.value: v for v in ModelType}
        mdir = next((d for d in MODEL_DIRS if os.path.exists(os.path.join(d, REC_MODEL))), None)
        p = {"Global.use_cls": False, "Global.log_level": "critical",
             "Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
             "Det.ocr_version": ver[DET_MODEL[1]], "Det.model_type": typ[DET_MODEL[2]]}
        if mdir:
            p["Rec.model_path"] = os.path.join(mdir, REC_MODEL)
            if os.path.exists(os.path.join(mdir, DET_MODEL[0])):
                p["Det.model_path"] = os.path.join(mdir, DET_MODEL[0])
        _TL.rapid = RapidOCR(params=p)
    return _TL.rapid


def page_segments(page):
    """pypdfium2 쪽 → 글 조각 [(x0, y0, x1, y1, 글, 신뢰도)] — 좌표는 PDF 점(pt), 위에서부터"""
    import numpy as np
    img = page.render(scale=SCALE).to_pil().convert("RGB")
    r = _engine()(np.array(img), use_det=True, use_cls=False, use_rec=True)
    out = []
    for box, txt, sc in zip(r.boxes if r.boxes is not None else [], r.txts or (), r.scores or ()):
        if not txt or not txt.strip():
            continue
        xs, ys = [float(q[0]) / SCALE for q in box], [float(q[1]) / SCALE for q in box]
        out.append((min(xs), min(ys), max(xs), max(ys), txt.strip(), float(sc)))
    return out
