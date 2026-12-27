#!/bin/sh
# Builds both apps with the current harness and the current code of the branch.
export ANDROID_HOME=/opt/homebrew/share/android-commandlinetools JAVA_HOME=/opt/homebrew/Cellar/openjdk@17/17.0.19/libexec/openjdk.jdk/Contents/Home
cd "$(dirname "$0")" || exit 1
rsync -a --delete --exclude BenchActivity.java ../projects/taowen_bionicx/android/app/src/main/java/ app-after/app/src/main/java/
for v in before after; do cp harness/BenchActivity.java app-$v/app/src/main/java/com/winlator/; (cd app-$v && ./gradlew --no-daemon -q :app:assembleDebug 2>&1 | grep -vE "SDK XML|^Note" | head -20); done
