#!/usr/bin/env bash
# Build one local platform for the same reusable container and scan checks as CI.
set -euo pipefail
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$PROJECT_DIR"
if (( $# < 1 || $# > 2 )) || [[ ! $1 =~ ^linux/(amd64|arm64)$ ]]; then
  echo "Usage: ./tools/build_image.sh linux/amd64|linux/arm64 [image:tag]" >&2
  exit 2
fi
exec docker buildx build --pull --load --platform "$1" --tag "${2:-fail2ban-journald:latest}" resources/fail2ban
