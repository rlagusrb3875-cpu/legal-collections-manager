#!/bin/bash
# Mac에서 Windows용 실행 파일 하나(법조치자동화.exe = 압류추심 검수 + 지급명령 업로드)를 만든다.
#   PYTHON=.venv/bin/python bash tools/build_windows.sh
# 결과: dist/법조치자동화.exe  +  dist/법조치자동화_v<버전>.zip (exe + 안내문 + 사용 가이드)
# exe 안에 파이썬·부품·프로그램이 모두 들어 있고, 처음 실행 때 %LOCALAPPDATA%\LegalAuto 에 풀린다.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
PYV=3.12.10
NAME="LegalAuto"
ZIPNAME="법조치자동화"
VER=$(grep -E '^VERSION *=' app/main.py | head -1 | cut -d'"' -f2)
CACHE="$ROOT/build/cache"
OUT="$ROOT/build/$NAME"
DIST="$ROOT/dist"
# 도구(Go·go-winres): ../case-manager/tools/setup_build_tools.sh 로 받은 것을 함께 쓴다 (TOOLS 로 바꿀 수 있음)
TOOLS="${TOOLS:-$ROOT/../case-manager/.tools}"
if [ -z "${GO:-}" ] && [ -x "$TOOLS/go/bin/go" ]; then GO="$TOOLS/go/bin/go"; GOBIN_DIR="$TOOLS/bin"; fi
GO=${GO:-go}
GOBIN_DIR=${GOBIN_DIR:-$("$GO" env GOPATH)/bin}
export GOCACHE=${GOCACHE:-$TOOLS/gocache} GOPATH=${GOPATH:-$TOOLS/gopath} GOFLAGS=${GOFLAGS:--mod=mod}
PY=${PYTHON:-python3}

mkdir -p "$CACHE"
rm -rf "$OUT" "$DIST"
mkdir -p "$DIST" "$OUT/runtime" "$OUT/lib"

# 1) 파이썬 (Windows 임베디드판, 설치 불필요) — 다른 프로젝트에서 받아 둔 것이 있으면 재사용
EMB="$CACHE/python-$PYV-embed-amd64.zip"
for OLD in "$ROOT/../case-manager/build/cache/python-$PYV-embed-amd64.zip"; do
  [ -f "$EMB" ] || { [ -f "$OLD" ] && cp "$OLD" "$EMB"; } || true
done
[ -f "$EMB" ] || curl -sSfL -o "$EMB" "https://www.python.org/ftp/python/$PYV/python-$PYV-embed-amd64.zip"
unzip -q "$EMB" -d "$OUT/runtime"
PTH=$(ls "$OUT"/runtime/python3*._pth)
cat > "$PTH" <<EOF
python312.zip
.
..\\lib
..\\app
..\\app\\core
import site
EOF

# 2) 부품 (Windows 64비트용 휠) — 화면(pywebview) · 엑셀 · PDF · 그림 · Windows OCR · RapidOCR(ONNX)
"$PY" -m pip install --quiet --disable-pip-version-check --target "$OUT/lib" \
  --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 \
  --only-binary=:all: --no-deps --cache-dir "$CACHE/pip" \
  pywebview bottle typing_extensions \
  pythonnet clr_loader cffi pycparser \
  openpyxl et_xmlfile xlrd pypdfium2 pillow \
  winocr winrt-runtime winrt-Windows.Media.Ocr winrt-Windows.Globalization \
  winrt-Windows.Graphics.Imaging winrt-Windows.Storage.Streams winrt-Windows.Foundation \
  winrt-Windows.Foundation.Collections \
  rapidocr==3.10.1 onnxruntime numpy opencv-python-headless shapely pyclipper \
  omegaconf pyyaml colorlog tqdm six requests urllib3 idna charset_normalizer certifi
"$PY" -m pip install --quiet --disable-pip-version-check --target "$OUT/lib" --no-deps --cache-dir "$CACHE/pip" proxy_tools
find "$OUT/lib" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$OUT/lib/bin" "$OUT"/lib/*.dist-info/RECORD
rm -rf "$OUT/lib/webview/platforms/android" "$OUT/lib/webview/lib/WebBrowserInterop.x86.dll" 2>/dev/null || true
# sqlite3 는 남김 — 압류추심 검수원장(검수원장.db)에 씀
# RapidOCR 패키지에 딸린 모델(중국어 등)은 빼고, 쓰는 두 개만 아래 4)에서 넣는다
rm -rf "$OUT/lib/rapidocr/models"/*.onnx

# 2-1) RapidOCR 모델 2개 (인터넷 없이 돌게 exe 안에 넣음) — 받은 파일은 SHA256 으로 확인
#   글자 찾기: PP-OCRv6 det small (다국어) · 글자 읽기: PP-OCRv5 한국어 rec mobile
MODELS="$CACHE/ocr_models"
mkdir -p "$MODELS"
RAPID_URL="https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"
fetch_model() {  # 이름 경로 sha256
  local f="$MODELS/$1"
  if [ ! -f "$f" ] || [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" != "$3" ]; then
    curl -sSfL -o "$f" "$RAPID_URL/$2"
  fi
  [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$3" ] || { echo "모델 확인 실패: $1"; exit 1; }
}
fetch_model PP-OCRv6_det_small.onnx PP-OCRv6/det/PP-OCRv6_det_small.onnx 090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f
fetch_model korean_PP-OCRv5_rec_mobile.onnx PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b

# 3) 프로그램
rsync -a --exclude "__pycache__" --exclude ".DS_Store" --exclude "ocr_models" app/ "$OUT/app/"
mkdir -p "$OUT/app/core/ocr_models" && cp "$MODELS"/*.onnx "$OUT/app/core/ocr_models/"
cp packaging/app.ico "$OUT/app/app.ico"
echo "$VER" > "$OUT/app/VERSION"

# 4) 실행 파일: 위 폴더 전체를 exe 안에 넣는다
"$PY" tools/make_zip.py --contents "$OUT" launcher/payload.zip
echo "$VER" > launcher/version.txt
shasum -a 256 launcher/payload.zip | cut -c1-12 > launcher/build.txt   # 내용 지문: 같은 판을 다시 빌드해도 회사 PC 에서 다시 풀게
IFS=. read -r V1 V2 V3 <<< "$VER"
(cd launcher && rm -f *.syso && "$GOBIN_DIR/go-winres" simply --arch amd64 --icon ../packaging/icon.png --manifest gui \
   --product-name "법조치 자동화" --file-description "법조치 자동화 (압류추심 검수 + 지급명령 업로드)" --original-filename "법조치자동화.exe" \
   --product-version "$V1.$V2.$V3.0" --file-version "$V1.$V2.$V3.0" --copyright "개인 프로젝트")
EXE="$DIST/법조치자동화.exe"
(cd launcher && GOOS=windows GOARCH=amd64 CGO_ENABLED=0 "$GO" build -trimpath -ldflags "-H=windowsgui -s -w" -o "$EXE" .)
rm -f launcher/payload.zip
echo dev > launcher/build.txt

# 5) 전달용 zip (exe + 안내문)
MAIL="$ROOT/build/mail/$ZIPNAME"
rm -rf "$MAIL" && mkdir -p "$MAIL"
cp "$EXE" "$MAIL/"
cp packaging/처음_읽어주세요.txt "$MAIL/"
perl -pi -e 's/\r?\n/\r\n/' "$MAIL/처음_읽어주세요.txt"
cp "$MAIL/처음_읽어주세요.txt" "$DIST/"
# 사용 가이드 폴더(docs/)가 있을 때만 함께 넣음
if [ -d docs ]; then
  cp docs/사용가이드.md "$MAIL/" && cp docs/사용가이드.md "$DIST/"
  cp -R docs/압류추심 "$MAIL/압류추심_가이드" && cp -R docs/압류추심 "$DIST/압류추심_가이드"
  cp -R docs/지급명령 "$MAIL/지급명령_가이드" && cp -R docs/지급명령 "$DIST/지급명령_가이드"
fi
ZIP="$DIST/${ZIPNAME}_v${VER}.zip"
"$PY" tools/make_zip.py "$MAIL" "$ZIP"
du -sh "$OUT" "$EXE" "$ZIP"
echo "완료: $EXE"
