# shellcheck shell=bash
# Types Apple's iCloud Passwords verification code into the extension's pop-up in Chrome. Never in a default set.

LABEL=local.matrix-enabler.passwords-coded
AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/$LABEL.plist"
SRC="$MOD_DIR/passwords_coded.swift"
BIN_DIR="$ME_HOME/passwords-coded"
BIN="$BIN_DIR/matrix-enabler-passwords"

passwords_plist() {
  cat <<E
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$LABEL</string>
<key>ProgramArguments</key><array><string>$(xml_escape "$BIN")</string></array>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>LimitLoadToSessionType</key><string>Aqua</string>
<key>StandardOutPath</key><string>$(xml_escape "$BIN_DIR/helper.log")</string>
<key>StandardErrorPath</key><string>$(xml_escape "$BIN_DIR/helper.log")</string>
</dict></plist>
E
}

module_install() {
  cat <<'E'

  WARNING: passwords-coded weakens the protection of your saved passwords.
  Apple shows a 6-digit code so that a person has to confirm that Chrome may use
  iCloud Passwords. This types the code for you. While it is on, anything that can
  open that pop-up in your Chrome gets past the check, without you.
  Keep it only if you accept that.
  Turn it off:  ./uninstall.sh --passwords-coded

E
  if installed "$MODULE" && built "$BIN" "$SRC" && passwords_plist | cmp -s - "$PLIST"; then
    say "$MODULE: already installed"; return 0
  fi
  if dry; then say "$MODULE: would build $BIN and add $PLIST"; return 0; fi
  need_macos 14
  need_swift
  build_swift "$BIN" "$SRC"
  mkdir -p "$MOD_STATE"
  make_dir "$AGENTS"
  backup "$PLIST"
  passwords_plist > "$PLIST"
  rm -f "$BIN_DIR/asked"   # a new build has to ask macOS again
  agent_start "$LABEL" "$PLIST"
  say "$MODULE: installed. Turn on matrix-enabler-passwords in System Settings > Privacy & Security,"
  say "  under Accessibility and under Screen & System Audio Recording. It starts within a minute after that."
}

module_uninstall() {
  agent_stop "$LABEL"
  rm -f "$PLIST"
  rm -rf "$BIN_DIR"
  drop_dirs
  rm -rf "$MOD_STATE"
  say "$MODULE: removed. You can also delete matrix-enabler-passwords from the two lists in Privacy & Security."
}
