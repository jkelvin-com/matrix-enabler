# shellcheck shell=bash
# A small launch agent that puts the first Terminal window in full screen, then exits.

LABEL=local.matrix-enabler.terminal-fullscreen
AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/$LABEL.plist"
SCRIPT="$ME_HOME/terminal-fullscreen.applescript"

xml_escape() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

module_install() {
  if without_block full-screen top | grep 'terminal-fullscreen' >/dev/null; then
    # (grep reads to the end on purpose: with pipefail, grep -q can break the pipe.)
    warn "full-screen: $ZSHRC already starts another terminal-fullscreen agent, so this was skipped."
    return 0
  fi
  if dry; then
    say "full-screen: would add $PLIST, $SCRIPT and a block at the top of $ZSHRC"
    return 0
  fi
  warn_if_not_zsh
  mkdir -p "$MOD_STATE"
  make_dir "$AGENTS"
  backup "$PLIST"
  cp "$MOD_DIR/terminal-fullscreen.applescript" "$SCRIPT"
  cat > "$PLIST" <<E
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$LABEL</string>
<key>ProgramArguments</key><array><string>/usr/bin/osascript</string><string>$(xml_escape "$SCRIPT")</string></array>
</dict></plist>
E
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST" ||
    warn "full-screen: the agent will load the next time you log in."
  add_block full-screen top "$MOD_DIR/block.zsh"
  say "full-screen: installed. macOS may ask once to let osascript control your Mac; say yes."
}

module_uninstall() {
  remove_block full-screen top
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST" "$SCRIPT"
  drop_dirs
  rm -rf "$MOD_STATE"
  say "full-screen: removed"
}
