"""채권 처음 주소 열고 로그인 단추 누르기 (가짜 관리 사이트 + 헤드리스 크롬)

  ../seizure_app/.venv/bin/python -u dev/test_autologin.py
"""
import subprocess, sys, tempfile, time, urllib.request, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app' / 'core')]
import cdp, portal as H

TMP = Path(tempfile.mkdtemp(prefix='la_login_'))
CDP, PORT = 9341, 8771
ok = True
def chk(name, cond, extra=''):
    global ok
    ok &= bool(cond); print('OK ' if cond else 'XX ', name, extra, flush=True)

chk('처음 주소 = 법조치 주소 앞부분', H.book_home({"tpl": "https://crm1101.example.com/legal?debtorId={채무자키}&caseId={법조치키}"}) == "https://crm1101.example.com/")
chk('처음 주소 따로 적으면 그것', H.book_home({"tpl": "https://a.b/x", "login": "https://a.b/login"}) == "https://a.b/login")
# 이미 쓰던 PC(hub.json 에 1101·1102 만 저장)에도 가온을 한 번만 넣음
import os, json
os.environ['LOCALAPPDATA'] = str(TMP / 'local')
(TMP / 'local' / 'LegalAuto').mkdir(parents=True)
hj = TMP / 'local' / 'LegalAuto' / 'hub.json'
import hub as HB
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
hj.write_text(json.dumps({"books": [HB.make_book("1101"), HB.make_book("1102")], "book_i": 1}), encoding='utf-8')
HB.DATA = TMP / 'local' / 'LegalAuto'
hb = HB.Hub()
names = [b["name"] for b in hb.cfg["books"]]
chk('예전 PC 에 가온 채권 보탬', names == ["1101 채권", "1102 채권", "가온"] and hb.cfg["book_i"] == 1, names)
chk('가온 처음 주소 = https://crm.example.com/', H.book_home(hb.cfg["books"][2]) == "https://crm.example.com/")
hb.cfg["book_open"] = False
hb.del_book(2)
chk('가온을 지우면 다시 켜도 안 생김', [b["name"] for b in HB.Hub().cfg["books"]] == ["1101 채권", "1102 채권"])
chk('새 PC 기본 채권 3개', [b["name"] for b in HB.DEFAULTS["books"]] == ["1101 채권", "1102 채권", "가온"])

srv = subprocess.Popen([sys.executable, str(ROOT / 'dev/mock_server.py'), str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new', f'--remote-debugging-port={CDP}',
                       f'--user-data-dir={TMP/"ch"}', '--no-first-run', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=1); urllib.request.urlopen(f'http://127.0.0.1:{CDP}/json/version', timeout=1); break
        except Exception: time.sleep(0.25)
    b = cdp.connect(CDP)
    ctx = b.contexts[0]
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(f'http://127.0.0.1:{PORT}/'); time.sleep(0.8)
    chk('로그인 화면으로 보임', H.is_login(pg))
    st, note = H.auto_login(pg, wait=6)
    chk('로그인 단추 눌러 로그인됨', st == 'done', (st, note))
    st, note = H.auto_login(pg, wait=2)
    chk('이미 로그인이면 아무것도 안 함', st == 'already', (st, note))
finally:
    srv.terminate(); ch.terminate()
print('\n전체:', '통과' if ok else '실패')
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
