# Test Matrix Enabler on Windows with your own AI

For testers. This Windows version has never run on a real Windows PC, so something may break. Your own AI helper (Claude Code or Hermes) can run it, repair it and write the report.

1. Get the repo on your PC. In PowerShell:

   ```powershell
   git clone https://github.com/jkelvin-com/matrix-enabler.git
   cd matrix-enabler\windows
   ```

   No git? Download the [ZIP](https://github.com/jkelvin-com/matrix-enabler/archive/refs/heads/main.zip), unzip it, and open `matrix-enabler-main\windows`.
2. Open your AI helper in that `windows` folder.
3. Copy everything in the box below and give it to your helper.
4. At the end, run `.\report.ps1` yourself. Read the report, then choose: an email draft to bug-matrix@jkelvin.com, a plain text copy, or a GitHub issue draft (public). If the report is too long for the draft, it is on the clipboard: paste it with Ctrl+V. Nothing is sent until you press send.

```text
You are testing "Matrix Enabler for Windows" on my PC. You are in its "windows" folder.
The "mac" folder next to it is for Macs: leave it alone.
It has only been tested on a Mac with fake Windows folders. Find what breaks on this real PC, fix it in
these scripts, and leave me a report.

RULES
- Work as my normal user. No administrator rights, no UAC prompts, no changes to antivirus, firewall or
  machine-wide settings. If my antivirus blocks something, stop, and write that down as a result.
- Change files only inside this folder. Only install.ps1 and uninstall.ps1 may change anything else on my PC.
- Ask me before you close or restart Windows Terminal, Chrome or Hermes, and before waveform-fix.
- chrome-auto-allow removes Chrome's safety question: any program on this PC could then control Chrome and
  the accounts signed in to it. Tell me this and install it only if I say yes. Otherwise use -NoChromeAutoAllow.
- Keep the Chrome matching strict: only the X of the "Chrome is being controlled by automated test software"
  bar, and only Allow in the "Allow remote debugging?" box. Never match part of a text. Never press anything else.
- Keep these: works in Windows PowerShell 5.1 and PowerShell 7, .ps1 and .cs files in plain ASCII, C# 5 only,
  -DryRun changes nothing, a second install changes nothing, a backup before every change, uninstall puts
  everything back, low CPU.
- Make the smallest fix that works. Do not weaken a test or a check to make it pass. If a module cannot work
  on Windows, say so instead of faking it.
- Do not commit, push, open an issue, email, or send anything to anyone. Do not choose in the report.ps1 menu for me.
- Never put passwords, keys, tokens, names, emails or chat texts in the notes or the scripts.

STEPS
1. Read README.md, install.ps1 and lib\common.ps1.
2. Run the tests, once in each PowerShell I have:
     powershell -NoProfile -ExecutionPolicy Bypass -File tests\run.ps1
     pwsh -NoProfile -ExecutionPolicy Bypass -File tests\run.ps1
3. Run: powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -All -DryRun
   Show me what it would change. Go on when I say yes.
4. Install one module at a time (install.ps1 terminal-look, and so on). After each one, check it for real,
   and ask me what I see when you cannot see it yourself:
   - terminal-look: after reopening Windows Terminal, a green on black window opens at 111 x 39 and Hermes
     continues the last chat, or starts a new one when there is none.
   - full-screen (optional, not in -All): a new Windows Terminal window fills the screen.
   - voice-auto-on: in a new window, "hermes" shows voice mode on by itself, "hermes doctor" does not get
     "/voice on" typed into it, and nothing is left on the command line after Hermes ends.
   - tasks-open: the Hermes desktop app opens its running tasks list by itself.
   - chrome-bar-close, chrome-auto-allow: start the helper check with
       powershell -NoProfile -ExecutionPolicy Bypass -File lib\chrome-helper\helper.ps1 -Check
     then let Hermes connect to Chrome and see if the bar closes and the box is allowed.
     Read %USERPROFILE%\.matrix-enabler\chrome\helper.log. Note the CPU use in Task Manager after 5 minutes.
5. When something fails: find the real cause, fix it here, run the tests again, uninstall and install that
   module again, check again. If three different fixes fail, stop on that module and write down what you know.
6. Run install.ps1 a second time (it must say "already installed"). Then run uninstall.ps1 and check that
   everything is back as it was. Ask me if I want it installed again.
7. Write %USERPROFILE%\.matrix-enabler\tester-notes.txt in plain text: for each module "works", "fixed" or
   "does not work", what you saw, what you changed and why, and what you could not check.
8. Run: powershell -NoProfile -ExecutionPolicy Bypass -File report.ps1 -NoMenu
   Read the report. If anything private is still in it, tell me and fix lib\redact.ps1.
9. Tell me the result in a few lines, and ask me to run .\report.ps1 myself to review it and
   email it to bug-matrix@jkelvin.com.
```
