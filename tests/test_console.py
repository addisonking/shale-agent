"""What the corner console says, line by line."""
import json

import pytest

import console
import sky
from button import Button
from console import Console


@pytest.fixture
def con():
    out = []
    c = Console(out.append)
    c.on = True
    c.lines = lambda: [(m["kind"], m["text"]) for m in shown(out)]
    c.out = out
    return c


def shown(out):
    """As Shale shows them: `again` replaces the last."""
    rows = []
    for m in out:
        if m["again"]:
            rows.pop()
        rows.append(m)
    return rows


def test_what_it_hears_grows_in_place(con):
    con.pressed()
    for t in ("Tell it", "Tell it to make", "Tell it to make a PR", "Tell it to make a PR."):
        con.heard(t)
    con.final("Tell it to make a PR today.", "Tell it to make a PR today.")
    assert con.lines() == [("final", "Tell it to make a PR today.")]


def test_a_change_of_mind_gets_its_own_line(con):
    con.pressed()
    for t in ("Shale bottom", "Scroll to the bottom", "Scroll to the bottom of the page"):
        con.heard(t)
    con.final("Shane.", "Send it")
    assert con.lines() == [("heard", "Shale bottom"), ("heard", "Scroll to the bottom of the page"), ("final", "Shane."), ("means", "Send it")]


def test_what_it_started_on_stays_put(con):
    con.pressed()
    con.heard("Open Finder and")
    con.event({"event": "start", "goal": "Open Finder", "early": True})
    con.heard("Open Finder and go to")
    con.event({"event": "steer", "text": "Open Finder and go to", "final": False})
    con.heard("Open Finder and go to Downloads")
    con.final("Open Finder and go to Downloads.", "Open Finder and go to Downloads.")
    con.event({"event": "steer", "text": "Open Finder and go to Downloads.", "final": True})
    assert con.lines() == [("heard", "Open Finder and"), ("starts", "Open Finder"), ("starts", "Open Finder and go to"), ("final", "Open Finder and go to Downloads.")]


def test_actions_in_words():
    for act, note, want in (
        ({"type": "click", "x": 1, "y": 2, "on": "Send"}, "click(12,20)", ("did", "click “Send”")),
        ({"type": "click", "x": 402.4, "y": 542.5}, "click(724,634)", ("did", "click 402, 542")),
        ({"type": "click", "x": 1, "y": 2, "on": "Copy URL"}, 'click(1,2): copied "https://x.com"', ("did", 'click “Copy URL”, copied "https://x.com"')),
        ({"type": "press", "keys": ["cmd", "c"]}, "press(['cmd', 'c']): nothing was copied", ("missed", "press(['cmd', 'c']): nothing was copied")),
        ({"type": "press", "keys": ["cmd", "v"]}, 'press([\'cmd\', \'v\']): pasted "a (b): c"', ("did", 'press cmd+v, pasted "a (b): c"')),
        ({"type": "press", "keys": "cmd+w", "repeat": 3}, "press(cmd+w) x3/3", ("did", "press cmd+w x3")),
        ({"type": "type", "text": "on my way"}, "type('on my way')", ("did", "type “on my way”")),
        ({"type": "open_app", "name": "Yab"}, "opened Yab", ("did", "opened Yab")),
        ({"type": "scroll", "dy": -10}, "scroll(0,-800)", ("did", "scroll down")),
        ({"type": "click", "x": 1, "y": 1, "on": "Send"}, "BLOCKED click: that is 'Stop', not 'Send'. Look again", ("held", "that is 'Stop', not 'Send'. Look again")),
        ({"type": "press", "keys": ["cmd", "w"]}, "BLOCKED cmd+w: Yab has no open window", ("held", "Yab has no open window")),
        ({"type": "done", "message": "ok"}, "ok", None),
    ):
        assert console.did(act, note) == want, note


def test_thoughts():
    assert console.thought('{"thought": "Opening Finder", "actions": []}') == "Opening Finder"
    assert console.thought('Closing Finder, then checking T3.{"thought": "Closing Finder", "actions": []}') == "Closing Finder, then checking T3."
    assert console.thought("{broken") == "" and console.thought("") == ""


def test_off_says_nothing_and_the_clock_starts_with_the_press(con, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(console.time, "monotonic", lambda: now[0])
    con.on = False
    con.pressed()
    con.heard("open")
    con.event({"event": "held_back", "why": "no"})
    assert con.out == []
    con.on = True
    con.pressed()
    now[0] += 1.25
    con.heard("open Finder")
    con.busy = True
    now[0] += 1
    con.pressed()  # said while it's still at it: the same story
    con.heard("and Safari")
    con.busy = False
    now[0] += 9
    con.pressed()
    con.heard("open Finder")
    assert [m["t"] for m in con.out] == [1.2, 2.2, 0.0]


def test_a_whole_command(con, monkeypatch, tmp_path):
    """The real loop, on the pretend Mac of evals/fuzz.py: every step it took is in there, in order."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
    import fuzz

    # in its own process: the pretend Mac takes over sky for good
    code = f"""
import sys, json
sys.path[:0] = [{str(Path(fuzz.__file__).parent)!r}, {str(Path(sky.__file__).parent)!r}]
import os; os.environ["SKY_DRY"] = "1"
import sky, console, fuzz, tempfile
out = []
con = console.Console(out.append); con.on = True
run = sky.run_task
sky.run_task = lambda *a, **k: run(*a, **k, on_log=con.event)
for seed in range(60):
    with tempfile.TemporaryDirectory() as d:
        r = fuzz.play(seed, "dev", .35, d)
    log = r["trace"][0].mac.log
    out.append({{"sent": sum(e[1] == "send" for e in log), "quit": sum(e[1] == "quit" for e in log)}})
print(json.dumps(out))
"""
    import subprocess
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    out = json.loads(r.stdout.splitlines()[-1])
    kinds = {m["kind"] for m in out if "kind" in m}
    assert {"thinks", "did", "held", "checks", "missed", "starts"} <= kinds, kinds
    assert all(m["text"] and "\n" not in m["text"] for m in out if "kind" in m)


def test_the_button_reports_what_it_was_told():
    b, got = Button(), []
    b.on_heard, b.on_final, b.on_verbose = lambda t: got.append(("heard", t)), lambda t, m: got.append(("final", t, m)), lambda on: got.append(on)
    for m in ({"verbose": True}, {"listen": True}, {"hear": "open"}, {"say": "Open Finder."}):
        b.feed(m)
    assert got == [True, ("heard", "open"), ("final", "Open Finder.", "Open Finder.")] and not any("verbose" in m for _, m in b.lines)
