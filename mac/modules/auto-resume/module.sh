# shellcheck shell=bash
# A Hermes scheduled job that continues work a usage limit stopped. No model runs until it finds some.
# Set MATRIX_ENABLER_NOTIFY=telegram:<your chat id> (or any Hermes delivery target) for one short line.

SCRIPT="$HERMES_DIR/scripts/auto_resume.py"
JOBS="$HERMES_DIR/cron/jobs.json"

job_id()     { cat "$MOD_STATE/job" 2>/dev/null || true; }
job_exists() { [ -n "$(job_id)" ] && grep -q "\"$(job_id)\"" "$JOBS" 2>/dev/null; }

module_install() {
  local out id
  if [ -e "$SCRIPT" ] && [ ! -d "$MOD_STATE" ]; then
    warn "auto-resume: $SCRIPT already exists and is not ours, so this was skipped."; return 1
  fi
  if dry; then say "auto-resume: would add $SCRIPT and a Hermes job that runs it every 9 minutes"; return 0; fi
  command -v hermes >/dev/null 2>&1 || { warn "auto-resume: the hermes command is not on your PATH."; return 1; }
  mkdir -p "$MOD_STATE"
  make_dir "$HERMES_DIR/scripts"
  if ! cmp -s "$MOD_DIR/auto_resume.py" "$SCRIPT"; then cp "$MOD_DIR/auto_resume.py" "$SCRIPT"; fi
  if ! job_exists; then
    out="$(hermes cron create "every 9m" --name auto-resume --script auto_resume.py --no-agent \
      --deliver "${MATRIX_ENABLER_NOTIFY:-local}" --failure-deliver local --no-wrap-response 2>&1)" || true
    id="$(printf '%s\n' "$out" | sed -n 's/^Created job: \([A-Za-z0-9]*\).*/\1/p')"
    if [ -z "$id" ]; then
      rm -f "$SCRIPT"; drop_dirs; rm -rf "$MOD_STATE"
      warn "auto-resume: Hermes did not add the job: $out"; return 1
    fi
    printf '%s\n' "$id" > "$MOD_STATE/job"
  fi
  say "auto-resume: installed, Hermes job $(job_id), every 9 minutes."
  say "  Continued jobs spend your own Claude usage. Pause it with: hermes cron pause $(job_id)"
}

module_uninstall() {
  if job_exists; then hermes cron remove "$(job_id)" >/dev/null; fi
  rm -f "$SCRIPT"
  drop_dirs
  rm -rf "$MOD_STATE"
  say "auto-resume: removed. Its history stays in $HERMES_DIR/auto-resume, so nothing runs twice if you add it again."
}
