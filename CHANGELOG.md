# Changelog

## v3.6.9.4 (2027-01-01)

- echo-cancel (Mac) is here, and in the default set. In terminal voice you can talk over a spoken reply without the reply cutting itself off, recording stops when you stop talking even in rain or a noisy room, listening stays open for 9 minutes, and it follows the microphone you pick in macOS. Needs macOS 14 and the Command Line Tools. Not available on Windows.
- New optional Mac module passwords-coded: types the iCloud Passwords code into the pop-up in Chrome. Off by default. It gets past a check Apple makes on purpose, so read the warning first.
- `report.sh` also shows the log of these two.
- Windows: no change except the version number and the note about echo-cancel.

## v3.6.9.3 (2027-01-01)

- chrome-auto-allow (Mac): with Stage Manager, the Allow box can be parked at the side, partly off the screen, where clicks do nothing. Chrome is now brought to the centre first, the position is read again, and then Allow is clicked. Run `./install.sh` again to get it. macOS may ask for the Accessibility permission again, because the helper is rebuilt.
- Windows: no change except the version number.

## v3.6.9.2 (2027-01-01)

- terminal-look: windows open at a fixed 111 columns x 39 rows and run `hermes -c`, so your last chat continues. With no earlier chat, a new one starts.
- full-screen is now optional and off by default. Installing this version over an older one removes it, unless you ask for it with `--full-screen` (Mac) or `full-screen` (Windows).

## v3.6.9.1 (2027-01-01)

- Bug reports go by email to bug-matrix@jkelvin.com. `report.ps1` shows the report with private things taken out, then offers an email draft, a plain text copy or a GitHub issue draft. Nothing is sent by itself.
- New for Mac: `report.sh` does the same.

## v3.6.9 (2027-01-01)

Two versions in one repo, and a new version number. This entry also covers the earlier 1.0.0 and 1.1.0.

- The Mac version is now in `mac/`. If you cloned before, run `git pull` and use `mac/install.sh` and `mac/uninstall.sh`. What you installed keeps working.
- New Windows version in `windows/`. It is a beta and has never run on a real Windows PC. `FIX-WITH-AI.md` lets your own AI helper test and repair it, and `report.ps1` makes a report that it never sends by itself.
- New optional Mac module auto-resume: continues background jobs that a usage limit stopped, after the limit renews. Off by default, because it spends your own usage.
- chrome-bar-close: closes Chrome's "automated test software" bar.
- chrome-auto-allow: clicks Allow on Chrome's "Allow remote debugging?" box. It is on by default and prints a warning. Leave it out with `--no-chrome-auto-allow` (Mac) or `-NoChromeAutoAllow` (Windows).
- terminal-look, full-screen, voice-auto-on, tasks-open, and the optional waveform-fix.
- echo-cancel has a reserved slot and is coming soon.
- Installers with menu, dry run and backups, plus uninstallers. Enter in the menu picks the default set.
