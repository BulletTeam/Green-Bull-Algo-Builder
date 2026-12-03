#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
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
tree.getroot().insert(0, ET.Element('uses-permission', {f'{{{uri}}}name':'android.permission.INTERNET'}))
app = tree.getroot().find('application')
app.set(f'{{{uri}}}networkSecurityConfig', '@xml/network_security_config')
app.set(f'{{{uri}}}label', 'Green Bull')
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.BuilderActivity', f'{{{uri}}}exported': 'false'})
ET.SubElement(app, 'activity', {f'{{{uri}}}name': '.SecureDeskActivity', f'{{{uri}}}exported': 'false'})
tree.write(path, encoding='utf-8', xml_declaration=True)
PY
dart "$src/tool/check_api.dart"
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
mkdir -p "$src/build"
cp build/app/outputs/flutter-apk/app-debug.apk "$src/build/green-bull-debug.apk"
