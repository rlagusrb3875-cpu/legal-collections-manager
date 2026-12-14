#!/bin/bash
# Mac에서 Windows용 실행 파일 하나(카드압류대상추출.exe)를 만든다.
#   PYTHON=/opt/homebrew/bin/python3.13 bash tools/build_windows.sh
# 결과: dist/카드압류대상추출.exe  +  dist/CardTarget_v<판>.zip (exe + 안내문)
# Go·go-winres 는 case-manager/.tools 것을 같이 쓴다. 파이썬 임베디드판도 그쪽 캐시를 먼저 찾는다.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
PYV=3.12.10
NAME="CardTarget"
APPNAME="카드압류대상추출"
VER=$(grep -E '^VERSION' app/main.py | cut -d'"' -f2)
CACHE="$ROOT/build/cache"
OUT="$ROOT/build/$NAME"
DIST="$ROOT/dist"
TOOLS="$ROOT/../case-manager/.tools"
if [ -z "${GO:-}" ] && [ -x "$TOOLS/go/bin/go" ]; then GO="$TOOLS/go/bin/go"; GOBIN_DIR="$TOOLS/bin"; fi
GO=${GO:-go}
GOBIN_DIR=${GOBIN_DIR:-$("$GO" env GOPATH)/bin}
export GOCACHE=${GOCACHE:-$TOOLS/gocache} GOPATH=${GOPATH:-$TOOLS/gopath} GOFLAGS=${GOFLAGS:--mod=mod}
PY=${PYTHON:-python3}

mkdir -p "$CACHE"
rm -rf "$OUT" "$DIST"
mkdir -p "$DIST" "$OUT/runtime" "$OUT/lib"

# 1) 파이썬 (Windows 임베디드판, 설치 불필요)
EMB="$CACHE/python-$PYV-embed-amd64.zip"
for OLD in "$ROOT/../case-manager/build/cache/python-$PYV-embed-amd64.zip" "$ROOT/../case-manager/build/cache/python-$PYV-embed-amd64.zip"; do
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
import site
EOF

# 2) 창 부품 (pywebview — Windows 는 Edge WebView2). 판 번호는 종합관리에서 확인한 것 그대로
PIPC="$ROOT/../case-manager/build/cache/pip"; [ -d "$PIPC" ] || PIPC="$CACHE/pip"
"$PY" -m pip install --quiet --disable-pip-version-check --target "$OUT/lib" \
  --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 \
  --only-binary=:all: --no-deps --cache-dir "$PIPC" \
  pywebview==6.2.1 bottle==0.13.4 typing_extensions==4.16.0 \
  pythonnet==3.2.1 clr_loader==0.3.1 cffi==2.1.1 pycparser==3.12 \
  openpyxl et_xmlfile pypdfium2 pillow \
  rapidocr==3.10.1 onnxruntime numpy opencv-python-headless shapely pyclipper \
  omegaconf pyyaml colorlog tqdm six requests urllib3 idna charset_normalizer certifi
"$PY" -m pip install --quiet --disable-pip-version-check --target "$OUT/lib" --no-deps --cache-dir "$PIPC" proxy_tools==0.1.0
find "$OUT/lib" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$OUT/lib/bin" "$OUT"/lib/*.dist-info/RECORD
rm -rf "$OUT/lib/webview/platforms/android" "$OUT/lib/webview/lib/WebBrowserInterop.x86.dll" 2>/dev/null || true
# RapidOCR 패키지에 딸린 모델(중국어 등)은 빼고, 쓰는 두 개만 넣는다 (법조치 자동화와 같은 모델 · 같은 확인값)
rm -rf "$OUT/lib/rapidocr/models"/*.onnx
MODELS="$CACHE/ocr_models"
mkdir -p "$MODELS"
for OLD in "$ROOT/../legal_auto/build/cache/ocr_models"/*.onnx; do [ -f "$MODELS/$(basename "$OLD")" ] || cp "$OLD" "$MODELS/" 2>/dev/null || true; done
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
BUILD=$(cd "$OUT/app" && find . -type f | LC_ALL=C sort | xargs shasum | shasum | cut -c1-8)
STAMP="$VER-$BUILD"
echo "$STAMP" > "$OUT/app/VERSION"
perl -pi -e 's/(<(?:script|link)[^>]*(?:src|href)="[^"?:]+\.(?:js|css))"/$1?v='"$STAMP"'"/g' "$OUT/app/web/index.html"
grep -q "app.js?v=$VER" "$OUT/app/web/index.html" || { echo "판 번호 붙이기 실패"; exit 1; }

# 4) 실행 파일
"$PY" tools/make_zip.py --contents "$OUT" launcher/payload.zip
echo "$STAMP" > launcher/version.txt
IFS=. read -r V1 V2 V3 <<< "$VER"
(cd launcher && rm -f *.syso && "$GOBIN_DIR/go-winres" simply --arch amd64 --icon ../packaging/icon.png --manifest gui \
   --product-name "$APPNAME" --file-description "카드 압류대상 추출 (KCB 카드 개설정보)" --original-filename "$APPNAME.exe" \
   --product-version "$V1.$V2.$V3.0" --file-version "$V1.$V2.$V3.0" --copyright "개인 프로젝트")
EXE="$DIST/$APPNAME.exe"
(cd launcher && GOOS=windows GOARCH=amd64 CGO_ENABLED=0 "$GO" build -trimpath -ldflags "-H=windowsgui -s -w" -o "$EXE" .)
rm -f launcher/payload.zip

# 5) 보내기용 zip (exe + 안내문)
MAIL="$ROOT/build/mail/$APPNAME"
rm -rf "$MAIL" && mkdir -p "$MAIL"
cp "$EXE" "$MAIL/"
cp packaging/처음_읽어주세요.txt "$MAIL/"
perl -pi -e 's/\r?\n/\r\n/' "$MAIL/처음_읽어주세요.txt"
cp "$MAIL/처음_읽어주세요.txt" "$DIST/"
ZIP="$DIST/${NAME}_v${VER}.zip"
"$PY" tools/make_zip.py "$MAIL" "$ZIP"
du -sh "$OUT" "$EXE" "$ZIP"
echo "완료: $EXE"
