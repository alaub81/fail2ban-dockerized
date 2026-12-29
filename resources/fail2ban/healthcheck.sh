#!/bin/sh
set -eu
if ! fail2ban-client ping >/dev/null 2>&1; then
  echo "healthcheck: fail2ban ping failed"
  exit 1
fi
status=$(fail2ban-client status)
count=$(printf '%s\n' "$status" | sed -n 's/.*Number of jail:[[:space:]]*\([0-9][0-9]*\).*/\1/p')
if [ -z "$count" ] || [ "$count" -eq 0 ]; then
  echo "healthcheck: no enabled jails"
  exit 1
fi
# SMTP availability is deliberately separate from firewall readiness.
for jail in ${F2B_REQUIRED_JAILS:-}; do
  if ! fail2ban-client status "$jail" >/dev/null 2>&1; then
    echo "healthcheck: required jail unavailable: $jail"
    exit 1
  fi
done
echo healthy
