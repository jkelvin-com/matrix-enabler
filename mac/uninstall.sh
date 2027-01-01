#!/bin/bash
# Removes Matrix Enabler modules and puts back what was there before.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

usage() {
  cat <<'E'
Usage: ./uninstall.sh [--dry-run] [--module-name ...]

With no module names, every installed module is removed.
Example: ./uninstall.sh --full-screen
E
}

CHOSEN=""
FAILED=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --all) CHOSEN="$ALL_MODULES" ;;
    -h|--help) usage; exit 0 ;;
    --*) is_module "${1#--}" || { usage >&2; die "unknown option $1"; }
         CHOSEN="$CHOSEN ${1#--}" ;;
    *) usage >&2; die "unknown option $1" ;;
  esac
  shift
done

check_system
[ -n "$CHOSEN" ] || CHOSEN="$ALL_MODULES"
if dry; then say "Dry run: nothing will be changed."; fi

# Last in, first out: then config.yaml can go back byte for byte.
ORDER=""
for m in $ALL_MODULES; do ORDER="$m $ORDER"; done

found=0
for m in $ORDER; do
  case " $CHOSEN " in *" $m "*) ;; *) continue ;; esac
  installed "$m" || continue
  found=1
  if dry; then say "$m: would be removed and the old setup put back"; continue; fi
  run_module uninstall "$m"
done
if [ "$found" -eq 0 ]; then say "Nothing to remove."; fi
if ! dry; then
  rmdir "$STATE" 2>/dev/null || true
  if [ -d "$ME_HOME/backups" ]; then say "Backups are kept in $ME_HOME/backups. Delete that folder when you no longer need it."; fi
fi
exit "$FAILED"
