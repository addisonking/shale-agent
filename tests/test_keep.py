import json

import pytest

import keep
from button import Button


def run_of(tmp_path, *lines, name="20261226-205525-x"):
    d = tmp_path / "runs" / name
    d.mkdir(parents=True)
    (d / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    (d / "turn_01.jpg").write_bytes(b"x" * 1000)
    return d


turn = lambda note: {"event": "turn", "notes": [note]}


@pytest.mark.parametrize("said, wrong", [
    ("No, you didn't do it.", True), ("You're still having issues.", True), ("Can you open it back up?", False), ("Put it back.", True), ("Try again", True),
    ("Open the third thread", False), ("Now close it", False), ("Notes, please", False),
])
def test_corrections(said, wrong):
    assert keep.corrects(said) == wrong


def test_what_looks_wrong(tmp_path):
    # Dec 26 2026, the panel: the same button, a few pixels apart
    loop = run_of(tmp_path, *(turn(f"click({x},{y})") for x, y in ((1487, 64), (1485, 61), (1485, 65))))
    assert keep.reasons(loop) == ["clicked the same thing three times"]
    fine = run_of(tmp_path, turn("click(10,10)"), turn("click(900,10)"), {"event": "steer", "final": True, "text": "and open mail"}, name="b")
    assert keep.reasons(fine) == [] and keep.reasons(tmp_path / "gone") == []
    told = run_of(tmp_path, {"event": "steer", "final": True, "text": "No, the other one"}, {"event": "verify_failed"}, name="c")
    assert keep.reasons(told) == ["corrected: No, the other one", "verify failed"]


def test_kept_with_what_was_heard_and_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(keep, "KEPT", tmp_path / "kept")
    b = Button()
    b.feed({"listen": True}), b.feed({"say": "close it"}), b.feed({"use": {"model": "x"}})
    d = keep.keep(run_of(tmp_path, turn("x")), ["stopped"], list(b.lines))
    assert [json.loads(x) for x in (d / "heard.jsonl").read_text().splitlines()][1]["say"] == "close it" and len(b.lines) == 2
    assert (tmp_path / "kept").stat().st_mode & 0o77 == 0
    keep.keep(tmp_path / "runs" / d.name, ["corrected: no"])
    assert json.loads((d / "why.json").read_text()) == ["stopped", "corrected: no"]
    assert keep.keep(tmp_path / "runs" / d.name, []) is None
    monkeypatch.setattr(keep, "KEEP_BYTES", 2500)
    for n in "6789":
        keep.keep(run_of(tmp_path, turn("x"), name=f"20261226-20552{n}-y"), ["stopped"])
    assert [p.name[14] for p in sorted((tmp_path / "kept").iterdir())] == ["8", "9"]
