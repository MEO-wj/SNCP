#!/usr/bin/env bash
# 仅在维护者本机执行，密钥和随机密码只通过标准输入交给 GitHub CLI。
set -euo pipefail
repo='MEO-wj/SNCP'
dir="$HOME/.config/sncp-android"
if ! command -v gh >/dev/null; then
  echo '请先安装 GitHub CLI 并执行 gh auth login' >&2
  exit 1
fi
gh auth status --hostname github.com >/dev/null
test -s "$dir/release.p12" && test -s "$dir/password" || { echo '未找到签名文件' >&2; exit 1; }
openssl pkcs12 -in "$dir/release.p12" -passin "file:$dir/password" -clcerts -nokeys |
  openssl x509 -outform DER |
  openssl dgst -sha256 | grep -q '1c8b2b7f20fe5aa46af8efd33139fbe5d357df27c4dde89b77936bfdd88c50f6'
openssl base64 -A -in "$dir/release.p12" | gh secret set ANDROID_KEYSTORE_BASE64 --repo "$repo"
gh secret set ANDROID_KEYSTORE_PASSWORD --repo "$repo" < "$dir/password"
echo 'SNCP Android 签名凭据已配置'
