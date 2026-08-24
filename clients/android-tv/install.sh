#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE="com.peterzhou.tv"
ACTIVITY="$PACKAGE/.MainActivity"
SERIAL=""
TCL_VENDOR=0
JSON_OUTPUT=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --serial)
      SERIAL="${2:-}"
      shift 2
      ;;
    --tcl-vendor)
      TCL_VENDOR=1
      shift
      ;;
    --json)
      JSON_OUTPUT=1
      shift
      ;;
    *)
      echo "usage: $0 --serial <private-ip:port> [--tcl-vendor] [--json]" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$SERIAL" ]]; then
  echo "--serial is required" >&2
  exit 2
fi
python3 - "$SERIAL" <<'PY'
import ipaddress
import sys

serial = sys.argv[1]
host, separator, port = serial.rpartition(":")
try:
    address = ipaddress.ip_address(host)
    parsed_port = int(port)
except (ValueError, TypeError):
    raise SystemExit("TV serial must be a private IP and ADB port")
if not separator or not address.is_private or not 1 <= parsed_port <= 65535:
    raise SystemExit("TV serial must be a private IP and ADB port")
PY

ADB="${PETER_ZHOU_ADB:-$(command -v adb || true)}"
if [[ -z "$ADB" || ! -x "$ADB" ]]; then
  echo "adb not found; install Android Platform-Tools or set PETER_ZHOU_ADB" >&2
  exit 2
fi
APK="$ROOT/build/peter-zhou-tv-debug.apk"
"$ROOT/build.sh" >/dev/null

SDK_ROOT="${ANDROID_SDK_ROOT:-/opt/homebrew/share/android-commandlinetools}"
TOOLS_VERSION="${PETER_ZHOU_ANDROID_BUILD_TOOLS:-35.0.0}"
AAPT2="$SDK_ROOT/build-tools/$TOOLS_VERSION/aapt2"
if [[ ! -x "$AAPT2" ]]; then
  echo "missing Android package inspector: $AAPT2" >&2
  exit 2
fi
BADGING="$($AAPT2 dump badging "$APK")"
if ! printf '%s\n' "$BADGING" | grep -q "package: name='$PACKAGE'"; then
  echo "refusing to install an unexpected Android package" >&2
  exit 3
fi
VERSION_CODE="$(printf '%s\n' "$BADGING" | sed -nE "s/.*versionCode='([0-9]+)'.*/\1/p" | head -1)"
if [[ -z "$VERSION_CODE" ]]; then
  echo "unable to read Android package version" >&2
  exit 3
fi

python3 - "$ADB" "$SERIAL" <<'PY'
import subprocess
import sys

adb, serial = sys.argv[1:]
try:
    connected = subprocess.run(
        [adb, "connect", serial],
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )
    state = subprocess.run(
        [adb, "-s", serial, "get-state"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
except subprocess.TimeoutExpired:
    raise SystemExit("Android TV ADB connection timed out")
if connected.returncode != 0 or state.returncode != 0 or state.stdout.strip() != "device":
    raise SystemExit("Android TV is not ready for installation")
PY

installed_version() {
  "$ADB" -s "$SERIAL" shell dumpsys package "$PACKAGE" 2>/dev/null \
    | sed -nE 's/^[[:space:]]*versionCode=([0-9]+).*/\1/p' \
    | head -1
}

INSTALL_LOG="$ROOT/build/install.txt"
set +e
"$ADB" -s "$SERIAL" install -r "$APK" >"$INSTALL_LOG" 2>&1
install_status=$?
set -e
INSTALLER="adb_package_manager"
if ! grep -q "Success" "$INSTALL_LOG"; then
  if [[ "$TCL_VENDOR" != "1" ]] || ! grep -q "disabled from pm by system default" "$INSTALL_LOG"; then
    cat "$INSTALL_LOG" >&2
    exit "$install_status"
  fi
  INSTALLER="tcl_package_installer_renew"
  previous_version="$(installed_version || true)"
  if [[ -n "$previous_version" && "$previous_version" != "$VERSION_CODE" ]]; then
    if ! "$ADB" -s "$SERIAL" uninstall "$PACKAGE" >/dev/null; then
      echo "unable to replace the outdated fixed Android TV package" >&2
      exit 4
    fi
  fi
  REMOTE_APK="/sdcard/Download/peter-zhou-tv.apk"
  "$ADB" -s "$SERIAL" push "$APK" "$REMOTE_APK" >/dev/null
  "$ADB" -s "$SERIAL" shell am startservice \
    -a com.tcl.packageinstaller.service.renew.PackageInstallerService \
    --es uri "file://$REMOTE_APK" \
    --es currentPackageName "$PACKAGE" \
    --es version_code "$VERSION_CODE" \
    --es install_flag sdcard >/dev/null
  installed=0
  attempt=0
  while [[ "$attempt" -lt 15 ]]; do
    current_version="$(installed_version || true)"
    if [[ "$current_version" == "$VERSION_CODE" ]]; then
      installed=1
      break
    fi
    attempt=$((attempt + 1))
    sleep 1
  done
  "$ADB" -s "$SERIAL" shell rm "$REMOTE_APK" >/dev/null || true
  if [[ "$installed" != "1" ]]; then
    echo "TCL PackageInstallerRenew did not install $PACKAGE" >&2
    exit 4
  fi
fi

current_version="$(installed_version || true)"
if [[ "$current_version" != "$VERSION_CODE" ]]; then
  echo "installed Android package version does not match the built APK" >&2
  exit 4
fi

if ! "$ADB" -s "$SERIAL" shell appops set \
  "$PACKAGE" SYSTEM_ALERT_WINDOW allow >/dev/null; then
  echo "unable to grant the fixed TV display overlay permission" >&2
  exit 4
fi

LAUNCH_LOG="$ROOT/build/launch.txt"
"$ADB" -s "$SERIAL" shell am start -W -n "$ACTIVITY" >"$LAUNCH_LOG"
if ! grep -q "Status: ok" "$LAUNCH_LOG"; then
  cat "$LAUNCH_LOG" >&2
  exit 4
fi

if [[ "$JSON_OUTPUT" == "1" ]]; then
  python3 - "$PACKAGE" "$INSTALLER" <<'PY'
import json
import sys

print(json.dumps({
    "schema_version": "peter_zhou_tv_install.v1",
    "status": "installed",
    "package": sys.argv[1],
    "installer": sys.argv[2],
}, ensure_ascii=False))
PY
else
  echo "status=installed"
  echo "package=$PACKAGE"
  echo "installer=$INSTALLER"
fi
