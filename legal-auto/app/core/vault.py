# -*- coding: utf-8 -*-
"""계약서 보관함 — 양수도계약서 PDF 를 한 번 넣어 두고, 리스트의 매입정보(채권사·차수)로 맞춘다.

보관함 폴더:  <자료 폴더>\\계약서보관함\\*.pdf
꼬리표:       vault.json  {"files": {파일이름: {"co": 채권사, "rd": 차수}}, "alias": [[리스트 이름, 계약서 이름]],
                           "manual": {"채권사|차수": 파일이름}}
규칙 (시안과 같음)
  · 이름 비교는 (주)·주식회사·띄어쓰기·대소문자 무시, 04차 = 4차
  · 채권사·차수가 같은 파일이 하나면 그것
  · 그 채권사 파일이 하나뿐이고 차수가 없으면 그것
  · 애매하면 확인필요 (짐작하지 않음). 사람이 고른 것은 기억해서 다음부터 자동
"""
import json
import os
import re
import shutil
from pathlib import Path

from listfile import split_info


def norm_co(s):
    s = str(s or "")
    s = re.sub(r"\(\s*주\s*\)|㈜|주식회사", "", s)
    s = re.sub(r"[\s_\-·.,()\[\]]", "", s)
    return s.lower()


def guess_tags(filename):
    """파일 이름에서 채권사·차수 짐작: 'A카드 04차_자산양수도계약서.pdf' → ('A카드', '4')"""
    stem = Path(filename).stem
    # 'CRM1101(A카드).pdf' → 괄호 안 회사 이름
    m = re.match(r"(?i)\s*crm\s*\d+\s*[\(\[](.+?)[\)\]]\s*(.*)$", stem)
    if m:
        stem = (m.group(1) + " " + m.group(2)).strip()
    stem = re.sub(r"(?i)\bcrm\s*\d+\b", " ", stem)
    stem = re.sub(r"(자산)?양수도\s*계약서|채권\s*양수도|계약서", " ", stem)
    co, rd = split_info(stem)
    co = re.sub(r"[_\-\s]+", " ", co).strip()
    return co, rd


class Vault:
    def __init__(self, data_dir):
        self.dir = Path(data_dir) / "계약서보관함"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.meta_path = Path(data_dir) / "vault.json"
        self.meta = {"files": {}, "alias": [], "manual": {}}
        try:
            self.meta.update(json.loads(self.meta_path.read_text(encoding="utf-8")))
        except Exception:
            pass
        self.sync()

    def save(self):
        tmp = self.meta_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.meta, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.meta_path)

    def sync(self):
        """폴더에 직접 넣거나 지운 파일도 반영"""
        names = {p.name for p in self.dir.glob("*.pdf")} | {p.name for p in self.dir.glob("*.PDF")}
        files = self.meta["files"]
        changed = False
        for n in names - set(files):
            co, rd = guess_tags(n)
            files[n] = {"co": co, "rd": rd}
            changed = True
        for n in set(files) - names:
            files.pop(n)
            changed = True
        if changed:
            self.save()

    # ------------------------------------------------------------ 보기·고치기
    def view(self):
        self.sync()
        return {"dir": str(self.dir),
                "files": [{"f": n, "co": v.get("co", ""), "rd": v.get("rd", ""),
                           "size": (self.dir / n).stat().st_size if (self.dir / n).exists() else 0}
                          for n, v in sorted(self.meta["files"].items())],
                "alias": self.meta["alias"], "manual": self.meta["manual"]}

    def add(self, paths):
        added, skipped = [], []
        for p in paths:
            p = Path(p)
            if p.suffix.lower() != ".pdf" or not p.is_file():
                skipped.append(p.name)
                continue
            dest = self.dir / p.name
            shutil.copy2(p, dest)  # 원본은 그대로 두고 복사
            co, rd = guess_tags(p.name)
            self.meta["files"][p.name] = {"co": co, "rd": rd}
            added.append(p.name)
        self.save()
        return {"added": added, "skipped": skipped}

    def set_tags(self, f, co, rd):
        if f not in self.meta["files"]:
            raise ValueError("보관함에 없는 파일입니다")
        co = str(co or "").strip()
        rd = re.sub(r"\D", "", str(rd or ""))
        if not rd:   # 채권사 칸에 「A카드-1차」처럼 차수까지 적은 경우 나눠 둠
            c2, r2 = split_info(co)
            if r2 and c2:
                co, rd = c2, r2
        self.meta["files"][f] = {"co": str(co or "").strip(), "rd": str(int(rd)) if rd else ""}
        self.save()

    def remove(self, f):
        p = self.dir / f
        if p.exists():
            p.unlink()
        self.meta["files"].pop(f, None)
        self.meta["manual"] = {k: v for k, v in self.meta["manual"].items() if v != f}
        self.save()

    def add_alias(self, a, b):
        a, b = str(a).strip(), str(b).strip()
        if a and b and [a, b] not in self.meta["alias"]:
            self.meta["alias"].append([a, b])
            self.save()

    def remove_alias(self, i):
        if 0 <= i < len(self.meta["alias"]):
            self.meta["alias"].pop(i)
            self.save()

    def set_manual(self, co, rd, f):
        key = f"{norm_co(co)}|{rd or ''}"
        if f:
            self.meta["manual"][key] = f
        else:
            self.meta["manual"].pop(key, None)
        self.save()

    def path(self, f):
        return self.dir / f

    # ------------------------------------------------------------ 맞추기
    def _canon(self, co):
        c = norm_co(co)
        for a, b in self.meta["alias"]:
            if norm_co(a) == c:
                return norm_co(b)
        return c

    @staticmethod
    def _tag(v):
        """꼬리표 채권사 칸에 차수까지 적혀 있으면(A카드-1차, 차수 빈칸) 나눠서 비교"""
        co, rd = v.get("co", ""), v.get("rd", "") or ""
        c2, r2 = split_info(co)
        if r2 and c2 and (not rd or rd == r2):
            return {"co": c2, "rd": r2}
        return {"co": co, "rd": rd}

    def match(self, co, rd):
        """→ {"st": "ok"|"chk", "file", "why", "kind", "cand": [파일이름]}"""
        c, r = self._canon(co), (rd or "")
        label = co or "(매입정보 없음)"
        man = self.meta["manual"].get(f"{norm_co(co)}|{r}")
        if man and man in self.meta["files"]:
            return {"st": "ok", "file": man, "why": "보관함에서 사람이 지정"}
        if not c:
            return {"st": "chk", "why": "리스트에 매입정보가 비어 있음", "kind": "none", "cand": []}
        items = [(n, self._tag(v)) for n, v in self.meta["files"].items()]
        same = [(n, v) for n, v in items if v.get("co") and norm_co(v["co"]) == c]
        if r:
            hit = [n for n, v in same if v.get("rd") == r]
            if len(hit) == 1:
                return {"st": "ok", "file": hit[0], "why": "채권사·차수 일치"}
            if len(hit) > 1:
                return {"st": "chk", "why": f"{label} {r}차 계약서가 {len(hit)}개", "kind": "round", "cand": hit}
            no_r = [n for n, v in same if not v.get("rd")]
            if len(same) == 1 and len(no_r) == 1:
                return {"st": "ok", "file": no_r[0], "why": "차수 없는 계약서가 하나뿐"}
            if same:
                have = ", ".join(sorted({(v.get("rd") + "차") if v.get("rd") else "차수 없음" for _, v in same}))
                return {"st": "chk", "why": f"보관함에 {label} {r}차가 없음 (있는 차수: {have})", "kind": "round",
                        "cand": [n for n, _ in same]}
        else:
            if len(same) == 1:
                return {"st": "ok", "file": same[0][0], "why": "그 채권사 계약서가 하나뿐"}
            if len(same) > 1:
                return {"st": "chk", "why": f"매입정보에 차수가 없어 후보 {len(same)}개", "kind": "round",
                        "cand": [n for n, _ in same]}
        sim = [n for n, v in items if v.get("co") and (norm_co(v["co"]) in c or c in norm_co(v["co"]))]
        if sim:
            names = sorted({(self._tag(self.meta["files"][n])["co"] + (" " + self._tag(self.meta["files"][n])["rd"] + "차" if self._tag(self.meta["files"][n])["rd"] else "")) for n in sim})
            return {"st": "chk", "why": f"이름이 다름 — 비슷한 이름: {', '.join(names)}", "kind": "name", "cand": sim}
        return {"st": "chk", "why": "보관함에 이 회사 계약서가 없음", "kind": "none", "cand": []}
