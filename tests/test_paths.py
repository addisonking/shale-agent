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


PAGES = [("com.apple.BluetoothSettings", frozenset({"com.apple.bluetoothsettings", "com.apple.preferences.bluetooth"}), frozenset({"bluetooth"}), frozenset()),
         ("com.apple.Network-Settings.extension", frozenset({"com.apple.network-settings.extension", "com.apple.preference.network"}), frozenset({"network"}), frozenset({"network"})),
         ("com.apple.wifi-settings-extension", frozenset({"com.apple.wifi-settings-extension", "com.apple.preference.network"}), frozenset({"wifi"}), frozenset({"network"})),
         ("com.apple.settings.PrivacySecurity.extension", frozenset({"com.apple.settings.privacysecurity.extension"}), frozenset({"privacysecurity"}), frozenset())]


@pytest.mark.parametrize("url, opens", [
    ("x-apple.systempreferences:com.apple.preference.Bluetooth", "com.apple.BluetoothSettings"),  # what it said. macOS has never called it that
    ("https://x-apple.systempreferences:com.apple.preference.Bluetooth", "com.apple.BluetoothSettings"),  # after we had told it that's what it opened
    ("x-apple.systempreferences:Bluetooth", "com.apple.BluetoothSettings"), ("x-apple.systempreferences://Wi-Fi", "com.apple.wifi-settings-extension"),
    ("x-apple.systempreferences:com.apple.preference.network", "com.apple.Network-Settings.extension"),  # two had that once
    ("x-apple.systempreferences:Privacy%20%26%20Security?Privacy_Camera", "com.apple.settings.PrivacySecurity.extension?Privacy_Camera"),
    ("x-apple.systempreferences:AirPods", ""), ("x-apple.systempreferences:", ""),
])
def test_a_page_in_system_settings(monkeypatch, url, opens):
    ran = []
    monkeypatch.setattr(sky, "_settings_pages", lambda: PAGES)
    monkeypatch.setattr(sky.subprocess, "run", lambda argv, **k: ran.append(argv))
    monkeypatch.setattr(sky, "wait_title_settle", lambda prev: None)
    monkeypatch.setattr(sky, "_front_title", lambda: "Bluetooth")
    said = sky.open_url(url)
    assert ran == [["open", "x-apple.systempreferences:" + opens]] and ("no page" in said) == (not opens) and "browser" not in said


@pytest.mark.parametrize("url, opens", [("example.com", "https://example.com"), ("localhost:3000", "https://localhost:3000"), ("https://x.com/a", "https://x.com/a"), ("facetime:dana", "https://facetime:dana")])
def test_only_that_one_is_no_website(monkeypatch, url, opens):
    """A link can call someone or run something, past the guard."""
    ran = []
    monkeypatch.setattr(sky.subprocess, "run", lambda argv, **k: ran.append(argv))
    monkeypatch.setattr(sky, "wait_title_settle", lambda prev: None)
    monkeypatch.setattr(sky, "_front_title", lambda: "")
    sky.open_url(url)
    assert ran == [["open", opens]]


@pytest.mark.skipif(not sky.Path("/System/Library/ExtensionKit/Extensions/Bluetooth.appex").exists(), reason="another macOS")
def test_the_pages_this_macos_has():
    for name in ("Bluetooth", "Wi-Fi", "Displays", "Sound", "Keyboard", "Battery", "Notifications", "Network", "Spotlight", "com.apple.preference.sound"):
        assert sky.settings_page(name), name


@pytest.mark.parametrize("goal, page", [
    ("Open the bluetooth settings.", ("bluetooth", True)), ("open wi-fi settings", ("wi-fi", True)), ("Okay, take me to my bluetooth preferences", ("bluetooth", True)),
    ("open bluetooth settings and then click on my headphones", ("bluetooth", False)), ("open bluetooth settings and connect my headphones", None), ("open the system network settings", ("network", True)),
    ("open network settings", None), ("open the settings", None), ("open settings for this chat", None), ("open airpods settings", None), ("close the bluetooth settings", None),
    ("what are my bluetooth settings", None),
])
def test_opens_a_page_without_looking(monkeypatch, goal, page):
    monkeypatch.setattr(sky, "_settings_pages", lambda: PAGES)
    assert sky.settings_asked(goal) == page
