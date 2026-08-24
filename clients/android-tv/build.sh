#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK_ROOT="${ANDROID_SDK_ROOT:-/opt/homebrew/share/android-commandlinetools}"
TOOLS_VERSION="${PETER_ZHOU_ANDROID_BUILD_TOOLS:-35.0.0}"
PLATFORM_VERSION="${PETER_ZHOU_ANDROID_PLATFORM:-35}"
TOOLS="$SDK_ROOT/build-tools/$TOOLS_VERSION"
ANDROID_JAR="$SDK_ROOT/platforms/android-$PLATFORM_VERSION/android.jar"
PACKAGE="com.peterzhou.tv"
JSON_OUTPUT=0
if [[ "${1:-}" == "--json" ]]; then
  JSON_OUTPUT=1
elif [[ $# -gt 0 ]]; then
  echo "usage: $0 [--json]" >&2
  exit 2
fi

for tool in aapt2 d8 zipalign apksigner; do
  if [[ ! -x "$TOOLS/$tool" ]]; then
    echo "missing Android build tool: $TOOLS/$tool" >&2
    exit 2
  fi
done
if [[ ! -f "$ANDROID_JAR" ]]; then
  echo "missing Android platform: $ANDROID_JAR" >&2
  exit 2
fi

BUILD="$ROOT/build"
KEY_CACHE="$ROOT/.android-cache"
mkdir -p "$KEY_CACHE"
python3 - "$BUILD" "$ROOT" <<'PY'
from pathlib import Path
import shutil
import sys

build = Path(sys.argv[1]).resolve()
root = Path(sys.argv[2]).resolve()
if build != root / "build":
    raise SystemExit("unsafe Android build directory")
shutil.rmtree(build, ignore_errors=True)
build.mkdir(parents=True)
PY
mkdir -p "$BUILD/classes" "$BUILD/dex"

"$TOOLS/aapt2" compile \
  --dir "$ROOT/app/src/main/res" \
  -o "$BUILD/compiled-res.zip"
"$TOOLS/aapt2" link \
  -o "$BUILD/unsigned-unaligned.apk" \
  -I "$ANDROID_JAR" \
  -A "$ROOT/app/src/main/assets" \
  --manifest "$ROOT/app/src/main/AndroidManifest.xml" \
  --min-sdk-version 23 \
  --target-sdk-version 28 \
  --version-code 5 \
  --version-name 0.2.3 \
  "$BUILD/compiled-res.zip"

SOURCES="$(find "$ROOT/app/src/main/java" -name '*.java' -type f | sort)"
javac \
  -source 8 \
  -target 8 \
  -bootclasspath "$ANDROID_JAR" \
  -d "$BUILD/classes" \
  $SOURCES
jar cf "$BUILD/classes.jar" -C "$BUILD/classes" .
"$TOOLS/d8" --lib "$ANDROID_JAR" --min-api 23 --output "$BUILD/dex" "$BUILD/classes.jar"
/usr/bin/zip -q -j "$BUILD/unsigned-unaligned.apk" "$BUILD/dex/classes.dex"
"$TOOLS/zipalign" -f 4 "$BUILD/unsigned-unaligned.apk" "$BUILD/aligned.apk"

KEYSTORE="$KEY_CACHE/debug.keystore"
if [[ ! -f "$KEYSTORE" ]]; then
  keytool -genkeypair \
    -keystore "$KEYSTORE" \
    -storepass android \
    -alias androiddebugkey \
    -keypass android \
    -dname "CN=Peter Zhou TV Debug,O=Peter Zhou,C=CN" \
    -keyalg RSA \
    -keysize 2048 \
    -validity 10000 \
    -noprompt >/dev/null 2>&1
fi

APK="$BUILD/peter-zhou-tv-debug.apk"
"$TOOLS/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-key-alias androiddebugkey \
  --ks-pass pass:android \
  --key-pass pass:android \
  --out "$APK" \
  "$BUILD/aligned.apk"
"$TOOLS/apksigner" verify --verbose --print-certs "$APK" >"$BUILD/signature.txt"
"$TOOLS/aapt2" dump badging "$APK" >"$BUILD/badging.txt"
"$TOOLS/aapt2" dump permissions "$APK" >"$BUILD/permissions.txt"
/usr/bin/unzip -l "$APK" >"$BUILD/contents.txt"
grep -q "package: name='$PACKAGE'" "$BUILD/badging.txt"
grep -q "launchable-activity: name='$PACKAGE.MainActivity'" "$BUILD/badging.txt"

if [[ "$JSON_OUTPUT" == "1" ]]; then
  python3 - "$APK" "$PACKAGE" <<'PY'
import json
from pathlib import Path
import sys

print(json.dumps({
    "schema_version": "peter_zhou_tv_build.v1",
    "status": "built",
    "package": sys.argv[2],
    "apk": str(Path(sys.argv[1]).resolve()),
}, ensure_ascii=False))
PY
else
  echo "apk=$APK"
  echo "package=$PACKAGE"
  echo "status=built"
fi
