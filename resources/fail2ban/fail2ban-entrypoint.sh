#!/bin/sh
set -eu
umask 077
python3 /usr/local/lib/fail2ban/render_config.py
if [ "${F2B_WAIT_BEFORE_START:-0}" -gt 0 ]; then
  echo "entrypoint: waiting ${F2B_WAIT_BEFORE_START}s before start"
  sleep "$F2B_WAIT_BEFORE_START"
fi
mkdir -p /run/fail2ban
exec fail2ban-server -f
