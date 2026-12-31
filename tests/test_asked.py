"""What was asked for, when it takes no model to know."""
import pytest
import sky


@pytest.mark.parametrize("said, dy", [
    ("Scroll down.", -10), ("Okay, scroll up", 10), ("Can you scroll down a bit?", -4), ("scroll to the bottom", -400), ("Scroll all the way up.", 400), ("scroll back to the top", 400),
    # Dec 26 2026, how "scroll to the bottom" was heard
    ("Shale bottom.", -400), ("shell down", -10),
    ("scroll down in the sidebar", 0), ("scroll down and open the first one", 0), ("scroll down to the comments", 0), ("Shale settings", 0), ("open Shale", 0), ("page 3", 0), ("go to the bottom one", 0),
])
def test_scrolling(said, dy):
    assert sky.scroll_asked(said) == dy


@pytest.mark.parametrize("said, answer", [
    ("Can you close that settings notification?", False), ("Could you please open the panel?", False), ("Would you send it?", False),
    ("Can you find the cheapest flight?", True), ("Can you tell me what it says?", True), ("Is the build green?", True), ("What does it say", True), ("Can you open the thread and tell me who wrote last?", True),
    ("Tell Dana it reopens when I close it", False), ("Switch to the window where I was typing", False), ("Tell me when it closes", True), ("Which file is biggest?", True), ("Close the panel", False),
])
def test_a_polite_request_is_not_a_question(said, answer):
    assert sky.wants_answer(said) == answer


@pytest.mark.parametrize("said, which", [
    ("Can you close that settings notification?", ("settings", False)), ("Dismiss that notification.", ("", False)), ("clear all my notifications", ("", True)), ("get that notification out of the way", ("", False)),
    ("close the alert in the top right", ("", False)), ("close the notification settings", None), ("open the notification", None), ("close the panel", None), ("close the notification and open mail", None),
])
def test_closing_notifications(said, which):
    assert sky.notification_asked(said) == which


@pytest.mark.parametrize("said, keys", [
    ("Up.", [["up"]]), ("Down.", [["down"]]), ("Left.", [["left"]]), ("Right.", [["right"]]),
    ("Left, please.", [["left"]]), ("now left", [["left"]]),
    ("Go left", [["left"]]), ("Okay, go left.", [["left"]]), ("Move right", [["right"]]),
    ("Press the right arrow key.", [["right"]]), ("hit left arrow", [["left"]]), ("tap up arrow", [["up"]]),
    ("Go left, then left, then right, then left.", [["left"], ["left"], ["right"], ["left"]]),
    ("Up, down, left, right.", [["up"], ["down"], ["left"], ["right"]]),
    ("Up down left right", [["up"], ["down"], ["left"], ["right"]]),
    ("Left. Right. Up.", [["left"], ["right"], ["up"]]),
    ("Left twice, then down 3 times.", [["left"], ["left"], ["down"], ["down"], ["down"]]),
    # conversational filler, corrections, questions, and non-arrow commands stay with the model
    ("All right.", []), ("Alright.", []), ("Okay, right.", []), ("Yeah, right.", []), ("So, right.", []), ("Right?", []),
    ("Actually, right.", []), ("Actually, go left.", []), ("No, left.", []), ("Go left, no wait, right.", []),
    ("Scroll down", []), ("Page up", []), ("Go back", []), ("Go forward", []),
    ("The right", []), ("Go the left", []), ("Tap left", []), ("Click right", []), ("Left click", []),
    ("Press the right arrow button", []), ("Go up to the top", []), ("Go left and open Mail", []),
    ("Right now", []), ("Up 20 times", []), ("", []),
])
def test_arrow_keys_asked(said, keys):
    assert sky.keys_asked(said) == keys


@pytest.mark.parametrize("said, asked", [
    ("Undo", True), ("Undo.", True), ("Undo that.", True), ("undo it", True), ("Scratch that.", True), ("Okay, scratch that.", True),
    ("Undo that, please.", True), ("No, scratch that.", True), ("Actually, scratch that.", True), ("Oops. Undo.", True),
    ("Undo?", False), ("Undo the archive", False), ("Undo that and send it", False), ("Scratch that, open Safari", False),
    ("Don't undo that", False), ("Delete that", False), ("How do I undo that", False), ("Redo", False), ("", False),
])
def test_undo_asked(monkeypatch, said, asked):
    monkeypatch.setattr(sky, "front_app", lambda: "Notes")
    monkeypatch.setattr(sky, "in_text", lambda: True)
    assert sky.undo_asked(said) == ([["cmd", "z"]] if asked else [])


def test_undo_goes_where_the_cursor_is(monkeypatch):
    monkeypatch.setattr(sky, "in_text", lambda: False)
    monkeypatch.setattr(sky, "front_app", lambda: "Finder")
    assert sky.undo_asked("Undo") == []  # it would move a file back
    monkeypatch.setattr(sky, "front_app", lambda: "Ghostty")
    assert sky.undo_asked("Undo") == [["ctrl", "shift", "-"]]
    assert all(k in sky.KEYCODES or k in sky.MODIFIERS for k in ("ctrl", "shift", "-", "cmd", "z"))
