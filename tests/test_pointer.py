"""The agent's own pointer, and giving the mouse back. Nothing is drawn or moved here: a pretend mouse, and the lines for the drawing process."""
import subprocess
import sys
from types import SimpleNamespace as N

import pytest

import mcp_server as m
import pointer
import sky


@pytest.fixture
def mac(monkeypatch):
    mac = N(mouse=(900.0, 60.0), clock=100.0, told=[], timers=[], hidden=False)

    class Timer:
        def __init__(self, secs, do):
            self.secs, self.do, self.off = secs, do, False
            mac.timers.append(self)

        def start(self): pass
        def cancel(self): self.off = True

        def ring(self):
            monkeypatch.setattr(pointer.threading, "current_thread", lambda: self)
            self.do()
    monkeypatch.setattr(pointer, "threading", N(Timer=Timer, current_thread=lambda: None))
    monkeypatch.setattr(pointer, "_drawing", None)
    monkeypatch.setattr(pointer, "time", N(monotonic=lambda: mac.clock))
    monkeypatch.setattr(pointer, "_mouse", lambda: mac.mouse)
    monkeypatch.setattr(pointer, "_tell", lambda line, start=False: mac.told.append(line))
    monkeypatch.setattr(pointer.Quartz, "CGWarpMouseCursorPosition", lambda at: setattr(mac, "mouse", at))
    monkeypatch.setattr(pointer.Quartz, "CGAssociateMouseAndMouseCursorPosition", lambda on: None)
    monkeypatch.setattr(pointer.Quartz, "CGGetDisplaysWithPoint", lambda at, *a: (0, (1,), int(0 <= at[0] < 1000 and 0 <= at[1] < 1000)))
    monkeypatch.setattr(pointer, "_hide", lambda on: setattr(mac, "hidden", on))
    monkeypatch.setattr(sky, "_post", lambda ev, flags=0: setattr(mac, "mouse", tuple(sky.Quartz.CGEventGetLocation(ev))) if ev else None)
    monkeypatch.setattr(sky.time, "sleep", lambda s: None)
    monkeypatch.setattr(sky, "LIVE", True)
    for name in ("_home", "_back"):
        monkeypatch.setattr(pointer, name, None)

    def later(secs=1.0):
        mac.clock += secs
        for t in [t for t in mac.timers if not t.off]:
            t.off = True
            t.ring()
    mac.later = later
    return mac


def test_the_mouse_goes_back_after_a_click(mac):
    sky._mouse_click(300, 200)
    assert mac.mouse == (300, 200) and [line.split()[:4] for line in mac.told] == [["to", "300.0", "200.0", "0"], ["to", "300.0", "200.0", "1"]]
    assert mac.told[0].split()[5:7] == ["900.0", "60.0"], "it comes from where theirs is"
    mac.later()
    assert mac.mouse == (900, 60) and [t.secs for t in mac.timers] == [pointer.BACK]
    sky._mouse_click(300, 200, "right")  # where the mouse is, is where some apps open the menu
    assert mac.timers[-1].secs == pointer.BACK_RIGHT


def test_several_in_a_row_go_back_to_the_start(mac):
    sky._mouse_click(300, 200)
    mac.clock += 0.01  # macOS still says it's where it was
    mac.mouse = (900.0, 60.0)
    sky._mouse_click(400, 200)
    mac.clock += 0.1
    sky._mouse_drag(100, 100, 500, 500)
    assert mac.mouse == (500, 500) and [t.off for t in mac.timers] == [True, True, False]
    assert [line.split()[1:4] for line in mac.told[-2:]] == [["100.0", "100.0", "1"], ["500.0", "500.0", "0"]]
    mac.later()
    assert mac.mouse == (900, 60)


@pytest.mark.parametrize("moved, ends", [((330, 220), (930, 80)), ((301, 199), (900, 60)), ((700, 200), (900, 60))])
def test_the_user_moves_it_meanwhile(mac, moved, ends):
    """By as much as they moved it. Not off the screen."""
    sky._mouse_click(300, 200)
    mac.mouse = moved
    mac.later()
    assert mac.mouse == ends


def test_a_hover_stays_until_the_next_move(mac):
    sky.exec_action({"type": "move", "x": 300, "y": 200}, 1000, 1000, 0, 0)
    mac.later()
    assert mac.mouse == (300, 200) and not mac.timers
    sky._mouse_click(300, 210)
    mac.later()
    assert mac.mouse == (900, 60)
    sky._hover(300, 200)
    pointer.over()  # "move the mouse there" was all they asked
    sky._mouse_click(500, 500)
    mac.later()
    assert mac.mouse == (300, 200)


def test_a_hover_they_took_the_mouse_from(mac):
    """An agent on MCP never says it's done: minutes later the mouse is somewhere else, and that's where it goes back to."""
    sky._hover(300, 200)
    mac.clock, mac.mouse = 400.0, (700.0, 650.0)
    sky._mouse_click(100, 100)
    mac.later()
    assert mac.mouse == (700, 650)


def test_the_users_arrow_is_never_left_hidden(mac, monkeypatch):
    """Only while there is a timer to show it again."""
    sky._mouse_click(300, 200)
    assert mac.hidden and [t.off for t in mac.timers] == [False]
    sky._hover(400, 200)
    assert not mac.hidden and mac.timers[0].off
    sky._mouse_click(300, 200)
    mac.later()
    assert not mac.hidden
    monkeypatch.setattr(sky, "_post", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        sky._mouse_click(300, 200)
    assert mac.hidden and not mac.timers[-1].off
    mac.later()
    assert not mac.hidden


def test_a_mac_that_wont_hide_it(monkeypatch):
    """Other macOS, other private functions. The click goes on."""
    monkeypatch.setattr(pointer, "_hidden", False)
    monkeypatch.setattr(pointer, "_may_hide", lambda: 1 / 0)
    monkeypatch.setattr(pointer.Quartz, "CGDisplayHideCursor", lambda d: pytest.fail("not without the switch"))
    pointer._hide(True)
    assert not pointer._hidden


def test_over_doesnt_keep_the_mouse(mac):
    sky._mouse_click(300, 200)
    pointer.over()
    mac.later()
    assert mac.mouse == (900, 60) and mac.told[-1] == "over"


def test_evals_and_tests_have_no_pointer(mac, monkeypatch):
    monkeypatch.setattr(sky, "LIVE", False)
    sky._mouse_click(300, 200)
    assert mac.mouse == (300, 200)
    sky._wheel(300, 200, 80, 0)
    assert mac.told == mac.timers == []


def test_it_is_not_what_is_on_top(monkeypatch):
    """It sits on every spot that gets clicked: "something is on top of that", and `behind` would never see the window behind."""
    box = {"X": 0, "Y": 0, "Width": 72, "Height": 72}
    mine, theirs = {"kCGWindowLayer": pointer.LAYER, "kCGWindowOwnerName": "python", "kCGWindowBounds": box}, {"kCGWindowLayer": 0, "kCGWindowOwnerName": "Chat", "kCGWindowBounds": box}
    monkeypatch.setattr(sky.Quartz, "CGWindowListCopyWindowInfo", lambda *a: [mine, theirs])
    assert sky.top_window(30, 30) is theirs


@pytest.mark.parametrize("on_top, shown", [(7, True), (8, False)])
def test_other_agents_moves_show_too(monkeypatch, on_top, shown):
    """Pressed through accessibility: no mouse, but there is something to see. Unless the window is behind another."""
    told = []
    monkeypatch.setattr(sky, "LIVE", True)
    monkeypatch.setattr(sky, "top_window", lambda x, y: {"kCGWindowOwnerPID": on_top})
    monkeypatch.setattr(m, "_box", lambda node: (100, 100, 40, 20))
    monkeypatch.setattr(m, "AXUIElementPerformAction", lambda node, raw: 0)
    monkeypatch.setattr(pointer, "show", lambda *a: told.append(a) or 0)
    assert m._perform(m.State(7, "Chat", None), m.Element(None, "AXButton", "Send"), "AXPress")
    assert told == ([(120, 110), (120, 110, True)] if shown else [])


def test_without_a_drawing_process_it_only_isnt_seen(monkeypatch):
    dead = subprocess.Popen([sys.executable, "-c", ""], stdin=subprocess.PIPE)
    dead.wait()

    def no_more(*a, **k):
        raise OSError("no more processes")
    monkeypatch.setattr(pointer, "_drawing", dead)
    pointer.stay(), pointer.over()
    monkeypatch.setattr(pointer.subprocess, "Popen", no_more)
    monkeypatch.setattr(pointer, "_mouse", lambda: (0.0, 0.0))
    pointer.show(1, 1)


def test_the_mouse_is_back_before_the_agent_quits(monkeypatch):
    """With the real timer: `shale "do this"` closes the pipe right after the last click."""
    warped = []
    monkeypatch.setattr(pointer, "_mouse", lambda: (900.0, 60.0))
    monkeypatch.setattr(pointer, "_hide", lambda on: None)
    monkeypatch.setattr(pointer.Quartz, "CGWarpMouseCursorPosition", warped.append)
    monkeypatch.setattr(pointer.Quartz, "CGAssociateMouseAndMouseCursorPosition", lambda on: None)
    pointer.settle()  # nothing to wait for
    pointer.borrow()
    pointer.give_back(900.0, 60.0, pointer.BACK)
    pointer.settle()
    assert warped == [(900, 60)] and pointer._home is pointer._back is None


def test_it_ends_with_the_agent():
    """Whatever ended it: the pipe closes."""
    it = subprocess.Popen([sys.executable, pointer.__file__], stdin=subprocess.PIPE)
    it.stdin.close()
    assert it.wait(20) == 0


class Drawn:
    """A drawing process that says it's there after so many looks."""

    def __init__(self, monkeypatch, looks=3, dead=False):
        self.looks, self.dead, self.waited = looks, dead, 0
        for name, value in dict(_drawing=self, _shown=0, _landed=0, _mute=False, _tell=lambda *a, **k: None, _mouse=lambda: (0.0, 0.0), _news=self).items():
            monkeypatch.setattr(pointer, name, value)
        monkeypatch.setattr(pointer, "time", N(monotonic=lambda: self.waited * 0.02))

    def poll(self): return 1 if self.dead else None
    def __enter__(self): return self
    def __exit__(self, *a): pass

    def wait(self, secs):
        self.waited += 1
        if self.waited == self.looks:
            pointer._landed = pointer._shown


def test_nothing_is_clicked_before_the_pointer_is_there(monkeypatch):
    """The click went out as it left: it was still flying when the page opened (Dec 31 2026)."""
    it, clicked = Drawn(monkeypatch), []
    monkeypatch.setattr(sky, "LIVE", True)
    monkeypatch.setattr(sky.time, "sleep", lambda s: None)
    monkeypatch.setattr(pointer, "borrow", lambda hide: None)
    monkeypatch.setattr(pointer, "give_back", lambda *a: None)
    monkeypatch.setattr(sky, "_post", lambda ev, flags=0: clicked.append(it.waited))
    sky._mouse_click(300, 200)
    assert clicked == [3, 3, 3]
    # they said stop while it was on its way
    clicked.clear()
    it.waited, it.looks = 0, 9
    monkeypatch.setattr(sky, "STOP_EVENT", N(is_set=lambda: it.waited >= 2))
    sky._mouse_click(500, 200)
    assert not clicked and it.waited == 2


def test_it_never_waits_for_long(monkeypatch):
    it = Drawn(monkeypatch, looks=10**6)
    pointer.reach(1, 1)
    assert it.waited == pytest.approx(pointer.LANDS / 0.02, abs=1)
    pointer.reach(2, 2)  # it doesn't answer: once is enough
    assert it.waited == pytest.approx(pointer.LANDS / 0.02, abs=1)
    gone = Drawn(monkeypatch, dead=True)
    pointer.reach(1, 1)
    assert not gone.waited
