# shellcheck shell=bash
# A zsh function around hermes that types "/voice on" for you at start.

module_install() {
  if without_block voice-auto-on bottom |
     grep -E '^[[:space:]]*(alias[[:space:]]+hermes=|function[[:space:]]+hermes([[:space:]({]|$)|hermes[[:space:]]*\(\))' >/dev/null; then
    warn "voice-auto-on: $ZSHRC already has its own hermes alias or function, so this was skipped."
    return 0
  fi
  if dry; then say "voice-auto-on: would add a block at the end of $ZSHRC"; return 0; fi
  warn_if_not_zsh
  mkdir -p "$MOD_STATE"
  add_block voice-auto-on bottom "$MOD_DIR/block.zsh"
  say "voice-auto-on: installed. Open a new Terminal window and run hermes."
}

module_uninstall() {
  remove_block voice-auto-on bottom
  rm -rf "$MOD_STATE"
  say "voice-auto-on: removed"
}
