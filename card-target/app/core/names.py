# -*- coding: utf-8 -*-
"""기관 이름 맞추기 — KCB 기관 이름과 압류 신청서의 제3채무자 이름이 같은 회사인지.

1) 겉 글 지우기: 띄어쓰기, (주)·㈜·주식회사, 괄호 안 글(대표이사·본점·구 이름), 「대표이사 ○○○」
2) 이름표: 한 줄 = 「대표 이름 = 다른 이름, 다른 이름 …」. 같은 줄에 있으면 같은 회사.
   예) 농협은행 = NH농협카드, 농협카드  (농협 카드는 농협은행이 내므로 제3채무자는 농협은행)
이름표에 없으면 지운 뒤 글자가 똑같을 때만 같은 회사로 본다 (「신한」만으로 신한카드·신한은행을 묶지 않음).
"""
import re

DEFAULT_TABLE = """# 한 줄에 한 회사: 대표 이름 = 다른 이름, 다른 이름
# 대표 이름이 결과 엑셀 「제3채무자」 칸에 나옵니다. 띄어쓰기·(주)·주식회사·(카드)는 신경 쓰지 않아도 됩니다.
# 신청서 제3채무자 「대한민국」(괄호 없음 · 소관 우정사업본부)은 우체국 예금으로 저절로 맞춥니다. 「대한민국(소관:○○세무서)」 등은 아님.
# 「○○농업협동조합」 = 「○○농협」, 「○○수산업협동조합」 = 「○○수협」, 「○○신용협동조합」 = 「○○신협」은 저절로 맞춥니다.
신한카드 = 신한카드사, 엘지카드, LG카드
삼성카드 = 삼성카드사
현대카드 = 현대카드사
케이비국민카드 = KB국민카드, 국민카드, KB카드, 케이비카드
롯데카드 = 롯데카드사
우리카드 = 우리카드사
하나카드 = 하나카드사, 외환카드, 하나SK카드, 하나에스케이카드
비씨카드 = BC카드, 비씨, BC
농협은행 = NH농협은행, NH농협카드, 농협카드, 엔에이치농협은행, 엔에이치농협카드
한국씨티은행 = 씨티은행, 씨티카드, 한국씨티카드, 시티은행, 시티카드
수협은행 = Sh수협은행, 수협카드, 수협중앙회
아이엠뱅크 = iM뱅크, 대구은행, DGB대구은행, 아이엠뱅크(구대구은행), 대구은행카드
부산은행 = BNK부산은행, 부산은행카드
경남은행 = BNK경남은행, 경남은행카드
광주은행 = 광주은행카드
전북은행 = JB전북은행, 전북은행카드
제주은행 = 제주은행카드
중소기업은행 = 기업은행, IBK기업은행, IBK카드, 기업카드
한국산업은행 = 산업은행, KDB산업은행
케이뱅크 = K뱅크
카카오뱅크 = 카카오뱅크카드
토스뱅크 = 토스뱅크카드
우체국 = 우정사업본부, 우체국카드, 우정정보관리원, 우체국예금
새마을금고 = 새마을금고중앙회, MG새마을금고, 새마을금고카드
신협 = 신협중앙회, 신용협동조합중앙회, 신협카드
"""

# 예전 판 기본 이름표에만 있던 줄 — 사용자가 그때 「저장」해 파일에 남았어도 무시 (지금 기본값과 다르게 묶이지 않게)
OLD_DEFAULT_LINES = {
    "새마을금고중앙회 = MG새마을금고, 새마을금고카드",
    "신협중앙회 = 신협, 신협카드",
    "우체국 = 우정사업본부, 우체국카드",
    "# 대표 이름이 결과 엑셀 「제3채무자」 칸에 나옵니다. 띄어쓰기·(주)·주식회사는 신경 쓰지 않아도 됩니다.",
}


def user_lines(text):
    """사용자 이름표 글에서 기본 이름표(지금 · 예전)와 같은 줄을 뺀 것 — 저장 · 읽기 모두 이것만"""
    base = {ln.strip() for ln in DEFAULT_TABLE.splitlines()} | OLD_DEFAULT_LINES
    return "\n".join(ln for ln in (text or "").splitlines() if ln.strip() and ln.strip() not in base)


_COOP = [("농업협동조합", "농협"), ("수산업협동조합", "수협"), ("축산업협동조합", "축협"), ("신용협동조합", "신협"),
         ("엽연초생산협동조합", "엽연초조합"), ("인삼협동조합", "인삼협")]
_CORP = re.compile(r"(주식회사|\(주\)|㈜|\(株\)|株式會社|유한회사|\(유\))")


def clean(name):
    """비교용 겉 글 지우기"""
    s = str(name or "")
    s = _CORP.sub("", s)
    for a, b in _COOP:
        s = s.replace(a, b)
    s = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", s)   # 괄호 안 (대표·본점·구 이름)
    s = re.sub(r"대표이사\s*\S+", "", s)
    s = re.sub(r"[\s·.,\-_/()\[\]（）【】]", "", s)
    return s.upper()


def parse_table(text):
    """이름표 글 → {지운 이름: 대표 이름}, 잘못된 줄 목록"""
    out, bad = {}, []
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            bad.append(n)
            continue
        head, rest = line.split("=", 1)
        rep = head.strip()
        if not clean(rep):
            bad.append(n)
            continue
        for nm in [rep] + [x for x in re.split(r"[,，]", rest)]:
            # 괄호 이름 그대로(「아이엠뱅크(구대구은행)」)도, 괄호를 지운 이름도 같은 회사로
            for k in {clean(nm), re.sub(r"[\s·.,\-_/()（）]", "", str(nm)).upper()}:
                if k:
                    out[k] = rep
    return out, bad


class Matcher:
    def __init__(self, table_text=DEFAULT_TABLE):
        self.map, self.bad = parse_table(table_text)

    def key(self, name):
        """같은 회사면 같은 값 (이름표 대표 이름 또는 지운 글)"""
        # 제3채무자 「대한민국」 = 우체국 예금 (현업 확인). 괄호에 세무서 · 공소청 같은 다른 소관이 있으면 우체국 아님
        s = str(name or "")
        if re.sub(r"\s", "", s).startswith("대한민국"):
            inner = re.sub(r"\s", "", "".join(re.findall(r"[\(（]([^\)）]*)[\)）]", s)))
            if not inner or re.search(r"우정|우체국", inner):
                return self.key("우체국")
            return "대한민국(" + re.sub(r"^소관[:：]?", "", inner) + ")"
        raw = re.sub(r"[\s·.,\-_/()（）]", "", str(name or "")).upper()
        if raw in self.map:
            return self.map[raw]
        c = clean(name)
        return self.map.get(c, c)

    def known(self, name):
        raw = re.sub(r"[\s·.,\-_/()（）]", "", str(name or "")).upper()
        return raw in self.map or clean(name) in self.map

    def display(self, name):
        k = self.key(name)
        return k if self.known(name) else str(name or "").strip()

    def nearest(self, name, cutoff=0.75):
        """OCR 오독 바로잡기: 이름표에 없는 이름이 이름표 이름과 한두 글자만 다르면 그 대표 이름 (없으면 None)"""
        import difflib
        c = clean(name)
        if not c or self.known(name) or len(c) < 3:
            return None
        best = difflib.get_close_matches(c, list(self.map), n=1, cutoff=cutoff)
        if not best:
            return None
        k = best[0]
        if len(k) != len(c) or sum(1 for x, y in zip(k, c) if x != y) > max(1, len(c) // 5):
            return None     # 같은 길이에서 한두 글자 다를 때만 (다른 회사로 바꾸지 않게)
        return self.map[k]
