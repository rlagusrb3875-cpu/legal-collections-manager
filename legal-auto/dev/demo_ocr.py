# -*- coding: utf-8 -*-
"""시안용: 흐린·기울어진 스캔본 초본·정본을 실제 엔진(RapidOCR + OCR 다시 보기)으로 검수해 결과 묶음을 만든다.

demo_hub.py 가 불러 쓴다. 지어낸 값(dev/mock_server.py)만 쓰고, 한 번 만든 결과는 <임시폴더>/ocr_demo.json 에 저장해 다시 씀.
Mac 에는 Windows OCR 이 없어서, 시안에서는 「Windows OCR」 자리에 Tesseract 를 대신 넣는다 (이름에 그렇게 표시).
"""
import json
import time
from pathlib import Path

import engine as E
import mock_server as M
import ocr_bench as B


def _windows_stand_in():
    """Mac 시안용: Windows OCR 대신 Tesseract (낱말마다 조각)"""
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = "/opt/homebrew/bin/tesseract"

    def run(img, cfg):
        d = pytesseract.image_to_data(img, lang="kor+eng", config="--psm 6", output_type=pytesseract.Output.DICT)
        segs = [(d["left"][i], d["top"][i], d["left"][i] + d["width"][i], d["top"][i] + d["height"][i], t.strip(), None)
                for i, t in enumerate(d["text"]) if t.strip()]
        return E._ocr_text(segs)
    E.OCR_ENGINES["windows"] = run
    E.OCR_NAMES["windows"] = "Windows OCR(시안: Tesseract 대신)"


def _screen(c):
    return {"성명": c["name"], "주민등록번호": c["rrn"], "초본주소": c["addr"], "위변조바코드": c["barcode"],
            "관할법원": c["court"], "청구금액": c["claim"], "독촉비용": c["fee"], "총청구금액": c["total"],
            "신청원금": c["principal"], "신청합계": c["sum_"], "청구내용": c["content"], "집행권원서류명": c["doc"] or "",
            "승인요청일": c["req"], "제3채무자목록": [t[0] for t in c["thirds"]]}


def _bad_check_digit(r):
    d = r[:-1] + str((int(r[-1]) + 4) % 10)
    return d


# (법조치키, mock 건, 초본 망가뜨림, 정본 망가뜨림, 바꿀 것, 설명)
SCENES = [
    ("168601", "1008", "흐림", "흐림", {}, "흐린 스캔 — RapidOCR 이 모두 높은 신뢰도로 읽어 정상"),
    ("168602", "1001", "둘다", "둘다", {}, "아주 나쁜 스캔(흐림+옅음+압축) — 신뢰도 낮은 값은 확인필요"),
    ("168603", "1004", "기울어짐+흐림", "옅음", {"screen_rrn_bad": True}, "전산 주민번호 끝자리 오기 — 검증번호로 잡음 (관할법원·이자 기산일 오류는 원래 시험용으로 넣어 둔 것)"),
    ("168604", "1005", "옅음", "흐림", {"doc_barcode_S": True}, "정본 바코드에 영문 S — 5로 접어야만 맞음"),
    ("168605", "1007", "흐림", "기울어짐", {"screen_name": "강서윤"}, "전산 성명 오기 — 다시 읽어도 다름"),
    ("168606", "1003", "원본", "기울어짐", {}, "기울어진 스캔 — 바로 세워 모두 일치"),
]


def build(cfg, cache_path):
    cache_path = Path(cache_path)
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    _windows_stand_in()
    cfg = dict(cfg, ocr_engine="rapid")
    out = []
    for key, mk, k_cho, k_jeong, tw, desc in SCENES:
        c = dict(M.CASES[mk])
        if tw.get("doc_barcode_S"):
            bc = c["barcode"]
            i = bc.index("5")
            c["doc_barcode"] = bc[:i] + "S" + bc[i + 1:]
        scr = _screen(c)
        if tw.get("screen_rrn_bad"):
            scr["주민등록번호"] = _bad_check_digit(c["rrn"])
        if tw.get("screen_name"):
            scr["성명"] = tw["screen_name"]
        t0 = time.time()
        parsed, docs = {}, {}
        for name, make, kind in (("초본", M.chobon, k_cho), ("정본", M.jeongbon, k_jeong)):
            pdf = B.image_pdf(make(c), kind, int(mk))
            _, parsed[name], methods = E.read_doc(pdf, name, cfg, expect=scr)
            docs[name] = f"스캔본({kind}) / {','.join(methods)}"
        rows = [{"항목": "법조치키", "전산값": key, "비교문서": "엑셀", "문서값": key, "결과": E.OK, "비고": ""}]
        rows += E.run_checks(scr, parsed["초본"], parsed["정본"], cfg)
        E.ocr_review(rows, parsed, cfg)
        res = {"key": key, "name": scr["성명"], "debtor_key": str(15500000 + int(mk)), "rows": rows, "docs": docs,
               "partial": E.partial_claim(scr, cfg), "checks": list(E.CHECK_IDS), "sec": round(time.time() - t0, 1),
               "time": {"초본": 0, "정본": 0}, "at": "2026-12-08 14:0" + key[-1] + ":00", "memo": f"[시안] {desc}"}
        res["status"] = E.result_status(res)
        out.append(res)
        print(f"시안 OCR {key} {res['status']} ({res['sec']}초) — {desc}", flush=True)
    cache_path.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
    return out
