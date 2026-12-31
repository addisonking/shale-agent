import os

import pytest

import sky


@pytest.fixture
def did(monkeypatch):
    out = []
    monkeypatch.setattr(sky, "open_app", lambda n: out.append(("app", n)))
    monkeypatch.setattr(sky, "_press_keys", lambda k: out.append(tuple(k)))
    monkeypatch.setattr(sky, "_type_text", lambda t: out.append(t))
    monkeypatch.setattr(sky, "_front_title", lambda: "x")
    monkeypatch.setattr(sky, "wait_title_settle", lambda *a, **k: None)
    monkeypatch.setattr(sky.time, "sleep", lambda s: None)
    monkeypatch.setattr(sky, "_finder_in_front", lambda: True)
    monkeypatch.setattr(sky.subprocess, "run", lambda *a, **k: pytest.fail("touched the path itself"))
    return out


def test_known_folders_use_the_go_menu(did):
    for p in ("~/Downloads", "~/Downloads/", os.path.expanduser("~/Downloads"), "file://" + os.path.expanduser("~/Downloads")):
        did.clear()
        assert sky.open_url(p).startswith("went to ~/Downloads")
        assert did == [("app", "Finder"), ("cmd", "option", "l")]


def test_other_paths_go_through_go_to_folder(did):
    sky.open_url("~/projects/notes.txt")
    assert did == [("app", "Finder"), ("cmd", "shift", "g"), ("cmd", "a"), "~/projects/notes.txt", ("return",)]


def test_presses_nothing_unless_finder_is_in_front(did, monkeypatch):
    monkeypatch.setattr(sky, "_finder_in_front", lambda: False)
    assert sky.open_url("~/Desktop").startswith("error") and did == [("app", "Finder")]
