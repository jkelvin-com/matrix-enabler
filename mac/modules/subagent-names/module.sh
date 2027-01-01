# shellcheck shell=bash
# A Hermes plugin: short names for helper (subagent) sessions, with model and effort at the end.

module_install() {
  if plugins_current subagent-names; then say "$MODULE: already installed"; return 0; fi
  plugins_free subagent-names
  if dry; then say "$MODULE: would add $PLUGINS/subagent-names and switch it on"; return 0; fi
  need_hermes
  config_keep
  plugins_copy subagent-names
  if ! plugins_enable subagent-names; then
    if [ ! -e "$MOD_STATE/done" ]; then module_remove; fi
    return 1
  fi
  say "$MODULE: installed. Start hermes again to use it."
}

module_remove() { plugins_remove subagent-names; drop_dirs; rm -rf "$MOD_STATE"; }

module_uninstall() {
  module_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
