# shellcheck shell=bash
# A Hermes desktop plugin. The app loads it by itself within a few seconds.

PLUGIN_DIR="$HERMES_DIR/desktop-plugins/expand-running-tasks"

module_install() {
  if cmp -s "$MOD_DIR/plugin.js" "$PLUGIN_DIR/plugin.js"; then
    say "tasks-open: already installed"; return 0
  fi
  if dry; then say "tasks-open: would add $PLUGIN_DIR/plugin.js"; return 0; fi
  if ! installed "$MODULE"; then
    mkdir -p "$MOD_STATE"
    if [ -f "$PLUGIN_DIR/plugin.js" ]; then cp -p "$PLUGIN_DIR/plugin.js" "$MOD_STATE/plugin.js"; fi
  fi
  make_dir "$PLUGIN_DIR"
  backup "$PLUGIN_DIR/plugin.js"
  cp "$MOD_DIR/plugin.js" "$PLUGIN_DIR/plugin.js"
  say "tasks-open: installed"
}

module_uninstall() {
  backup "$PLUGIN_DIR/plugin.js"
  if [ -f "$MOD_STATE/plugin.js" ]; then
    cp -p "$MOD_STATE/plugin.js" "$PLUGIN_DIR/plugin.js"
  else
    rm -f "$PLUGIN_DIR/plugin.js"
  fi
  drop_dirs
  rm -rf "$MOD_STATE"
  say "tasks-open: removed"
}
