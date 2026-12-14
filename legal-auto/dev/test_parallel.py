"""압류추심 동시 처리: 탭 1개와 탭 3개의 결과가 건마다 똑같은지 (가짜 전산 12건 · 흐린 스캔본 OCR 포함)

  ../seizure_app/.venv/bin/python -u dev/test_parallel.py
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='sz_par_'))
os.environ['SEIZURE_DATA_DIR'] = str(TMP / 'data')
os.environ['LOCALAPPDATA'] = str(TMP / 'local')
(TMP / 'data').mkdir()
CDP, PORT = 9343, 8773
CFG = TMP / 'data' / 'config.json'
CFG.write_text(json.dumps({"cdp_port": CDP, "background_window": False, "batch_tabs": 1}), encoding='utf-8')
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app' / 'core')]
import openpyxl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
ok = True
def chk(name, cond, extra=''):
    global ok
    ok &= bool(cond); print('OK ' if cond else 'XX ', name, extra, file=sys.__stdout__, flush=True)

KEYS = [str(k) for k in range(1001, 1013)]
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


def snap(br):
    # 건마다: 상태 + 행(항목·전산값·문서값·결과·비고) — 시각·초 같은 것은 뺌
    return {r['key']: (r.get('status'), r.get('error'), sorted((x['항목'], str(x.get('전산값')), str(x.get('문서값')), x['결과'], x.get('비고') or '')
                                                              for x in r.get('rows', []))) for r in br.results}


try:
    import bridge_sz as B
    br = B.Bridge()
    br.set_skip_ok(False)
    out = {}
    for tabs in (1, 3):
        c = json.loads(CFG.read_text(encoding='utf-8')); c['batch_tabs'] = tabs; CFG.write_text(json.dumps(c), encoding='utf-8')
        br.load_list(str(lst)); br.start('list')
        t0, seen = time.time(), set()
        while br.run['running'] and time.time() - t0 < 600:
            for t in br.poll().get('tabs') or []:
                seen.add(t['key'])
            time.sleep(0.3)
        out[tabs] = (snap(br), round(time.time() - t0, 1), br.summary())
        print(f'   탭 {tabs}개: {out[tabs][1]}초 · 동시에 본 건 {len(seen)}', file=sys.__stdout__)
    a, b = out[1][0], out[3][0]
    chk('12건 모두 결과 (탭 1개)', set(a) == set(KEYS) and all(v[0] != '오류' for v in a.values()), {k: v[1] for k, v in a.items() if v[0] == '오류'})
    chk('12건 모두 결과 (탭 3개)', set(b) == set(KEYS) and all(v[0] != '오류' for v in b.values()), {k: v[1] for k, v in b.items() if v[0] == '오류'})
    diff = [k for k in KEYS if a.get(k) != b.get(k)]
    for k in diff[:3]:
        print('   다름', k, json.dumps([x for x in a[k][2] if x not in b[k][2]], ensure_ascii=False)[:400], '↔',
              json.dumps([x for x in b[k][2] if x not in a[k][2]], ensure_ascii=False)[:400], file=sys.__stdout__)
    chk('탭 1개와 탭 3개의 결과가 건마다 같음 (다른 건 결과·OCR·다운로드가 섞이지 않음)', not diff, diff)
    chk('탭 3개가 더 빠름', out[3][1] < out[1][1], (out[1][1], out[3][1]))
    chk('끝나면 지금 보는 건 목록이 비어 있음', out[3][2]['cur'] == [], out[3][2]['cur'])
finally:
    srv.terminate(); ch.terminate()
print('\n전체:', '통과' if ok else '실패')
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
