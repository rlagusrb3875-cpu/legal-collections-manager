"""전산 바로 고치기: 실제 관리 사이트 모양 제3채무자 표(입력칸 · 「대한민국」+소관 칸 · 대표자/송달주소 칸 · 선택 · 「제3채무자 저장」)에서
검수 → 고칠 값 → 고쳐 저장 → 다시 열어 확인 → 고친 기록 → 다시 검수까지

  ../seizure_app/.venv/bin/python -u dev/test_fix.py
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='sz_fix_'))
os.environ['SEIZURE_DATA_DIR'] = str(TMP / 'data')
os.environ['LOCALAPPDATA'] = str(TMP / 'local')
(TMP / 'data').mkdir()
CDP, PORT = 9344, 8774
CFG = TMP / 'data' / 'config.json'
CFG.write_text(json.dumps({"cdp_port": CDP, "background_window": False, "batch_tabs": 2,
                           "checks": {"registry": False}}), encoding='utf-8')
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app' / 'core')]
import openpyxl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
ok = True
def chk(name, cond, extra=''):
    global ok
    ok &= bool(cond); print('OK ' if cond else 'XX ', name, extra, file=sys.__stdout__, flush=True)

KEYS = ['2001', '2002', '2003', '1001']
wb = openpyxl.Workbook(); ws = wb.active; ws.append(['법조치키', 'URL'])
for k in KEYS: ws.append([k, f'http://127.0.0.1:{PORT}/case?key={k}'])
lst = TMP / 'list.xlsx'; wb.save(lst)
srv = subprocess.Popen([sys.executable, str(ROOT / 'dev/mock_server.py'), str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new', f'--remote-debugging-port={CDP}',
                       f'--user-data-dir={TMP/"ch"}', '--no-first-run', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(120):
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{PORT}/case?key=1001', timeout=1); urllib.request.urlopen(f'http://127.0.0.1:{CDP}/json/version', timeout=1); break
    except Exception: time.sleep(0.25)


def wait(br, limit=300):
    t0 = time.time()
    while br.run['running'] and time.time() - t0 < limit:
        time.sleep(0.3)


def rows_of(br, key, item):
    r = br._find(key) or {}
    return [x for x in r.get('rows', []) if x['항목'] == item]


try:
    import bridge_sz as B
    import fixer as F
    br = B.Bridge()
    br.set_skip_ok(False)
    br.load_list(str(lst)); br.start('list'); wait(br)
    tax = rows_of(br, '2001', '관할세무서')
    chk('실제 모양 「대한민국」+소관 칸을 세무서로 읽음 (형식 오류 아님)', tax and tax[0]['전산값'] == '서대구세무서' and tax[0]['결과'] == '불일치',
        [(x['전산값'], x['결과'], x['비고']) for x in tax])
    fx = br.fixes()
    by = {c['key']: c for c in fx}
    chk('고칠 건 = 2001 · 2002 · 2003 (1001 은 없음)', set(by) == {'2001', '2002', '2003'}, list(by))
    ch3 = {c['label']: c for it in by.get('2003', {}).get('items', []) for c in it['changes']}
    chk('2003: 위변조바코드 → 정본 번호', ch3.get('위변조바코드', {}).get('new') == '4002-5102-6202-7302', ch3.get('위변조바코드'))
    chk('2003: 관할법원 서울남부 → 대구지방법원', ch3.get('관할법원', {}).get('new') == '대구지방법원', ch3.get('관할법원'))
    chk('2003: 법조치세부 예금 → 예금+세무서', ch3.get('법조치세부', {}).get('new') == '예금+세무서', ch3.get('법조치세부'))
    kd = [c for l, c in ch3.items() if l.startswith('압류구분')]
    chk('2003: 세무서 줄 압류구분 예금 → 세무서', kd and kd[0]['new'] == '세무서' and '수성세무서' in [l for l in ch3 if l.startswith('압류구분')][0], list(ch3))
    am = [c for l, c in ch3.items() if l.startswith('안분금액')]
    chk('2003: 안분금액 끝 줄만 1원 고침', len(am) == 1 and am[0]['old'] == '2,749,499' and am[0]['new'] == '2,749,500', am)
    ch1 = [c for it in by.get('2001', {}).get('items', []) for c in it['changes']]
    chk('2001: 소관 서대구세무서 → 수성세무서', any(c['old'] == '서대구세무서' and c['new'] == '수성세무서' and c['label'] == '소관' for c in ch1), ch1)
    ch2 = [c for it in by.get('2002', {}).get('items', []) for c in it['changes']]
    chk('2002: 송달주소 + 이름 칸(crm 우체국 = 대한민국(○○공소청)) 고침',
        sorted(c['label'] for c in ch2) == ['송달주소', '제3채무자명'] and any(c['new'] == '대한민국(대구광역공소청)' for c in ch2), ch2)
    view = next(v for v in br.results_view()['rows'] if v['key'] == '2001')
    chk('결과 화면에 고칠 값이 실림', view['fixes'] and view['fixes'][0]['changes'], view['fixes'])

    # 2002 는 그 사이 사람이 주소를 고쳤다고 치고 (검수 때 값과 달라짐) → 건너뛰어야
    ids = [it['id'] for c in fx for it in c['items']]
    # 가짜 전산에 직접 저장 요청을 보내 2002 송달주소를 바꿔 둠
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}/save3?key=2002', method='POST',
                                 data=json.dumps([{"i": 1, "name": "대한민국", "sogwan": "과학기술정보통신부 우정사업본부",
                                                   "rep": "위 법률상 대표자 법무부장관 이용철", "addr": "사람이 먼저 고친 주소"}]).encode())
    urllib.request.urlopen(req).read()
    br.start_fix(ids); wait(br)
    log = F.load_log()
    chk('고친 기록에 칸마다 한 줄', len(log) == len(ch1) + len(ch2) + len(ch3), len(log))
    l3 = [e for e in log if e['법조치키'] == '2003']
    chk('2003 모두 고침 (표 → 제3채무자 저장, 사건기본정보 → 압류및추심 수정, 다시 열어 확인)', l3 and all(e['결과'] == '고침' for e in l3),
        [(e['항목'], e['결과'], e['비고']) for e in l3])
    for item in ('위변조바코드', '관할법원', '법조치세부', '안분금액 합계'):
        rr = rows_of(br, '2003', item)
        chk(f'2003 다시 검수 → {item} 일치', rr and all(x['결과'] == '일치' for x in rr), [(x['전산값'], x['결과'], x['비고']) for x in rr])
    l1 = [e for e in log if e['법조치키'] == '2001']
    chk('기록 칸: 시각·법조치키·채무자키·항목·이전 값·새 값·결과', l1 and all(set(F.LOG_COLS) <= set(e) for e in l1), l1[:1])
    chk('2001 고침 (다시 열어 확인)', l1 and all(e['결과'] == '고침' for e in l1), [(e['항목'], e['결과'], e['비고']) for e in l1])
    chk('2001 채무자키가 기록에 있음', l1 and l1[0]['채무자키'], l1[:1])
    chk('2001 소관 기록: 서대구세무서 → 수성세무서', any(e['이전 값'] == '서대구세무서' and e['새 값'] == '수성세무서' for e in l1), l1)
    l2 = [e for e in log if e['법조치키'] == '2002']
    chk('2002 송달주소는 지금 값이 달라 건너뜀 · 이름 칸은 고침', l2 and all(e['결과'] == ('건너뜀' if e['새 값'].startswith('대구 수성구') else '고침') for e in l2)
        and len(l2) == 2, [(e['결과'], e['비고']) for e in l2])
    tax = rows_of(br, '2001', '관할세무서')
    chk('고친 뒤 다시 검수 → 관할세무서 일치', tax and tax[0]['결과'] == '일치' and tax[0]['전산값'] == '수성세무서',
        [(x['전산값'], x['결과'], x['비고']) for x in tax])
    adr = rows_of(br, '2001', '공소청 주소')
    chk('고친 뒤 다시 검수 → 공소청 주소 일치', adr and all(x['결과'] == '일치' for x in adr), [(x['전산값'], x['결과'], x['비고']) for x in adr])
    chk('고친 건은 고칠 목록에서 빠짐', '2001' not in {c['key'] for c in br.fixes()}, br.fixes())
    p = F.write_log_xlsx(TMP / 'x.xlsx')
    w = openpyxl.load_workbook(p).active
    chk('고친기록.xlsx 머리글', [c.value for c in w[1]] == F.LOG_COLS, [c.value for c in w[1]])
    chk('고친기록.xlsx 줄 수', w.max_row == 1 + len(log), w.max_row)
    chk('실행 화면 상태: 끝나면 kind 비움', br.summary()['kind'] == '', br.summary()['kind'])
finally:
    srv.terminate(); ch.terminate()
print('\n전체:', '통과' if ok else '실패')
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
