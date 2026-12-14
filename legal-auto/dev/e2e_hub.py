# -*- coding: utf-8 -*-
"""통합 끝까지 시험: 가짜 전산(dev/mock_server.py) + 헤드리스 크롬 + 실제 엔진·공통(hub)

  python dev/e2e_hub.py

  · 원래 신청 리스트: 서식 깨짐 · 채무자키 빈 줄 · 중복 · 결재상태 「반려」 거르기
  · 채권 자동 판별: 틀린 채권이 골라져 있어도 첫 건을 열어 보고 맞는 채권으로 바꿈
  · 검수원장: 정상 건은 다음 목록에서 건너뜀 · 예상 시간
  · 한 번에 한 일: 압류추심이 도는 동안 지급명령 시작 막힘 → 「끝나면 바로 시작」으로 이어서 시작
  · 로그인 풀림: 멈추고 기다렸다가 로그인되면 그 건부터 이어서
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
TMP = Path(tempfile.mkdtemp(prefix="la_e2e_"))
for k, v in {"LOCALAPPDATA": TMP / "local", "USERPROFILE": TMP / "home", "SEIZURE_DATA_DIR": TMP / "sz"}.items():
    os.environ[k] = str(v)
    Path(v).mkdir(parents=True, exist_ok=True)
CDP, PORT = 9337, 8767
BASE = f"http://127.0.0.1:{PORT}"
(TMP / "sz" / "config.json").write_text(json.dumps({"background_window": False, "batch_page_timeout": 8}), encoding="utf-8")
hub_json = {"books": [{"name": "틀린 채권", "code": "", "tpl": BASE + "/nothing?key={법조치키}&ck={채무자키}", "img": ""},
                      {"name": "시험 채권", "code": "", "tpl": BASE + "/case?key={법조치키}&ck={채무자키}", "img": ""}],
            "book_i": 0, "cdp_port": CDP, "login_url": "", "seeded": ["가온"]}
(TMP / "local" / "LegalAuto").mkdir(parents=True)
(TMP / "local" / "LegalAuto" / "hub.json").write_text(json.dumps(hub_json, ensure_ascii=False), encoding="utf-8")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "core"), str(ROOT / "dev")]
import openpyxl  # noqa: E402

ok = True


def chk(name, cond, extra=""):
    global ok
    ok &= bool(cond)
    print("OK " if cond else "XX ", name, "" if cond and not extra else extra, file=sys.__stdout__, flush=True)


def wait(fn, sec=240):
    t0 = time.time()
    while time.time() - t0 < sec:
        if fn():
            return True
        time.sleep(0.3)
    return False


# ---- 신청 리스트 (지급명령과 같은 머리글), 서식 깨뜨림
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["고객번호", "대표계좌키", "법조치키", "채무자키", "매입정보", "접수유형", "채무자명", "결재상태", "청구금액"])
ws.append(["C1", "A1", 1001, 5512031, "A카드-1차", "전자", "홍길동", "승인요청", 12345678])
ws.append(["C2", "A2", 1002, 5512009, "A카드-1차", "전자", "김철수", "승인요청", 5000000])
ws.append(["C3", "A3", 1003, None, "A카드-1차", "전자", "빈칸", "승인요청", 1])       # 채무자키 없음
ws.append(["C4", "A4", 1001, 5512031, "A카드-1차", "전자", "홍길동", "승인요청", 1])   # 중복
ws.append(["C5", "A5", 1004, 5512040, "A카드-1차", "전자", "이반려", "반려", 1])       # 대상 아님
good = TMP / "ok.xlsx"
wb.save(good)
raw = TMP / "신청리스트_1205.xlsx"
with zipfile.ZipFile(good) as zi, zipfile.ZipFile(raw, "w") as zo:
    for n in zi.namelist():
        zo.writestr(n, b"<styleSheet><cellStyles><cellStyle name='court'/>" if n == "xl/styles.xml" else zi.read(n))

srv = subprocess.Popen([PY, str(ROOT / "dev/mock_server.py"), str(PORT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from chrome_bin import CHROME, EXTRA as CHROME_EXTRA  # noqa: E402
ch = subprocess.Popen([CHROME, *CHROME_EXTRA, '--headless=new',
                       f"--remote-debugging-port={CDP}", f"--user-data-dir={TMP / 'ch'}", "--no-first-run", "about:blank"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(120):
    try:
        urllib.request.urlopen(BASE + "/case?key=1001", timeout=1)
        urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version", timeout=1)
        break
    except Exception:
        time.sleep(0.25)

try:
    sys.argv = ["main"]
    import main as M
    hub, sz, po = M.HUB, M.SZ, M.PO

    # 1) 목록 넣기
    v = sz.load_list(str(raw))
    chk("결재상태 반려 1건 뺌 · 채무자키 없음 1 · 중복 1", v["na"] == 1 and v["skipped"] == 1 and v["dups"] == 1 and v["count"] == 2, v)
    chk("미리보기 2줄 (법조치키·채무자키·주소)", [p["key"] for p in v["preview"]] == ["1001", "1002"] and v["preview"][0]["dkey"] == "5512031")
    chk("처음엔 건당 35초로 대략, 탭 수로 나눔 (원장 비어 있음)", v["rough"] and v["eta"] == round(35 * v["todo"] / v["tabs"]), (v["eta"], v["todo"], v["tabs"]))

    # 2) 틀린 채권으로 시작 → 첫 건을 열어 보고 맞는 채권으로
    chk("시작 전 채권 = 틀린 채권", hub.book()["name"] == "틀린 채권")
    sz.start("list")
    chk("채권 자동 판별 → 시험 채권", hub.book()["name"] == "시험 채권", hub.msgs[-1:])
    chk("목록 주소도 새 채권으로", sz.list_items[0][1].startswith(BASE + "/case"))

    # 3) 도는 동안 지급명령 시작은 막힘
    po.load_list(str(raw))
    try:
        po.start()
        chk("압류추심 도는 중 지급명령 시작 막힘", False)
    except RuntimeError as e:
        chk("압류추심 도는 중 지급명령 시작 막힘", "쓰는 중" in str(e), str(e)[:60])
    try:
        hub.set_book(0)
        chk("도는 중 채권 바꾸기 막힘", False)
    except RuntimeError:
        chk("도는 중 채권 바꾸기 막힘", True)
    wait(lambda: not sz.run["running"])
    res = {r["key"]: r.get("status") for r in sz.results}
    chk("두 건 검수 (오류 아님)", set(res) == {"1001", "1002"} and "오류" not in res.values(), res)

    # 4) 검수원장: 정상 건은 다음부터 건너뜀, 예상 시간
    v = sz.load_list(str(raw))
    n_ok = sum(1 for s in res.values() if s == "정상")
    chk(f"이미 정상 {n_ok}건 건너뜀", v["ok"] == n_ok and v["todo"] == 2 - n_ok, v)
    chk("예상 시간이 나옴", v["avg"] > 0 and (v["eta"] > 0 or v["todo"] == 0), (v["avg"], v["eta"]))
    v = sz.set_skip_ok(False)
    chk("「이미 정상 건 빼기」 끄면 다시 전부", v["todo"] == 2)
    sz.set_skip_ok(True)
    sz.set_skip_ok(False)

    # 5) 로그인 풀림 → 멈추고 기다렸다가 이어서
    urllib.request.urlopen(BASE + "/login?on=1")
    hub.cfg["auto_book"] = False     # 판별 단계에서 로그인 화면이 먼저 걸리지 않게 (판별의 로그인 안내는 따로 확인)
    sz.start("list")
    got = wait(lambda: hub.login.get("app") == "sz", 60)
    chk("로그인 풀림 알아채고 기다림", got, hub.msgs[-2:])
    chk("화면용: 검수 상태에 login 표시", sz.poll()["login"] is True)
    urllib.request.urlopen(BASE + "/login?on=0")
    wait(lambda: not sz.run["running"])
    res2 = {r["key"]: r.get("status") for r in sz.results}
    chk("다시 로그인 뒤 이어서 끝까지 (오류 없음)", set(res2) == {"1001", "1002"} and "오류" not in res2.values(), res2)
    hub.cfg["auto_book"] = True

    # 6) 판별: 로그인 화면이면 안내하고 막음
    urllib.request.urlopen(BASE + "/login?on=1")
    try:
        sz.start("list")
        chk("판별 중 로그인 화면 → 안내", False)
        wait(lambda: not sz.run["running"])
    except RuntimeError as e:
        chk("판별 중 로그인 화면 → 안내", "로그인" in str(e), str(e)[:70])
    urllib.request.urlopen(BASE + "/login?on=0")

    # 7) 끝나면 바로 시작: 압류추심 도는 중 지급명령 대기 → 끝나면 자동 시작
    sz.start("list")
    q = hub.queue("po", {})
    chk("대기 걸림", q["app"] == "po")
    wait(lambda: not sz.run["running"])
    started = wait(lambda: po.run.get("running") or po.run.get("done_at"), 30)
    chk("압류추심 끝나자 지급명령 이어서 시작", started and any("이어서 시작" in m[1] for m in hub.msgs), hub.msgs[-2:])
    po.stop()
    wait(lambda: not po.run["running"], 60)

    # 8) 첫 화면 요약
    h = hub.home()
    chk("첫 화면 요약 (두 일 숫자·알림)", h["sz"]["n"] == 2 and h["po"]["n"] >= 1 and len(h["feed"]) > 0, {k: h[k] for k in ("running", "book")})
    # 9) 채권 더하기·주소 고치기·지우기
    hub.add_book(code="1103")
    chk("전산 번호만으로 채권 추가", hub.cfg["books"][-1]["tpl"].startswith("https://crm1103.example.com/legal"))
    chk("지급명령 채권 목록도 같이", po.cfg["profiles"][-1]["name"] == "1103 채권")
    try:
        hub.edit_book(2, tpl="https://x/{채무자키}")
        chk("{법조치키} 없는 주소는 막음", False)
    except ValueError:
        chk("{법조치키} 없는 주소는 막음", True)
    hub.del_book(2)
    chk("채권 지우기", len(hub.cfg["books"]) == 2)
finally:
    srv.terminate()
    ch.terminate()
print("\n전체:", "통과" if ok else "실패")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
