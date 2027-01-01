#!/usr/bin/env bash
# 构建结束后再签名，避免项目依赖安装和 Gradle 直接接触私钥。
set -euo pipefail
umask 077
tools="${ANDROID_HOME:?}/build-tools/36.0.0"
store="$(mktemp "${RUNNER_TEMP:?}/sncp.XXXXXXXX")"
trap 'rm -f "$store"' EXIT
printf '%s' "${ANDROID_KEYSTORE_BASE64:?}" | base64 --decode > "$store"
unset ANDROID_KEYSTORE_BASE64
mkdir -p output
name="SNCP-${APK_VERSION:?}-${APK_BUILD:?}.apk"
"$tools/apksigner" sign --ks "$store" --ks-type PKCS12 --ks-key-alias sncp \
  --ks-pass env:ANDROID_KEYSTORE_PASSWORD --key-pass env:ANDROID_KEYSTORE_PASSWORD \
  --out "output/$name" android/app/build/outputs/apk/release/app-release-unsigned.apk
unset ANDROID_KEYSTORE_PASSWORD
cd output
report="$("$tools/apksigner" verify --verbose --print-certs "$name")"
fingerprint="$(printf '%s\n' "$report" | awk '/^Signer #1 certificate SHA-256 digest:/ {print $NF}')"
expected="1c8b2b7f20fe5aa46af8efd33139fbe5d357df27c4dde89b77936bfdd88c50f6"
if [[ "$fingerprint" != "$expected" ]]; then
  echo "::error::APK 签名与 SNCP 正式证书不符"
  exit 1
fi
badging="$("$tools/aapt" dump badging "$name")"
grep -Fq "package: name='top.handywote.sncpfoodmate' versionCode='$APK_BUILD' versionName='$APK_VERSION'" <<< "$badging"
sha256sum "$name" > "$name.sha256"
printf '### %s\n\n签名证书 SHA-256  `%s`\n\n' "$name" "$fingerprint" >> "$GITHUB_STEP_SUMMARY"
cat "$name.sha256" >> "$GITHUB_STEP_SUMMARY"
