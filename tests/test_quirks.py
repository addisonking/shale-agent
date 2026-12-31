"""Menu shortcut extraction and safe local quirk memory."""
import quirks


def test_chord_decoding_and_normalization():
    assert quirks._chord("s", 0) == "cmd+s"
    assert quirks._chord("t", 1) == "cmd+shift+t"
    assert quirks._chord("i", 2) == "cmd+option+i"
    assert quirks._chord("s", 8) == ""  # no modifier
    assert quirks._chord("\x08", 0) == ""  # non-printable ignored
    assert quirks.normalize_keys(["Command", "Shift", "S"]) == "cmd+shift+s"
    assert quirks.normalize_keys("opt+cmd+i") == "cmd+option+i"
    assert quirks.normalize_keys(["return"]) == ""  # bare key ignored


def test_shortcuts_rank_goal_matches_first():
    items = [
        ("New Private Window", "cmd+shift+n"),
        ("Toggle DevTools", "cmd+option+i"),
        ("Hide Sidebar", "cmd+s"),
        ("Show All Tabs", "cmd+shift+\\"),
    ]
    picked = quirks.pick_shortcuts(items, "Can you minimize the sidebar?", limit=2)
    assert picked[0] == ("Hide Sidebar", "cmd+s")


def test_learning_persists_safe_shortcuts_and_rejects_risky_or_generic(tmp_path):
    store = tmp_path / "quirks.json"
    assert quirks.learn_shortcut("Yab", ["cmd", "s"], "Toggling sidebar", path=store)
    assert quirks.remember("system", "Use cmd+tab to switch apps cleanly", path=store)
    # generic and guarded shortcuts are never learned
    for app, keys, thought in [
        ("Yab", ["cmd", "c"], "Copying link"),
        ("Yab", ["cmd", "w"], "Closing tab"),
        ("Yab", ["cmd", "q"], "Quitting Yab"),
        ("Finder", ["cmd", "delete"], "Deleting file"),
        ("Mail", ["cmd", "shift", "d"], "Sending email"),
        ("Slack", ["cmd", "return"], "Submitting message"),
        ("Yab", ["cmd", "s"], "Deleting everything"),
    ]:
        assert not quirks.learn_shortcut(app, keys, thought, path=store), (app, keys, thought)
    # dedupes by keys when learned again
    assert quirks.learn_shortcut("Yab", ["cmd", "s"], "Hiding sidebar", path=store)
    data = quirks.load(store)
    assert len(data["apps"]["Yab"]) == 1 and "Hiding sidebar: press cmd+s" in data["apps"]["Yab"][0]["note"]
    lines = quirks.context_lines("Yab", 0, "hide the sidebar", path=store)
    assert "Remembered for Yab: Hiding sidebar: press cmd+s" in lines and "Remembered for macOS:" in lines
