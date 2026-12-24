#!/usr/bin/env bash
# Build the web app, copy it into the Android project and compile a debug APK (installable by hand).
set -euo pipefail
cd "$(dirname "$0")/.."
export JAVA_HOME="${JAVA_HOME:-$HOME/Downloads/AndroidStudio/jbr}"
export ANDROID_HOME="${ANDROID_HOME:-$LOCALAPPDATA/Android/Sdk}"
# Set VITE_DATA_URL to the online news folder, so the app updates by itself.
npm run build
if [ -n "${VITE_DATA_URL:-}" ]; then rm -rf dist/data/hours; fi  # past hours are read online
npx cap sync android
cd android
./gradlew assembleDebug --no-daemon -q
cp app/build/outputs/apk/debug/app-debug.apk ../NewsGlobe.apk
echo "APK: $(cd .. && pwd)/NewsGlobe.apk"
