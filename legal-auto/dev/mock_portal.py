# -*- coding: utf-8 -*-
"""가짜 관리 사이트 (시험용) — 사용자가 보낸 캡처의 흐름을 흉내 낸다.

  /collect/file?debtorId=채무자키           이미지 화면: 파일 목록 + 다운로드 버튼
  /legal?debtorId=..&caseId=법조치키     법조치 화면: 위쪽에 결재상태 [저장](함정), 아래 파일 영역, 맨 아래 채권계산서
  /pop/calc?lk=..                                  계산서 팝업: 왼쪽 계산서(합계), 오른쪽 파일명 + 저장 + 닫기

  python dev/mock_portal.py [포트]    (기본 18765)
"""
import base64
import html
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEBTORS = {}   # 채무자키 → {"name", "files": [파일이름]}
CASES = {}     # 법조치키 → {"amt", "calc_amt", "files": [{"name", "gub", "saved"}]}
LOCK = threading.Lock()
OPT = {"custom": False, "fade": 0}   # fade: 고른 뒤 목록이 사라지기까지 남는 ms (실제 MUI 처럼 닫히는 동안 눌림) · True = 실제 관리 사이트처럼 끌어올리는 드롭다운(MUI 식, mousedown 에 열림)
GUB = ["선택", "원인서류", "양수도계약서", "양도통지서", "서증", "채권계산서", "위임서류", "초본"]
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n" + b" " * 400


def setup(fixture):
    OPT["custom"] = bool(fixture.get("custom"))
    OPT["fade"] = int(fixture.get("fade") or 0)
    DEBTORS.clear()
    CASES.clear()
    DEBTORS.update(fixture.get("debtors", {}))
    for lk, c in fixture.get("cases", {}).items():
        CASES[lk] = {"amt": c["amt"], "calc_amt": c.get("calc_amt", c["amt"]),
                     "files": [{"name": n, "gub": g, "saved": True} for n, g in c.get("files", [["위임서류.pdf", "위임서류"], ["초본.pdf", "초본"]])]}


def page(title, body, script=""):
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font:13px sans-serif}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:4px 8px}}
.btn{{background:#1d6fd6;color:#fff;border:0;padding:3px 10px;border-radius:3px;cursor:pointer}}</style></head>
<body>{body}<script>{script}</script></body></html>""".encode("utf-8")


def collect_page(dk):
    d = DEBTORS.get(dk)
    rows = ""
    for i, f in enumerate((d or {}).get("files", [])):
        rows += (f"<tr><td>{i+1}</td><td><span class='fn'>{html.escape(f)}</span></td><td>2026-11-20</td>"
                 f"<td><button class='btn' onclick=\"location.href='/dl?dk={dk}&i={i}'\">다운로드</button></td></tr>")
    return page("이미지", f"<h3>이미지 · {dk}</h3><table><tr><th>No</th><th>파일명</th><th>등록일</th><th></th></tr>{rows}</table>")


MUI_JS = r"""
// MUI 처럼: 칸을 mousedown 해야 목록이 body 끝에 뜸. 스크립트 click() 으로는 안 열림
function muiOpen(trig){
  document.querySelectorAll('.MuiPopover-root').forEach(x=>{ if(!x.dataset.closing) x.remove(); });  // 닫히는 중인 다른 목록은 남음
  const opts=JSON.parse(trig.dataset.opts), r=trig.getBoundingClientRect();
  const pop=document.createElement('div'); pop.className='MuiPopover-root'; pop.setAttribute('role','presentation');
  pop.innerHTML='<div class="MuiPaper-root" style="position:absolute;background:#fff;border:1px solid #999;left:'+(r.left+scrollX)+'px;top:'+(r.bottom+scrollY)+'px"><ul class="MuiMenu-list" role="listbox"></ul></div>';
  for(const o of opts){const li=document.createElement('li');li.className='MuiMenuItem-root';li.setAttribute('role','option');li.textContent=o;li.style.padding='4px 12px';li.style.cursor='pointer';
    li.onclick=()=>{trig.textContent=o;trig.nextElementSibling.value=String(opts.indexOf(o));
      if(window.FADE){pop.dataset.closing='1';setTimeout(()=>pop.remove(),window.FADE)}else pop.remove();};pop.querySelector('ul').appendChild(li)}
  document.body.appendChild(pop);
}
document.addEventListener('mousedown',e=>{const t=e.target.closest('.MuiSelect-select');if(t){e.preventDefault();muiOpen(t)}});
function selVal(box){const s=box.querySelector('select');if(s)return s.value;
  const t=box.querySelector('.MuiSelect-select'), v=box.querySelector('.mui-val').value;return v===''?t.textContent:JSON.parse(t.dataset.opts)[+v]}
"""


def dd(cls, opts, cur):
    if OPT["custom"]:
        return (f"<span class='MuiInputBase-root' style='position:relative;display:inline-block;min-width:110px;border:1px solid #888;padding:3px 8px'>"
                f"<div class='MuiSelect-select {cls}' role='combobox' aria-haspopup='listbox' tabindex='0' "
                f"data-opts='{html.escape(json.dumps(opts, ensure_ascii=False))}'>{html.escape(cur)}</div>"
                f"<input aria-hidden='true' tabindex='-1' class='MuiSelect-nativeInput mui-val' value='{opts.index(cur) if cur in opts else ''}' "
                f"style='position:absolute;opacity:0;pointer-events:none;width:100%;left:0;bottom:0'>"
                f"<svg class='MuiSvgIcon-root MuiSelect-icon' width='12' height='12' style='pointer-events:none'><path d='M1 3l5 5 5-5'/></svg></span>")
    o = "".join(f"<option {'selected' if g == cur else ''}>{g}</option>" for g in opts)
    return f"<select class='{cls}'>{o}</select>"


def legal_page(dk, lk):
    c = CASES.get(lk)
    if not c:
        return page("없음", "<p>법조치 정보가 없습니다</p>")
    rows = ""
    for f in c["files"]:
        rows += (f"<tr data-saved='{1 if f['saved'] else 0}'><td><input type=checkbox></td><td>{html.escape(f['name'])}</td>"
                 f"<td><button class='btn'>미리보기</button><button class='btn'>다운로드</button></td><td>2026-12-03</td>"
                 f"<td class='gcell'>{dd('gub', GUB, f['gub'])}</td></tr>")
    body = f"""
<h3>법조치: {lk}</h3>
<table><tr><th>신청원금</th><td>1,993,630</td><th>신청합계</th><td>{c['amt']:,}</td></tr></table>
<p>결재상태 <select><option>승인요청</option><option>승인</option></select> <button class='btn' onclick="alert('결재상태 저장됨');window.__wrong=1">저장</button></p>
<div style="height:300px"></div>
<div id="filebox"><b>파일</b>
 <button class='btn' id='addBtn'>파일추가</button> <button class='btn' id='saveBtn'>저장</button>
 <button class='btn'>선택 파일 삭제</button> <button class='btn'>선택다운로드</button>
 <input type="file" id="fi" multiple style="display:none">
 <table id="ft"><tr><th></th><th>파일명</th><th>보기</th><th>일자</th><th>파일구분</th></tr>{rows}</table>
</div>
<div style="height:200px"></div>
<div id="lcbox">채권계산서 : {dd('lc', ['법비용구분', '적용', '미적용', '매입당시금액'], '법비용구분')}
 <input type="date" value="2026-12-03"> <button class='btn' id='gen'>생성</button></div>"""
    script = f"""
const LK={json.dumps(lk)}, DK={json.dumps(dk)}, GUB={json.dumps(GUB)}, CUSTOM={json.dumps(OPT["custom"])}; window.FADE={OPT["fade"]};
{MUI_JS}
const pending=[];
document.getElementById('addBtn').onclick=()=>document.getElementById('fi').click();
document.getElementById('fi').onchange=e=>{{
  for(const f of e.target.files){{
    const tr=document.createElement('tr');tr.dataset.saved='0';
    tr.innerHTML='<td><input type=checkbox></td><td></td><td></td><td>2026-12-03</td><td class="gcell">'+(CUSTOM
      ? '<span class="MuiInputBase-root" style="display:inline-block;min-width:110px;border:1px solid #888;padding:3px 8px"><div class="MuiSelect-select gub" role="combobox" aria-haspopup="listbox" tabindex="0">선택</div><input aria-hidden="true" tabindex="-1" class="MuiSelect-nativeInput mui-val" value="" style="position:absolute;opacity:0;pointer-events:none;width:100%;left:0;bottom:0"><svg class="MuiSvgIcon-root MuiSelect-icon" width="12" height="12" style="pointer-events:none"><path d="M1 3l5 5 5-5"/></svg></span>'
      : '<select class="gub">'+GUB.map(g=>'<option>'+g+'</option>').join('')+'</select>')+'</td>';
    if(CUSTOM) tr.querySelector('.MuiSelect-select').dataset.opts=JSON.stringify(GUB);
    tr.children[1].textContent=f.name; document.getElementById('ft').appendChild(tr); pending.push([f,tr]);
  }}
}};
document.getElementById('saveBtn').onclick=async()=>{{
  const trs=[...document.querySelectorAll('#ft tr')].slice(1);
  if(trs.some(tr=>selVal(tr.querySelector('.gcell'))==='선택')){{alert('파일구분을 선택하세요');return}}
  const up=[];
  for(const [f,tr] of pending){{const b=await new Promise(r=>{{const fr=new FileReader();fr.onload=()=>r(fr.result.split(',')[1]);fr.readAsDataURL(f)}});
    up.push({{name:f.name,gub:selVal(tr.querySelector('.gcell')),data:b}})}}
  const gubs=trs.map(tr=>[tr.children[1].textContent,selVal(tr.querySelector('.gcell'))]);
  await fetch('/save?lk='+LK,{{method:'POST',body:JSON.stringify({{up,gubs}})}});
  alert('저장되었습니다'); location.reload();
}};
document.getElementById('gen').onclick=()=>{{
  if(selVal(document.getElementById('lcbox'))!=='미적용'){{alert('법비용구분을 선택하세요');return}}
  if(!CUSTOM){{window.open('/pop/calc?lk='+LK+'&dk='+DK,'calc','width=1100,height=700');return}}
  const ov=document.createElement('div');ov.id='calcov';
  ov.style.cssText='position:fixed;left:0;top:0;right:0;bottom:0;background:rgba(0,0,0,.4)';
  ov.innerHTML='<iframe style="position:absolute;left:5%;top:5%;width:90%;height:90%;background:#fff;border:0" src="'+location.protocol+'//localhost:'+location.port+'/pop/calc?modal=1&lk='+LK+'&dk='+DK+'"></iframe>';
  document.body.appendChild(ov); document.title='채권 계산서';
}};
window.addEventListener('message',e=>{{
  if(e.data==='calcsaved'){{document.getElementById('calcov').remove();location.reload()}}
  if(e.data==='calcclose'){{document.getElementById('calcov').remove()}}
}});"""
    return page("법조치", body, script)


def calc_page(lk, modal=False):
    c = CASES[lk]
    a = c["calc_amt"]
    body = f"""<div style="display:flex;gap:20px"><div style="width:700px;border:1px solid #999;padding:20px">
<h2 style="text-align:center">채 권 계 산 서</h2>
<table><tr><th>계좌번호</th><th>대출과목</th><th>원금잔액</th><th>인수전이자잔액</th><th>합 계</th></tr>
<tr><td>1449715</td><td>신용카드</td><td>{a-1037348:,}</td><td>1,037,348</td><td>{a:,}</td></tr>
<tr><td colspan=4>합 계</td><td>{a:,}</td></tr></table></div>
<div><table><tr><th>파일명</th><td><input type="text" id="fn"></td><td><button class='btn' id='sv'>저장</button></td></tr></table>
<small>변경하지 않는 경우 입력하지 않고 그대로 저장해주세요.</small><br><button id='cl'>닫기</button></div></div>"""
    script = f"""
document.getElementById('sv').onclick=async()=>{{
  const n=document.getElementById('fn').value||{json.dumps(lk)};
  await fetch('/calcsave?lk={lk}&n='+encodeURIComponent(n),{{method:'POST'}});
  alert('저장되었습니다'); if(window.opener) window.opener.location.reload(); window.close();
}};
document.getElementById('cl').onclick=()=>window.close();"""
    if modal:   # 실제 관리 사이트처럼: 오른쪽 칸은 표가 아닌 div, 저장·닫기도 div
        body = body.replace("""<div><table><tr><th>파일명</th><td><input type="text" id="fn"></td><td><button class='btn' id='sv'>저장</button></td></tr></table>""",
                            """<div style="width:420px"><div style="display:flex;gap:8px;align-items:center"><div class="lab" style="background:#ddd;padding:4px 10px">파일명</div>
<div class="fld"><input type="text" id="fn"></div><div class="sv" id="sv" style="background:#1d4ed8;color:#fff;padding:4px 14px;cursor:pointer">저장</div></div>""")
        body = body.replace("<button id='cl'>닫기</button>", "<div id='cl' style='display:inline-block;border:1px solid #999;padding:3px 12px;cursor:pointer'>닫기</div>")
        script = f"""
document.getElementById('sv').addEventListener('click',async()=>{{
  const n=document.getElementById('fn').value||{json.dumps(lk)};
  await fetch('/calcsave?lk={lk}&n='+encodeURIComponent(n),{{method:'POST'}});
  alert('저장되었습니다'); parent.postMessage('calcsaved','*');
}});
document.getElementById('cl').addEventListener('click',()=>parent.postMessage('calcclose','*'));"""
    return page("채권계산서", body, script)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", extra=None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/collect/file":
            return self._send(collect_page(q.get("debtorId", "")))
        if u.path == "/legal":
            return self._send(legal_page(q.get("debtorId", ""), q.get("caseId", "")))
        if u.path == "/pop/calc":
            return self._send(calc_page(q.get("lk", ""), q.get("modal") == "1"))
        if u.path == "/dl":
            d = DEBTORS[q["dk"]]
            name = d["files"][int(q["i"])]
            from urllib.parse import quote
            return self._send(PDF, "application/pdf", {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
        if u.path == "/state":
            return self._send(json.dumps(CASES, ensure_ascii=False).encode("utf-8"), "application/json")
        self._send(page("관리 사이트", "<p>홈</p>"))

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        with LOCK:
            c = CASES[q["lk"]]
            if u.path == "/calcsave":
                c["files"].append({"name": q["n"] + ".pdf", "gub": "선택", "saved": False})
            elif u.path == "/save":
                req = json.loads(raw or b"{}")
                for f in req.get("up", []):
                    c["files"].append({"name": f["name"], "gub": f["gub"], "saved": True,
                                       "pdf": base64.b64decode(f["data"])[:5].decode("latin-1")})
                gmap = dict(req.get("gubs", []))
                for f in c["files"]:
                    if f["name"] in gmap:
                        f["gub"] = gmap[f["name"]]
                    f["saved"] = True
        self._send(b"{}", "application/json")


def serve(port=18765, fixture=None):
    if fixture:
        setup(fixture)
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 18765,
          {"debtors": {"1234567": {"name": "김민수", "files": ["김민수_1차 양도통지서.pdf", "김민수_2차 양도통지서.pdf"]}},
           "cases": {"168561": {"amt": 3030978}}})
    print("가짜 관리 사이트: http://127.0.0.1:18765/legal?debtorId=1234567&caseId=168561")
    threading.Event().wait()
