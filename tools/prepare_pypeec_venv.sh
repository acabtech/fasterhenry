#!/usr/bin/env bash
# Shared PyPEEC venv preparation for the Linux CI jobs.
#
# Extracted from the identical inline blocks in `.github/workflows/ci.yml`
# (the ARM matrix leg and the ubuntu-latest validation job, issue #555) so
# the version check, stamp rules and failed-cache handling live in one
# place. The workflow keeps the cache key, restore and save steps; both
# preparation steps call this script.
#
# Environment:
#   PYPEEC_VERSION  required  the pinned PyPEEC version (one workflow-scope pin)
#   CACHE_HIT       optional  'true' when actions/cache restored an entry
# Exits 0 with a restored-or-fresh venv at /tmp/pypeec-venv, or fails.
set -euo pipefail

: "${PYPEEC_VERSION:?PYPEEC_VERSION must be set}"
venv=/tmp/pypeec-venv
# Written last, after a *complete* install -- a tree without it is
# partial by definition, whatever else it happens to contain.
stamp="$venv/.ci-install-complete"
venv_ok() {
  [ -x "$venv/bin/python" ] || return 1
  [ -f "$stamp" ] && [ "$(cat "$stamp")" = "$PYPEEC_VERSION" ] || return 1
  "$venv/bin/python" -c 'import sys, importlib.metadata as md; import pypeec; sys.exit(0 if md.version("pypeec") == sys.argv[1] else 1)' "$PYPEEC_VERSION"
}
if venv_ok; then
  echo "pypeec venv: restored from cache in ${SECONDS}s (pypeec $PYPEEC_VERSION)"
  exit 0
fi
if [ "${CACHE_HIT:-false}" = 'true' ]; then
  echo "::warning::cached pypeec venv failed validation -- installing clean. The bad entry stays until its key expires; bump the salt in 'pypeec venv cache key' to evict it now."
fi
rm -rf "$venv"
python3 -m venv "$venv"
"$venv/bin/pip" install -q "pypeec==$PYPEEC_VERSION"
"$venv/bin/python" -c 'import sys, importlib.metadata as md; import pypeec; sys.exit(0 if md.version("pypeec") == sys.argv[1] else 1)' "$PYPEEC_VERSION"
printf '%s' "$PYPEEC_VERSION" > "$stamp"
echo "pypeec venv: clean install in ${SECONDS}s (pypeec $PYPEEC_VERSION)"
