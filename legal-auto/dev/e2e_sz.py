"""압류추심 혼자(통합 없이): 원래 신청 리스트로 검수 (가짜 전산 + 헤드리스 크롬 + 실제 엔진)

  python dev/e2e_sz.py
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, zipfile, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='sz_raw_'))
os.environ['SEIZURE_DATA_DIR'] = str(TMP / 'data')
os.environ['LOCALAPPDATA'] = str(TMP / 'local')
(TMP / 'data').mkdir()
CDP, PORT = 9335, 8766
(TMP / 'data' / 'config.json').write_text(json.dumps({"cdp_port": CDP, "background_window": False,
  "case_urls": [{"name": "시험 A", "tpl": f"http://127.0.0.1:{PORT}/case?key={{법조치키}}&ck={{채무자키}}"},
                {"name": "시험 B", "tpl": f"http://localhost:{PORT}/case?key={{법조치키}}&ck={{채무자키}}"}], "case_url_i": 0}), encoding='utf-8')
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app' / 'core'), str(ROOT / 'dev')]
import openpyxl
ok = True
def chk(name, cond, extra=''):
    global ok
    ok &= bool(cond); print('OK ' if cond else 'XX ', name, extra, file=sys.__stdout__, flush=True)

# 1) 원래 신청 리스트 (지급명령 리스트 모양) + 서식 깨짐
wb = openpyxl.Workbook(); ws = wb.active
ws.append(['고객번호', '대표계좌키', '법조치키', '채무자키', '매입정보', '접수유형', '채무자명', '결재상태', '청구금액'])
ws.append(['C1', 'A1', 1001, 5512031, 'A카드-1차', '전자', '홍길동', '승인요청', 12345678])
ws.append(['C2', 'A2', 1002, 5512009, 'A카드-1차', '전자', '김철수', '승인요청', 5000000])
ws.append(['C3', 'A3', 1003, None, 'A카드-1차', '전자', '빈칸', '승인요청', 1])      # 채무자키 없음 → 뺌
ws.append(['C4', 'A4', 1001, 5512031, 'A카드-1차', '전자', '홍길동', '승인요청', 1])  # 같은 법조치키 → 한 번만
good = TMP / 'ok.xlsx'; wb.save(good)
raw = TMP / '신청리스트_서식깨짐.xlsx'
with zipfile.ZipFile(good) as zi, zipfile.ZipFile(raw, 'w') as zo:
    for n in zi.namelist():
        zo.writestr(n, b"<styleSheet><cellStyles><cellStyle name='court'/>" if n == 'xl/styles.xml' else zi.read(n))
# 2) 예전 URL 목록
wb = openpyxl.Workbook(); ws = wb.active
ws.append(['법조치키', 'URL']); ws.append(['1001', f'http://127.0.0.1:{PORT}/case?key=1001'])
urll = TMP / 'URL목록.xlsx'; wb.save(urll)

import engine as E
items = E.read_batch_list(str(raw), E.case_url(E.load_config())[1])
chk('서식 깨진 원래 신청 리스트 읽기', [k for k, _ in items] == ['1001', '1002'], items)
chk('주소 틀에 두 값', items[0][1] == f'http://127.0.0.1:{PORT}/case?key=1001&ck=5512031', items[0][1])
chk('채무자키 없는 건 · 중복 건 셈', E.LIST_INFO['skipped'] == 1 and E.LIST_INFO['dups'] == 1, (E.LIST_INFO['skipped'], E.LIST_INFO['dups']))
chk('채무자키 덧붙임 값', E.LIST_EXTRA.get('1002') == {'채무자키': '5512009'})
it2 = E.read_batch_list(str(urll), 'X')
chk('예전 URL 목록은 그대로', it2 == [('1001', f'http://127.0.0.1:{PORT}/case?key=1001')] and E.LIST_INFO['kind'] == 'url', it2)
try:
    E.read_batch_list(str(raw), '')
    chk('주소 틀 없으면 안내', False)
except RuntimeError as e:
    chk('주소 틀 없으면 안내', '전산 주소' in str(e), str(e)[:60])

# 3) 끝까지: 가짜 전산 + 크롬 + Bridge
srv = subprocess.Popen([sys.executable, str(ROOT / 'dev/mock_server.py'), str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new', f'--remote-debugging-port={CDP}',
                       f'--user-data-dir={TMP/"ch"}', '--no-first-run', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(80):
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{PORT}/case?key=1001', timeout=1); urllib.request.urlopen(f'http://127.0.0.1:{CDP}/json/version', timeout=1); break
    except Exception: time.sleep(0.25)
try:
    import bridge_sz as B
    br = B.Bridge()
    v = br.load_list(str(raw))
    chk('화면용 목록 정보', v['kind'] == 'raw' and v['book'] == '시험 A' and v['count'] == 2, v)
    v2 = br.set_case_url(1)['list']
    chk('채권 바꾸면 주소 다시 만듦', v2['book'] == '시험 B' and br.list_items[0][1].startswith('http://localhost'), br.list_items[0][1])
    br.set_case_url(0)
    br.start('list')
    t0 = time.time()
    while br.run['running'] and time.time() - t0 < 240: time.sleep(0.5)
    res = {r['key']: (r.get('status'), r.get('url'), r.get('debtor_key')) for r in br.results}
    print('   결과', json.dumps(res, ensure_ascii=False))
    chk('두 건 모두 검수됨 (오류 아님)', set(res) == {'1001', '1002'} and all(s and s != '오류' for s, _, _ in res.values()))
    chk('결과에 만든 주소·채무자키', res['1001'][1].endswith('ck=5512031') and res['1002'][2] == '5512009')
finally:
    srv.terminate(); ch.terminate()
print('\n전체:', '통과' if ok else '실패')
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
