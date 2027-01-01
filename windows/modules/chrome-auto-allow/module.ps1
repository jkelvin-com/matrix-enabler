# Clicks Allow on Chrome's "Allow remote debugging?" box.
. (Join-Path $Root 'lib/chrome-helper/helper-setup.ps1')

function Test-Part { Test-ChromeModule 'chrome-auto-allow' }
function Install-Part {
    Write-Host @'

  WARNING: chrome-auto-allow removes Chrome's safety question.
  Any program on this PC could then control Chrome and the accounts signed in to it.
  Keep it only if you accept that.
  Turn it off:  .\uninstall.ps1 chrome-auto-allow
  Skip it:      .\install.ps1 -All -NoChromeAutoAllow

'@ -ForegroundColor Yellow
    Install-ChromeModule 'chrome-auto-allow'
}
function Uninstall-Part { Uninstall-ChromeModule 'chrome-auto-allow' }
