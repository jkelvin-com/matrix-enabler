# shellcheck shell=bash
# Shared by chrome-bar-close and chrome-auto-allow. One small program runs for both,
# and it only does the jobs whose modules are installed.

LABEL=local.matrix-enabler.chrome
AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/$LABEL.plist"
SRC_DIR="$ROOT/lib/chrome-helper"
BIN_DIR="$ME_HOME/chrome"
BIN="$BIN_DIR/matrix-enabler-chrome"

chrome_sum() { cat "$SRC_DIR/match.swift" "$SRC_DIR/main.swift" | shasum -a 256 | cut -d ' ' -f 1; }

chrome_plist() {
  cat <<E
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$LABEL</string>
<key>ProgramArguments</key><array>
<string>$(xml_escape "$BIN")</string>
E
  if installed chrome-bar-close; then echo "<string>--close-bar</string>"; fi
  if installed chrome-auto-allow; then echo "<string>--allow</string>"; fi
  cat <<E
</array>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>LimitLoadToSessionType</key><string>Aqua</string>
<key>StandardOutPath</key><string>$(xml_escape "$BIN_DIR/helper.log")</string>
<key>StandardErrorPath</key><string>$(xml_escape "$BIN_DIR/helper.log")</string>
</dict></plist>
E
}

# Build on this Mac. The same source is not built twice, because macOS asks for the permission again after a new build.
chrome_build() {
  local tmp
  if [ -x "$BIN" ] && [ "$(cat "$BIN_DIR/source.sum" 2>/dev/null)" = "$(chrome_sum)" ]; then return 0; fi
  tmp="$(mktemp -d)"
  if ! swiftc -O -o "$tmp/matrix-enabler-chrome" "$SRC_DIR/match.swift" "$SRC_DIR/main.swift"; then
    rm -rf "$tmp"; warn "$MODULE: the helper did not build."; return 1
  fi
  mkdir -p "$BIN_DIR"
  mv -f "$tmp/matrix-enabler-chrome" "$BIN"
  chrome_sum > "$BIN_DIR/source.sum"
  rm -rf "$tmp"
}

chrome_install() {
  if installed "$MODULE" && [ -x "$BIN" ] && [ "$(cat "$BIN_DIR/source.sum" 2>/dev/null)" = "$(chrome_sum)" ] &&
     chrome_plist | cmp -s - "$PLIST"; then
    say "$MODULE: already installed"; return 0
  fi
  if dry; then say "$MODULE: would build $BIN and add $PLIST"; return 0; fi
  need_swift
  chrome_build
  mkdir -p "$MOD_STATE"
  make_dir "$AGENTS"
  backup "$PLIST"
  chrome_plist > "$PLIST"
  agent_start "$LABEL" "$PLIST"
  say "$MODULE: installed. Turn on matrix-enabler-chrome in System Settings > Privacy & Security > Accessibility."
}

chrome_uninstall() {
  local other
  for other in chrome-bar-close chrome-auto-allow; do
    if [ "$other" = "$MODULE" ] || ! installed "$other"; then continue; fi
    # The other module still needs the helper: restart it without this job.
    drop_dirs
    rm -rf "$MOD_STATE"
    chrome_plist > "$PLIST"
    agent_start "$LABEL" "$PLIST"
    say "$MODULE: removed"
    return 0
  done
  agent_stop "$LABEL"
  rm -f "$PLIST"
  rm -rf "$BIN_DIR"
  drop_dirs
  rm -rf "$MOD_STATE"
  say "$MODULE: removed. You can also delete matrix-enabler-chrome from the Accessibility list."
}
