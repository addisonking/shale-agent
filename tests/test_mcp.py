"""The tools other agents get. No window of this Mac is touched: accessibility is a small pretend tree, and the mouse and keyboard write down what they'd do."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import hands
import mcp_server as m
import pytest
import sky

ROOT = Path(__file__).resolve().parent.parent


class Node:
    def __init__(self, role, name="", *children, actions=(), box=(100, 100, 50, 20), settable=False, **more):
        self.at = {"AXRole": role, "AXTitle": name, "AXChildren": list(children), "AXEnabled": True, **more}
        self.actions, self.box, self.settable, self.done = list(actions), box, settable, []

    def named(self, name):
        return next((n for n in self.all() if name in (n.at["AXTitle"], n.at.get("AXDescription"))), None)

    def all(self):
        yield self
        for c in self.at["AXChildren"]:
            yield from c.all()


def button(name, **more):
    return Node("AXButton", name, actions=["AXPress"], **more)


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """An app called Chat with one window, behind Finder."""
    window = Node("AXWindow", "Dana", Node("AXGroup", "", button("Send"), button("↑", AXDescription="Send message"), button("Refresh")),
                  Node("AXTextField", "Message", settable=True, AXValue="hi"), Node("AXTextField", "PIN", settable=True, AXSubrole="AXSecureTextField", AXValue="1234"),
                  Node("AXTextArea", "Notes", settable=True, AXValue="one 🥯 two one"), Node("AXButton", "Off", actions=["AXPress"], AXEnabled=False),
                  Node("AXRow", "Lunch", actions=["AXPress", "Name:Archive\nTarget:0x0\nSelector:(null)", "Name:Delete\nTarget:0x0\nSelector:(null)"]),
                  Node("AXSlider", "Volume", settable=True, AXValue=3.0), box=(100, 100, 800, 600))
    app = Node("AXApplication", "Chat", window, AXFocusedWindow=window, AXWindows=[window])
    mac = SimpleNamespace(window=window, app=app, front=1, did=[], top=7, label="", prompt=False)
    running = SimpleNamespace(processIdentifier=lambda: 7, localizedName=lambda: "Chat", bundleIdentifier=lambda: "test.chat", activationPolicy=lambda: 0,
                              isTerminated=lambda: False, bundleURL=lambda: SimpleNamespace(path=lambda: "/Applications/Chat.app"), isFinishedLaunching=lambda: True)

    def put(node, key, value):
        node.done.append((key, value))
        if not node.settable:
            return -25205
        else:
            node.at[key] = value
        return 0

    def do(node, action):
        node.done.append(action)
        return 0

    for where, name, fake in (
        (m, "_running", lambda: [running]), (m, "AXIsProcessTrusted", lambda: True), (m, "AXUIElementCreateApplication", lambda pid: app),
        (m, "AXUIElementSetMessagingTimeout", lambda *a: 0), (m, "_read", lambda n, keys: [n.at.get(k) for k in keys]), (sky, "_ax", lambda n, k: n.at.get(k) if n else None),
        (m, "AXUIElementCopyActionNames", lambda n, _: (0, n.actions)), (m, "AXUIElementIsAttributeSettable", lambda n, k, _: (0, n.settable)),
        (m, "AXUIElementSetAttributeValue", put), (m, "AXUIElementPerformAction", do), (m, "AXValueCreate", lambda kind, v: v), (m, "_box", lambda n: n.box),
        (m, "_windows", lambda pid, on: [(5, 0, window.box)]), (m, "picture", lambda st: setattr(st, "region", st.frame) or setattr(st, "size", (1600, 1200)) or b"jpeg"),
        (m, "_wake", lambda *a: None), (m, "_bring", lambda pid: setattr(mac, "front", pid)), (m, "SETTLE", 0), (m, "HOSTS", ["/Applications/Terminal.app"]), (m, "STATES", {}), (m.Quartz, "CGPreflightScreenCaptureAccess", lambda: True),
        (sky, "front_pid", lambda: mac.front), (sky, "front_app", lambda: "Chat" if mac.front == 7 else "Finder"), (sky, "system_prompt", lambda: mac.prompt),
        (sky, "top_window", lambda x, y: {"kCGWindowOwnerPID": mac.top, "kCGWindowOwnerName": "Other"}), (sky, "label_at", lambda x, y: mac.label),
        (sky, "enter_sends", lambda: True), (sky, "in_text", lambda: True), (sky, "focused", lambda: ("AXTextArea", "")), (m, "_no_password", lambda: None),
        (sky, "_mouse_click", lambda *a: mac.did.append(("click", *a))), (sky, "_mouse_drag", lambda *a: mac.did.append(("drag", *a))), (sky, "_type_text", lambda t: mac.did.append(("type", t))),
        (sky, "_stroke", lambda *a: mac.did.append(("key", *a))), (sky, "_post", lambda ev, *a: mac.did.append(("post", ev))), (sky, "quit_app", lambda name, pid=0: mac.did.append(("quit", pid)) or "quit Chat"),
        (m.Quartz, "CGEventCreateScrollWheelEvent", lambda *a: ("wheel", *a[3:])), (m.Quartz, "CGEventCreateMouseEvent", lambda *a: "move"), (hands, "LOCK", str(tmp_path / "hands")),
    ):
        monkeypatch.setattr(where, name, fake)
    mac.text = use("get_app_state", app="Chat")
    return mac


def use(name, ok=True, **args):
    r = m.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
    assert r["isError"] is not ok, r["content"][0]["text"]
    return r["content"][0]["text"]


def number(mac, name):
    return next(line.split()[0] for line in mac.text.splitlines() if f'"{name}"' in line)


def test_what_it_sees(mac):
    assert "App: Chat (test.chat), behind other apps" in mac.text and "Screenshot: 1600 x 1200 pixels" in mac.text
    assert '\n0 window "Dana"\n  1 button "Send"\n  2 button "↑" ("Send message")\n' in mac.text, "a box without a name is no line"
    assert 'text field "Message" = "hi" settable' in mac.text and "actions: Archive, Delete" in mac.text and '"Off" disabled' in mac.text
    assert 'slider "Volume" = 3 settable' in mac.text
    assert "1234" not in mac.text, "passwords stay out of it"
    assert mac.front == 1 and mac.did == [], "looking changes nothing"


def test_a_plain_press_leaves_the_front_app_alone(mac):
    use("click", app="Chat", element_index=number(mac, "Refresh"))
    use("click", app="test.chat", element_index=int(number(mac, "Refresh")))
    assert mac.window.named("Refresh").done == ["AXPress"] * 2 and mac.front == 1 and mac.did == []


@pytest.mark.parametrize("name", ["Send", "↑"])
def test_sending_takes_the_users_words(mac, name):
    n, it = number(mac, name), mac.window.named(name)
    for words in ({}, {"asked": "write to Dana"}, {"asked": "write it but don't send it"}):
        assert use("click", ok=False, app="Chat", element_index=n, **words).startswith("Held")
    assert it.done == []
    use("click", app="Chat", element_index=n, asked="send it")
    assert it.done == ["AXPress"]


def test_every_way_to_send_is_held(mac):
    n = number(mac, "Send")
    mac.label = sky.guards.ButtonLabel("Send")
    for name, args in (("perform_secondary_action", dict(element_index=n, action="Press")), ("click", dict(element_index=n, click_count=2)), ("click", dict(x=5, y=5)),
                       ("press_key", dict(key="Return")), ("press_key", dict(key="KP_Enter")), ("press_key", dict(key="super+Return")), ("type_text", dict(text="hi\n")), ("type_text", dict(text="hi\r"))):
        assert use(name, ok=False, app="Chat", **args).startswith("Held"), (name, args)
    assert mac.did == [] and mac.window.named("Send").done == []
    use("press_key", app="Chat", key="Return", asked="tell Dana hi")
    assert mac.did == [("key", 36, 0)]


def test_other_things_that_cant_be_taken_back(mac):
    assert "deletes" in use("perform_secondary_action", ok=False, app="Chat", element_index=number(mac, "Lunch"), action="Delete")
    use("perform_secondary_action", app="Chat", element_index=number(mac, "Lunch"), action="Archive")
    assert mac.window.named("Lunch").done == ["Name:Archive\nTarget:0x0\nSelector:(null)"]
    assert "quits" in use("press_key", ok=False, app="Chat", key="super+q")
    use("press_key", app="Chat", key="super+q", asked="quit Chat")
    assert mac.did == [("quit", 7)], "never as keys"
    for key in ("super+Tab", "super+space", "super+shift+q", "ctrl+super+q"):
        assert "whole Mac" in use("press_key", ok=False, app="Chat", key=key)


def test_passwords_and_permissions_are_the_users(mac, monkeypatch):
    assert "password" in use("set_value", ok=False, app="Chat", element_index=number(mac, "PIN"), value="1")
    assert mac.window.named("PIN").done == []
    mac.prompt = True
    assert "macOS is asking" in use("click", ok=False, app="Chat", element_index=number(mac, "Refresh"))


def test_not_the_app_it_runs_in(mac, monkeypatch):
    monkeypatch.setattr(m, "HOSTS", ["/Applications/Python.app", "/Applications/Chat.app"])
    for name, args in (("click", dict(element_index=number(mac, "Refresh"))), ("type_text", dict(text="y")), ("press_key", dict(key="y")), ("set_value", dict(element_index="4", value="y"))):
        assert "off limits" in use(name, ok=False, app="Chat", **args)
    assert mac.did == []


def test_pixels_and_points(mac):
    use("click", app="Chat", x=800, y=600)
    assert mac.did == [("click", 500.0, 400.0, "left", 1)] and mac.front == 7
    mac.window.box = (150, 120, 800, 600)  # moved: the same spot in it
    use("click", app="Chat", x=800, y=600, mouse_button="right")
    assert mac.did[-1] == ("click", 550.0, 420.0, "right", 1)
    mac.window.box = (150, 120, 700, 600)
    assert "window changed" in use("click", ok=False, app="Chat", x=800, y=600)
    assert "outside" in use("click", ok=False, app="Chat", x=1600, y=0)
    mac.window.box, mac.top = (150, 120, 800, 600), 9
    assert "Other is on top" in use("click", ok=False, app="Chat", x=800, y=600)
    assert len(mac.did) == 2


def test_nothing_is_typed_when_the_app_doesnt_come_to_the_front(mac, monkeypatch):
    monkeypatch.setattr(m, "_bring", lambda pid: None)
    assert "didn't come to the front" in use("type_text", ok=False, app="Chat", text="hi") and mac.did == []


def test_values_and_text(mac):
    use("set_value", app="Chat", element_index=number(mac, "Message"), value="see you")
    use("set_value", app="Chat", element_index=number(mac, "Volume"), value="7.5")
    assert mac.window.named("Message").at["AXValue"] == "see you" and mac.window.named("Volume").at["AXValue"] == 7.5
    assert "holds a number" in use("set_value", ok=False, app="Chat", element_index=number(mac, "Volume"), value="loud")
    n, notes = number(mac, "Notes"), mac.window.named("Notes")
    assert "2 times" in use("select_text", ok=False, app="Chat", element_index=n, text="one")
    use("select_text", app="Chat", element_index=n, text="one", prefix="two ")
    assert notes.at["AXSelectedTextRange"] == (11, 3), "an emoji counts for two"
    use("select_text", app="Chat", element_index=n, text="two", selection="cursor_after")
    assert notes.at["AXSelectedTextRange"] == (10, 0)


def test_scrolling_needs_no_front(mac):
    use("scroll", app="Chat", x=5, y=5, direction="down", pages=0.5)
    assert ("post", ("wheel", -270, 0)) in mac.did and mac.front == 1


@pytest.mark.parametrize("key,code,names", [("Return", 36, set()), ("super+c", 8, {"cmd"}), ("super+C", 8, {"cmd"}), ("A", 0, {"shift"}), ("Page_Down", 121, set()), ("KP_0", 82, set()),
                                            ("ctrl+alt+Up", 126, {"ctrl", "opt"}), ("plus", 24, {"shift"}), ("+", 24, {"shift"}), ("super+plus", 24, {"cmd", "shift"}), ("?", 44, {"shift"}), ("Delete", 51, set()),
                                            ("BackSpace", 51, set()), ("ForwardDelete", 117, set()), ("F5", 96, set())])
def test_keys(key, code, names):
    flags = 0
    for n in names:
        flags |= sky.MODIFIERS[n]
    assert m.chord(key)[:2] == (code, flags)


@pytest.mark.parametrize("key", ["", "super+", "c+super", "super+c+v", "Retrun", "super+Hello"])
def test_not_keys(key):
    with pytest.raises(m.Refused):
        m.chord(key)


def test_turns_with_shale(mac):
    n = number(mac, "Refresh")
    with hands.hold(voice=True) as ours:
        assert ours and "by voice right now" in use("click", ok=False, app="Chat", element_index=n)
    assert "since you last looked" in use("click", ok=False, app="Chat", element_index=n)
    use("get_app_state", app="Chat")
    use("click", app="Chat", element_index=n)
    assert mac.window.named("Refresh").done == ["AXPress"]
    with hands.hold() as ours, hands.hold(0.05) as theirs:
        assert ours and not theirs


def test_it_has_to_look_first(mac, monkeypatch):
    m.STATES.clear()
    assert "get_app_state for Chat first" in use("click", ok=False, app="Chat", element_index=1)
    assert "isn't running" in use("click", ok=False, app="Nope", element_index=1)


def test_macos_answers_with_the_app_itself(mac):
    """27.4 does that at times, for every app: it went round in circles until it had a thousand lines."""
    mac.app.at.update(AXFocusedWindow=mac.app, AXWindows=[mac.app])
    text = use("get_app_state", app="Chat")
    assert "doesn't say what's in it" in text and "Screenshot:" in text and len(text.splitlines()) < 8
    use("click", app="Chat", x=800, y=600)
    assert mac.did == [("click", 500.0, 400.0, "left", 1)]


def test_bad_arguments(mac):
    for args in (dict(), dict(app="Chat"), dict(app="Chat", element_index=999), dict(app="Chat", element_index=-1), dict(app="Chat", element_index=True), dict(app="Chat", x="5", y=5),
                 dict(app="Chat", element_index=1, what=1), dict(app="Chat", element_index=1, click_count=9), dict(app="Chat", element_index=1, mouse_button="middle")):
        use("click", ok=False, **args)
    use("click", app="Chat", element_index=number(mac, "Refresh"), x=None)  # some clients fill in null
    assert mac.did == []


def test_the_protocol():
    """The real process, the way a client starts it."""
    lines = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": "a", "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope"}}, [], {"jsonrpc": "2.0", "id": 4, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}}]
    r = subprocess.run([sys.executable, "mcp_server.py"], cwd=ROOT, input="\n".join([*map(json.dumps, lines), "not json", ""]), capture_output=True, text=True, timeout=30)
    got = [json.loads(line) for line in r.stdout.splitlines()]
    assert [g["id"] for g in got] == [0, "a", 2, 3, None, 4, None], r.stderr
    assert got[0]["result"]["protocolVersion"] == "2025-06-18" and got[5]["result"]["protocolVersion"] == m.VERSIONS[0]
    tools = {t["name"]: t for t in got[1]["result"]["tools"]}
    assert set(tools) == {"list_apps", "get_app_state", "click", "perform_secondary_action", "set_value", "select_text", "scroll", "drag", "press_key", "type_text"}
    assert all(set(t["inputSchema"]["required"]) <= set(t["inputSchema"]["properties"]) for t in tools.values())
    assert [g["error"]["code"] for g in got if "error" in g] == [-32601, -32602, -32600, -32700]


def test_everything_it_needs_gets_installed():
    listed = next(line for line in (ROOT / "install.sh").read_text().splitlines() if line.startswith("cp ")).split()
    assert {p.name for p in ROOT.glob("*.py")} | {"run", "mcp", "pyproject.toml", "uv.lock"} <= set(listed)
