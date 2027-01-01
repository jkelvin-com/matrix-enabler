# shellcheck shell=bash
# A Hermes plugin: writes a handoff and carries on in a fresh conversation. Experimental, never in a default set.

module_install() {
  if plugins_current auto-handoff; then say "$MODULE: already installed"; return 0; fi
  plugins_free auto-handoff
  if dry; then say "$MODULE: would add $PLUGINS/auto-handoff and switch it on"; return 0; fi
  need_hermes
  config_keep
  plugins_copy auto-handoff
  if ! plugins_enable auto-handoff; then
    if [ ! -e "$MOD_STATE/done" ]; then module_remove; fi
    return 1
  fi
  say "$MODULE: installed, experimental. Start hermes again, then type /handoff-now when you want a fresh conversation."
  say "  It does nothing by itself. To let it move at 45 percent of the context:"
  say "  hermes config set plugins.entries.auto-handoff.settings.auto true"
}

module_remove() { plugins_remove auto-handoff; drop_dirs; rm -rf "$MOD_STATE"; }

module_uninstall() {
  module_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
