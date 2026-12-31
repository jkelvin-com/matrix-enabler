# shellcheck shell=bash
# Closes Chrome's "controlled by automated test software" bar. It never answers a question.

# shellcheck source=/dev/null
. "$ROOT/lib/chrome-helper/helper.sh"

module_install() { chrome_install; }
module_uninstall() { chrome_uninstall; }
