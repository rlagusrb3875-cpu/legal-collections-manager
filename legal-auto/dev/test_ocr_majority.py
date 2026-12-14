"""OCR 다수결 (세 번 읽어 두 번 같으면 일치) — 사용자 사진 12-10 두 경우 + 오기를 놓치면 안 되는 경우
   python dev/test_ocr_majority.py"""
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["SEIZURE_DATA_DIR"] = tempfile.mkdtemp(prefix="sz_maj_")
sys.path.insert(0, str(ROOT / "app" / "core"))
import engine as E  # noqa: E402

fails = []
CFG = {"ocr_majority": True}


def case(label, kind, screen_v, orig_ok, orig_score, reads, expect):
    want = E._val_key(kind, screen_v)
    agree = [r for r in reads if (E._has_value(kind, r["text"], want) if kind != "date" else E.to_date(screen_v) in E._dates_in(r["text"]))]
    k = "digits" if kind == "date" else kind
    got = E.ocr_majority(orig_ok, {"eng": "rapid", "score": orig_score}, reads, agree, k, want if kind != "date" else None, 0.9, CFG)
    ok = bool(got) == expect
    print(("  ok  " if ok else "  XX  ") + f"{label} → {'일치(다수결)' if got else '다수결 아님'} {got or ''}")
    if not ok:
        fails.append(label)


R = lambda t, sc=0.99: {"eng": "rapid", "text": t, "score": sc}
W = lambda t: {"eng": "windows", "text": t, "score": None}
print("① 사용자 사진")
case("바코드 2B447: 처음·RapidOCR 다시 = 2B447, Windows = 28447", "barcode", "2026-0068003287-2B447", True, 0.99,
     [R("2026-0068003287-2B447"), W("2026-0068003287-28447")], True)
case("등기부 발급일 2026-11-27: RapidOCR 다시 '2026/1/27', Windows '길 2026/11/27'", "date", "2026-11-27", True, 1.0,
     [R("2026/1/27"), W("길 2026/11/27")], True)
print("② 오기를 놓치면 안 되는 경우")
case("전산 28447(오기) · 처음 2B447 · RapidOCR 다시 2B447 · Windows 28447", "barcode", "2026-0068003287-28447", False, 0.99,
     [R("2026-0068003287-2B447"), W("2026-0068003287-28447")], False)
case("RapidOCR 만 두 번 같고 Windows 는 숫자가 아예 다름 (헷갈리는 글자 아님)", "barcode", "2026-0068003287-2B447", True, 0.99,
     [R("2026-0068003287-2B447"), W("2026-0068003281-2B447")], False)
case("같다고 본 읽기의 신뢰도가 낮음", "barcode", "2026-0068003287-2B447", True, 0.99,
     [R("2026-0068003287-2B447", 0.7), W("2026-0068003287-28447")], False)
case("Windows OCR 없음 (두 번만 읽음) → 다수결 안 씀", "barcode", "2026-0068003287-2B447", True, 0.99,
     [R("2026-0068003287-28447")], False)
case("셋 다 다름", "date", "2026-11-27", True, 0.99, [R("2026/1/27"), W("2026/11/21")], False)
CFG["ocr_majority"] = False
case("설정에서 끄면 예전처럼", "barcode", "2026-0068003287-2B447", True, 0.99,
     [R("2026-0068003287-2B447"), W("2026-0068003287-28447")], False)
print(f"\n{'모두 통과' if not fails else f'실패 {len(fails)}개'}")
sys.exit(1 if fails else 0)
