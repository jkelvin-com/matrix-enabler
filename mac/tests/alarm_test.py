"""Offline tests for mac-alarm: a throw-away folder stands in for sound, volume, messages, dialog and launchd."""
import datetime as dt, importlib.util, json, os, shutil, signal, subprocess, tempfile, time, unittest
os.environ["TZ"] = "UTC-8"           # eight hours east, whatever this Mac is set to
time.tzset()
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "mac-alarm", "mac_alarm.py")
TUNE = {"limit": 4, "gap": 0.3, "quiet": 0.3, "call_quiet": 0.6, "hold_talk": 2, "pause_talk": 0.8, "hold_call": 6, "poll": 0.1}


def module():
    spec = importlib.util.spec_from_file_location("ma", S)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Pure(unittest.TestCase):
    m = module()

    def test_time(self):
        now = dt.datetime(2027, 1, 2, 3, 50, 10)
        p = lambda s: self.m.parse_time(s, now).isoformat()
        self.assertEqual(p("08:00"), "2027-01-02T08:00:00")
        self.assertEqual(p("3:50"), "2027-01-03T03:50:00")
        self.assertEqual(p("8am"), "2027-01-02T08:00:00")
        self.assertEqual(p("12am"), "2027-01-03T00:00:00")
        self.assertEqual(p("8:30 pm"), "2027-01-02T20:30:00")
        self.assertEqual(p("2027-01-03T08:00+08:00"), "2027-01-03T08:00:00")
        self.assertEqual(p("2027-01-03T00:00:00Z"), "2027-01-03T08:00:00")
        for bad in ("8", "25:00", "2027-01-05", "2027-01-01T08:00", "13pm", "soon"):
            with self.assertRaises(ValueError, msg=bad):
                p(bad)

    def test_event_words(self):
        for minutes, words in ((60, "is one hour away"), (58, "is one hour away"), (120, "is two hours away"), (45, "is 45 minutes away"),
                               (52.9, "is 55 minutes away"), (90, "is one hour and 30 minutes away"), (7, "is 7 minutes away"),
                               (0.5, "is starting now"), (-3, "is starting now"), (-20, "has already started")):
            self.assertEqual(self.m.away(minutes), words)
        e = {"id": "e1", "label": "Your event", "at": "2027-01-03T08:00:00"}
        wake = {"kind": "wake", "label": "", "due": "2027-01-03T06:00:00", "event": e}
        att = dict(wake, kind="attention", due="2027-01-03T07:00:00")
        self.assertEqual(self.m.spoken(wake), "Wake up, wake up. It's 6:00 AM. Wake up, wake up. It's 6:00 AM.")
        self.assertEqual(self.m.spoken(att), " ".join(["Attention, attention. Your event is one hour away."] * 2))
        self.assertIn("Your event is 30 minutes away", self.m.spoken(att, self.m.epoch({"due": "2027-01-03T07:30:00"})))
        self.assertEqual(self.m.spoken({"kind": "attention", "label": "oven", "due": att["due"]}), "Attention, attention. oven. Attention, attention. oven.")

    def test_words(self):
        say = lambda level, label="": self.m.spoken({"kind": level, "label": label, "due": "2027-01-03T08:00:00"})
        self.assertEqual(say("wake"), " ".join(["Wake up, wake up. It's 8:00 AM."] * 2))
        self.assertEqual(say("attention", "Your event is one hour away"), " ".join(["Attention, attention. Your event is one hour away."] * 2))
        self.assertEqual(say("warning", "Website is down."), " ".join(["Warning, warning. Website is down."] * 2))
        self.assertIn("Please check your Mac", say("warning"))

    def test_settings(self):
        m, real = self.m, (self.m.HOME, self.m.subprocess)
        with tempfile.TemporaryDirectory() as home:
            runs = []
            m.HOME, mac = home, m.Mac()
            m.subprocess = type("S", (), dict(vars(subprocess), run=staticmethod(
                lambda cmd, **k: runs.append(cmd) or subprocess.CompletedProcess(cmd, 0, b'[[9, "typed"]]', b""))))
            try:
                mac.message("x")                              # nothing set up: nothing is sent, no own voice
                self.assertFalse(mac.speak_to_file("x", "out.mp3"))
                self.assertEqual(runs, [])
                self.assertEqual(mac.signs(0), [])
                json.dump({"awake": ["/bin/awake"], "notify": "telegram", "voice": ["/bin/voice"], "not_a_call": ["com.example."]}, open(home + "/settings.json", "w"))
                mac.message("hello")
                self.assertEqual(runs.pop(), ["hermes", "send", "--quiet", "--to", "telegram", "hello"])
                mac.speak_to_file("x", "out.mp3")
                self.assertEqual((runs[0][0], runs[0][2]), ("/bin/voice", "out.mp3"))
                self.assertEqual((mac.signs(5), runs[-1]), ([[9, "typed"]], ["/bin/awake", "5"]))
                self.assertIsNone(m.sort_out([(9, "com.example.share", True, True)], {}, set())[0])
                self.assertEqual(m.sort_out([(9, "com.other", True, True)], {}, set())[0], "com.other")
            finally:
                m.HOME, m.subprocess = real

    def test_who(self):
        H = "/Users/x/.hermes/tools/python/bin/python3"
        table = {1: (0, "launchd"), 50: (1, "/bin/zsh"), 100: (50, H + " -I"), 101: (100, "/Users/x/.hermes/plugins/voice-endpoint/vpmic"),
                 102: (100, "/usr/bin/afplay x"), 200: (1, "/Applications/Google Chrome.app/Contents/x --user-data-dir=/Users/x/.hermes/p"),
                 300: (1, "/usr/libexec/replayd"), 400: (1, "/Applications/Remio Host.app/x"), 500: (1, "/Applications/Claude.app/x")}
        f = lambda *p: self.m.sort_out(list(p), table, {100})
        vp = (101, "", True, True)
        self.assertEqual(f(vp, (300, "com.apple.replayd", True, False), (400, "com.remio.server", True, True)), (None, None, True, False))
        self.assertEqual(f(vp, (102, "", False, True)), (None, None, True, True))
        self.assertEqual(f((100, "", False, True))[3], True)
        self.assertEqual(f((200, "com.google.Chrome.helper", True, True))[0], "com.google.Chrome.helper")
        self.assertEqual(f((200, "com.google.Chrome.helper", False, True)), (None, None, False, False))   # a video is not a call
        self.assertEqual(f((9, "com.apple.avconferenced", True, True))[0], "com.apple.avconferenced")
        self.assertEqual(f((9, "us.zoom.xos", True, True))[0], "us.zoom.xos")
        self.assertEqual(f((500, "com.anthropic.claudefordesktop", True, False))[:2], (None, "com.anthropic.claudefordesktop"))

    def test_talk(self):
        t = lambda **k: self.m.told_talk(dict({"mode": True, "recording": True}, **k), 1000)
        self.assertIsNone(t())
        self.assertTrue(t(speaking=True) and t(playing=True) and t(agent=True, voice_at=950))
        self.assertIsNone(t(agent=True, voice_at=500))
        self.assertIsNone(t(mode=False, speaking=True))
        now = time.time()
        line = lambda ago, what: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - ago)) + ",123 INFO speech.voice.mode: " + what + "\n"
        g = self.m.guessed_talk
        self.assertTrue(g(line(5, "Voice recording started (x)"), True, False, now))
        self.assertIsNone(g(line(100, "Voice recording started (x)"), True, False, now))
        self.assertTrue(g(line(100, "Voice recording started (x)") + line(20, "WAV written: x"), True, False, now))
        self.assertIsNone(g(line(300, "WAV written: x"), False, False, now))
        self.assertTrue(g("", False, True, now))


class Flow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="alarm-t-")
        self.env = dict(os.environ, MAC_ALARM_DRY=self.d, MAC_ALARM_TUNE=json.dumps(TUNE))
        self.speaker(0.25, 1)
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        shutil.rmtree(self.d)

    def speaker(self, v=None, m=None):
        p = self.d + "/speaker.json"
        if v is not None:
            json.dump({"v": v, "m": m}, open(p, "w"))
        for _ in range(50):
            try:
                s = json.load(open(p))
                return s["v"], s["m"]
            except ValueError:
                time.sleep(0.01)

    def world(self, **k):
        json.dump(k, open(self.d + "/w.tmp", "w"))
        os.replace(self.d + "/w.tmp", self.d + "/world.json")

    def cmd(self, *a):
        return subprocess.run(["/usr/bin/python3", S] + list(a), env=self.env, stdout=subprocess.PIPE, timeout=30).stdout.decode()

    def new(self, label="x"):
        return self.cmd("now", "--label", label).split()[1]

    def start(self, aid):
        p = subprocess.Popen(["/usr/bin/python3", S, "_ring", aid], env=self.env)
        self.procs.append(p)
        return p

    def log(self):
        try:
            return open(self.d + "/events.log").read()
        except OSError:
            return ""

    def until(self, what, secs=8):
        end = time.time() + secs
        while time.time() < end:
            if what():
                return True
            time.sleep(0.02)
        self.fail("timeout\n" + self.log())

    def loud(self):
        return self.speaker() == (1.0, 0)

    def clean(self):
        self.assertEqual(os.listdir(self.d + "/alarms"), [])
        self.assertEqual(os.listdir(self.d + "/agents"), [])
        self.assertFalse(os.path.exists(self.d + "/volume.json"))

    def test_kill9_then_relaunch(self):
        self.world(clip=3)
        a = self.new()
        p = self.start(a)
        self.until(self.loud)
        p.kill(); p.wait()
        self.assertEqual(self.speaker(), (1.0, 0))            # nobody could restore yet
        self.world(clip=0.3)
        q = self.start(a)
        self.until(lambda: self.log().count("play") > 3)
        self.cmd("stop")
        self.assertEqual(q.wait(5), 0)
        self.assertEqual(self.speaker(), (0.25, 1))
        self.assertEqual(self.log().count("message"), 1)     # no second start message
        self.clean()

    def test_kill9_then_only_stop(self):
        self.world(clip=3)
        p = self.start(self.new())
        self.until(self.loud)
        p.kill(); p.wait()
        self.cmd("stop")
        self.assertEqual(self.speaker(), (0.25, 1))
        self.clean()

    def test_term(self):
        self.world(clip=3)
        p = self.start(self.new())
        self.until(self.loud)
        p.terminate()
        self.assertEqual(p.wait(5), 1)                        # not 0, so launchd starts it again
        self.assertEqual(self.speaker(), (0.25, 1))

    def test_two_at_once(self):
        self.world(clip=0.5)
        a, b = self.new("one"), self.new("two")
        p, q = self.start(a), self.start(b)
        self.until(lambda: a + ".mp3" in self.log() and b + ".mp3" in self.log())
        self.cmd("stop")
        self.assertEqual((p.wait(5), q.wait(5)), (0, 0))
        self.assertEqual(self.speaker(), (0.25, 1))
        self.clean()

    def test_second_survives_cancel_of_first(self):
        self.world(clip=0.3)
        a, b = self.new("one"), self.new("two")
        p = self.start(a); self.until(self.loud); q = self.start(b)
        self.cmd("cancel", a)
        p.terminate(); p.wait(5)                              # what bootout does
        n = self.log().count(b + ".mp3")
        self.until(lambda: self.log().count(b + ".mp3") > n + 1)
        self.cmd("stop")
        self.assertEqual(q.wait(5), 0)
        self.assertEqual(self.speaker(), (0.25, 1))
        self.clean()

    def test_you_change_volume(self):
        self.world(clip=1.5)
        p = self.start(self.new())
        self.until(self.loud)
        self.speaker(0.5, 0)
        self.cmd("stop"); p.wait(5)
        self.assertEqual(self.speaker(), (0.5, 0))

    def test_you_mute(self):
        self.speaker(0.4, 0)
        self.world(clip=1.5)
        p = self.start(self.new())
        self.until(self.loud)
        self.speaker(1.0, 1)
        self.cmd("stop"); p.wait(5)
        self.assertEqual(self.speaker(), (0.4, 1))

    def test_call_never_rings(self):
        self.world(busy=["call", "com.google.Chrome.helper"])
        p = self.start(self.new())
        self.until(lambda: "on a call" in self.log())
        time.sleep(3)
        self.assertNotIn("play", self.log())
        self.assertEqual(self.speaker(), (0.25, 1))
        self.world()                                          # the call ends
        self.until(lambda: "play" in self.log())
        self.cmd("stop"); p.wait(5)
        self.clean()

    def test_call_all_the_time(self):
        self.world(busy=["call", "x"])
        p = self.start(self.new())
        self.assertEqual(p.wait(12), 0)
        self.assertNotIn("play", self.log())
        self.assertIn("never rang", self.log())
        self.clean()

    def test_call_starts_while_ringing(self):
        self.world(clip=2)
        p = self.start(self.new())
        self.until(self.loud)
        self.world(clip=2, busy=["call", "x"])
        self.until(lambda: self.speaker() == (0.25, 1), 2)
        n = self.log().count("play")
        time.sleep(1.5)
        self.assertEqual(self.log().count("play"), n)
        self.cmd("stop"); p.wait(5)

    def test_talk_waits_then_rings(self):
        self.world(busy=["talk", "you are speaking"])
        p = self.start(self.new())
        self.until(lambda: "talking" in self.log())
        time.sleep(1)
        self.assertNotIn("play", self.log())
        self.until(lambda: "play" in self.log(), 4)           # 2 s here stands for 10 minutes
        self.cmd("stop"); p.wait(5)

    def test_button(self):
        p = self.start(self.new())
        self.until(self.loud)
        self.world(tapped=True)
        self.assertEqual(p.wait(5), 0)
        self.assertEqual(self.speaker(), (0.25, 1))
        self.clean()

    def test_no_answer(self):
        p = self.start(self.new("oven"))
        self.assertEqual(p.wait(15), 0)
        self.assertIn("no answer: oven", self.log())
        self.assertEqual(self.speaker(), (0.25, 1))
        self.clean()

    def edit(self, aid, ago):
        f = "%s/alarms/%s.json" % (self.d, aid)
        a = json.load(open(f))
        a["due"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - ago))
        json.dump(a, open(f, "w"))

    def test_cancel_all(self):
        self.new("one"), self.new("two")
        self.assertEqual(self.cmd("cancel", "all").count("CANCELLED"), 2)
        self.assertEqual(self.log().count("bootout"), 2)
        self.clean()

    def test_missed(self):
        a = self.new(); self.edit(a, 3600)
        self.assertEqual(self.start(a).wait(8), 0)
        self.assertIn("off or asleep", self.log()); self.assertNotIn("play", self.log())
        self.clean()

    def test_late_still_rings(self):
        a = self.new(); self.edit(a, 1200)
        p = self.start(a); self.until(self.loud); self.cmd("stop"); p.wait(5)

    def test_not_due_and_no_voice(self):
        self.world(voice=False)
        out = self.cmd("set", (dt.datetime.now() + dt.timedelta(hours=5)).isoformat(timespec="minutes"), "--label", "面包 $(x) \"q\"")
        a = out.split()[1]
        self.assertIn("speak live", out)
        self.assertEqual(self.start(a).wait(5), 0)
        self.assertIn(a, self.cmd("list"))
        self.cmd("stop")                                      # nothing rings: a later alarm must stay
        self.assertIn(a, self.cmd("list"))
        self.cmd("cancel", a)
        self.assertIn("No alarms", self.cmd("list"))
        self.clean()

    # ── events ──
    def event(self, minutes, *more):
        at = dt.datetime.now() + dt.timedelta(minutes=minutes, seconds=30)
        return self.cmd("event", at.isoformat(timespec="seconds"), "--label", "Your event", *more)

    def stored(self):
        out = {}
        for n in os.listdir(self.d + "/alarms"):
            if n.endswith(".json") and not n.endswith(".run.json"):
                a = json.load(open(self.d + "/alarms/" + n))
                out[a["kind"]] = a
        return out

    def events(self):
        return [json.load(open(self.d + "/events/" + n)) for n in os.listdir(self.d + "/events")]

    def put(self, **at):
        """Move the alarms of the event: seconds from now."""
        iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + s))
        for kind, a in self.stored().items():
            if kind in at:
                a["due"] = iso(at[kind])
            if "event" in at:
                a["event"]["at"] = iso(at["event"])
            json.dump(a, open("%s/alarms/%s.json" % (self.d, a["id"]), "w"))

    def since(self, **k):
        e = self.events()[0]
        json.dump(dict(e, **k), open("%s/events/%s.json" % (self.d, e["id"]), "w"))

    def gone(self):
        self.clean()
        self.assertEqual(os.listdir(self.d + "/events"), [])

    def test_event_sets_lists_cancels_both(self):
        out = self.event(300)
        eid, got, said = out.split()[2], self.stored(), self.cmd("list")
        self.assertEqual(sorted(got), ["attention", "wake"])
        gap = lambda k: round((self.m.event_time(got[k]) - self.m.epoch(got[k])) / 60)
        self.assertEqual((gap("wake"), gap("attention")), (120, 60))
        self.assertEqual(said.count("[event " + eid), 2)
        self.assertIn("Your event is one hour away", said)
        self.assertIn("ALREADY SET event " + eid, self.cmd("event", self.events()[0]["at"], "--label", "Your event"))
        self.assertIn("CANCELLED event", self.cmd("cancel", eid))
        self.assertIn("No alarms", self.cmd("list"))
        self.gone()

    m = Pure.m

    def test_event_other_leads(self):
        self.event(300, "--wake-before", "90", "--attention-before", "30")
        self.assertIn("is 30 minutes away", self.cmd("list"))
        self.assertEqual(self.cmd("event", "23:59", "--wake-before", "60"), "")           # attention not after the wake alarm

    def test_event_near(self):
        self.assertIn("No wake alarm", self.event(90))
        self.assertEqual(list(self.stored()), ["attention"])
        self.assertIsNotNone(self.events()[0]["since"])
        self.cmd("cancel", self.events()[0]["id"]); self.gone()
        self.assertIn("Attention 30 minutes before", self.event(40))
        self.assertIn("is 30 minutes away", self.cmd("list"))
        self.cmd("cancel", self.events()[0]["id"]); self.gone()
        self.assertIn("too near", self.event(12))
        self.gone()

    def test_event_flow_fell_asleep_again(self):
        """The wake alarm rings and is stopped, one message at once, then nothing: attention rings."""
        self.event(300); self.put(wake=0, event=7200)
        self.since(wake_at=time.time() - 1)
        p = self.start(self.stored()["wake"]["id"]); self.until(self.loud)
        self.world(tapped=True); self.assertEqual(p.wait(5), 0)
        e = self.events()[0]
        self.assertAlmostEqual(e["since"], time.time(), delta=5)
        self.assertEqual(list(self.stored()), ["attention"])
        self.since(since=time.time() - 3500, wake_at=time.time() - 3600)
        self.world(signs=[[time.time() - 3500, "a message"], [time.time() - 3220, "a message"]])   # the first 5 minutes only
        time.sleep(1.1)
        self.put(attention=0, event=3600)
        a = self.stored()["attention"]["id"]
        q = self.start(a); self.until(lambda: a + ".mp3" in self.log())
        self.assertIn("attention: Your event is one hour away", self.log())
        self.cmd("stop"); q.wait(5)
        self.assertEqual(self.speaker(), (0.25, 1)); self.gone()

    def ready(self, since=-3500, late=0, **world):
        self.event(300); self.cmd("cancel", self.stored()["wake"]["id"])
        self.since(since=since and time.time() + since, wake_at=time.time() - 3600)
        self.put(attention=-late, event=3600 - late)
        self.world(**world)
        open(self.d + "/events.log", "w").close()
        return self.stored()["attention"]["id"]

    def test_attention_silent_when_up(self):
        p = self.start(self.ready(signs=[[time.time() - 1500, "a message"]]))
        self.assertEqual(p.wait(6), 0)
        for word in ("play", "message", "volume", "dialog"):
            self.assertNotIn(word, self.log())
        self.assertIn("silent, you are up: a message at", open(self.d + "/alarm.log").read())
        self.gone()

    def test_attention_rings_when_unsure(self):
        for k in ({}, {"signs": "broken"}):
            time.sleep(1.1)                                   # a stop in the same second would count for the next alarm
            a = self.ready(**k)
            p = self.start(a); self.until(lambda: "play" in self.log())
            self.cmd("stop"); p.wait(5); self.gone()

    def test_attention_rings_when_wake_was_never_stopped(self):
        a = self.ready(since=None, signs=[[time.time() - 60, "a message"]])
        p = self.start(a); self.until(lambda: "play" in self.log())
        self.assertNotIn("signs", self.log())
        self.cmd("stop"); p.wait(5); self.gone()

    def test_attention_goes_silent_while_waiting(self):
        """A talk is going on when it is due; once that shows as a sign it never rings."""
        self.env["MAC_ALARM_TUNE"] = json.dumps(dict(TUNE, ask=0.5, hold_talk=20))
        p = self.start(self.ready(busy=["talk", "you are speaking"]))
        self.until(lambda: "talking" in self.log())
        self.world(busy=["talk", "you are speaking"], signs=[[time.time() - 5, "Hermes session"]])
        self.assertEqual(p.wait(6), 0)
        self.assertNotIn("play", self.log()); self.gone()

    def test_attention_late_says_real_time(self):
        a = self.ready(late=1200)
        p = self.start(a); self.until(lambda: "play say" in self.log())                 # not the clip with the wrong time
        self.assertNotIn(".mp3", self.log())
        self.cmd("stop"); p.wait(5); self.gone()

    def test_attention_replaces_waiting_wake(self):
        self.event(300); self.put(wake=-1000, attention=0, event=3600)
        got = self.stored()
        p = self.start(got["attention"]["id"]); self.until(lambda: got["attention"]["id"] + ".mp3" in self.log())
        self.assertNotIn(got["wake"]["id"] + ".mp3", self.log())
        self.cmd("stop"); p.wait(5); self.gone()

    def test_stop_without_ringer_is_remembered(self):
        self.event(300); self.put(wake=-10, event=7200)
        self.since(wake_at=time.time() - 10)
        self.cmd("stop")
        self.assertEqual(list(self.stored()), ["attention"])
        self.assertIsNotNone(self.events()[0]["since"])


if __name__ == "__main__":
    unittest.main(warnings="ignore")
