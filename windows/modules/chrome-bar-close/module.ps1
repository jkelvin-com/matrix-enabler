# Closes Chrome's "controlled by automated test software" bar. It never answers a question.
. (Join-Path $Root 'lib/chrome-helper/helper-setup.ps1')

function Test-Part { Test-ChromeModule 'chrome-bar-close' }
function Install-Part { Install-ChromeModule 'chrome-bar-close' }
function Uninstall-Part { Uninstall-ChromeModule 'chrome-bar-close' }
