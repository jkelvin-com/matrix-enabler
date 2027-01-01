# Matrix Enabler for Mac

v3.6.9.4. On Windows? Use the [Windows version](../windows/README.md) (beta).

A green on black, voice first setup for [Hermes Agent](https://github.com/NousResearch/hermes-agent) on macOS. Take all of it or only the parts you like.

Unofficial community add-on for Hermes Agent. Not made by Nous Research, and unrelated to the Matrix chat protocol.

## Install

You need macOS and Hermes Agent. `echo-cancel` and `passwords-coded` need macOS 14 or newer. Everything was tested on one Apple silicon Mac with macOS 27.3; older versions and Intel Macs are untested.

```bash
git clone https://github.com/jkelvin-com/matrix-enabler.git
cd matrix-enabler/mac
./install.sh --dry-run --all   # see what would change
./install.sh                   # pick from a menu
./install.sh --all             # everything except full-screen, waveform-fix, auto-resume and passwords-coded
```

Or name modules: `./install.sh --terminal-look --voice-auto-on`

### Warning about chrome-auto-allow

This module is on by default: `--all` and the menu's default choice include it. It removes Chrome's safety question. **Any program on your Mac could then control Chrome and the accounts signed in to it.** Keep it only if you accept that.

```bash
./install.sh --all --no-chrome-auto-allow   # leave it out
./uninstall.sh --chrome-auto-allow          # turn it off later
```

### Warning about passwords-coded

This module is off unless you ask for it by name, and the menu asks you again. Apple shows a 6-digit code so that a person has to confirm that Chrome may use iCloud Passwords. This types the code for you. **While it is on, anything that can open that pop-up in your Chrome gets past the check, without you.**

```bash
./install.sh --passwords-coded     # turn it on
./uninstall.sh --passwords-coded   # turn it off
```

## Modules

| # | Module | What it does | CPU |
|---|---|---|---|
| 1 | `terminal-look` | Adds the Terminal profile "Hermes Cyberpunk" and makes it the default. Every new window opens at 111 columns x 39 rows and runs `hermes -c`, which continues your last chat. | none |
| 2 | `full-screen` | Optional, off by default. The first Terminal window opens in full screen. | a short script at open, then it exits |
| 3 | `voice-auto-on` | `hermes`, `hermes -c` and `hermes -r <chat>` start with voice mode on. Press Ctrl+B once, then talk. | none after start |
| 4 | `echo-cancel` | Voice in the terminal: talk over a spoken reply without the reply cutting itself off, and recording stops when you stop talking, even in rain or a noisy room. | a small program while voice is on, not measured |
| 5 | `tasks-open` | The desktop app opens its running tasks list by itself. | very small, only when the page changes |
| 6 | `waveform-fix` | Optional, off by default. The waveform moves while you talk over a reply in the desktop app. | very small, only while you talk |
| 7 | `chrome-bar-close` | Closes Chrome's "Chrome is being controlled by automated test software" bar. | under 0.1% |
| 8 | `chrome-auto-allow` | Clicks Allow on Chrome's "Allow remote debugging?" box. **Read the warning above.** | about 0.1%, with 7 included |
| 9 | `auto-resume` | Optional, off by default. When your Claude usage window renews, background jobs that the limit stopped continue by themselves. **It spends your own usage.** | about 0.01% (0.05 seconds every 9 minutes) |
| 10 | `passwords-coded` | Optional, off by default. Types the iCloud Passwords code into the extension's pop-up in Chrome. **Read the warning above.** | about 0.04% while idle |

## Good to know

- **terminal-look:** quit Terminal (Cmd+Q) and open it again. If the profile is missing, double-click `modules/terminal-look/Hermes Cyberpunk.terminal`. For a plain shell, choose Shell > New Window > Basic. With no earlier chat, `hermes -c` says so and a new chat starts. Change the window size in Terminal > Settings > Profiles > Window. Installing this module again sets it back to 111 x 39.
- **full-screen:** it was on by default before v3.6.9.2. Installing this version over an older one removes it, unless you add `--full-screen`. macOS may ask to let `osascript` control your Mac. It needs a yes to work.
- **voice-auto-on:** needs voice already set up in Hermes. Skip it once with `command hermes`.
- **echo-cancel:**
  - It adds two Hermes plugins, `voice-endpoint` and `voice-echo-guard`, and builds one small program (needs Apple's Command Line Tools). The Hermes source is not changed. It is for voice in the terminal (`/voice on`), not for the desktop app.
  - Permission: Microphone, for the terminal app you run Hermes in. Hermes voice already asks for it.
  - The microphone goes through Apple's voice processing, which takes the Mac's own sound out. For Voice Isolation, click the microphone in the menu bar while you talk and choose Mic Mode. If Apple's processing is not available, a second echo filter takes over.
  - Recording ends after 1.8 seconds without speech. If you changed `voice.silence_duration` in Hermes, yours is used. This needs the speech detector that comes with Hermes' own on-device speech recognition. Without it, Hermes' normal silence check stays.
  - Listening stays open for 9 minutes when nobody talks, and it follows the microphone you pick in macOS, even in the middle of a sentence.
  - Settings, for example: `hermes config set plugins.entries.voice-endpoint.settings.voice_isolation false`. Others: `stop_seconds`, `adaptive_stop` and `follow_input` there, and `echo_guard`, `long_wait` and `wait_minutes` under `voice-echo-guard`.
  - Tested by talking over replies on a Mac's own speakers at full volume. Other speakers, other languages and other Hermes versions are less tested. If a Hermes update changes the voice code, the plugins step aside, and Hermes' log says so.
  - To end voice by saying a word, no module is needed: Hermes ends it when you say just "stop". Change the words in `voice.stop_phrases`.
- **waveform-fix:** this changes the Hermes app source, and a Hermes update may drop it. After installing, run `hermes desktop --build-only`. Details: [issue 181173](https://github.com/NousResearch/hermes-agent/issues/181173).
- **chrome-bar-close and chrome-auto-allow:**
  - They share one small program, built on your Mac from `lib/chrome-helper` (needs Apple's Command Line Tools: `xcode-select --install`). It only does the jobs whose modules you installed.
  - Turn on `matrix-enabler-chrome` in System Settings > Privacy & Security > Accessibility. No other permission is needed. If an update builds it again, macOS may need you to remove it from that list and add it again.
  - It matches the exact texts of that one bar and that one box, in English and Chinese (Simplified and Traditional), in Google Chrome only. If Chrome changes the texts, it does nothing.
  - The bar is how Chrome tells you a program is controlling it. Closing it does not stop that program.
  - Allow needs a real click, so the pointer jumps there and back. If another app covers the box, or Stage Manager parked it at the side, Chrome comes to the centre for a moment.
  - CPU is worked out from the measured cost of one look, on one Apple silicon Mac with one Chrome window. More windows cost a little more. The log is `~/.matrix-enabler/chrome/helper.log`.
- **auto-resume:**
  - A Hermes scheduled job runs a small script every 9 minutes. The check itself uses no model and no tokens. The jobs it continues do, on your own plan.
  - It continues one-shot sessions, subagents and scheduled runs whose last event was a usage limit, once an account in Hermes has room again. Each job gets a new run on your default model, at most 3 tries, and at most 3 run at once.
  - It leaves alone: chats, finished jobs, jobs you stopped, jobs older than 24 hours, and jobs that another booked job or a note in `~/.hermes/handoffs` already names.
  - The new run is told to check what is done first and never repeat messages, posts, payments or pushes. That is an instruction to a model, not a lock, so keep risky jobs out: put a part of the job's name in `~/.hermes/auto-resume/skip.txt`.
  - It is silent by default. For one short line when it continues or gives up on something: `MATRIX_ENABLER_NOTIFY=telegram:<your chat id> ./install.sh --auto-resume`
  - Look without changing anything: `python3 ~/.hermes/scripts/auto_resume.py --dry-run`. The Hermes gateway must be running.

- **passwords-coded:**
  - Built on your Mac (needs the Command Line Tools). Turn on `matrix-enabler-passwords` in System Settings > Privacy & Security, under Accessibility (to read and type the code) and under Screen & System Audio Recording (to check that the pop-up is the right one). macOS may ask for the second one again from time to time.
  - It acts only when Apple's own code window and the iCloud Passwords pop-up are both showing. It clicks the first box, types the code and puts your app back in front. It waits while you type, and tries twice at most.
  - The code is never saved, logged or copied. The log is `~/.matrix-enabler/passwords-coded/helper.log`.
  - English only, Google Chrome only. It filled real codes on one Mac, in about 2 seconds. There it was started in another way, so giving the permissions to this build is untested. If Apple or Chrome changes the windows, it does nothing.

## Report a bug

`./report.sh` makes one plain text report with private things taken out and shows it to you. It sends nothing. You choose: open an email draft to [bug-matrix@jkelvin.com](mailto:bug-matrix@jkelvin.com), copy it, or open a [GitHub issue](https://github.com/jkelvin-com/matrix-enabler/issues) draft (issues are public). A long report is put on the clipboard for you to paste. You press send.

Want to add a remark? Write it in `~/.matrix-enabler/tester-notes.txt` first.

## Undo

```bash
./uninstall.sh                 # remove everything
./uninstall.sh --full-screen   # remove one module
```

Your old settings come back. Every file is copied to `~/.matrix-enabler/backups` before it is changed, and those copies stay until you delete them.

## Tests

`./tests/run.sh` works in a throwaway home folder and never touches your setup. The sound tests need numpy: `HERMES_PYTHON=<a Python with numpy> ./tests/run.sh`.

## License

[MIT](../LICENSE), © 富源承忠 jKelvin.com
