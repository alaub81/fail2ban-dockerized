#!/usr/bin/env bash
# Validate configuration and extraction with the pinned official Renovate image.
set -euo pipefail
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$PROJECT_DIR"
if (( $# != 0 )); then
  echo "Usage: ./tests/dependency-check.sh" >&2
  exit 2
fi
for tool in docker jq; do
  command -v "$tool" >/dev/null || { echo "Missing dependency: $tool" >&2; exit 1; }
done
image=$(jq -er .renovate test-images.json)
docker run --rm --network none --entrypoint renovate-config-validator \
  -v "$PWD/renovate.json:/config/renovate.json:ro" "$image" --strict /config/renovate.json
docker run --rm --network none --entrypoint node \
  -v "$PWD/renovate.json:/config/renovate.json:ro" \
  -v "$PWD/lint-tools.json:/config/lint-tools.json:ro" \
  -v "$PWD/test-images.json:/config/test-images.json:ro" \
  -v "$PWD/tests/renovate-extract.cjs:/config/extract.cjs:ro" "$image" /config/extract.cjs
