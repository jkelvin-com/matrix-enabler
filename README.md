# Matrix Enabler

A green on black, voice first setup for [Hermes Agent](https://github.com/NousResearch/hermes-agent). Take all of it or only the parts you like.

## Pick your system

| | Status | Start here |
|---|---|---|
| **Mac** | v3.6.9.7 | **[Mac guide](mac/README.md)** |
| **Windows** | v3.6.9.7 beta, never run on a real Windows PC | **[Windows guide](windows/README.md)**, or [test it with your own AI](windows/FIX-WITH-AI.md) |

Hermes Agent must be installed first. These commands only show what would change:

**Mac** (Terminal)

```bash
git clone https://github.com/jkelvin-com/matrix-enabler.git
cd matrix-enabler/mac
./install.sh --dry-run --all
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/jkelvin-com/matrix-enabler.git
cd matrix-enabler\windows
Set-ExecutionPolicy -Scope Process Bypass   # this window only
.\install.ps1 -All -DryRun
```

Then run `./install.sh` or `.\install.ps1` to pick from a menu.

> **Warning 1:** `chrome-auto-allow` is on by default. It clicks Allow on Chrome's remote debugging question, so any program on your computer could then control Chrome and the accounts signed in to it. Leave it out with `--no-chrome-auto-allow` (Mac) or `-NoChromeAutoAllow` (Windows).
>
> **Warning 2:** `passwords-coded` (Mac) is off unless you ask for it. It types Apple's iCloud Passwords code for you, so anything that can open that pop-up in Chrome gets past Apple's check.

## What you get

- **terminal-look**: a green on black terminal, 111 x 39, that continues your last Hermes chat
- **full-screen**: optional, the terminal opens in full screen
- **voice-auto-on**: Hermes starts with voice mode on
- **echo-cancel**: Mac only, talk over spoken replies without them cutting themselves off, even on loud speakers, and it stops listening when you stop talking, even in rain, and one sentence does not come in twice
- **Hermes voice isolation**: Mac only, part of echo-cancel and on by default. Only a voice cuts a spoken reply, not road, tyre, wind or rain noise. Songs and other people can count as a voice, and a short word like "stop" can be missed. [How it works and how to switch it off](mac/README.md#hermes-voice-isolation)
- **tasks-open**: the desktop app opens its running tasks list by itself
- **chrome-bar-close**: closes Chrome's "automated test software" bar
- **chrome-auto-allow**: see the warning above
- **waveform-fix**: optional, patches the Hermes desktop app
- **auto-resume**: optional, Mac only, continues jobs a usage limit stopped, and spends your own usage
- **passwords-coded**: optional, Mac only, see warning 2
- **mac-alarm**: optional, Mac only, the Mac rings and calls you out loud until you press Space, then your old volume comes back
- **eleven-voice**: optional, Mac only, an ElevenLabs voice with a louder setting, uses your own key and credits
- **auto-handoff**: optional, Mac only, **experimental**, carries on in a fresh chat with a written handoff
- **subagent-names**: optional, Mac only, helper sessions get short names with model and effort

Files are backed up before they are changed, and the uninstaller puts your old settings back. Changes: [CHANGELOG](CHANGELOG.md).

## Found a bug?

Run `./report.sh` in the `mac` folder, or `.\report.ps1` in the `windows` folder. It shows you a report with private things taken out, then opens an email draft to [bug-matrix@jkelvin.com](mailto:bug-matrix@jkelvin.com) if you choose that. Nothing is sent by itself.

Unofficial community add-on. Not made by Nous Research, and unrelated to the Matrix chat protocol.

[MIT](LICENSE), © 富源承忠 jKelvin.com
