#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
: "${SDK:?Android SDK required}"
TOOLS="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-35/android.jar"
test -f "$JAR"
for tool in aapt2 d8 zipalign apksigner; do test -x "$TOOLS/$tool"; done
rm -rf build
mkdir -p build/classes build/dex build/output
"$TOOLS/aapt2" compile --dir res -o build/resources.zip
"$TOOLS/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -o build/unsigned.apk build/resources.zip
javac --release 8 -classpath "$JAR" -d build/classes $(find src -name '*.java')
jar cf build/classes.jar -C build/classes .
"$TOOLS/d8" --lib "$JAR" --min-api 26 --output build/dex build/classes.jar
(cd build/dex && zip -q ../unsigned.apk classes.dex)
"$TOOLS/zipalign" -f -p 4 build/unsigned.apk build/aligned.apk
# Testing only. A caller can supply a persistent private debug keystore for upgrades.
KEYSTORE="${NEPSE_ANDROID_KEYSTORE:-$PWD/build/test.keystore}"
if [[ ! -f "$KEYSTORE" ]]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=NEPSE Research Test,O=Development,C=NP"
fi
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-key-alias androiddebugkey --ks-pass pass:android --key-pass pass:android --out build/output/NEPSE-Elite-Beta.apk build/aligned.apk
"$TOOLS/apksigner" verify --verbose --print-certs build/output/NEPSE-Elite-Beta.apk
"$TOOLS/aapt2" dump badging build/output/NEPSE-Elite-Beta.apk
(cd build/output && sha256sum NEPSE-Elite-Beta.apk > SHA256SUMS)
