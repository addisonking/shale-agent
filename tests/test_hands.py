"""The real keyboard and mouse code, with the last step (handing the event to macOS) caught. The evals can't see this:
their page has its own hands."""
import pytest
import Quartz

import sky

CMD, SHIFT, ALT = Quartz.kCGEventFlagMaskCommand, Quartz.kCGEventFlagMaskShift, Quartz.kCGEventFlagMaskAlternate


@pytest.fixture
def sent(monkeypatch):
    out = []

    def post(tap, ev):
        kind = Quartz.CGEventGetType(ev)
        flags = Quartz.CGEventGetFlags(ev)
        if kind == Quartz.kCGEventFlagsChanged:
            out.append(("release", Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGKeyboardEventKeycode), flags))
        elif kind in (Quartz.kCGEventKeyDown, Quartz.kCGEventKeyUp):
            code = Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGKeyboardEventKeycode)
            text = Quartz.CGEventKeyboardGetUnicodeString(ev, 4, None, None)[1] if code == 0 else ""
            out.append(("down" if kind == Quartz.kCGEventKeyDown else "up", code, flags, text))
        else:
            assert flags == 0
            at = Quartz.CGEventGetLocation(ev)
            out.append((kind, round(at.x), round(at.y), Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGMouseEventClickState)))

    monkeypatch.setattr(Quartz, "CGEventPost", post)
    monkeypatch.setattr(sky.time, "sleep", lambda s: None)
    sky.STOP_EVENT.clear()
    return out


def do(**act):
    return sky.exec_action(act, 1000.0, 500.0, 0.0, 0.0)


def test_shortcuts(sent):
    do(type="press", keys=["cmd", "w"])
    assert [e[:3] for e in sent] == [("down", 13, CMD), ("up", 13, CMD), ("release", 55, 0)]
    sent.clear()
    do(type="press", keys="cmd+option+l")
    assert [e[:3] for e in sent] == [("down", 37, CMD | ALT), ("up", 37, CMD | ALT), ("release", 58, 0), ("release", 55, 0)]
    sent.clear()
    do(type="press", keys=["cmd"])  # nothing to press with it
    assert sent == []


@pytest.mark.parametrize("text, keys, code, flags", [
    (True, ["cmd", "End"], 125, CMD), (True, ["ctrl", "end"], 125, CMD), (True, ["cmd", "home"], 126, CMD), (True, ["cmd", "shift", "end"], 125, CMD | SHIFT),
    (True, ["end"], 119, 0),
    (False, ["cmd", "end"], 119, CMD),  # cmd+down opens a file in Finder
    (True, ["ctrl", "alt", "end"], 119, Quartz.kCGEventFlagMaskControl | ALT),  # with option it's a second cursor in VS Code
])
def test_the_end_of_a_text(sent, monkeypatch, text, keys, code, flags):
    monkeypatch.setattr(sky, "in_text", lambda: text)
    sky._press_keys(keys)
    assert sent[0][:3] == ("down", code, flags) and sent[1][:3] == ("up", code, flags)


def test_typing(sent):
    do(type="type", text="aB!é")
    downs = [e for e in sent if e[0] == "down"]
    assert [e[1:3] for e in downs[:3]] == [(0, 0), (11, SHIFT), (18, SHIFT)]
    assert downs[3][3] == "é"
    assert [e for e in sent if e[0] == "release"] == [("release", 56, 0)] * 2
    assert len(sent) == 10


def test_control_shortcut_then_plain_click(sent):
    do(type="press", keys=["ctrl", "cmd", "f"])
    assert sent[-2:] == [("release", 59, 0), ("release", 55, 0)]
    do(type="click", x=100, y=100)
    assert sent[-2][0] == Quartz.kCGEventLeftMouseDown


def test_mouse(sent):
    do(type="click", x=500, y=500)
    assert {e[1:3] for e in sent} == {(500, 250)} and [e[0] for e in sent][-2:] == [Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp]
    for kind, clicks in (("double_click", 2), ("triple_click", 3)):
        sent.clear()
        do(type=kind, x=500, y=500)
        assert sent[-1][3] == clicks
    for act in (dict(type="right_click", x=1, y=1), dict(type="move", x=1, y=1), dict(type="drag", x=1, y=1, to_x=9, to_y=9), dict(type="scroll", x=5, y=5, dy=-3)):
        sent.clear()
        do(**act)
        assert sent, act


def test_a_stop_lands_between_letters(sent):
    sky.STOP_EVENT.set()
    do(type="type", text="hello")
    sky.STOP_EVENT.clear()
    assert sent == []


def test_long_text_pastes_instead_of_keystrokes(sent, monkeypatch):
    pasted = []
    monkeypatch.setattr(sky, "front_app", lambda: "T3 Code (Nightly)")
    monkeypatch.setattr(sky, "_paste_text", lambda t, _: (pasted.append(t), sky._press_keys(["cmd", "v"]), True)[-1])
    msg = "Why does it take so long for turns? Investigate the transcripts."
    do(type="type", text=msg)
    assert pasted == [msg] and [e[:3] for e in sent] == [("down", 9, CMD), ("up", 9, CMD), ("release", 55, 0)]
    # Calculator still gets keystrokes even for long expressions
    sent.clear()
    pasted.clear()
    monkeypatch.setattr(sky, "front_app", lambda: "Calculator")
    do(type="type", text="(12345+67890)*(2+3+4)=")
    assert not pasted and len(sent) > 20


@pytest.mark.parametrize("meanwhile, keys, note", [("", 3, "type("), ("stop", 0, "type("), ("steer", 0, "type("), ("another app", 0, "nothing was typed")])
def test_what_happens_while_the_clipboard_is_saved(sent, monkeypatch, meanwhile, keys, note):
    """That can take a second, with a big picture on it."""
    from types import SimpleNamespace as N
    steer, front, put_back = sky.threading.Event(), [1], []

    def items():
        {"stop": sky.STOP_EVENT.set, "steer": steer.set, "another app": lambda: front.__setitem__(0, 2)}.get(meanwhile, lambda: None)()
        return []
    board = N(pasteboardItems=items, clearContents=lambda: None, writeObjects_=lambda x: True, changeCount=lambda: 1)
    monkeypatch.setattr(sky.Cocoa, "NSPasteboard", N(generalPasteboard=lambda: board))
    monkeypatch.setattr(sky.threading, "Thread", lambda **k: N(start=lambda: put_back.append(1)))
    monkeypatch.setattr(sky, "front_pid", lambda: front[0])
    monkeypatch.setattr(sky, "front_app", lambda: "Notes")
    try:
        said = sky.exec_action(dict(type="type", text="a line that is long enough to be pasted"), 1000., 500., 0., 0., steer_event=steer)[1]
    except ValueError as e:
        said = str(e)
    sky.STOP_EVENT.clear()
    assert len(sent) == keys and note in said and put_back == [1]  # their clipboard always comes back


def test_click_menubar_uses_resolved_icon_coordinates(sent, monkeypatch):
    monkeypatch.setattr(sky, "menubar_points", lambda app: [(1357.0, 20.0, "Shale"), (1391.0, 20.0, "Shale")] if app == "Shale" else [])
    done, note = do(type="click_menubar", app="Shale")
    assert not done and "1357,20" in note and {e[1:3] for e in sent} == {(1357, 20)}
    sent.clear()
    done, note = do(type="click_menubar", app="Shale", index=1)
    assert not done and "1391,20" in note and {e[1:3] for e in sent} == {(1391, 20)}
    sent.clear()
    done, note = do(type="click_menubar", app="NoSuchApp")
    assert not done and note.startswith("error:") and not sent
