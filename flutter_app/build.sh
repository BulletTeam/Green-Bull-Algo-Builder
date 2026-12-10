#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mode="${1:---release}"
case "$mode" in
  --ci-test)
    # Disposable CI signing identity; never distribute this APK.
    export GB_ANDROID_KEYSTORE="$work/ci-signing.p12"
    export GB_ANDROID_KEY_ALIAS=gb-ci-test
    GB_ANDROID_STORE_PASSWORD=$(openssl rand -hex 24)
    export GB_ANDROID_STORE_PASSWORD
    export GB_ANDROID_KEY_PASSWORD="$GB_ANDROID_STORE_PASSWORD"
    keytool -genkeypair -storetype PKCS12 -keystore "$GB_ANDROID_KEYSTORE" \
      -storepass:env GB_ANDROID_STORE_PASSWORD -keypass:env GB_ANDROID_KEY_PASSWORD \
      -alias "$GB_ANDROID_KEY_ALIAS" -keyalg RSA -keysize 2048 -validity 2 \
      -dname "CN=Green Bull disposable CI test" >/dev/null 2>&1
    ;;
  --release)
    : "${GB_ANDROID_KEYSTORE:?Release signing keystore required}"
    : "${GB_ANDROID_KEY_ALIAS:?Release key alias required}"
    : "${GB_ANDROID_STORE_PASSWORD:?Release keystore password required}"
    : "${GB_ANDROID_KEY_PASSWORD:?Release key password required}"
    : "${GB_ANDROID_CERT_SHA256:?Expected release certificate SHA-256 required}"
    test -f "$GB_ANDROID_KEYSTORE"
    export GB_ANDROID_KEYSTORE GB_ANDROID_KEY_ALIAS GB_ANDROID_STORE_PASSWORD GB_ANDROID_KEY_PASSWORD GB_ANDROID_CERT_SHA256
    ;;
  *) echo "Usage: build.sh --ci-test | --release" >&2; exit 2 ;;
esac
rm -f "$src/build/green-bull-release.apk" "$src/build/green-bull-debug.apk" "$src/build/release-verification.txt" "$src/build/SHA256SUMS"
flutter create --empty --no-pub --platforms=android --org app.greenbull --project-name green_bull "$work/app"
cd "$work/app"
cp "$src/lib/"*.dart lib/
cp "$src/android_src/"*.kt android/app/src/main/kotlin/app/greenbull/green_bull/
mkdir -p test android/app/src/main/res/xml
cp "$src/test/widget_test.dart" test/widget_test.dart
cp "$src/network_security_config.xml" android/app/src/main/res/xml/
python3 - <<'PY'
from pathlib import Path
import xml.etree.ElementTree as ET
path = Path('android/app/src/main/AndroidManifest.xml')
uri = 'http://schemas.android.com/apk/res/android'
ET.register_namespace('android', uri)
tree = ET.parse(path)
for perm in ('android.permission.INTERNET', 'android.permission.POST_NOTIFICATIONS', 'android.permission.RECEIVE_BOOT_COMPLETED'):
    tree.getroot().insert(0, ET.Element('uses-permission', {f'{{{uri}}}name': perm}))
app = tree.getroot().find('application')
app.set(f'{{{uri}}}networkSecurityConfig', '@xml/network_security_config')
app.set(f'{{{uri}}}label', 'Green Bull')
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.BuilderActivity', f'{{{uri}}}exported': 'false'})
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.SecureDeskActivity', f'{{{uri}}}exported': 'false'})
ET.SubElement(app, 'service', {f'{{{uri}}}name': '.NotificationService', f'{{{uri}}}exported': 'false',
                               f'{{{uri}}}permission': 'android.permission.BIND_JOB_SERVICE'})
tree.write(path, encoding='utf-8', xml_declaration=True)
# Flutter's generated project defaults release to debug signing. Replace
# that exact assignment; fail if the template changes rather than silently
# using the debug certificate. All secrets remain environment variables.
gradle = Path('android/app/build.gradle.kts')
s = gradle.read_text()
old = 'signingConfig = signingConfigs.getByName("debug")'
if s.count(old) != 1 or s.count('    buildTypes {') != 1:
    raise SystemExit('Unexpected Flutter Gradle signing template')
s = s.replace('    buildTypes {', '''    signingConfigs {
        create("gbRelease") {
            storeFile = file(System.getenv("GB_ANDROID_KEYSTORE"))
            storePassword = System.getenv("GB_ANDROID_STORE_PASSWORD")
            keyAlias = System.getenv("GB_ANDROID_KEY_ALIAS")
            keyPassword = System.getenv("GB_ANDROID_KEY_PASSWORD")
        }
    }
    buildTypes {''', 1)
s = s.replace(old, 'signingConfig = signingConfigs.getByName("gbRelease")', 1)
gradle.write_text(s)
PY
dart "$src/tool/check_api.dart"
flutter pub get
flutter analyze
flutter test
flutter build apk --release
apk=build/app/outputs/flutter-apk/app-release.apk
sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Android SDK required}}"
signer=$(find "$sdk/build-tools" -type f -name apksigner | sort -V | tail -1)
test -x "$signer"
"$signer" verify --verbose --print-certs "$apk" > "$work/signature.txt"
# Verify the actual APK signer against the configured keystore certificate,
# including SDK tools that report signers by SDK range rather than number.
keytool -exportcert -keystore "$GB_ANDROID_KEYSTORE" -alias "$GB_ANDROID_KEY_ALIAS" \
  -storepass:env GB_ANDROID_STORE_PASSWORD > "$work/signing-cert.der"
python3 - "$work/signature.txt" "$mode" "$work/signing-cert.der" <<'PY'
import hashlib,os,re,sys
from pathlib import Path
report=Path(sys.argv[1]).read_text()
expected=hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest()
lines=[line.strip() for line in report.splitlines() if "certificate SHA-256 digest:" in line and "Signer" in line]
digests=set()
for line in lines:
    m=re.fullmatch(r"(?:Signer(?: #[0-9]+| \([^)]*\))?|V[1234](?:\.[0-9]+)? Signer:?) certificate SHA-256 digest:\s*([0-9a-fA-F:]+)",line)
    if not m:
        raise SystemExit("Unrecognized APK signer report format")
    digest=m.group(1).replace(":","").lower()
    if not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise SystemExit("Malformed APK signer digest")
    digests.add(digest)
if digests!={expected}:
    raise SystemExit("APK signer does not match configured certificate")
if sys.argv[2]=="--release":
    pinned=os.environ["GB_ANDROID_CERT_SHA256"].replace(":","").lower()
    if not re.fullmatch(r"[0-9a-f]{64}",pinned) or pinned!=expected:
        raise SystemExit("Release certificate fingerprint mismatch")
PY
analyzer="$sdk/cmdline-tools/latest/bin/apkanalyzer"
test -x "$analyzer"
test "$("$analyzer" manifest debuggable "$apk")" = false
test "$("$analyzer" manifest application-id "$apk")" = app.greenbull.green_bull
mkdir -p "$src/build"
commit=$(git -C "$src" rev-parse HEAD 2>/dev/null || echo unknown)
apk_sha=$(sha256sum "$apk" | cut -d' ' -f1)
built_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
provenance="source_commit=$commit\napk_sha256=$apk_sha\nbuilt_utc=$built_utc\n"
if [ "$mode" = --ci-test ]; then
  printf "mode=release-build-ci-only\nmanifest_debuggable=false\napk_signature_verified=true\ndistributable=false\n$provenance" > "$src/build/release-verification.txt"
else
  cp "$apk" "$src/build/green-bull-release.apk"
  printf "mode=release-signed-client\nmanifest_debuggable=false\napk_signature_verified=true\nbackend_bundled=false\nlive_orders_enabled=false\n$provenance" > "$src/build/release-verification.txt"
  (cd "$src/build" && sha256sum green-bull-release.apk > SHA256SUMS)
fi
