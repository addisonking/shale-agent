"""Pressing a button by its name, and leaving it to the model whenever that isn't certain."""
import json

import pytest

import controls
import sky
from test_loops import Screen, session  # noqa: F401

C = controls.Control
THERE = [C("Zoom In", 100, 40), C("Zoom Out", 140, 40), C("Preferences… (⌘,)", 200, 40), C("Edit", 300, 40), C("Edit", 300, 90), C("Edit history", 300, 120)]


@pytest.mark.parametrize("goal, name", [
    ("Click the Zoom In button.", "Zoom In"), ("tap zoom out", "Zoom Out"), ('press the button labeled "Zoom In"', "Zoom In"),
    ("Switch to the Edit history thread", "Edit history"), ("Go to preferences", "Preferences… (⌘,)"), ("click on Zoom Out", "Zoom Out"),
])
def test_finds_the_one_they_named(goal, name):
    assert controls.named(controls.asked(goal)[0], THERE).name == name


@pytest.mark.parametrize("goal", [
    "Press the right arrow key", "press cmd+l", "hit enter", "press escape", "click Zoom In and then Zoom Out", "click zoom in twice", "don't click Zoom In",
    "click everything except Edit", "scroll down", "What does the Zoom In button do?", "Click Zoom In, no, Zoom Out", "tell Dana to click Zoom In",
])
def test_not_plainly_about_one_control(goal):
    assert controls.asked(goal) is None


@pytest.mark.parametrize("goal", ["click Edit", "click zoom", "click the zoom button"])
def test_two_of_them_or_only_nearly(goal):
    assert controls.named(controls.asked(goal)[0], THERE) is None


@pytest.mark.parametrize("goal, names, want", [
    ("hide the right sidebar", ["Hide right sidebar"], "Hide right sidebar"),
    ("close the side panel", ["Close right panel"], "Close right panel"),
    ("close the side panel", ["Toggle right panel"], None),  # it may be closed already: this would open it
    ("close the side panel", ["Show right panel"], None),  # it is closed
    ("close the side panel", ["Show or hide right panel"], None),
    ("open the sidebar", ["Show sidebar"], "Show sidebar"),
    ("open the sidebar", ["Hide sidebar"], None),
    ("close the side panel", ["Hide terminal drawer"], None),  # another thing altogether
    ("close the left panel", ["Hide right panel"], None),
    ("close the side panel", ["Hide right panel", "Hide left panel"], None),
    ("close the terminal drawer", ["Hide terminal drawer", "Hide right panel"], "Hide terminal drawer"),
    ("close the drawer", ["Hide terminal drawer", "Hide right panel"], None),
    ("close the files panel", ["Hide right panel"], None),
    ("hide the sidebar", ["Sidebar settings"], None),
])
def test_only_the_panel_button_that_fits(goal, names, want):
    one = controls.panel(goal, [C(n, 1, 1) for n in names], lambda n: bool(sky._PANEL.search(n)))
    assert (one and one.name) == want


def test_an_eval_never_reads_the_real_window(monkeypatch):
    monkeypatch.setattr(controls, "AXUIElementCreateApplication", lambda pid: pytest.fail("looked at the real Mac"))
    assert controls.LIVE is False and controls.on_screen(123, lambda n: True, lambda x, y: "") == []


def tree(monkeypatch, *children, slow=0.0):
    clock = [0.0]

    def read(node, keys):
        clock[0] += slow
        return [node.get(k) for k in keys]

    monkeypatch.setattr(controls, "LIVE", True)
    monkeypatch.setattr(controls, "_read", read)
    monkeypatch.setattr(controls.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(controls, "AXUIElementCreateApplication", lambda pid: {"AXFocusedWindow": {"AXRole": "AXWindow", "AXChildren": list(children)}})
    monkeypatch.setattr(controls, "AXUIElementSetMessagingTimeout", lambda *a: 0)
    monkeypatch.setattr(controls, "AXValueGetValue", lambda v, *_: (True, v))


class At:
    def __init__(self, x, y, width=20, height=20):
        self.x, self.y, self.width, self.height = x, y, width, height


def button(name, x, **more):
    return {"AXRole": "AXButton", "AXDescription": name, "AXPosition": At(x, 0), "AXSize": At(0, 0), **more}


def test_reads_names_and_places_and_checks_what_a_click_would_hit(monkeypatch):
    tree(monkeypatch, {"AXRole": "AXToolbar", "AXChildren": [button("zoom in", 0), button("covered", 50), button("off", 100, AXEnabled=False)]})
    seen = controls.on_screen(1, lambda n: True, lambda x, y: {10: "zoom in", 60: "a sheet on top", 110: "off"}[x])
    assert seen == [C("zoom in", 10, 10)]


def test_out_of_time_means_none(monkeypatch):
    tree(monkeypatch, button("zoom in", 0), *({"AXRole": "AXGroup"} for _ in range(50)), slow=0.02)
    assert controls.on_screen(1, lambda n: True, lambda x, y: "zoom in") == []


@pytest.fixture
def press(session, monkeypatch):  # noqa: F811
    def go(name, goal, turns, changed=True, **kw):
        monkeypatch.setattr(sky.controls, "on_screen", lambda pid, wanted, label_at: [C(name, 500, 400)] if wanted(name) else [])
        monkeypatch.setattr(sky, "label_at", lambda *a: sky.guards.ButtonLabel(name))
        monkeypatch.setattr(sky, "click_changed", lambda *a, **k: changed)
        monkeypatch.setattr(sky, "get_os_context", lambda *a: 'App: Browser | Window: "Feed"')
        return session(turns, [], goal=goal, **kw)[1]
    return go


def test_one_click_and_no_model(press, session):  # noqa: F811
    did = press("Zoom Out", "Click the Zoom Out button.", [])
    assert [(a["type"], a.get("on")) for a in did] == [("click", "Zoom Out"), ("done", None)] and session.result == "Clicked Zoom Out"


def test_nothing_changed_so_the_model_looks(press):
    did = press("Zoom Out", "Click the Zoom Out button.", [{"type": "done", "message": "It's as far out as it goes"}], changed=False)
    assert did[-1]["message"] == "It's as far out as it goes"


def test_going_somewhere_is_checked_by_the_model(press):
    did = press("Roadmap", "Go to Roadmap", [{"type": "done", "message": "There"}])
    assert [a["type"] for a in did] == ["click", "done"] and did[-1]["message"] == "There"


@pytest.mark.parametrize("name", ["Send", "Delete", "Stop", "Archive", "Buy now"])
def test_what_cant_be_undone_is_left_to_the_guarded_way(press, name):
    assert press(name, f"Click {name}", [{"type": "done", "message": "looked"}] * 6)[0]["type"] != "click"


def test_an_earlier_request_goes_first(press, monkeypatch):
    """ "Settle this thread", and then "go to Dana" before that was done: Dana's got settled."""
    class Voice:
        is_speaking, repressed, n = False, False, 0
        pending_final = type("E", (), {"is_set": lambda self: False})()
        ready_to_act = lambda self, sending: True  # noqa: E731
        rest_of = lambda self, goal: True  # noqa: E731

    told = iter([(False, "Go to Dana", True)])
    pending = iter([True])
    monkeypatch.setattr(sky, "_voice_pending", lambda v: next(pending, False))
    monkeypatch.setattr(sky, "_collect_steer", lambda *a: next(told))
    looked = []
    monkeypatch.setattr(sky, "named_control", lambda *a: looked.append(a))
    press("Dana", "Rename this thread", [{"type": "done", "message": "ok"}] * 6, voice_monitor=Voice())
    assert not looked


BAR = [controls.Icon(n, x, 20, frozenset(map(controls._key, also))) for n, x, also in (
    ("Clamperl", 1459, ("Clamperl",)), ("Wi\u2011Fi", 1533, ("Wi\u2011Fi", "wifi")), ("Battery", 1573, ("Battery",)), ("Control Center", 1615, ("Control Center", "controlcenter")))]


@pytest.mark.parametrize("said, name", [
    ("wifi", "Wi\u2011Fi"), ("Wi-Fi icon", "Wi\u2011Fi"), ("wifi icon in menu bar", "Wi\u2011Fi"), ("the Wi-Fi symbol in the top menu bar", "Wi\u2011Fi"), ("Clicking wifi menu icon", "Wi\u2011Fi"),
    ("control center", "Control Center"), ("battery status icon", "Battery"), ("clamperl", "Clamperl"),
    ("wifi and battery", None), ("battery settings", None), ("the icon in the menu bar", None), ("", None), ("bluetooth", None),
])
def test_an_icon_in_the_menu_bar_by_its_name(said, name):
    one = controls.icon(said, BAR)
    assert (one and one.name) == name


def test_two_with_that_name_are_for_the_model():
    assert controls.icon("clamperl", BAR + [BAR[0]._replace(x=1400)]) is None


def bar_item(name, x, pid=1, ident="", sub="AXMenuExtra", role="AXMenuBarItem", title=""):
    return {"AXRole": role, "AXSubrole": sub, "AXTitle": title, "AXDescription": name, "AXIdentifier": ident, "AXPosition": At(x, 8), "AXSize": At(0, 0, 24, 22), "pid": pid}


def test_reads_the_menu_bar(monkeypatch):
    """Right to left, over a notch, and not into the menus of the app in front."""
    tree(monkeypatch)
    from types import SimpleNamespace as N
    there = [bar_item("Clock", 950, ident="com.apple.menuextra.clock"), bar_item("Wi\u2011Fi, connected, 3 bars", 900, ident="com.apple.menuextra.wifi"), bar_item("", 870, pid=2),
             bar_item("", 630, pid=3, title="Clamperl: staying awake"), bar_item("Help", 600, sub=None), bar_item("Hidden", 560)]
    at = lambda wide, x, y, _: next(((0, i) for i in there if i["AXPosition"].x <= x < i["AXPosition"].x + 24), (0, {"AXRole": "AXWindow"}))
    monkeypatch.setattr(controls, "AXUIElementCopyElementAtPosition", at)
    monkeypatch.setattr(controls, "AXUIElementCreateSystemWide", lambda: None)
    monkeypatch.setattr(controls, "AXUIElementGetPid", lambda node, _: (0, node["pid"]))
    monkeypatch.setattr(controls.Quartz, "CGDisplayBounds", lambda _: N(size=N(width=1000, height=600), origin=N(x=0, y=0)))
    apps = {1: ("com.apple.controlcenter", "Control Center"), 2: ("io.tailscale", "Tailscale"), 3: ("clamperl", "Clamperl")}
    monkeypatch.setattr(controls.Cocoa, "NSRunningApplication", N(runningApplicationWithProcessIdentifier_=lambda pid: N(bundleIdentifier=lambda: apps[pid][0], localizedName=lambda: apps[pid][1])))
    assert [(i.name, i.x) for i in controls.icons()] == [("Clamperl", 642), ("Tailscale", 882), ("Wi\u2011Fi", 912), ("Clock", 962)]
    assert controls.icon("control center", controls.icons()) is None, "that's who draws them, not what they're called"


@pytest.mark.parametrize("goal, host, on, done", [
    ("click the wifi icon in the menu bar", True, "Wi\u2011Fi", True), ("click the wifi icon", True, "Wi\u2011Fi", True), ("tap the control center icon", False, "Control Center", True),
    ("open the battery menu in the menu bar", False, "Battery", True),
    ("click wifi", False, None, None), ("click the file menu in the menu bar", False, None, None),
])
def test_an_icon_needs_no_model(monkeypatch, goal, host, on, done):
    from types import SimpleNamespace as N
    monkeypatch.setattr(sky, "_front", lambda: N(processIdentifier=lambda: 5))
    monkeypatch.setattr(sky, "_host_pids", lambda: {5} if host else set())
    monkeypatch.setattr(controls, "icons", lambda: BAR)
    monkeypatch.setattr(sky, "apps_named", lambda text: [])
    got = sky.named_control(goal, "", (1800, 1169, 0, 0))
    assert (got and (got[0]["on"], got[1])) == (on and (on, done))


def test_in_the_window_first(monkeypatch):
    """"Click the battery icon" with one in the window: that one, and with nothing named so there the menu bar's."""
    from types import SimpleNamespace as N
    monkeypatch.setattr(sky, "_front", lambda: N(processIdentifier=lambda: 5))
    monkeypatch.setattr(sky, "_host_pids", lambda: set())
    monkeypatch.setattr(controls, "icons", lambda: BAR)
    monkeypatch.setattr(controls, "on_screen", lambda pid, wanted, label_at: [C("Battery", 300, 300)])
    assert sky.named_control("click the battery icon", "", (1000, 1000, 0, 0))[0]["y"] == 300
    assert sky.named_control("click the battery icon in the menu bar", "", (1800, 1000, 0, 0))[0]["y"] == 20


@pytest.mark.parametrize("said, what", [("Turn on sync.", ("sync", True)), ("turn sync back on", ("sync", True)), ("Enable the sync toggle", ("sync", True)), ("switch off my location, please", ("location", False)),
                                        ("turn off Wi-Fi", ("wi fi", False)), ("turn it off", None), ("turn on sync and quit", None), ("toggle sync", None), ("turn left", None), ("turn the volume down", None)])
def test_which_switch_and_which_way(said, what):
    assert controls.flip_asked(said) == what


def test_a_switch_goes_by_its_name_or_the_text_in_front_of_it():
    """System Settings doesn't name them."""
    switches = [([], 1, (1000, 300, 40, 20)), ([], 0, (1000, 340, 40, 20)), (["Sync"], 1, (300, 100, 40, 20)), (["Show sounds"], 2, (300, 130, 40, 20))]
    texts = [("True Tone", (600, 300, 80, 16)), ("Night Shift", (600, 341, 80, 16)), ("Night Shift", (1100, 300, 80, 16))]
    states = {name: controls._state(name, switches, texts) for name in ("true tone", "night shift", "sync", "show sounds", "bluetooth")}
    assert states == {"true tone": True, "night shift": False, "sync": True, "show sounds": None, "bluetooth": None}
    assert controls._state("sync", switches * 2, texts) is None, "two of them: no telling which"


@pytest.mark.parametrize("role, sub", [("AXCheckBox", "AXSwitch"), ("AXCheckBox", None), ("AXButton", "AXSwitch")])
def test_it_knows_a_switch_when_it_sees_one(monkeypatch, role, sub):
    """In System Settings it's a checkbox, in an AppKit app a button (test Mac, Dec 31 2026)."""
    tree = {"app": ["window"], "window": ["AXWindow", None, "Notes", None, None, None, None, ["send", "sync"]], "send": ["AXButton", None, "Send", None, 1, "at", "size", None],
            "sync": [role, sub, None, "Sync", 1, "at", "size", None]}
    monkeypatch.setattr(controls, "LIVE", True)
    monkeypatch.setattr(controls, "AXUIElementCreateApplication", lambda pid: "app")
    monkeypatch.setattr(controls, "AXUIElementSetMessagingTimeout", lambda *a: None)
    monkeypatch.setattr(controls, "_read", lambda node, keys: tree[node])
    monkeypatch.setattr(controls, "AXValueGetValue", lambda v, *a: (True, type("V", (), dict(x=10, y=10, width=40, height=20))))
    assert controls.switch(7, "sync") is True and controls.switch(7, "send") is None
