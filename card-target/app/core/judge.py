# -*- coding: utf-8 -*-
"""판정 — 카드 한 장마다 「추가 검토 대상 / 기존 신청이력 있음 / 확인 필요」 (v1.2.0, 검토 의견 반영).

이 판정은 「자료로 확인되는 범위」만 말한다. 신청 이력이 있다고 실제 집행이 끝난 것은 아니고,
카드 개설정보만으로 예금 잔액이나 집행 가능성은 알 수 없다. 기관 이름 맞춤도 검토를 돕는 수단일 뿐
제3채무자의 법적 동일성을 보장하지 않는다.

규칙
  기존 신청이력 있음 : 개설일자 「뒤」에 낸 압류 신청 중 그 카드 기관을 제3채무자로 넣은 신청이 있음
  추가 검토 대상     : 원자료에 그 채무자가 있는데(신청이 있거나 「없음」 줄) 개설 뒤 그 기관 신청이 없음
  확인 필요          : 자료만으로 정할 수 없음
     · 압류 원자료를 안 넣음 / 원자료에 그 채무자가 없음 (이력이 없는 건지 빠진 건지 모름)
     · 원자료에서 그 채무자 줄을 일부 못 읽음
     · 개설일과 같은 날 신청, 개설일이 월까지만 있음, 그림 PDF(OCR) 글자를 고쳤거나 흐리게 읽음
기관: 제3채무자 = 기관1 (현업 확인).
      단, 기관2가 지역농협 · 개별 새마을금고 · 단위 신협 · 지역 수협처럼 별도 법인이면 제3채무자 = 기관2 (현업 확인).
      압류 대상은 카드가 아니라 연결된 예금 계좌이고, 그 계좌는 기관2에 있기 때문. 기관2 이름으로 낸 신청만 진행으로 보고,
      기관1(농협은행 등)만 넣은 신청은 기관2 예금에 미치지 않으므로 추가 검토 대상(비고 「기존 신청은 ○○만」).
"""
import calendar
import re

OCR_LOW = 0.9   # 그림 PDF 를 OCR 로 읽은 줄 중 이보다 낮으면 「확인」
CATEGORY = {"카드", "카드사", "신용카드사", "은행", "캐피탈", "캐피탈사", "증권", "증권사", "저축은행", "상호금융",
            "보험", "보험사", "기타", "업권", "여신금융", "여전사", "백화점", "유통"}


def debtor_key_of(filename):
    """PDF 파일 이름 → 채무자키 (확장자·「 (1)」 같은 꼬리는 뗌)"""
    stem = re.sub(r"\.pdf$", "", str(filename).rsplit("/", 1)[-1].rsplit("\\", 1)[-1], flags=re.I).strip()
    m = re.match(r"^([0-9A-Za-z\-]+)", stem)
    return m.group(1) if m else stem


def _k(key):
    """채무자키 비교용 (엑셀이 앞 0을 지운 경우까지)"""
    s = str(key or "").strip()
    return s.lstrip("0") or s


def _cmp_date(card):
    d = card["개설일자"]
    if card.get("개설정밀도") == "month":
        y, m = map(int, d.split("-")[:2])
        return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"
    return d


def _parts(card):
    """제3채무자로 볼 기관 = 기관1 (현업 결정: 「농협은행으로 봐야 해, 세부 기관명은 필요 없어」).
    기관1 이 「카드사」 · 「은행」 같은 업권 이름뿐이거나 비었을 때만 기관2."""
    a, b = card.get("기관1", "").strip(), card.get("기관2", "").strip()
    if a and re.sub(r"\s", "", a) not in CATEGORY:
        return a
    return b or a


def _branch(card):
    """기관1 을 제3채무자로 쓸 때의 기관2 (동부산농협 · 기장새마을금고 같은 세부 기관) — 예전 신청에 이 이름을 넣었어도 진행한 것으로 봄"""
    a, b = card.get("기관1", "").strip(), card.get("기관2", "").strip()
    return b if b and _parts(card) == a and b != a else ""


LOCAL_SUFFIX = re.compile(r"(농협|축협|수협|신협|새마을금고|산림조합|인삼협|엽연초조합)$")
CENTRAL = {"농협", "축협", "수협", "신협", "새마을금고", "산림조합", "인삼협", "엽연초조합",
           "NH농협", "MG새마을금고", "엔에이치농협", "엠지새마을금고"}


def is_local_coop(name):
    """지역농협 · 개별 새마을금고 · 단위 조합처럼 중앙회 · 은행과 별도 법인인 기관 (남동농협, 기장새마을금고 …)"""
    from core.names import clean
    c = clean(name)
    return bool(c) and bool(LOCAL_SUFFIX.search(c)) and c not in CENTRAL and not c.endswith("중앙회")


def third_party_name(card, matcher):
    """결과에 적을 제3채무자 이름 (이름표에 있으면 대표 이름, 「(카드)」 꼬리는 뗌).
    기관2가 지역 조합 · 금고면 기관2 (현업 확인)"""
    b = _branch(card)
    x = b if b and is_local_coop(b) else _parts(card)
    if matcher.known(x):
        return matcher.display(x)
    return re.sub(r"\s*\(카드\)\s*$", "", x)


NEW, HAS, CHECK = "추가 검토 대상", "기존 신청이력 있음", "확인 필요"
ORDER = {NEW: 0, CHECK: 1, HAS: 2}


def judge(pdfs, raw, matcher):
    """
    pdfs: {파일이름: extract_cards 결과}
    raw : read_seizures 결과 전체 ({"apps", "none", "bad_keys", …}) — 안 넣었으면 None
    → {"cards":[…], "targets":[…], "checks":[…], "unknown_names":[…], "stats":{…}}
    """
    seizure = (raw or {}).get("apps") or {}
    apps_by = {}
    for key, lst in seizure.items():
        apps_by.setdefault(_k(key), []).extend(lst)
    for lst in apps_by.values():
        lst.sort(key=lambda a: a["신청일자"])
    none_keys = {_k(k) for k in (raw or {}).get("none", [])}
    bad_keys = {_k(k) for k in (raw or {}).get("bad_keys", [])}

    cards, checks, unknown = [], [], {}
    seen_keys = set()
    for fname, res in sorted(pdfs.items()):
        key = debtor_key_of(fname)
        if _k(key) in seen_keys:
            checks.append({"채무자키": key, "구분": "PDF", "내용": f"같은 채무자키 PDF가 또 있음 ({fname}) — 둘 다 읽음"})
        seen_keys.add(_k(key))
        if res.get("problem"):
            checks.append({"채무자키": key, "구분": "PDF", "내용": f"{fname}: {res['problem']}"})
            continue
        apps = apps_by.get(_k(key), [])
        if raw is None:
            src = "원자료 없음"
        elif apps or _k(key) in none_keys:
            src = ""
        else:
            src = "원자료에 채무자 없음"
        for card in res.get("rows", []):
            fixed = ""
            if card.get("OCR"):     # 그림 PDF: 기관 이름 한두 글자 오독(새마울금고)을 이름표 이름으로
                for fld in ("기관1", "기관2"):
                    v = card.get(fld, "")
                    near = matcher.nearest(v) if v else None
                    if near:
                        fixed += f" · OCR 「{v}」→「{near}」로 고침"
                        card = dict(card, **{fld: near})
            name = third_party_name(card, matcher)
            ikeys = {matcher.key(_parts(card))} - {""}
            branch = _branch(card)
            bkey = matcher.key(branch) if branch else ""
            local = branch if branch and is_local_coop(branch) else ""
            x = _parts(card)
            major = matcher.display(x) if matcher.known(x) else re.sub(r"\s*\(카드\)\s*$", "", x)
            if not local and x and re.sub(r"\s", "", x) not in CATEGORY and not matcher.known(x):
                unknown.setdefault(x, set()).add(key)
            od = _cmp_date(card)

            def by_major(app):
                return any(matcher.key(t) in ikeys for t in app["제3채무자"])

            def by_branch(app):
                return bool(bkey) and any(matcher.key(t) == bkey for t in app["제3채무자"])

            after = [a for a in apps if a["신청일자"] > od]
            same = [a for a in apps if a["신청일자"] == od]
            notes, why = [], []
            if local:
                # 지역농협 · 개별 금고 · 조합(기관2)이 제3채무자 — 기관2 이름 신청만 진행으로 봄
                covered = [a for a in after if by_branch(a)]
                major_only = [a for a in after if by_major(a) and not by_branch(a)]
            else:
                covered = [a for a in after if by_major(a) or by_branch(a)]
                major_only = []
            prev = ""
            if src:
                verdict = CHECK
                notes.append(src)
                why.append("원자료를 안 넣어 신청 이력을 알 수 없음" if raw is None else
                           "원자료에 이 채무자가 없음 — 신청 이력이 없는 건지 자료가 빠진 건지 확인 (이력이 없으면 원자료에 「없음」 줄)")
            elif covered:
                verdict, prev = HAS, covered[0]["신청일자"]
                why.append(f"{prev} 신청에 포함 (개설 뒤 신청)")
            else:
                verdict = NEW
                if major_only:
                    notes.append(f"기존 신청은 {major}만")
                    why.append(f"{major_only[0]['신청일자']} 신청에 「{major}」만 있음 — 「{local}」은 별도 법인이라 그 예금에는 미치지 않음")
                if not apps:
                    why.append("원자료에 「신청 이력 없음」으로 적힌 채무자")
                elif not after:
                    why.append(f"개설 뒤 신청 없음 (마지막 신청 {apps[-1]['신청일자']})")
                else:
                    why.append("개설 뒤 신청(" + ", ".join(a["신청일자"] for a in after) + ")에 이 기관 없음")
            if verdict != HAS and not src:
                if same:
                    verdict = CHECK
                    notes.append("같은 날 신청 있음")
                    why.append("개설일과 같은 날 신청 있음")
                if card.get("개설정밀도") == "month":
                    verdict = CHECK
                    notes.append("개설 월만 있음")
                    why.append("개설일이 월까지만 있음")
            if _k(key) in bad_keys:
                verdict = CHECK
                notes.append("원자료 일부 못 읽음")
                why.append("원자료에서 이 채무자 줄 일부를 건너뜀 — 「확인 필요」 탭의 원자료 줄 확인")
            if fixed:
                verdict = CHECK
                notes.append("OCR 이름 고침")
                why.append(fixed.strip(" ·"))
            if card.get("OCR") and (card.get("신뢰도") or 1) < OCR_LOW:
                verdict = CHECK
                notes.append("OCR 확인")
                why.append(f"그림 PDF를 흐리게 읽음(신뢰도 {card.get('신뢰도'):.2f}) — PDF와 대조")
            cards.append({
                "채무자키": key, "파일": fname, "기관1": card.get("기관1", ""), "기관2": card.get("기관2", ""),
                "카드종류": card.get("카드종류", ""), "개설일자": card["개설일자"], "제3채무자": name,
                "판정": verdict, "검토 구분": verdict, "사유": " · ".join(why), "확인": "확인" if verdict == CHECK else "",
                "신청건수": len(apps), "기존 신청일": prev, "비고": ", ".join(dict.fromkeys(notes)),
                "마지막신청일": apps[-1]["신청일자"] if apps else "", "쪽": card.get("쪽"), "원문": card.get("원문", ""),
                "읽은 방법": "OCR" if card.get("OCR") else "글자",
            })

    # 채무자키 + 제3채무자 로 묶기 (같은 회사 카드 여러 장 → 한 줄)
    groups = {}
    for c in cards:
        if c["판정"] != NEW:
            continue
        g = groups.setdefault((c["채무자키"], matcher.key(c["제3채무자"]) or c["제3채무자"]), {
            "채무자키": c["채무자키"], "제3채무자": c["제3채무자"], "카드": [], "확인": ""})
        g["카드"].append(c)
        if c["확인"]:
            g["확인"] = "확인"
    targets = []
    for g in groups.values():
        cs = sorted(g["카드"], key=lambda c: c["개설일자"])
        targets.append({
            "채무자키": g["채무자키"], "제3채무자": g["제3채무자"],
            "기관1": cs[-1]["기관1"], "기관2": cs[-1]["기관2"],
            "카드종류": ", ".join(dict.fromkeys(c["카드종류"] for c in cs if c["카드종류"])),
            "개설일자": cs[-1]["개설일자"], "카드수": len(cs),
            "개설일자들": ", ".join(c["개설일자"] for c in cs),
            "사유": cs[-1]["사유"], "확인": g["확인"],
            "마지막신청일": cs[-1]["마지막신청일"], "신청건수": cs[-1]["신청건수"],
        })
    targets.sort(key=lambda t: (t["채무자키"], t["개설일자"]))

    stats = {
        "pdf": len(pdfs), "pdf_problem": sum(1 for r in pdfs.values() if r.get("problem")),
        "pdf_empty": sum(1 for r in pdfs.values() if not r.get("problem") and not r.get("rows")),
        "cards": len(cards), "target_cards": sum(1 for c in cards if c["판정"] == NEW),
        "has_cards": sum(1 for c in cards if c["판정"] == HAS), "check_cards": sum(1 for c in cards if c["판정"] == CHECK),
        "raw": raw is not None,
        "targets": len(targets), "debtors_with_target": len({t["채무자키"] for t in targets}),
        "checks": len(checks),
    }
    unknown_names = [{"기관 이름": n, "채무자키 예": ", ".join(sorted(ks)[:3]), "건수": len(ks)}
                     for n, ks in sorted(unknown.items(), key=lambda kv: -len(kv[1]))]
    return {"cards": cards, "targets": targets, "checks": checks, "unknown_names": unknown_names, "stats": stats}
