# Interactive `hermes`, and resuming a chat with -c/--continue or -r/--resume,
# start with voice mode armed (press Ctrl+B once, then just talk).
# Queues "/voice on" as type-ahead; Hermes runs it once its prompt is ready.
# Skip once with: command hermes
hermes() {
  # "hermes /voice on" is the same as bare hermes.
  [[ "$*" == "/voice on" ]] && set --
  local arm=0 val rc
  case "$#:$1" in
    0:|1:-c|1:--continue) arm=1 ;;
    2:-c|2:--continue|2:-r|2:--resume) val=$2 ;;
    1:--continue=?*|1:--resume=?*) val=${1#*=} ;;
  esac
  # One plain lowercase word could be a subcommand (hermes -c doctor): leave those alone.
  if [[ -n $val && $val != -* ]] && [[ $val == latest || $val == *[^a-z-]* ]]; then arm=1; fi
  if (( ! arm )) || [[ ! -t 0 || ! -t 1 ]]; then
    command hermes "$@"
    return
  fi
  stty -echo 2>/dev/null
  /usr/bin/perl -e 'for (split //, "/voice on\n") { ioctl(STDIN, 0x80017472, $_) or exit 1 }' 2>/dev/null
  stty echo 2>/dev/null
  command hermes "$@"
  rc=$?
  # Failed start (no such chat): drop the unread "/voice on" so the shell doesn't run it.
  (( rc )) && /usr/bin/perl -MPOSIX -e 'POSIX::tcflush(0, TCIFLUSH)' 2>/dev/null
  return $rc
}
