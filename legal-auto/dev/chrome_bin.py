# -*- coding: utf-8 -*-
"""시험·시연용 크롬 찾기 (macOS · Windows · Linux). 환경 변수 CHROME 으로 직접 정할 수도 있다."""
import os
import shutil

_CANDIDATES = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
]
CHROME = next((p for p in _CANDIDATES if p and os.path.exists(p)), None)
if not CHROME:
    raise SystemExit("크롬을 찾지 못했어요 — 환경 변수 CHROME 에 크롬 경로를 넣어 주세요")
# CI(리눅스 컨테이너)에서는 샌드박스를 끄고 돌린다
EXTRA = ["--no-sandbox", "--disable-dev-shm-usage"] if os.environ.get("CI") else []
