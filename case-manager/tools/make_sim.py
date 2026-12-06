# -*- coding: utf-8 -*-
"""시뮬레이션용 HTML 하나 만들기 — 실제 프로그램 코드를 브라우저 안 파이썬(Pyodide)에서 시연 자료로 돌린다.

    python tools/make_sim.py            → dist/종합관리_시뮬레이션.html (+ recovery.html · tdb.html)
    python tools/make_sim.py --out docs/demo   → 웹에 올릴 판 (docs/demo/index.html)

- 화면(app/ui)과 기능 코드(app/*.py, app/core, app/data)를 그대로 넣는다. 고친 코드를 다시 반영하려면 이 파일을 다시 실행.
- 처음 열 때 Pyodide(브라우저용 파이썬)를 인터넷(cdn.jsdelivr.net)에서 받는다. 법원 사이트에는 접속하지 않는다.
- 자료는 브라우저 메모리에만 있고 새로 고치면 처음 시연 상태로 돌아간다.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def sources():
    out = {}
    for base, dirs, files in os.walk(APP):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "ui", ".claude")]
        for f in files:
            if f.endswith((".py", ".json")) and f != "main.py":
                full = os.path.join(base, f)
                out[os.path.relpath(full, APP).replace(os.sep, "/")] = read(full)
    return out


BOOT_PY = r'''
import json, os, sys
for p, c in json.loads(SRC).items():
    full = "/sim/app/" + p
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(c)
sys.path.insert(0, "/sim/app")
os.environ["LOCALAPPDATA"] = "/sim/local"
os.environ["USERNAME"] = "시연"
os.makedirs(os.path.expanduser("~/Desktop"), exist_ok=True)

import base64, shutil
import traceback
import js
from bridge import Bridge
from demo import install, install_forms
from core import forms as FM
import form_sample

# 브라우저 안에는 PDF 부품(pdfium·reportlab)이 없다 → 견본 양식의 그림·칸은 미리 만들어 넣은 것을 쓴다
SIMF = json.loads(SIMFORM)


def _sample_make(path):
    with open(path, "wb") as f:
        f.write(base64.b64decode(SIMF["pdf"]))
    return path


def _tw(s, size, kind="myeongjo", bold=False):  # 글자 폭 어림 (한글 1em, 영문·숫자 0.55em)
    return sum(1.0 if ord(ch) > 0x2E80 else 0.3 if ch == " " else 0.55 for ch in s) * size * (1.04 if bold else 1)


def _build(src, pages, fields, sets, out, kind="myeongjo", seal=None):
    out = out[:-4] + "_시뮬레이션_값목록.txt"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    names = {i["k"]: i["n"] for i in FM.ITEMS}
    with open(out, "w", encoding="utf-8") as f:
        f.write("시뮬레이션에서는 PDF를 만들지 않아요. 실제 프로그램에서는 회사 양식 PDF 위에 아래 값이 채워져요.\n\n")
        for i, v in enumerate(sets, 1):
            f.write(f"[{i}]\n")
            for fd in fields:
                k = fd.get("item")
                if fd["type"] == "check":
                    if v.get(k) == fd.get("opt"):
                        f.write(f"  ✓ {names.get(k, k)} = {fd['opt']}\n")
                elif fd["type"] != "seal":
                    f.write(f"  {names.get(k, k)}: {FM.fmt_value(k, fd.get('fmt'), v.get(k))}{fd.get('suffix', '') if v.get(k) else ''}\n")
            f.write("\n")
    return out


form_sample.make = _sample_make
FM.normalize = lambda src, dst: shutil.copyfile(src, dst)
FM.page_info = lambda path: json.loads(json.dumps(SIMF["pages"]))
FM.render_png = lambda path, index=0, scale=2.0: SIMF["png"]
FM.detect = lambda path: json.loads(json.dumps(SIMF["detect"]))
FM.text_width = _tw
FM.build = _build

bridge = Bridge("/sim/data")
install(bridge)
install_forms(bridge, force=True)
bridge.store.set_setting("run.delay", 0)
bridge.store.set_setting("me", "시연")


def _download(path):
    """프로그램이 파일·폴더를 열려고 하면 → 브라우저 내려받기로"""
    import shutil
    if os.path.isdir(path) or os.path.exists(os.path.join(os.path.dirname(path), "_목록.xlsx")):
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        z = shutil.make_archive("/tmp/" + os.path.basename(folder), "zip", folder)
        js.simDownload(z, os.path.basename(folder) + ".zip")
    elif os.path.isfile(path):
        js.simDownload(path, os.path.basename(path))
    return True


def _blocked(text):
    def f(*a, **k):
        raise ValueError(text)
    return f


bridge.reveal = _download
bridge.open_path = _download
bridge.auction_start = _blocked("시뮬레이션에서는 법원경매정보 창을 열 수 없어요 (경매 결과 화면은 시연 자료로 볼 수 있어요)")
bridge.auction_window = bridge.auction_start
bridge.meta_refresh = _blocked("시뮬레이션에서는 법원 사이트에 접속하지 않아요")
bridge.data_dir_change = _blocked("시뮬레이션에서는 자료 폴더를 바꿀 수 없어요")
bridge.choose_folder = lambda: None
_fm_make = bridge.fm_make
bridge.fm_make = lambda *a, **k: dict(_fm_make(*a, **k), sim=True)
for _n in ("fm_add", "fm_import", "fm_seal_set"):
    setattr(bridge, _n, _blocked("시뮬레이션에서는 내 PDF·그림을 넣을 수 없어요 — 양식함의 견본 양식으로 시연해 보세요 (실제 프로그램에서는 돼요)"))


def dispatch(name, args_json):
    args = json.loads(args_json or "{}")
    if name.startswith("_") or not hasattr(bridge, name):
        return json.dumps({"ok": False, "error": f"알 수 없는 기능: {name}"}, ensure_ascii=False)
    try:
        fn = getattr(bridge, name)
        data = fn(**args) if isinstance(args, dict) else fn(*args)
        return json.dumps({"ok": True, "data": data}, ensure_ascii=False, default=str)
    except Exception as ex:
        print(traceback.format_exc())
        return json.dumps({"ok": False, "error": str(ex) or ex.__class__.__name__}, ensure_ascii=False)
'''

BOOT_JS = r'''
<div id="simLoad"><div class="box"><div class="lg"><i class="ci"><img src="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 32 32%22%3E%3Crect width=%2232%22 height=%2232%22 rx=%228%22 fill=%22%2317223b%22/%3E%3Cg fill=%22none%22 stroke=%22%23fff%22 stroke-width=%221.8%22 stroke-linecap=%22round%22 stroke-linejoin=%22round%22%3E%3Cpath d=%22M16 7v17M11 24h10M9 10h14M9 10l-3.5 8M9 10l3.5 8M23 10l-3.5 8M23 10l3.5 8%22/%3E%3C/g%3E%3Cg fill=%22%23fff%22%3E%3Cpath d=%22M5 18h8a4 4 0 0 1-8 0zM19 18h8a4 4 0 0 1-8 0z%22/%3E%3Ccircle cx=%2216%22 cy=%227%22 r=%221.6%22/%3E%3C/g%3E%3C/svg%3E" alt="종합관리"></i>종합관리</div><b>시뮬레이션 준비 중</b><span id="simStep">브라우저용 파이썬을 받는 중… (처음 한 번 10~30초)</span><div class="pb"><i id="simBar"></i></div>
<small>실제 프로그램 코드를 시연용 가짜 자료로 돌려요. 법원 사이트에는 접속하지 않고, 자료는 이 창 안에만 있어요.</small></div></div>
<div id="simBadge" title="새로 고치면 처음 시연 상태로 돌아가요">시뮬레이션 · 가짜 자료 <button onclick="location.reload()">처음으로</button></div>
<input type="file" id="simFile" accept=".xlsx,.xlsm,.xls,.csv" hidden>
<script src="__PYODIDE__pyodide.js"></script>
<script>
(async () => {
  const step = (t, p) => { document.getElementById('simStep').textContent = t; document.getElementById('simBar').style.width = p + '%'; };
  try {
    step('브라우저용 파이썬을 받는 중… (처음 한 번 10~30초)', 10);
    const py = await loadPyodide({indexURL: '__PYODIDE__'});
    step('엑셀 부품을 받는 중…', 45);
    await py.loadPackage(['ssl', 'sqlite3']);
    await py.loadPackage('openpyxl').catch(async () => { await py.loadPackage('micropip'); await py.pyimport('micropip').install(['openpyxl']); });
    step('프로그램과 시연 자료를 준비하는 중…', 75);
    window.simDownload = (path, name) => {
      const data = py.FS.readFile(path);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([data]));
      a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      toast('내려받기: ' + name);
    };
    py.globals.set('SRC', document.getElementById('pysrc').textContent);
    py.globals.set('SIMFORM', document.getElementById('pyform').textContent);
    await py.runPythonAsync(document.getElementById('pyboot').textContent);
    const dispatch = py.globals.get('dispatch');
    const pickFile = () => new Promise(res => {
      const inp = document.getElementById('simFile');
      inp.value = '';
      inp.onchange = async () => {
        const f = inp.files[0]; if (!f) return res(null);
        const p = '/sim/upload/' + f.name;
        py.FS.mkdirTree('/sim/upload');
        py.FS.writeFile(p, new Uint8Array(await f.arrayBuffer()));
        res(p);
      };
      inp.click();
    });
    window.pywebview = {api: {call: async (name, args) => {
      if (name === 'choose_file') return {ok: true, data: await pickFile()};
      await new Promise(r => setTimeout(r, 0));
      return JSON.parse(dispatch(name, JSON.stringify(args || {})));
    }}};
    step('다 됐어요', 100);
    document.getElementById('simLoad').remove();
    window.dispatchEvent(new Event('pywebviewready'));
    // 준비 전에 미리 열린 회수 분석 · 통합 대시보드 iframe 은 다시 열어 자료를 받게 함
    document.querySelectorAll('iframe').forEach(f => { try { f.contentWindow.location.reload(); } catch (e) {} });
  } catch (e) {
    step('준비하지 못했어요: ' + e.message + ' — 인터넷 연결(cdn.jsdelivr.net)을 확인해 주세요', 100);
    console.error(e);
  }
})();
</script>
'''

SIM_CSS = """
#simLoad{position:fixed;inset:0;background:var(--bg);z-index:999;display:grid;place-items:center}
#simLoad .box{width:440px;max-width:calc(100% - 32px);background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:26px 26px 22px;display:flex;flex-direction:column;gap:10px}
#simLoad .lg{display:flex;align-items:center;gap:10px;font-weight:700;font-size:16px;margin-bottom:6px}
#simLoad .lg i{width:42px;height:28px;border-radius:8px;background:#fff;border:1px solid var(--line);display:grid;place-items:center;font-style:normal}
#simLoad .lg i img{width:28px;height:auto;display:block}
#simLoad span,#simLoad small{color:var(--sub);font-size:13px;line-height:1.6}
#simLoad small{color:var(--faint);font-size:12px}
#simLoad .pb{height:5px;background:var(--line);border-radius:4px;overflow:hidden}
#simLoad .pb i{display:block;height:100%;width:0;background:var(--text);transition:width .4s}
#simBadge{position:fixed;right:16px;bottom:14px;z-index:60;background:var(--dark-btn);color:var(--dark-btn-text);font-size:12px;border-radius:20px;padding:5px 6px 5px 13px;display:flex;gap:8px;align-items:center;opacity:.92}
#simBadge button{border:0;border-radius:14px;padding:3px 9px;font-size:11.5px;background:rgba(127,127,127,.35);color:inherit}
"""


def sim_form():
    """견본 주소보정서: PDF · 쪽 크기 · 그림 · 칸 찾기 결과를 이 PC에서 미리 만들어 둔다."""
    import base64
    import tempfile
    sys.path.insert(0, APP)
    from core import forms as FM
    from form_sample import make
    p = make(os.path.join(tempfile.mkdtemp(), "sample.pdf"))
    with open(p, "rb") as f:
        pdf = base64.b64encode(f.read()).decode()
    return {"pdf": pdf, "pages": FM.page_info(p), "png": FM.render_png(p, 0, 2.0), "detect": FM.detect(p)}


def main():
    ui = os.path.join(APP, "ui")
    html = read(os.path.join(ui, "index.html"))
    html = re.sub(r'<link rel="stylesheet" href="([\w.]+)">', lambda m: f"<style>\n{read(os.path.join(ui, m[1]))}\n</style>", html)
    html = html.replace("</head>", f"<style>{SIM_CSS}</style>\n</head>")
    html = html.replace("<title>종합관리</title>", "<title>종합관리 (시뮬레이션)</title>")
    src = json.dumps(sources(), ensure_ascii=False).replace("</", "<\\/")
    form = json.dumps(sim_form(), ensure_ascii=False).replace("</", "<\\/")
    boot = (f'<script type="application/json" id="pysrc">{src}</script>\n'
            f'<script type="application/json" id="pyform">{form}</script>\n'
            f'<script type="text/x-python" id="pyboot">{BOOT_PY}</script>\n' + BOOT_JS.replace("__PYODIDE__", PYODIDE))
    scripts = re.findall(r'<script src="([\w.]+)"></script>', html)
    for s in scripts:
        js = read(os.path.join(ui, s))
        if "</script" in js:
            sys.exit(f"{s} 안에 </script 글자가 있어요")
        html = html.replace(f'<script src="{s}"></script>', f"<script>\n{js}\n</script>")
    html = html.replace("</body>", boot + "\n</body>")
    # --out <폴더>: 웹에 올릴 판 (폴더/index.html). 회수 분석 · 통합 대시보드는 iframe 으로 열리므로 같은 폴더에 함께 둔다
    if "--out" in sys.argv:
        out = os.path.join(os.path.abspath(sys.argv[sys.argv.index("--out") + 1]), "index.html")
    else:
        out = os.path.join(ROOT, "dist", "종합관리_시뮬레이션.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    for page in ("recovery.html", "tdb.html"):
        with open(os.path.join(os.path.dirname(out), page), "w", encoding="utf-8") as f:
            f.write(read(os.path.join(ui, page)))
    print(f"{out} ({os.path.getsize(out) // 1024}KB) + recovery.html · tdb.html")


if __name__ == "__main__":
    main()
