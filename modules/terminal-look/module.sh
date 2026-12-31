# shellcheck shell=bash
# Adds the "Hermes Cyberpunk" profile to Terminal and makes it the default.

PROFILE="Hermes Cyberpunk"
# A path to a .plist can be given here for testing.
DOMAIN="${MATRIX_ENABLER_TERMINAL_DOMAIN:-com.apple.Terminal}"
BUDDY=/usr/libexec/PlistBuddy

read_key() { defaults read "$DOMAIN" "$1" 2>/dev/null; }

module_install() {
  local tmp key n=0
  tmp="$(mktemp -d)"
  defaults export "$DOMAIN" "$tmp/before.plist" 2>/dev/null || plutil -create xml1 "$tmp/before.plist"
  $BUDDY -x -c "Print ':Window Settings:$PROFILE'" "$tmp/before.plist" > "$tmp/now.plist" 2>/dev/null || true
  $BUDDY -x -c "Print" "$MOD_DIR/$PROFILE.terminal" > "$tmp/new.plist"

  if installed "$MODULE" && cmp -s "$tmp/now.plist" "$tmp/new.plist" &&
     [ "$(read_key "Default Window Settings")" = "$PROFILE" ] &&
     [ "$(read_key "Startup Window Settings")" = "$PROFILE" ]; then
    say "terminal-look: already installed"; rm -rf "$tmp"; return 0
  fi
  if dry; then
    say "terminal-look: would add the profile '$PROFILE' to Terminal and make it the default"
    rm -rf "$tmp"; return 0
  fi

  mkdir -p "$BACKUPS"; chmod 700 "$ME_HOME"
  cp "$tmp/before.plist" "$BACKUPS/com.apple.Terminal.plist"
  if ! installed "$MODULE"; then
    mkdir -p "$MOD_STATE"
    if [ -s "$tmp/now.plist" ]; then cp "$tmp/now.plist" "$MOD_STATE/profile.plist"; fi
    for key in "Default Window Settings" "Startup Window Settings"; do
      n=$((n + 1))
      read_key "$key" > "$MOD_STATE/key$n" || rm -f "$MOD_STATE/key$n"
    done
    if ! $BUDDY -c "Print ':Window Settings'" "$tmp/before.plist" >/dev/null 2>&1; then : > "$MOD_STATE/no-settings"; fi
  fi
  defaults write "$DOMAIN" "Window Settings" -dict-add "$PROFILE" "$(cat "$tmp/new.plist")"
  defaults write "$DOMAIN" "Default Window Settings" -string "$PROFILE"
  defaults write "$DOMAIN" "Startup Window Settings" -string "$PROFILE"
  rm -rf "$tmp"
  say "terminal-look: installed. Quit Terminal (Cmd+Q) and open it again."
}

module_uninstall() {
  local tmp key n=0
  tmp="$(mktemp -d)"
  defaults export "$DOMAIN" "$tmp/now.plist"
  mkdir -p "$BACKUPS"; chmod 700 "$ME_HOME"
  cp "$tmp/now.plist" "$BACKUPS/com.apple.Terminal.plist"

  $BUDDY -c "Delete ':Window Settings:$PROFILE'" "$tmp/now.plist" >/dev/null 2>&1 || true
  if [ -f "$MOD_STATE/profile.plist" ]; then
    $BUDDY -c "Add ':Window Settings:$PROFILE' dict" \
           -c "Merge '$MOD_STATE/profile.plist' ':Window Settings:$PROFILE'" "$tmp/now.plist" >/dev/null
  fi
  defaults import "$DOMAIN" "$tmp/now.plist"
  if [ -e "$MOD_STATE/no-settings" ] &&
     [ "$($BUDDY -c "Print ':Window Settings'" "$tmp/now.plist" | wc -l | tr -d ' ')" = 2 ]; then
    defaults delete "$DOMAIN" "Window Settings"
  fi
  for key in "Default Window Settings" "Startup Window Settings"; do
    n=$((n + 1))
    # Leave it alone if you have since chosen another profile.
    [ "$(read_key "$key")" = "$PROFILE" ] || continue
    if [ -f "$MOD_STATE/key$n" ]; then
      defaults write "$DOMAIN" "$key" -string "$(cat "$MOD_STATE/key$n")"
    else
      defaults delete "$DOMAIN" "$key"
    fi
  done
  rm -rf "$tmp" "$MOD_STATE"
  say "terminal-look: removed. Quit Terminal (Cmd+Q) and open it again."
}
