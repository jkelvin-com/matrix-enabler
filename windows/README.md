# Matrix Enabler for Windows (beta)

v3.6.9.7. On a Mac? Use the [Mac version](../mac/README.md).

> **Beta. Untested on a real Windows PC.** It was written on a Mac and checked there with fake Windows folders. Expect rough edges, and please [help test it](FIX-WITH-AI.md).

A green on black, voice first setup for [Hermes Agent](https://github.com/NousResearch/hermes-agent) on native Windows. Unofficial community add-on, not made by Nous Research.

## Install

You need Windows 10 or 11, [Hermes Agent](https://hermes-agent.nousresearch.com/docs/user-guide/windows-native) and Windows Terminal (open it once first). No administrator rights. In PowerShell:

```powershell
git clone https://github.com/jkelvin-com/matrix-enabler.git
cd matrix-enabler\windows
Set-ExecutionPolicy -Scope Process Bypass   # this window only
.\install.ps1 -All -DryRun                  # see what would change
.\install.ps1                               # pick from a menu
.\install.ps1 -All                          # everything except full-screen and waveform-fix
.\install.ps1 terminal-look voice-auto-on   # only these
```

### Warning about chrome-auto-allow

This module is on by default: `-All` and the menu's default choice include it. It removes Chrome's safety question. **Any program on your PC could then control Chrome and the accounts signed in to it.** Keep it only if you accept that.

```powershell
.\install.ps1 -All -NoChromeAutoAllow   # leave it out
.\uninstall.ps1 chrome-auto-allow       # turn it off later
```

## Modules

| # | Module | What it does | Runs in the background |
|---|---|---|---|
| 1 | `terminal-look` | Adds the Windows Terminal profile "Hermes Cyberpunk" and makes it the default. New windows open at 111 columns x 39 rows and run `hermes -c`, which continues your last chat. | no |
| 2 | `full-screen` | Optional, off by default. Windows Terminal opens in full screen (its own `launchMode` setting). F11 leaves it. | no |
| 3 | `voice-auto-on` | `hermes`, `hermes -c` and `hermes -r <chat>` start with voice mode on. Press Ctrl+B once, then talk. | no |
| 4 | `echo-cancel` | **Not available on Windows.** It uses Apple's voice processing. Nothing is installed. Hermes voice isolation is part of it, so that is not on Windows either. | |
| 5 | `tasks-open` | The desktop app opens its running tasks list by itself. | no |
| 6 | `waveform-fix` | Optional, off by default. The waveform moves while you talk over a reply in the desktop app. | no |
| 7 | `chrome-bar-close` | Closes Chrome's "Chrome is being controlled by automated test software" bar. | one small helper |
| 8 | `chrome-auto-allow` | Clicks Allow on Chrome's "Allow remote debugging?" box. **Read the warning above.** | the same helper |

## Good to know

- **terminal-look:** close every Windows Terminal window and open it again. For a plain shell, pick another profile from the arrow next to the tabs. With no earlier chat, `hermes -c` says so and a new chat starts. Windows Terminal has one size for all profiles: change it in Settings > Startup > Launch size. Installing this module again sets it back to 111 x 39. After an uninstall, Windows Terminal may keep an empty entry for the profile in its own list.
- **full-screen:** it was on by default before v3.6.9.2. Installing this version over an older one removes it, unless you name `full-screen`.
- **voice-auto-on:** needs voice already set up in Hermes. It adds a small function to your PowerShell profile that types `/voice on` into that window's own input. Skip it once with `hermes.exe`. It does not work in Command Prompt or Git Bash.
- **waveform-fix:** changes the Hermes app source, so it needs git and a source install, not the Store version. After installing, run `hermes desktop --build-only`. Details: [issue 181173](https://github.com/NousResearch/hermes-agent/issues/181173).
- **chrome modules:** the helper starts when you sign in and uses Windows UI Automation. It matches the exact texts of that one bar and that one box, in English and Chinese (Simplified and Traditional), in Google Chrome only. If a normal press on Allow is ignored, it makes a real click and puts the pointer back. The bar is how Chrome tells you a program is controlling it, and closing it does not stop that program. CPU use on Windows has not been measured. Some antivirus programs may dislike a hidden helper: do not switch yours off for this.

## Tell us how it went

- [FIX-WITH-AI.md](FIX-WITH-AI.md): a prompt for your own Claude or Hermes to run the installer and repair what breaks.
- `.\report.ps1`: makes one plain text report with private things taken out and shows it to you. It sends nothing. You choose: open an email draft to [bug-matrix@jkelvin.com](mailto:bug-matrix@jkelvin.com), copy it, or open a [GitHub issue](https://github.com/jkelvin-com/matrix-enabler/issues) draft (issues are public). A long report is put on the clipboard for you to paste. You press send.

`echo-cancel`, `auto-resume`, `passwords-coded`, `auto-handoff`, `mac-alarm`, `eleven-voice` and `subagent-names` are in the Mac version only.

## Undo

```powershell
.\uninstall.ps1               # remove everything
.\uninstall.ps1 full-screen   # remove one module
```

Your old settings come back. Every file is copied to `.matrix-enabler\backups` in your home folder before it is changed. Those copies and the log stay until you delete them.

## Tests

`.\tests\run.ps1` works on a copy with made-up folders and never touches your setup.

## License

[MIT](../LICENSE), © 富源承忠 jKelvin.com
