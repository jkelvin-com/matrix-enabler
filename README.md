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

## Modules

| # | Module | What it does | CPU |
|---|---|---|---|
| 1 | `terminal-look` | Adds the Terminal profile "Hermes Cyberpunk" and makes it the default. Every new window starts `hermes`. | none |
| 2 | `full-screen` | The first Terminal window opens in full screen. | a short script at open, then it exits |
| 3 | `voice-auto-on` | `hermes`, `hermes -c` and `hermes -r <chat>` start with voice mode on. Press Ctrl+B once, then talk. | none after start |
| 4 | `echo-cancel` | **Coming soon.** Nothing is installed yet. | |
| 5 | `tasks-open` | The desktop app opens its running tasks list by itself. | very small, only when the page changes |
| 6 | `waveform-fix` | Optional, off by default. The waveform moves while you talk over a reply in the desktop app. | very small, only while you talk |

## Good to know

- **terminal-look:** quit Terminal (Cmd+Q) and open it again. If the profile is missing, double-click `modules/terminal-look/Hermes Cyberpunk.terminal`. For a plain shell, choose Shell > New Window > Basic.
- **full-screen:** macOS may ask to let `osascript` control your Mac. It needs a yes to work.
- **voice-auto-on:** needs voice already set up in Hermes. Skip it once with `command hermes`.
- **waveform-fix:** this changes the Hermes app source, and a Hermes update may drop it. After installing, run `hermes desktop --build-only`. Details: [issue 181173](https://github.com/NousResearch/hermes-agent/issues/181173).

## Undo

```bash
./uninstall.sh                 # remove everything
./uninstall.sh --full-screen   # remove one module
```

Your old settings come back. Every file is copied to `~/.matrix-enabler/backups` before it is changed, and those copies stay until you delete them.

## License

MIT, © 富源承忠 jKelvin.com
