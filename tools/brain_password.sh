#!/usr/bin/env bash
# CoreMemory Brain web şifresini değiştirir (gizli prompt, argv'ye şifre koymaz).
# Kullanım: bash tools/brain_password.sh
set -euo pipefail

USER_NAME="${1:-huseyin}"
HTPASSWD="/etc/nginx/.htpasswd-corememory"

read -r -s -p "Yeni şifre (${USER_NAME}): " PW; echo
if [ "${#PW}" -lt 12 ]; then
  echo "Şifre en az 12 karakter olmalı." >&2; exit 1
fi

HASH="$(printf '%s' "$PW" | openssl passwd -apr1 -stdin)"
unset PW

TMP="$(mktemp)"
printf '%s:%s\n' "$USER_NAME" "$HASH" > "$TMP"
sudo install -o root -g www-data -m 640 "$TMP" "$HTPASSWD"
rm -f "$TMP"
unset HASH

sudo nginx -t
sudo systemctl reload nginx
echo "Şifre güncellendi: https://memory.pehlivancore.com/brain/ (kullanıcı: ${USER_NAME})"
