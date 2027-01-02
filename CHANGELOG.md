# Changelog

## v3.6.9.7 (2027-01-03)

- Road mode is now called **Hermes voice isolation**, and it is **on by default** for everyone who installs echo-cancel (Mac). Only a voice cuts a spoken reply, not road, tyre, wind or rain noise. Installing this version over an older one switches it on, unless you set `road_mode` to false yourself.
- Songs and other people can count as a voice, and a short word like "stop" can be missed. To switch it off: `./install.sh --no-hermes-voice-isolation`, or set `hermes_voice_isolation` to false. More in the [Mac guide](mac/README.md#hermes-voice-isolation).
- The old key `road_mode` and the old flags `--road-mode` and `--no-road-mode` still work.
- It is not Apple's Voice Isolation microphone mode, and not the `voice_isolation` setting of `voice-endpoint`.
- Windows: not included, because echo-cancel is Mac only. No change except the version number and that note.

## v3.6.9.6 (2027-01-03)

- Road mode (Mac, part of echo-cancel) has its own switch: `./install.sh --road-mode` and `./install.sh --no-road-mode`. It is for voice in a car: road, tyre, wind and rain noise no longer cut a spoken reply, your voice still does. Off by default.
- Road mode passed its first real drive, one drive in one car. Songs and other people can still cut a reply, and one short word is often missed. What was tested and what was not is in the [Mac guide](mac/README.md#hermes-voice-isolation).
- The voice code itself is the same as in v3.6.9.5.
- Windows: road mode is not included, because echo-cancel is Mac only. No change except the version number and that note.

## v3.6.9.5 (2027-01-02)

- New optional Mac module mac-alarm: the Mac rings a low bell and calls you out loud until you press Space. Three levels: wake, attention and warning. Full volume only while it sounds, then your old volume and mute come back. It does not ring in a call. `event` sets a wake alarm 2 hours before something and a second one 1 hour before.
- echo-cancel (Mac): one sentence no longer comes in twice, and a spoken reply no longer comes back as your message. `wait_minutes 0` keeps listening until you end it. New road mode for the car, off by default and not tested on the road.
- New optional Mac module eleven-voice: an ElevenLabs voice for spoken replies with a louder setting. Long Chinese replies are made sentence by sentence, so they no longer time out. Uses your own key and credits.
- New optional Mac module auto-handoff, experimental: `/handoff-now` writes a handoff and carries on in a fresh chat. Doing that by itself at 45 percent of the context is off by default.
- New optional Mac module subagent-names: helper sessions get short names with model and effort.
- `./install.sh --all` installs the same modules as before. The README now says what was used for real, what was only tested offline, and what was not tested.
- Uninstalling everything now goes in reverse order, so `config.yaml` comes back byte for byte with several modules too.
- Windows: no change except the version number and the list of Mac only modules.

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
