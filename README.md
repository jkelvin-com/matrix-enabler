# Matrix Enabler

A green on black, voice first setup for [Hermes Agent](https://github.com/NousResearch/hermes-agent) on macOS. Take all of it or only the parts you like.

Unofficial community add-on for Hermes Agent. Not made by Nous Research, and unrelated to the Matrix chat protocol.

## Install

You need macOS and Hermes Agent. From this folder:

```bash
./install.sh --dry-run --all   # see what would change
./install.sh                   # pick from a menu
./install.sh --all             # everything except waveform-fix
```

Or name modules: `./install.sh --terminal-look --voice-auto-on`

### Warning about chrome-auto-allow

This module is on by default: `--all` and the menu's default choice include it. It removes Chrome's safety question. **Any program on your Mac could then control Chrome and the accounts signed in to it.** Keep it only if you accept that.

```bash
./install.sh --all --no-chrome-auto-allow   # leave it out
./uninstall.sh --chrome-auto-allow          # turn it off later
```

## Modules

| # | Module | What it does | CPU |
|---|---|---|---|
| 1 | `terminal-look` | Adds the Terminal profile "Hermes Cyberpunk" and makes it the default. Every new window starts `hermes`. | none |
| 2 | `full-screen` | The first Terminal window opens in full screen. | a short script at open, then it exits |
| 3 | `voice-auto-on` | `hermes`, `hermes -c` and `hermes -r <chat>` start with voice mode on. Press Ctrl+B once, then talk. | none after start |
| 4 | `echo-cancel` | **Coming soon.** Nothing is installed yet. | |
| 5 | `tasks-open` | The desktop app opens its running tasks list by itself. | very small, only when the page changes |
| 6 | `waveform-fix` | Optional, off by default. The waveform moves while you talk over a reply in the desktop app. | very small, only while you talk |
| 7 | `chrome-bar-close` | Closes Chrome's "Chrome is being controlled by automated test software" bar. | under 0.1% |
| 8 | `chrome-auto-allow` | Clicks Allow on Chrome's "Allow remote debugging?" box. **Read the warning below.** | about 0.1%, with 7 included |

## Good to know

- **terminal-look:** quit Terminal (Cmd+Q) and open it again. If the profile is missing, double-click `modules/terminal-look/Hermes Cyberpunk.terminal`. For a plain shell, choose Shell > New Window > Basic.
- **full-screen:** macOS may ask to let `osascript` control your Mac. It needs a yes to work.
- **voice-auto-on:** needs voice already set up in Hermes. Skip it once with `command hermes`.
- **waveform-fix:** this changes the Hermes app source, and a Hermes update may drop it. After installing, run `hermes desktop --build-only`. Details: [issue 181173](https://github.com/NousResearch/hermes-agent/issues/181173).
- **chrome-bar-close and chrome-auto-allow:**
  - They share one small program, built on your Mac from `lib/chrome-helper` (needs Apple's Command Line Tools: `xcode-select --install`). It only does the jobs whose modules you installed.
  - Turn on `matrix-enabler-chrome` in System Settings > Privacy & Security > Accessibility. No other permission is needed. If an update builds it again, macOS may need you to remove it from that list and add it again.
  - It matches the exact texts of that one bar and that one box, in English and Chinese (Simplified and Traditional), in Google Chrome only. If Chrome changes the texts, it does nothing.
  - The bar is how Chrome tells you a program is controlling it. Closing it does not stop that program.
  - Allow needs a real click, so the pointer jumps there and back. If another app covers the box, Chrome comes forward for a moment.
  - CPU is worked out from the measured cost of one look, on one Apple silicon Mac with one Chrome window. More windows cost a little more. The log is `~/.matrix-enabler/chrome/helper.log`.

## Undo

```bash
./uninstall.sh                 # remove everything
./uninstall.sh --full-screen   # remove one module
```

Your old settings come back. Every file is copied to `~/.matrix-enabler/backups` before it is changed, and those copies stay until you delete them.

## License

MIT, © 富源承忠 jKelvin.com
