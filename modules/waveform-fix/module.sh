# shellcheck shell=bash
# Patches one source file of the Hermes desktop app (NousResearch/hermes-agent issue 181173).

SRC="$HERMES_DIR/hermes-agent"
PATCH="$MOD_DIR/waveform-181173.patch"
TARGET="$SRC/apps/desktop/src/app/chat/composer/hooks/use-voice-conversation.ts"

patch_state() {
  if ( cd "$SRC" && git apply --reverse --check "$PATCH" ) 2>/dev/null; then echo applied
  elif ( cd "$SRC" && git apply --check "$PATCH" ) 2>/dev/null; then echo clean
  else echo conflict; fi
}

module_install() {
  [ -f "$TARGET" ] || { warn "waveform-fix: no Hermes source at $SRC, so this was skipped."; return 1; }
  case "$(patch_state)" in
    applied) say "waveform-fix: already applied"; return 0 ;;
    conflict) warn "waveform-fix: this Hermes version has different code (maybe already fixed). Nothing was touched."; return 1 ;;
  esac
  if dry; then say "waveform-fix: would patch $TARGET"; return 0; fi
  backup "$TARGET"
  ( cd "$SRC" && git apply "$PATCH" )
  mkdir -p "$MOD_STATE"
  say "waveform-fix: source patched. To build it, run: hermes desktop --build-only"
  warn "this changes the Hermes app source. A Hermes update may drop it; run this again if so."
}

module_uninstall() {
  if [ ! -f "$TARGET" ]; then rm -rf "$MOD_STATE"; say "waveform-fix: Hermes source is gone, nothing to undo"; return 0; fi
  case "$(patch_state)" in
    applied)
      backup "$TARGET"
      ( cd "$SRC" && git apply --reverse "$PATCH" )
      say "waveform-fix: source restored. To rebuild, run: hermes desktop --build-only" ;;
    clean) say "waveform-fix: a Hermes update had already removed it" ;;
    conflict) warn "waveform-fix: the code has changed since, so it was left alone. The original is in $ME_HOME/backups."; return 1 ;;
  esac
  rm -rf "$MOD_STATE"
}
