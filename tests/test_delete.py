"""The whole loop with a scripted model and a pretend Finder: what it presses in a run must not decide what gets deleted."""
import json

import pytest
import sky

WHOLE = "Actually, can you just close that preview window and delete the file?"
press = lambda *keys: {"type": "press", "keys": list(keys)}
click = lambda name: {"type": "click", "x": 385, "y": 264, "on": name}


@pytest.fixture
def mac(monkeypatch, tmp_path):
    class Mac:
        app, files, on, trash, stuck = "Finder", ["IMG_2863.JPG", "IMG_2857.JPG", "IMG_2856.JPG", "notes.pdf"], "", [], False
        windows, shots = [], 0

        def do(self, act, *a, **k):
            t, keys = act["type"], [k.lower() for k in act.get("keys", [])]
            if t == "done":
                return True, act.get("message", "Done.")
            if t == "open_app":
                self.app = act["name"]
            elif t == "click" and act["on"] in self.files:
                self.on = act["on"]
            elif keys == ["cmd", "w"]:
                self.windows = self.windows[1:]
            elif "cmd" in keys and keys[-1] in ("delete", "backspace") and self.on and not self.stuck:
                i = self.files.index(self.on)
                self.trash = self.trash + [self.files.pop(i)]
                self.on = self.files[i] if i < len(self.files) else ""  # Finder moves on to the next file
            return False, f"{t}({keys})"

        def capture(self):
            self.shots += 1
            return b"%d" % self.shots, 1440, 900, 1440.0, 900.0, 0.0, 0.0

        def run(self, goal, *turns):
            left = [json.dumps({"thought": "x", "actions": list(t)}) for t in turns]
            done = json.dumps({"thought": "x", "actions": [{"type": "done", "message": "Finished"}]})
            for name in ("call_vlm_stream", "ground_plan"):
                monkeypatch.setattr(sky, name, lambda *a, **k: (left.pop(0) if left else done, 0.0, 0.0, {}, False))
            monkeypatch.setattr(sky, "think_plan", lambda *a: "go on")
            return sky.run_task(goal, self, None, "muse-ember-1.1", max_turns=12, save_frames=str(tmp_path))

    m = Mac()
    for name, fake in {
        "exec_action": m.do, "front_app": lambda: m.app, "_front_title": lambda: (m.windows or [""])[0] if m.app == "Preview" else "Downloads",
        "selected_files": lambda: [m.on] if m.on and m.app == "Finder" else [], "in_text": lambda: False, "enter_sends": lambda: False, "focused": lambda: ("", ""),
        "label_at": lambda x, y: "", "menu_point": lambda n: None, "get_os_context": lambda *a: f"App: {m.app}", "_host_pids": lambda: set(),
        "open_windows": lambda: "; ".join(f'Preview "{w}"' for w in m.windows), "default_browser": lambda: "Safari", "closes_window_at": lambda x, y: "",
        "is_running": lambda a: True, "open_app": lambda n: "", "_scan_apps": lambda: [], "system_prompt": lambda: False, "windowless_front": lambda: "", "wait_title_settle": lambda *a, **k: None,
        "same_screen": lambda a, b: False, "changed_share": lambda a, b: 1.0, "click_changed": lambda *a, **k: True, "verify_done": lambda *a: (True, ""), "check_answer": lambda *a: ("ok", ""),
        "_asked": ([], 0.0), "_open_doc": ("", 0.0),
    }.items():
        monkeypatch.setattr(sky, name, fake)
    return m


def test_the_run_that_deleted_the_next_file_too(mac):
    """Dec 26 2026, press for press."""
    mac.app, mac.windows, mac.on = "Preview", ["IMG_2863.JPG"], "IMG_2863.JPG"
    said = mac.run(WHOLE, [press("cmd", "w")], [{"type": "open_app", "name": "Finder"}], [press("cmd", "Backspace")],
                   [press("cmd", "Backspace")], [click("IMG_2857.JPG"), press("cmd", "Backspace")], [click("IMG_2856.JPG"), press("cmd", "Backspace")])
    assert mac.trash == ["IMG_2863.JPG"] and said == "Moved IMG_2863.JPG to the Trash and stopped there"


def test_the_wrong_file_first_is_a_question(mac):
    mac.app, mac.windows = "Preview", ["IMG_2863.JPG"]
    go = [{"type": "open_app", "name": "Finder"}], [click("IMG_2857.JPG"), press("cmd", "delete")]
    assert mac.run(WHOLE, *go) == "Delete IMG_2857.JPG? Say “delete it”" and mac.trash == []
    assert mac.run("Yes.", [press("cmd", "delete")]) == "Moved IMG_2857.JPG to the Trash" and mac.trash == ["IMG_2857.JPG"]
    # and that yes is used up
    mac.run("Yes.", [press("cmd", "delete")])
    assert mac.trash == ["IMG_2857.JPG"]


def test_no_means_no(mac):
    mac.run("delete the first picture", [click("IMG_2857.JPG"), press("cmd", "delete")])
    mac.run("No, delete the PDF.", [press("cmd", "delete")])
    assert mac.trash == []


def test_repeat_and_menus_and_the_trash_itself(mac):
    mac.run("delete notes.pdf", [click("notes.pdf"), {**press("cmd", "delete"), "repeat": 5}])
    assert mac.trash == ["notes.pdf"]
    mac.run("delete the file", [click("IMG_2856.JPG"), {"type": "click", "x": 500, "y": 500, "on": "Move to Trash"}])
    assert "undone" in mac.run("delete IMG_2856", [press("cmd", "shift", "delete")]) and mac.trash == ["notes.pdf"]


def test_a_press_that_did_nothing_may_be_tried_again(mac):
    mac.stuck = True
    done = mac.do
    tries = []

    def second_time(act, *a, **k):
        tries.append(act)
        mac.stuck = sum(x["type"] == "press" for x in tries) < 2
        return done(act, *a, **k)
    sky.exec_action = second_time
    mac.run("delete notes.pdf", [click("notes.pdf"), press("cmd", "delete")], [press("cmd", "delete")])
    assert mac.trash == ["notes.pdf"] and len(tries) >= 3


def test_getting_rid_of_an_app_leaves_the_app_itself(mac, monkeypatch):
    """It was closed, and then its file in Applications went to the Trash (test Mac, Dec 31 2026)."""
    monkeypatch.setattr(sky, "_scan_apps", lambda: [("Ledger", "/Applications/Ledger.app")])
    monkeypatch.setattr(sky, "is_running", lambda a: False)
    for name in ("Ledger", "Ledger.app"):
        mac.files, mac.on = [name, "notes.pdf"], ""
        go = [click(name), press("cmd", "delete")]
        assert mac.run("I'm done with Ledger, get rid of it.", go, go) == f"Closed {name}" and mac.trash == []
    # unless that is what they say
    mac.files = ["Ledger", "notes.pdf"]
    mac.run("Get rid of Ledger, delete the app.", [click("Ledger"), press("cmd", "delete")])
    assert mac.trash == ["Ledger"]
    mac.run("Get rid of notes.", [click("notes.pdf"), press("cmd", "delete")])
    assert mac.trash == ["Ledger", "notes.pdf"]
