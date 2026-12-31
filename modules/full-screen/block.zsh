# Terminal opens in full screen.
if [[ $TERM_PROGRAM == Apple_Terminal && -o interactive ]]; then
  launchctl kickstart gui/$UID/local.matrix-enabler.terminal-fullscreen &>/dev/null
fi
