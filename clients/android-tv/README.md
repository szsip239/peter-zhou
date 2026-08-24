# Peter Zhou Android TV Client

This client is a native TV shell with an embedded Android System WebView. Its bounded
full-screen display service renders only host-built `tv_content_bundle.v1` content from
app-specific storage, remains visible above vendor TV-input activities, and stops on
Back, host `stop`, or configured session expiry. It has no model adapter, grading logic,
router access, canonical student data, or Internet permission.

Build a debug APK with pinned Android SDK tools:

```bash
ANDROID_SDK_ROOT=/opt/homebrew/share/android-commandlinetools ./build.sh
```

Build artifacts and local debug signing material stay under ignored `build/`. Runtime
installation and publication are owned by `skills/peter-zhou/scripts/tv_display.py`.
`install.sh` always rebuilds the current fixed package, verifies the exact installed
version, replaces only an outdated fixed TCL package when that firmware cannot update
in place, and grants only the Android display-overlay app-op needed by that package.
