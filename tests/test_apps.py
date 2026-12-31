"""Which app they mean, which one a close would hit, and what the button does with words that keep coming."""
import pytest
import sky
from button import Button

_REAL_SCAN = sky._scan_apps
APPS = ["T3 Code (Nightly)", "Google Chrome", "Plex", "Plex HTPC", "Safari", "Yab", "Finder", "Music", "Notes"]


@pytest.fixture(autouse=True)
def apps(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", lambda: [(a, a) for a in APPS])


def test_opening_an_app_takes_no_model(monkeypatch):
    monkeypatch.setattr(sky, "default_browser", lambda: "Yab")
    monkeypatch.setattr(sky, "_browser_apps", lambda: {"Yab", "Safari", "Google Chrome"})
    for said, want in {"Go to T3 code": ("T3 Code (Nightly)", True), "Go to T3 code and tell it that": ("T3 Code (Nightly)", False), "Can you open up Chrome": ("Google Chrome", True),
                       "Okay, open the Finder. Go to Downloads": ("Finder", False), "open music": ("Music", True),
                       "Open my browser": ("Yab", True), "Open my Ya browser": ("Yab", True), "Open my Yab browser and go to YouTube": ("Yab", False)}.items():
        assert sky.app_to_open(said) == want, said
    for said in ["go to music", "open plex in my browser", "open the first image", "go to my downloads", "open", "close Finder", "tell me about Finder"]:
        assert sky.app_to_open(said) is None, said


def test_an_app_by_the_sound_of_it():
    # "Go back to T3 Gun." matched no app, and the model made "going back in T3" of it
    windows = 'Yab "Clock" on gemini.google.com; T3 Code (Nightly) "shale"; Linear "Issues"; Mail "Inbox"'
    for said, app in {"Go back to T3 Gun.": "T3 Code (Nightly)", "go back over to T30": "T3 Code (Nightly)", "Go to Yad": "Yab", "switch to Yabba": "Yab", "go to T3 cone and tell it hi": "T3 Code (Nightly)"}.items():
        assert (sky.app_to_open(said, windows) or [""])[0] == app, said
    for said in ["go to T3 chat", "go to the T3 pricing page", "go to main", "go to the Yad thread", "go to the top", "go to general", "go to Yad's house party", "open Discard"]:
        assert sky.app_to_open(said, windows) is None, said
    assert sky.app_to_open("Go to Yad", 'Notes "a"') is None  # it isn't open


def test_back_to_is_not_the_back_button():
    for goal in ("Go back to T3 Gun.", "Close X and go back to the shale thread", "go back over to Slack and tell it to try the smaller one first", "return to T3 Code"):
        assert sky.presses_back("Back", set(), goal) and sky.presses_back("", {"cmd", "["}, goal), goal
        assert not sky.presses_back("Feedback", set(), goal) and not sky.presses_back("Back up now", set(), goal) and not sky.presses_back("", {"cmd", "l"}, goal)
    assert sky.plainly("Close X and go back over to the shale thread") == "Close X and go over to the shale thread"
    for goal in ("Go back", "go back a page", "go back to the previous page", "Go back to the search results", "go back to my regular home timeline", "press back to get to the list", "scroll back to the top"):
        assert not sky.presses_back("Back", set(), goal) and sky.plainly(goal) == goal, goal


def test_an_app_or_the_tab_of_that_name():
    assert sky.app_to_open("open Plex") == ("Plex", True) and sky.app_to_open("open Plex", 'Plex "Plex"; Yab "Inbox"') == ("Plex", True)
    assert sky.app_to_open("open Plex", 'T3 Code "x"; Yab "Bob" on app.plex.tv') is None


def test_a_name_can_be_a_page_that_is_open():
    for name, host in {"linear": "linear.app", "figma": "www.figma.com", "spotify": "open.spotify.com", "guardian": "news.guardian.co.uk"}.items():
        w = f'Notes "a"; Firefox "Something else" on {host}'
        assert sky.site_named(f"go to {name} and scroll down", w) == {name: f'Firefox "Something else" on {host}'}, host
        assert sky.site_named(f"open the {name} app", w) == {} and sky.app_to_open(f"open {name}", w) is None
    windows = 'T3 Code (Nightly) "x"; Yab "Bob\'s Burgers" on app.plex.tv; Safari "Inbox" on mail.google.com'
    assert sky.site_named("Bring my the Plex window to the foreground", windows) == {"plex": 'Yab "Bob\'s Burgers" on app.plex.tv'}
    assert sky.site_named("Close the actual Plex app", windows) == {} and sky.site_named("open the first image", windows) == {}


def test_something_that_is_open_already():
    for said in ["Go to the Figma file I have open", "switch to Spotify in my browser", "just open the tab I had open", "bring the ferry page to the front", "my recipe tab"]:
        assert sky._HAVE_OPEN.search(said), said
    for said in ["open youtube in my browser", "open a new tab", "open Finder", "go to hacker news", "search for open source fonts"]:
        assert not sky._HAVE_OPEN.search(said), said
    assert sky.open_browser('Notes "a"; Firefox "b" on example.org') == "Firefox" and sky.open_browser('Notes "a"') == ""


def test_the_close_that_would_have_hit_yab():
    assert sky.closes_the_wrong_one("Closing Safari window behind", "Yab") == "Safari"
    assert sky.closes_the_wrong_one("click the red close button in the top-left corner of the Safari window", "Yab") == "Safari"
    assert sky.closes_the_wrong_one("Closing Safari window, keeping Yab tab", "Safari") == "" and sky.closes_the_wrong_one("Closing the window", "Yab") == ""
    assert sky.closes_the_wrong_one("Closing T3 Code", "T3 Code (Nightly)") == ""


def test_new_words_only_interrupt_when_they_change_something():
    b = Button()
    b.feed({"listen": True})
    b.steer.clear()
    b.feed({"hear": "Go to T3 code."}), b.feed({"hear": "Go to T3 code."})
    assert b.steer.is_set() and b.latest_partial() == "Go to T3 code"
    b.steer.clear()
    for words in ["Go to T3 code and start", "Go to T3 code and", "Go to T3 code and start", "Go to T3 code and start"]:
        b.feed({"hear": words})
    assert not b.steer.is_set() and b.partials.empty()
    b.feed({"hear": "Go to T3 code and find the thread. Then"})
    assert not b.steer.is_set() and b.latest_partial() == "Go to T3 code and find the thread"
    # long sentence growing and wavering in clause 2 must not keep cancelling clause 1
    for w in [
        "Go to T3 code and find the thread and ask about OpenCode Go",
        "Go to T3 code and find the thread and ask about OpenCode Go",
        "Go to T3 code and find the thread and ask about open code Go models",
        "Go to T3 code and find the thread and ask about open code Go models",
    ]:
        b.feed({"hear": w})
    assert not b.steer.is_set()
    b.feed({"say": "Go to T3 code and find the thread and ask about OpenCode Go models like DeepSeek."})
    assert not b.steer.is_set()
    b.feed({"hear": "Go to T3 code, no, go to Finder. Then"})
    assert b.steer.is_set()


def test_what_it_was_thinking():
    assert sky.thought_of('Closing it.{"thought": "Closing Notes window", "actions": []}') == "Closing Notes window" and sky.thought_of("no json") == ""


def test_only_capsule_windows_are_hidden():
    from types import SimpleNamespace
    make = lambda bid, title, layer, y, w, h: SimpleNamespace(
        owningApplication=lambda: SimpleNamespace(bundleIdentifier=lambda: bid),
        title=lambda: title,
        windowLayer=lambda: layer,
        frame=lambda: SimpleNamespace(origin=SimpleNamespace(x=620, y=y), size=SimpleNamespace(width=w, height=h)),
    )
    assert sky._is_capsule_window(make("shale.companion", "shale-capsule", 3, 0, 560, 130))
    assert sky._is_capsule_window(make("shale.companion", "", 25, 0, 560, 130))
    # Shale's NSMenu dropdown and Settings window must remain visible in screenshots
    assert not sky._is_capsule_window(make("shale.companion", "", 101, 25, 220, 180))
    assert not sky._is_capsule_window(make("shale.companion", "Shale", 0, 120, 340, 420))
    assert not sky._is_capsule_window(make("com.apple.Safari", "shale-capsule", 3, 0, 560, 130))


def test_shale_is_not_blocked_as_host_and_shell_hint_is_targeted(monkeypatch):
    monkeypatch.setattr(sky, "HOST_NAME", "Shale")
    monkeypatch.setattr(sky, "HOST_BUNDLE", "/Applications/Shale.app")
    assert sky._host_pids() == set()
    for phrase in ("Open the shell settings", "Click on that shell icon from the menu bar", "Open the Shell app"):
        assert sky._SHELL_FOR_SHALE.search(phrase) and sky._SHALE_CLUES.search(phrase) and not sky._TERM_CLUES.search(phrase), phrase
    for phrase in ("Open a terminal shell", "Run a shell script", "Open zsh shell"):
        assert not (sky._SHELL_FOR_SHALE.search(phrase) and sky._SHALE_CLUES.search(phrase) and not sky._TERM_CLUES.search(phrase)), phrase


def test_scan_apps_skips_internal_coreservices_helpers(monkeypatch):
    monkeypatch.setattr(sky, "_APP_CACHE", None)
    names = {stem for stem, _ in _REAL_SCAN()}
    assert "Finder" in names and "PreviewShell" not in names


def test_running_apps_without_window_lists_menubar_apps(monkeypatch):
    from types import SimpleNamespace
    app = lambda name, path, policy=1, dead=False: SimpleNamespace(
        localizedName=lambda: name, activationPolicy=lambda: policy, isTerminated=lambda: dead,
        bundleURL=lambda: SimpleNamespace(path=lambda: path) if path else None,
    )
    running = [
        app("Yab", "/Applications/Yab.app", 0),
        app("Shale", "/Applications/Shale.app", 1),
        app("Shale", "/Applications/Shale.app", 1),
        app("Tailscale", "/Applications/Tailscale.app", 1),
        app("Calendar", "/System/Applications/Calendar.app", 0),
        app("Docker Desktop", "/Applications/Docker.app/Contents/MacOS/Docker Desktop.app", 1),
        app("AirDrop", "/System/Library/CoreServices/Finder.app/Contents/Applications/AirDrop.app", 1),
        app("AccessibilityVisualsAgent", "/System/Library/CoreServices/AccessibilityVisualsAgent.app", 1),
        app("Siri", "/System/Applications/Siri AI.app", 1),
        app("bgd", "/Applications/bgd.app", 2),
        app("DeadApp", "/Applications/DeadApp.app", 1, dead=True),
        app("NoBundle", None, 1),
    ]
    monkeypatch.setattr(sky.Cocoa, "NSWorkspace", SimpleNamespace(sharedWorkspace=lambda: SimpleNamespace(runningApplications=lambda: running)))
    assert sky.running_apps_without_window('Yab "Home"') == ["Calendar", "Shale (2)", "Tailscale"]


def test_app_named_in_and_quit_app(monkeypatch):
    from types import SimpleNamespace
    said = "Force close Preview and Terminal. Also close Calendar and System Settings. Just force quit them all."
    for ok in ("Preview", "Terminal", "Calendar", "System Settings"):
        assert sky.app_named_in(ok, said), ok
    for nope in ("T3 Code (Nightly)", "Yab", "Shale", "Clock", "Finder"):
        assert not sky.app_named_in(nope, said), nope
    assert sky.app_named_in("T3 Code (Nightly)", "quit T3 code") and sky.app_named_in("Google Chrome", "close Chrome")

    calls = []
    dead = [False]
    fake_app = SimpleNamespace(
        localizedName=lambda: "Preview",
        activationPolicy=lambda: 0,
        isTerminated=lambda: dead[0],
        terminate=lambda: (calls.append("term"), dead.__setitem__(0, True)),
        forceTerminate=lambda: (calls.append("force"), dead.__setitem__(0, True)),
    )
    monkeypatch.setattr(sky.Cocoa, "NSWorkspace", SimpleNamespace(sharedWorkspace=lambda: SimpleNamespace(runningApplications=lambda: [fake_app])))
    assert sky.quit_app("Preview") == "quit Preview" and calls == ["term"]
    calls.clear(); dead[0] = False
    assert sky.quit_app("Preview", force=True) == "force-quit Preview" and calls == ["force"]


def test_close_window_uses_ax_and_handles_multiple_instances(monkeypatch):
    from types import SimpleNamespace
    app = lambda name, pid, policy=1: SimpleNamespace(
        localizedName=lambda: name, processIdentifier=lambda: pid,
        activationPolicy=lambda: policy, isTerminated=lambda: False,
    )
    a1, a2, other = app("Shale", 101), app("Shale", 202), app("Notes", 303, 0)
    ws = SimpleNamespace(frontmostApplication=lambda: a1, runningApplications=lambda: [a1, a2, other])
    monkeypatch.setattr(sky.Cocoa, "NSWorkspace", SimpleNamespace(sharedWorkspace=lambda: ws))

    overlay = {"AXRole": "AXWindow"}  # floating overlay: no close button
    settings_win = {"AXRole": "AXWindow", "AXCloseButton": "shale-close", "AXMinimizeButton": "shale-min"}
    notes_win = {"AXRole": "AXWindow", "AXCloseButton": "notes-close"}
    trees = {
        101: {"AXWindows": [overlay]},
        202: {"AXFocusedWindow": settings_win, "AXWindows": [settings_win]},
        303: {"AXWindows": [notes_win]},
    }
    pressed = []
    monkeypatch.setattr(sky, "AXUIElementCreateApplication", lambda pid: trees[pid])
    monkeypatch.setattr(sky, "AXUIElementSetMessagingTimeout", lambda el, t: 0)
    monkeypatch.setattr(sky, "_ax", lambda node, k: node.get(k) if isinstance(node, dict) else None)
    monkeypatch.setattr(sky, "AXUIElementPerformAction", lambda btn, act: (pressed.append((btn, act)), 0)[1])

    # empty app targets frontmost app (Shale), skips overlay on pid 101, closes Settings on pid 202
    assert sky.close_window() == "closed Shale window" and pressed == [("shale-close", "AXPress")]
    pressed.clear()
    assert sky.close_window("Shale", minimize=True) == "minimized Shale window" and pressed == [("shale-min", "AXPress")]
    pressed.clear()
    assert sky.close_window("Notes") == "closed Notes window" and pressed == [("notes-close", "AXPress")]
    assert sky.close_window("Preview") == "Preview is not running"


def test_a_close_with_a_name_is_about_that_app_only(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", lambda: [(n, n) for n in ("Obsidian", "Google Chrome", "Notion", "Slack")])
    monkeypatch.setattr(sky, "open_windows", lambda: 'Google Chrome "Inbox"; Obsidian "Notes"; Slack "general"')
    wrong = lambda goal, app, closed=(): sky.closes_an_unnamed_one(goal, app, set(closed))
    assert wrong("Close that Obsidian window", "Google Chrome") == "Obsidian"
    assert wrong("Go to Slack and close Obsidian", "Slack") == "Obsidian"
    assert wrong("Close Notion", "Google Chrome", ["Notion"]) == "Notion"  # it's gone already, and this is the next one
    assert wrong("Close Obsidian", "Obsidian") == "" and wrong("Close Obsidian and quit Slack", "Slack") == ""
    assert wrong("Close Notion", "Google Chrome") == ""  # a page: the app isn't open
    for unclear in ("Close this window", "Close the Slack tab", "Close everything but Obsidian", "Close Obsidian and close that window too", "Close all the windows except Slack"):
        assert wrong(unclear, "Google Chrome") == "", unclear


def _app(name, dies_after=0, calls=None, pid=1):
    from types import SimpleNamespace
    left = [None]

    def gone():
        if left[0] is None:
            return False
        left[0] -= 1
        return left[0] < 0
    return SimpleNamespace(localizedName=lambda: name, activationPolicy=lambda: 0, isTerminated=gone, processIdentifier=lambda: pid,
                           terminate=lambda: (calls.append(name), left.__setitem__(0, dies_after if left[0] is None else left[0])))


def _running(monkeypatch, *apps, front=None):
    from types import SimpleNamespace
    space = SimpleNamespace(runningApplications=lambda: list(apps), frontmostApplication=lambda: front or apps[0])
    monkeypatch.setattr(sky.Cocoa, "NSWorkspace", SimpleNamespace(sharedWorkspace=lambda: space))


def test_quitting_takes_as_long_as_it_takes(monkeypatch):
    # Dec 29 2026: Yab needed more than the 0.8 s it got, so cmd+q followed, and T3 Code was in front by then
    sky.STOP_EVENT.clear()
    calls = []
    _running(monkeypatch, _app("Yab", 30, calls))  # looked at every 0.04 s: 1.2 s
    assert sky.quit_app("Yab") == "quit Yab" and calls == ["Yab"]
    sky.STOP_EVENT.set()  # and "stop" doesn't wait for it
    t = sky.time.monotonic()
    _running(monkeypatch, _app("Yab", 9999, calls))
    try:
        assert "still open" in sky.quit_app("Yab") and sky.time.monotonic() - t < 1
    finally:
        sky.STOP_EVENT.clear()
    said = sky.threading.Event()
    said.set()  # nor does something new they said
    t = sky.time.monotonic()
    assert "still open" in sky.quit_app("Yab", steer_event=said) and sky.time.monotonic() - t < 1


def test_quitting_one_of_two_versions(monkeypatch):
    calls = []
    _running(monkeypatch, _app("T3 Code", 0, calls, 5), _app("T3 Code", 0, calls, 6), _app("T3 Code (Nightly)", 0, calls, 7))
    assert sky.quit_app("T3 Code", pid=5) == "quit T3 Code" and calls == ["T3 Code"]
    assert sky.quit_app("T3 Code", pid=99) == "T3 Code is not running" and calls.pop()
    _running(monkeypatch, _app("T3 Code", 0, calls), _app("T3 Code (Nightly)", 0, calls))
    assert sky.quit_app("T3 Code (Nightly)") == "quit T3 Code (Nightly)" and calls == ["T3 Code (Nightly)"]


@pytest.mark.parametrize("keys", [["cmd", "q"], ["command", "q"], "cmd+q", ["cmd", "shift", "q"], ["meta", "q"], ["cmd", "option", "q"], ["ctrl", "cmd", "q"]])
def test_cmd_q_never_goes_out_as_keys(monkeypatch, keys):
    # keys land in whatever is in front by then, and cmd+shift+q logs out of the Mac
    monkeypatch.delenv("SKY_DRY", raising=False)
    calls = []
    _running(monkeypatch, _app("Yab", 0, calls))
    monkeypatch.setattr(sky, "_post", lambda *a: pytest.fail("a key went out"))
    assert sky.exec_action({"type": "press", "keys": keys}, 1, 1, 0, 0)[1].endswith("quit Yab") and calls == ["Yab"]


def test_the_front_app_is_asked_for_afresh(monkeypatch):
    # macOS only updates its answer when a run loop runs, and none does while the model thinks
    from types import SimpleNamespace
    now = ["Yab"]
    _running(monkeypatch, _app("x"), front=SimpleNamespace(localizedName=lambda: now[0]))
    loop = SimpleNamespace(runUntilDate_=lambda _: now.__setitem__(0, "T3 Code"))
    monkeypatch.setattr(sky.Cocoa, "NSRunLoop", SimpleNamespace(currentRunLoop=lambda: loop))
    assert sky.front_app() == "T3 Code" and sky.front_moved("Yab") == "Yab was in front, now T3 Code is"
    assert not sky.front_moved("T3 Code") and not sky.front_moved("") and not sky.front_moved("Unknown")


def test_a_chord_by_any_name():
    assert sky.chord_of(["Command", "W"]) == sky.chord_of("super+w") == sky.chord_of(["meta", "w"]) == {"cmd", "w"} and sky.chord_of(None) == set()
    for one in ("cmd+shift+t", ["esc"], ["return"], ["enter", "return"], ["up", "up"], ["cmd", "option", "left"], []):
        assert not sky.two_keys(sky.chord_of(one)), one
    assert sky.two_keys(sky.chord_of("cmd+return+q"))
    assert sky.exec_action({"type": "press", "keys": ["cmd", "return", "q"]}, 1, 1, 0, 0)[1].startswith(("INVALID", "dry"))
    assert sky.guards.key_kind([1, "cmd"], "Yab", False) is None and sky.guards.key_kind([["cmd", "w"]], "Yab", False) is None


def test_closing_a_window_stays_with_one_app(monkeypatch):
    closed = []
    _running(monkeypatch, _app("T3 Code (Nightly)", pid=7), _app("T3 Code", pid=5))
    monkeypatch.setattr(sky, "AXUIElementCreateApplication", lambda pid: pid)
    monkeypatch.setattr(sky, "AXUIElementSetMessagingTimeout", lambda *a: None)
    monkeypatch.setattr(sky, "_ax", lambda el, k: "AXWindow" if k == "AXRole" else [el] if k == "AXWindows" else el)
    monkeypatch.setattr(sky, "AXUIElementPerformAction", lambda el, what: closed.append(el) or 0)
    assert sky.close_window("T3 Code") == "closed T3 Code window" and closed == [5]
    assert sky.close_window("T3 Code", pid=5) == "closed T3 Code window" and closed == [5, 5]
    _running(monkeypatch, _app("T3 Code (Nightly)", pid=7))
    assert "not running" in sky.close_window("T3 Code", pid=5) and closed == [5, 5]


def test_what_only_fell_to_the_front(monkeypatch):
    # by process: 1 and 2 are two copies of the same app
    front, running, windows = [1], {1, 2, 3, 4}, {1: 1, 2: 1, 3: 1, 4: 0}
    monkeypatch.setattr(sky, "front_pid", lambda: front[0])
    monkeypatch.setattr(sky, "has_window", lambda p: windows.get(p, 0) > 0)
    monkeypatch.setattr(sky.Cocoa, "NSRunningApplication", type("A", (), {"runningApplicationWithProcessIdentifier_": staticmethod(
        lambda p: type("B", (), {"isTerminated": staticmethod(lambda: False)}) if p in running else None)}))
    at = sky.InFront()
    assert not at.look()
    front[0] = 3  # went there, the other is still around
    assert not at.look()
    running.remove(3); front[0] = 1
    assert at.look()
    front[0] = 2  # and nothing after that is "it" either
    assert at.look()
    at.meant()  # they said something new
    assert not at.look()
    running.remove(2); front[0] = 1  # the other copy of the same app came up
    assert at.look()
    at.meant(); windows[1] = 0  # on its way out: the last window is gone, and it's still in front
    assert not at.look()
    front[0] = 4  # still running, too
    assert at.look()
    at.meant(); front[0] = 1  # 4 never had a window, like Finder
    assert not at.look()


def test_a_repeated_press_stays_with_one_copy_of_an_app(monkeypatch):
    monkeypatch.delenv("SKY_DRY", raising=False)
    sky.STOP_EVENT.clear()
    pressed = []
    monkeypatch.setattr(sky, "_press_keys", pressed.append)
    monkeypatch.setattr(sky, "front_app", lambda: "Ghostty")
    monkeypatch.setattr(sky, "front_pid", lambda: 1 if len(pressed) < 2 else 2)
    assert sky.exec_action({"type": "press", "keys": ["cmd", "w"], "repeat": 5}, 1, 1, 0, 0)[1].endswith("x2/5") and len(pressed) == 2


def test_what_macos_calls_an_app(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", _REAL_SCAN)
    assert sky.called("Messages", "iMessage") and sky.app_meant_in("Messages", "quit imessage")
    assert not sky.called("Messages", "mail") and not sky.called("Safari", "browser") and not sky.other_names("No Such App")


@pytest.mark.parametrize("said,app", [("quit imessage", "Messages"), ("Quit Messages.", "Messages"), ("quit out of yab", "Yab"), ("Can you quit the Messages app please?", "Messages"),
                                      ("exit T3 code", "T3 Code (Nightly)"), ("kill Yab", "Yab"), ("Okay, quit notes.", "Notes")])
def test_quitting_by_name_needs_no_model(monkeypatch, said, app):
    monkeypatch.setattr(sky, "_scan_apps", _REAL_SCAN)
    monkeypatch.setattr(sky, "running_names", lambda: ["Finder", "Shale", "Messages", "Yab", "T3 Code (Nightly)", "Notes"])
    monkeypatch.setattr(sky, "HOST_NAME", "Ghostty")
    assert sky.app_to_quit(said) == (app, True)


@pytest.mark.parametrize("said", ["quit it", "quit", "quit this app", "quit messages and open mail", "don't quit messages", "exit notes", "quit shale", "quit finder", "quit everything", "force quit messages",
                                  "close messages", "quit the side panel", "quit yab and messages", "quit messages, no wait", "should i quit messages?", "quit ghostty", "quit T3"])
def test_less_plain_quits_take_a_look(monkeypatch, said):
    monkeypatch.setattr(sky, "running_names", lambda: ["Finder", "Shale", "Messages", "Yab", "Notes", "Ghostty"])
    monkeypatch.setattr(sky, "HOST_NAME", "Ghostty")
    assert sky.app_to_quit(said) is None


def test_quitting_what_is_not_open(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", _REAL_SCAN)
    monkeypatch.setattr(sky, "running_names", lambda: ["Finder", "Yab"])
    assert sky.app_to_quit("quit imessage") == ("Messages", False)


def test_a_helper_by_the_same_name_is_not_the_app(monkeypatch):
    helper = _app("Messages", pid=9)
    helper.activationPolicy = lambda: sky.Cocoa.NSApplicationActivationPolicyProhibited
    _running(monkeypatch, _app("Yab"), helper)
    assert sky.is_running("Yab") and not sky.is_running("Messages")


def test_a_name_that_is_nearly_right_is_not_enough():
    for said in ("kill tab", "quit yad", "kill T3 server"):
        assert not sky.app_meant_in("Yab", said) and not sky.app_meant_in("T3 Code (Nightly)", said), said


def test_closing_one_window_is_about_that_one():
    for said in ("Close this window.", "close it", "close this tab", "Can you close the window?", "close this window and open Notes"):
        assert sky.closes_too_much(said, "Slack", True, 0) and sky.closes_too_much(said, "Slack", False, 1) and not sky.closes_too_much(said, "Slack", False, 0), said
    assert not sky.closes_too_much("close this tab and then close that window", "Slack", False, 1) and sky.closes_too_much("close this tab and then close that window", "Slack", False, 2)
    for said in ("close all windows", "close these windows", "close everything", "close both", "close this window and Slack", "close Yab", "open Notes", "close the other windows", "close three tabs"):
        assert not sky.closes_too_much(said, "Slack", True, 1), said


def test_one_close_and_nothing_else():
    assert all(sky.one_close(x) for x in ("Close this window.", "close it", "close this tab", "Can you close the window?"))
    assert not any(sky.one_close(x) for x in ("close this window and open Notes", "close all windows", "close three tabs", "close Yab", "open Notes", "go back"))


def test_a_thing_is_not_an_app(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", _REAL_SCAN)
    monkeypatch.setattr(sky, "running_names", lambda: ["Finder", "Clock", "Messages", "System Settings", "Safari", "T3 Code (Nightly)", "Contacts", "Podcasts"])
    for said in ("kill the timer", "kill timer", "close the alarm", "quit the browser", "kill T3 server", "exit preferences", "kill the podcast", "quit the sms", "close the address book"):
        assert sky.app_to_quit(said) is None, said
        assert not any(sky.app_named_in(a, said) for a in ("Clock", "System Settings", "Contacts", "Safari")), said
    assert sky.called("System Settings", "System Preferences") and sky.called("Messages", "SMS")


def test_another_name_only_counts_when_that_is_all_they_said(monkeypatch):
    monkeypatch.setattr(sky, "_scan_apps", _REAL_SCAN)
    for said in ("quit imessage", "Quit SMS.", "kill the iMessage app", "can you quit imessage please"):
        assert sky.app_meant_in("Messages", said), said
    for said in ("close SMS notifications", "close the SMS from Dana", "quit the sms", "delete that imessage and close the window", "shut the imessage thread", "exit the podcast"):
        assert not sky.app_meant_in("Messages", said) and not sky.app_meant_in("Podcasts", said), said


def test_two_copies_take_a_look(monkeypatch):
    monkeypatch.setattr(sky, "running_names", lambda: ["Yab", "Notes", "Notes"])
    assert sky.app_to_quit("quit notes") is None and sky.app_to_quit("quit yab") == ("Yab", True)


def test_a_dry_run_quits_nothing(monkeypatch):
    monkeypatch.setenv("SKY_DRY", "1")
    calls = []
    _running(monkeypatch, _app("Yab", 0, calls))
    for act in ({"type": "quit_app", "name": "Yab"}, {"type": "press", "keys": ["cmd", "q"]}):
        assert sky.exec_action(act, 1, 1, 0, 0)[1].startswith("dry:") and not calls
