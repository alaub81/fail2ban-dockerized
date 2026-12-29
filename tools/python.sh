#!/usr/bin/env bash
# Shared Python selection for the local shell entrypoints.
select_python() {
  local candidate
  for candidate in python3.15 python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
      PYTHON_RUNNER=$(command -v "$candidate")
      export PYTHON_RUNNER
      return
    fi
  done
  echo "Python 3.10+ is required; install it and rerun this command." >&2
  return 1
}
