# shellcheck shell=bash
# Clicks Allow on Chrome's "Allow remote debugging?" box.

# shellcheck source=/dev/null
. "$ROOT/lib/chrome-helper/helper.sh"

module_install() {
  cat <<'E'

  WARNING: chrome-auto-allow removes Chrome's safety question.
  Any program on this Mac could then control Chrome and the accounts signed in to it.
  Keep it only if you accept that.
  Turn it off:  ./uninstall.sh --chrome-auto-allow
  Skip it:      ./install.sh --all --no-chrome-auto-allow

E
  chrome_install
}
module_uninstall() { chrome_uninstall; }
