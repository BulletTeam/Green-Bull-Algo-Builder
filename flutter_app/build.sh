#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
desk_origin=$(PYTHONDONTWRITEBYTECODE=1 python3 - "$src/../backend" <<'PY'
import os
import sys

sys.path.insert(0, sys.argv[1])
from private_desk_start import vps_https_origin

configured = os.environ.get('GB_ANDROID_DESK_ORIGIN', '')
try:
    print(vps_https_origin(configured) if configured else 'https://127.0.0.1:8443')
except ValueError as exc:
    raise SystemExit(str(exc)) from None
PY
)
vps_desk=false
if [ "$desk_origin" != 'https://127.0.0.1:8443' ]; then vps_desk=true; fi
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mode="${1:---release}"
apk_version_args=()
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
    : "${GB_ANDROID_VERSION_NAME:?Approved release version name required}"
    : "${GB_ANDROID_VERSION_CODE:?Approved monotonically increasing release version code required}"
    [[ "$GB_ANDROID_VERSION_NAME" =~ ^[0-9]+(\.[0-9]+){1,3}([-+][A-Za-z0-9.-]+)?$ ]]
    [[ "$GB_ANDROID_VERSION_CODE" =~ ^[1-9][0-9]{0,9}$ ]]
    # The verified previous signed artifact used versionCode 1. A new test
    # candidate must preserve its signing identity and target the approved
    # HTTPS origin. A device may have a higher version; check before install.
    (( GB_ANDROID_VERSION_CODE > 1 && GB_ANDROID_VERSION_CODE <= 2100000000 ))
    [[ "${GB_ANDROID_DESK_ORIGIN:-}" = 'https://32.237.71.230' ]]
    [[ "$desk_origin" = 'https://32.237.71.230' ]]
    pinned_release_cert=$(printf '%s' "$GB_ANDROID_CERT_SHA256" | tr -d ':' | tr '[:upper:]' '[:lower:]')
    [[ "$pinned_release_cert" = 'b9d0668f81e3a18a3af528e0673c46e2ab929f74337f1ea9049e71f84974e3eb' ]]
    apk_version_args=(--build-name="$GB_ANDROID_VERSION_NAME" --build-number="$GB_ANDROID_VERSION_CODE")
    release_commit=$(git -C "$src" rev-parse --verify HEAD)
    [[ "$release_commit" =~ ^[0-9a-f]{40}$ ]]
    test -z "$(git -C "$src" status --porcelain --untracked-files=all)"
    test -f "$GB_ANDROID_KEYSTORE"
    # Fail before creating a Flutter project if the protected environment has
    # the wrong keystore/alias. The same certificate is checked again against
    # the actual signed APK below.
    keytool -exportcert -keystore "$GB_ANDROID_KEYSTORE" -alias "$GB_ANDROID_KEY_ALIAS" \
      -storepass:env GB_ANDROID_STORE_PASSWORD > "$work/preflight-signing-cert.der"
    preflight_signer_sha=$(sha256sum "$work/preflight-signing-cert.der" | cut -d' ' -f1)
    test "$preflight_signer_sha" = "$pinned_release_cert"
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
python3 - "$desk_origin" <<'PY'
from pathlib import Path
import sys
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
app.set(f'{{{uri}}}icon', '@drawable/gb_launcher')
app.set(f'{{{uri}}}roundIcon', '@drawable/gb_launcher')
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.BuilderActivity', f'{{{uri}}}exported': 'false'})
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.SecureDeskActivity', f'{{{uri}}}exported': 'false'})
ET.SubElement(app, 'service', {f'{{{uri}}}name': '.NotificationService', f'{{{uri}}}exported': 'false',
                               f'{{{uri}}}permission': 'android.permission.BIND_JOB_SERVICE'})
tree.write(path, encoding='utf-8', xml_declaration=True)
# Render the same small bull silhouette as Private Desk. Keep detail inside
# the adaptive icon safe area; the base drawable also gives Android 24/25 an
# actual Green Bull icon instead of Flutter's generated template.
res = Path('android/app/src/main/res')
for name in ('drawable', 'drawable-v26', 'drawable-v33', 'values'):
    (res / name).mkdir(parents=True, exist_ok=True)
desk_values = ET.Element('resources')
ET.SubElement(desk_values, 'string', {'name': 'gb_private_desk_origin', 'translatable': 'false'}).text = sys.argv[1]
ET.ElementTree(desk_values).write(res / 'values' / 'gb_private_desk.xml', encoding='utf-8', xml_declaration=True)
mark = ("M24,35 C29,42 38,43 44,38 L50,42 H58 L64,38 "
        "C70,43 79,42 84,35 C83,48 76,53 67,54 L65,67 "
        "L57,76 H51 L43,67 L41,54 C32,53 25,48 24,35 Z")
details = "M43,54 L49,58 M65,54 L59,58 M51,66 H57"
head = (f'<vector xmlns:android="{uri}" android:width="108dp" android:height="108dp" '
        'android:viewportWidth="108" android:viewportHeight="108">')
glyph = (f'<path android:fillColor="#37D6A0" android:pathData="{mark}"/>'
         f'<path android:fillColor="#00000000" android:strokeColor="#0D1C16" '
         f'android:strokeWidth="3.2" android:strokeLineCap="round" android:pathData="{details}"/>')
tile = ('<path android:fillColor="#0D1C16" android:pathData="M21,5 H87 Q103,5 103,21 '
        'V87 Q103,103 87,103 H21 Q5,103 5,87 V21 Q5,5 21,5 Z"/>')
(res / 'drawable' / 'gb_launcher.xml').write_text(head + tile + glyph + '</vector>', encoding='utf-8')
(res / 'drawable' / 'gb_launcher_foreground.xml').write_text(head + glyph + '</vector>', encoding='utf-8')
(res / 'values' / 'gb_launcher_colors.xml').write_text(
    '<resources><color name="gb_launcher_background">#0D1C16</color></resources>', encoding='utf-8')
adaptive = (f'<adaptive-icon xmlns:android="{uri}">'
            '<background android:drawable="@color/gb_launcher_background"/>'
            '<foreground android:drawable="@drawable/gb_launcher_foreground"/>')
(res / 'drawable-v26' / 'gb_launcher.xml').write_text(adaptive + '</adaptive-icon>', encoding='utf-8')
(res / 'drawable-v33' / 'gb_launcher.xml').write_text(
    adaptive + '<monochrome android:drawable="@drawable/gb_launcher_foreground"/></adaptive-icon>',
    encoding='utf-8')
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
flutter build apk --release --dart-define="GB_VPS_DESK=$vps_desk" "${apk_version_args[@]}"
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
numbers=re.findall(r"^Number of signers: (\d+)$",report,re.M)
if numbers and numbers!=["1"]:
    raise SystemExit("APK must contain exactly one signer")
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
application_id=$("$analyzer" manifest application-id "$apk")
test "$application_id" = app.greenbull.green_bull
# Read the origin from the signed binary, never just the configured input.
aapt2="$(dirname "$signer")/aapt2"
test -x "$aapt2"
"$aapt2" dump resources "$apk" > "$work/apk-resources.txt"
python3 - "$work/apk-resources.txt" "$desk_origin" <<'GB_ORIGIN_CHECK'
import re,sys
from pathlib import Path
text=Path(sys.argv[1]).read_text()
blocks=re.findall(r'^\s*resource 0x[0-9a-f]+ string/gb_private_desk_origin\s*\n((?:\s+\([^\n]*\) [^\n]+\n)+)',text,re.M)
if len(blocks)!=1:
    raise SystemExit("Missing or ambiguous embedded Desk origin")
values=re.findall(r'^\s*\(([^\n]*)\) "([^"\n]+)"\s*$',blocks[0],re.M)
if values != [('',sys.argv[2])]:
    raise SystemExit("Embedded Desk origin mismatch or resource overlay")
GB_ORIGIN_CHECK
version_name=$("$analyzer" manifest version-name "$apk")
version_code=$("$analyzer" manifest version-code "$apk")
[[ "$version_name" =~ ^[0-9]+(\.[0-9]+){1,3}([-+][A-Za-z0-9.-]+)?$ ]]
[[ "$version_code" =~ ^[1-9][0-9]{0,9}$ ]]
(( version_code <= 2100000000 ))
signer_cert_sha=$(sha256sum "$work/signing-cert.der" | cut -d' ' -f1)
[[ "$signer_cert_sha" =~ ^[0-9a-f]{64}$ ]]
if [ "$mode" = --release ]; then
  test "$version_name" = "$GB_ANDROID_VERSION_NAME"
  test "$version_code" = "$GB_ANDROID_VERSION_CODE"
fi
mkdir -p "$src/build"
commit=$(git -C "$src" rev-parse HEAD 2>/dev/null || echo unknown)
if [ "$mode" = --release ]; then test "$commit" = "$release_commit"; fi
apk_sha=$(sha256sum "$apk" | cut -d' ' -f1)
built_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
provenance="source_commit=$commit\napk_sha256=$apk_sha\nbuilt_utc=$built_utc\nvps_desk=$vps_desk\ndesk_origin=$desk_origin\napplication_id=$application_id\nversion_name=$version_name\nversion_code=$version_code\nsigner_cert_sha256=$signer_cert_sha\n"
if [ "$mode" = --ci-test ]; then
  printf "mode=release-build-ci-only\nmanifest_debuggable=false\napk_signature_verified=true\ndistributable=false\n$provenance" > "$src/build/release-verification.txt"
else
  cp "$apk" "$src/build/green-bull-release.apk"
  printf "mode=release-signed-client\nmanifest_debuggable=false\napk_signature_verified=true\nbackend_bundled=false\nlive_orders_enabled=false\n$provenance" > "$src/build/release-verification.txt"
  (cd "$src/build" && sha256sum green-bull-release.apk > SHA256SUMS)
fi
