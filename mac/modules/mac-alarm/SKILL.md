---
name: mac-alarm
description: Use when asked for an alarm or wake-up call on this Mac.
version: 1.0.0
author: Matrix Enabler (unofficial)
platforms: [macos]
---

# Mac alarm

The Mac rings at full volume and says the words, until the user presses Space or you run `stop`.

```bash
/usr/bin/python3 "__SCRIPT__" set 07:30                                     # "Wake up, wake up. It's 7:30 AM."
/usr/bin/python3 "__SCRIPT__" set 15:00 --level attention --label "Your event is one hour away"
/usr/bin/python3 "__SCRIPT__" now --level warning --label "Website is down"
/usr/bin/python3 "__SCRIPT__" event 2027-05-01T08:00 --label "Your event"     # wake 2 hours before, attention 1 hour before
/usr/bin/python3 "__SCRIPT__" list
/usr/bin/python3 "__SCRIPT__" cancel <id>                                   # an alarm or an event, or: cancel all
/usr/bin/python3 "__SCRIPT__" stop                                          # the user is awake
```

- The time is HH:MM, 7am, or an ISO time with the date. HH:MM means the next time the clock shows it.
- `--label` is spoken aloud twice, and people nearby hear it: keep it short, one main point, nothing private.
- `--volume 1-100`, 100 if left out. The old volume comes back after every clip.
- After `set`, tell the user the time that was printed. It rings only while the Mac is on, awake and logged in.
- `event` is for something that must not be missed. The second alarm says "Your event is one hour away". Other times:
  `--wake-before` and `--attention-before`, in minutes.
- `now` rings at once. Use it only when the user asked for it.
- When the user says they are up while it rings, run `stop`.
