"""한 리스트에 채권이 섞인 경우 (압류추심): 목록 채권에서 안 열리는 건은 다른 채권으로 열어 그 채권 양식으로 검수

  python dev/test_mixed_books.py
  가짜 전산: 주소에 bk=A/B 가 있으면 그 채권에 있는 건만 화면이 뜸 (/mixed?key=&bk= 로 정함)
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='sz_mixed_'))
os.environ['SEIZURE_DATA_DIR'] = str(TMP / 'data')
os.environ['LOCALAPPDATA'] = str(TMP / 'local')
(TMP / 'data').mkdir()
CDP, PORT = 9337, 8768
TPL = f"http://127.0.0.1:{PORT}/case?key={{법조치키}}&ck={{채무자키}}&bk="
(TMP / 'data' / 'config.json').write_text(json.dumps({
    "cdp_port": CDP, "background_window": False, "batch_tabs": 1, "batch_page_timeout": 6, "mixed_probe_sec": 6,
    "case_urls": [{"name": "시험 A", "tpl": TPL + "A"}, {"name": "시험 B", "tpl": TPL + "B"}], "case_url_i": 0}), encoding='utf-8')
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'app' / 'core'), str(ROOT / 'dev')]
ok = True


def chk(name, cond, extra=''):
    global ok
    ok &= bool(cond)
    print('OK ' if cond else 'XX ', name, extra, flush=True)


import engine as E  # noqa: E402

# 1) 주소 만들기 · 설정 고르기 (브라우저 없이)
cfg = E.load_config()
E.LIST_EXTRA.clear()
E.LIST_EXTRA['1002'] = {'채무자키': '5512009'}
ob = E.other_books(cfg, '1002', TPL.replace('{법조치키}', '1002').replace('{채무자키}', '5512009') + 'A')
chk('다른 채권 주소', ob == [(1, '시험 B', TPL.replace('{법조치키}', '1002').replace('{채무자키}', '5512009') + 'B')], ob)
chk('처음엔 목록 채권 설정 그대로', E.cfg_for_case(cfg, '1002') is cfg)
E.CASE_BOOK['1002'] = 1
chk('다른 채권 건은 그 채권 설정', E.cfg_for_case(cfg, '1002')['case_url_i'] == 1 and E.form_for(E.cfg_for_case(cfg, '1002'))[0] == '시험 B')
E.CASE_BOOK.clear()

# 1-2) 지급명령: 법조치 화면이 안 열린 건 → 다른 채권 건인지 실패 이유에 (저절로 올리지는 않음)
import bridge_po as BP  # noqa: E402
import portal as HB  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402


class _Hub:
    cfg = {"books": [{"name": "1101 채권"}, {"name": "1102 채권"}], "book_i": 0}
    probed = []

    def probe(self, lk, dk):
        self.probed.append(lk)
        return {"ok": 1 if lk == "7002" else 0}


class _Po:
    hub = _Hub()

    def _log(self, r, t):
        r["log"].append(t)

    def _set(self, r, s, **st):
        r[s] = st


err = HB.StepError("법조치 화면에서 「파일추가」 버튼(파일 영역)을 찾지 못함", "fail")
for lk in ("7001", "7002"):
    r = {"lk": lk, "dk": "1", "log": [], "n": {"st": "ok"}, "k": {"st": "wait"}, "u": {"st": "skip", "why": str(err)}}
    BP.Bridge._other_book_hint(_Po(), r, err)
    if lk == "7001":
        chk('지급명령: 지금 채권 건이면 덧붙이지 않음', r["u"]["why"] == str(err) and "other_book" not in r, r["u"])
    else:
        chk('지급명령: 다른 채권 건이면 실패 이유에 「1102 채권」', "「1102 채권」에서 열림" in r["u"]["why"] and r["u"]["st"] == "skip"
            and r.get("other_book") == "1102 채권", r["u"])
r = {"lk": "7003", "dk": "1", "log": [], "n": {"st": "fail", "why": "x"}, "k": {}, "u": {}}
BP.Bridge._other_book_hint(_Po(), r, HB.StepError("이미지 화면에 「통지서」가 없음", "fail"))
chk('지급명령: 다른 오류는 열어 보지 않음', "7003" not in _Hub.probed)

# 2) 끝까지: 가짜 전산 + 크롬 + 실제 엔진
srv = subprocess.Popen([sys.executable, str(ROOT / 'dev/mock_server.py'), str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new', f'--remote-debugging-port={CDP}',
                       f'--user-data-dir={TMP / "ch"}', '--no-first-run', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(80):
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{PORT}/case?key=1001', timeout=1)
        urllib.request.urlopen(f'http://127.0.0.1:{CDP}/json/version', timeout=1)
        break
    except Exception:
        time.sleep(0.25)
try:
    urllib.request.urlopen(f'http://127.0.0.1:{PORT}/mixed?key=1002&bk=B', timeout=2)
    urllib.request.urlopen(f'http://127.0.0.1:{PORT}/mixed?key=1004&bk=C', timeout=2)   # 어느 채권에도 없음
    keys = {'1001': '5512031', '1002': '5512009', '1004': '5512044'}
    for k, d in keys.items():
        E.LIST_EXTRA[k] = {'채무자키': d}
    items = [(k, E.fill_case_url(TPL + 'A', k, d)) for k, d in keys.items()]
    got = []
    out = TMP / 'out'
    out.mkdir()
    t0 = time.time()
    E.run_batch('', cfg, out, True, items=items, on_result=got.append)
    res = {r['key']: r for r in got}
    print('   걸린 시간', round(time.time() - t0), '초 ·', json.dumps({k: (r['status'], r.get('book'), r.get('error', '')[:60]) for k, r in res.items()},
                                                               ensure_ascii=False))
    r1, r2, r4 = res.get('1001', {}), res.get('1002', {}), res.get('1004', {})
    chk('1001 목록 채권(A)에서 그대로 검수', r1.get('status') not in (None, '오류') and not r1.get('book'), r1.get('error'))
    chk('1002 A 에서 안 열려 B 로 검수', r2.get('status') not in (None, '오류') and r2.get('book') == '시험 B' and r2.get('url', '').endswith('bk=B'),
        (r2.get('status'), r2.get('error')))
    row = next((x for x in r2.get('rows', []) if x['항목'] == '채권'), None)
    chk('1002 결과 첫 줄에 「채권」 안내', row is not None and '섞임' in row['비고'], row)
    chk('1002 기억 → 다시 검수·고치기도 B', E.CASE_BOOK.get('1002') == 1)
    chk('1004 어느 채권에도 없음 → 오류(화면 안 뜸 · 다른 채권도)', r4.get('status') == '오류' and E.NOT_OPEN in (r4.get('error') or '') and '다른 채권(시험 B)에서도 안 열림' in r4.get('error', ''), r4.get('error'))
    chk('_probe 표시는 결과에 남지 않음', all('_probe' not in r for r in got))
    # 3) 다시 검수: 1002 는 B 주소로, B 설정으로 바로
    got2 = []
    E.run_batch('', cfg, out, True, items=[('1002', r2['url'])], on_result=got2.append)
    chk('다시 검수: B 주소로 바로 열림', got2 and got2[0]['status'] != '오류' and not got2[0].get('book'), got2 and got2[0].get('error'))
finally:
    srv.terminate()
    ch.terminate()
print('\n전체:', '통과' if ok else '실패')
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
