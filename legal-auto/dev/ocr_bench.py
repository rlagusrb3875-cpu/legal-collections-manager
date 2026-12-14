# -*- coding: utf-8 -*-
"""흐린 스캔본 OCR 시험 (개발용).

가짜 전산의 초본·정본(지어낸 값)을 그림으로 만들어 일부러 망가뜨린 뒤 (글자층 없는 이미지 PDF),
엔진이 성명·주민번호·바코드·독촉비용을 몇 개나 맞게 읽는지 센다.

  .venv/bin/python dev/ocr_bench.py            # 지금 엔진
  .venv/bin/python dev/ocr_bench.py --save     # 망가뜨린 PDF 를 dev/bench_pdfs 에 저장 (눈으로 확인용)
  BENCH_OCR=tesseract …                          # 엔진 바꾸기 (기본 rapid)
  BENCH_KINDS=흐림,둘다 … 1001 1002               # 종류·건 고르기

두 번째 표 = 실제 검수처럼 OCR 다시 보기(ocr_review)까지 돌린 판정
  바른 전산 : 전산 값 = 문서 값. 일치가 많을수록 손이 덜 감 (확인필요·불일치 = 사람이 봐야 하는 것)
  전산 오기 : 전산 값을 한 글자 틀리게. 여기서 「일치」가 나오면 오기를 놓친 것 (0 이어야 함)
망가뜨리는 종류
  옅음   : 글자가 회색으로 옅고 배경 무늬가 있는 스캔 (잉크가 연한 복사본)
  흐림   : 초점이 안 맞은 듯 뿌옇고 해상도가 낮은 스캔 (팩스·재스캔)
  둘다   : 옅음 + 흐림 + JPEG 압축
"""
import io
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("BENCH_ENGINE") or os.path.join(HERE, "..", "app", "core"))
sys.path.insert(0, HERE)

import fitz  # noqa: E402  (개발용 PDF 만들기)
from PIL import Image, ImageFilter  # noqa: E402

import mock_server as M  # noqa: E402
import engine as E  # noqa: E402


def degrade(img, kind, seed):
    rnd = random.Random(seed)
    g = img.convert("L")
    if kind.startswith("기울어짐"):
        ang = rnd.choice([-1, 1]) * rnd.uniform(1.5, 4.0)
        g = g.rotate(ang, resample=Image.BICUBIC, fillcolor=255)
        if kind == "기울어짐+흐림":
            w, h = g.size
            g = g.resize((int(w * 0.6), int(h * 0.6)), Image.BILINEAR).resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))
        return g
    if kind in ("옅음", "둘다"):
        # 잉크를 옅게 (검정 0 → 회색 150~175) + 연한 사선 무늬 배경
        lo = rnd.randint(150, 175)
        g = g.point(lambda p: int(lo + (p / 255) * (255 - lo)))
        w, h = g.size
        pat = Image.new("L", g.size, 255)
        px = pat.load()
        for y in range(0, h, 2):
            for x in range((y // 2) % 14, w, 14):
                px[x, y] = 222
        g = Image.fromarray(__import__("numpy").minimum(__import__("numpy").array(g), __import__("numpy").array(pat)))
    if kind in ("흐림", "둘다"):
        w, h = g.size
        g = g.resize((int(w * 0.55), int(h * 0.55)), Image.BILINEAR).resize((w, h), Image.BILINEAR)
        g = g.filter(ImageFilter.GaussianBlur(1.6))
    if kind == "둘다":
        buf = io.BytesIO()
        g.save(buf, "JPEG", quality=30)
        g = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    return g


def image_pdf(pdf_bytes, kind, seed, dpi=200):
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    out = fitz.open()
    for i, page in enumerate(src):
        pix = page.get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        g = degrade(img, kind, seed * 10 + i)
        buf = io.BytesIO()
        g.save(buf, "PNG")
        p = out.new_page(width=page.rect.width, height=page.rect.height)
        p.insert_image(p.rect, stream=buf.getvalue())
    return out.tobytes()


def digits(s):
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def score(kind_doc, parsed, c):
    """맞게 읽은 항목 수 / 전체"""
    ok = {}
    ok["성명"] = parsed.get("성명") == c["name"]
    ok["주민번호"] = digits(parsed.get("주민등록번호"))[:7] == digits(c["rrn"])[:7]
    if kind_doc == "정본":
        want = c.get("doc_barcode", c["barcode"])
        cands = parsed.get("바코드후보") or []
        if hasattr(E, "bc_match"):
            ok["바코드"] = any(E.bc_match(want, b, ocr=True)[0] for b in cands)
        else:  # 이번 수정 전 엔진: 숫자만 비교 (오히려 너그러움)
            ok["바코드"] = any(digits(b) == digits(want) for b in cands)
        ok["독촉비용"] = parsed.get("독촉비용") == E.to_int(c.get("doc_fee", c["fee"]))
        style, segs, adj = M.INTEREST.get(KEY[0], ("없음", [], {}))
        want_i = [] if style == "없음" or adj.get("jeongbon_none") else [int(int(digits(c["claim"])) * segs[0][0])]
        got_i = [x["원금"] for x in (parsed.get("이자조항") or [])][:1]
        ok["이자"] = got_i == want_i
    return ok


KEY = [None]
TIMES = {}  # 종류 → [(문서, 읽기 초, 다시 보기 초)]


def _typo(item, v):
    """전산 오기 흉내: 한 글자 바꾸기"""
    v = str(v)
    if item == "성명":
        return v[:-1] + ("수" if v[-1] != "수" else "민")
    i = max(i for i, ch in enumerate(v[:8] if item == "주민등록번호" else v) if ch.isdigit())
    return v[:i] + str((int(v[i]) + 3) % 10) + v[i + 1:]


def review_rows(cfg, doc, parsed, c, typo=None):
    scr = {"성명": c["name"], "주민등록번호": c["rrn"], "위변조바코드": c.get("doc_barcode", c["barcode"]),
           "독촉비용": c.get("doc_fee", c["fee"])}
    if typo:
        scr[typo] = _typo(typo, scr[typo])
    rows = []

    def add(it, dn, sv, dv, res):
        rows.append({"항목": it, "전산값": sv, "비교문서": dn, "문서값": dv, "결과": res[0], "비고": res[1]})
    add("성명", doc, scr["성명"], parsed.get("성명"), E.cmp_name(scr["성명"], parsed.get("성명"), parsed.get("_text", "")))
    add("주민등록번호", doc, scr["주민등록번호"], parsed.get("주민등록번호"), E.cmp_rrn(scr["주민등록번호"], parsed.get("주민등록번호")))
    if doc == "정본":
        cands = parsed.get("바코드후보") or []
        res, note, hit = E.cmp_barcode(scr["위변조바코드"], cands, ocr=bool(parsed.get("_ocr")))
        add("위변조바코드", "정본", scr["위변조바코드"], hit or ", ".join(cands[:3]), (res, note))
        s_cost, j = E.to_int(scr["독촉비용"]), parsed.get("독촉비용")
        res = E.cmp_amount(s_cost, j)
        if res[0] != E.OK and E.amount_seen(s_cost, parsed.get("독촉비용후보", [])):
            res, j = (E.OK, "정본 독촉절차 비용 확인 (OCR 오인식 보정)"), s_cost
        add("독촉비용", "정본 독촉절차비용", scr["독촉비용"], j, res)
    if hasattr(E, "ocr_review"):
        E.ocr_review(rows, {doc: parsed}, cfg)
    return rows


def main():
    cfg = E.load_config()
    cfg.update(ocr_engine=os.environ.get("BENCH_OCR", "rapid"), tesseract_cmd="/opt/homebrew/bin/tesseract")
    if os.environ.get("BENCH_WIN"):   # Mac 에는 Windows OCR 이 없음 → 세 번째 읽기를 다른 엔진(예: tesseract)으로 흉내 (다수결 시험)
        E.OCR_ENGINES["windows"] = E.OCR_ENGINES[os.environ["BENCH_WIN"]]
        E._OCR.setdefault("failed", {}).pop("windows", None)
        print("세 번째 읽기 = " + os.environ["BENCH_WIN"] + " (Windows OCR 대신)", flush=True)
    if os.environ.get("BENCH_MAJ") == "0":
        cfg["ocr_majority"] = False
    review = {}  # (모드, 종류) → {결과: 수}
    misses = []
    save = "--save" in sys.argv
    keys = [a for a in sys.argv[1:] if a.isdigit()] or list(M.CASES)[:8]
    kinds = [x for x in os.environ.get("BENCH_KINDS", "원본,옅음,흐림,둘다,기울어짐,기울어짐+흐림").split(",")]
    outdir = os.path.join(HERE, "bench_pdfs")
    os.makedirs(outdir, exist_ok=True)
    total, hit, t0 = {}, {}, time.time()
    for k in keys:
        c = M.CASES[k]
        KEY[0] = k
        for kind in kinds:
            for doc, make in (("초본", M.chobon), ("정본", M.jeongbon)):
                pdf = image_pdf(make(c), kind, int(k))
                if save:
                    open(os.path.join(outdir, f"{k}_{doc}_{kind}.pdf"), "wb").write(pdf)
                expect = {"성명": c["name"], "주민등록번호": c["rrn"], "위변조바코드": c["barcode"]}
                t_read = time.time()
                try:
                    _, parsed, methods = E.read_doc(pdf, doc, cfg, expect=expect) if "expect" in E.read_doc.__code__.co_varnames \
                        else E.read_doc(pdf, doc, cfg)
                except Exception as e:
                    parsed, methods = {}, [f"실패 {e}"]
                t_read = time.time() - t_read
                if parsed:
                    t_rev = time.time()
                    rv = review_rows(cfg, doc, dict(parsed), c)
                    t_rev = time.time() - t_rev
                    TIMES.setdefault(kind, []).append((doc, t_read, t_rev))
                    for r in rv:
                        review.setdefault(("바른 전산", kind), {}).setdefault(r["결과"], 0)
                        review[("바른 전산", kind)][r["결과"]] += 1
                        if r["결과"] != E.OK:
                            print(f"    · {r['항목']} {r['결과']}: {r['비고'][:110]}", flush=True)
                    for item in ("성명", "주민등록번호") + (("위변조바코드", "독촉비용") if doc == "정본" else ()):
                        rt = next(r for r in review_rows(cfg, doc, dict(parsed), c, typo=item) if r["항목"] == item)
                        review.setdefault(("전산 오기", kind), {}).setdefault(rt["결과"], 0)
                        review[("전산 오기", kind)][rt["결과"]] += 1
                        if rt["결과"] == E.OK:
                            misses.append(f"{k} {doc} {kind} {item}: {rt['비고']}")
                for item, good in score(doc, parsed, c).items():
                    key = (kind, item)
                    total[key] = total.get(key, 0) + 1
                    hit[key] = hit.get(key, 0) + int(good)
                print(f"{k} {doc} {kind}: " + " ".join(f"{i}{'○' if g else '✕'}" for i, g in score(doc, parsed, c).items())
                      + f"  [{','.join(methods)[:90]}]", flush=True)
    print(f"\n== 결과 ({len(keys)}건 × 3종, {time.time() - t0:.0f}초) ==")
    items = ["성명", "주민번호", "바코드", "독촉비용", "이자"]
    print("        " + "  ".join(f"{i:>6}" for i in items) + "    합계")
    for kind in kinds:
        row, th, tt = [], 0, 0
        for i in items:
            n, h = total.get((kind, i), 0), hit.get((kind, i), 0)
            th, tt = th + h, tt + n
            row.append(f"{h:>2}/{n:<3}" if n else "   -  ")
        print(f"{kind:<6}  " + "  ".join(row) + f"  {th}/{tt} ({th / max(tt, 1) * 100:.0f}%)")
    if review:
        print("\n== 검수 판정 (OCR 다시 보기 포함) ==")
        for mode in ("바른 전산", "전산 오기"):
            print(f"[{mode}]" + ("  일치가 많을수록 좋음" if mode == "바른 전산" else "  일치 = 오기를 놓침 (0 이어야 함)"))
            for kind in kinds:
                d = review.get((mode, kind), {})
                print(f"  {kind:<8} 일치 {d.get(E.OK, 0):>3} · 확인필요 {d.get(E.CHK, 0):>3} · 불일치 {d.get(E.NG, 0):>3}")
        print("놓친 오기:", len(misses))
        print("\n== 시간 (한 건 = 초본 + 정본, 이 PC 기준) ==")
        for kind in kinds:
            ts = TIMES.get(kind, [])
            n = max(len(ts) / 2, 1)
            rd, rv = sum(t[1] for t in ts) / n, sum(t[2] for t in ts) / n
            print(f"  {kind:<8} 읽기 {rd:5.1f}초 + OCR 다시 보기 {rv:4.1f}초 = {rd + rv:5.1f}초/건")
        for m in misses:
            print("  ", m)


if __name__ == "__main__":
    main()
