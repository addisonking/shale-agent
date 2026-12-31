"""Runs that went wrong, kept for working out why. `python keep.py` lists them.

The last 15 runs get replaced within an hour of use, so the ones that look like a mistake are copied to kept/, with
their screenshots and what the button sent when. They stay on this Mac, in a folder only this user can read, up to
KEEP_BYTES: the oldest go first. Nothing here uploads anything. evals/README.md says how one becomes a test.
"""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEPT = ROOT / "kept"
KEEP_BYTES = 200_000_000
SOON = 30.0  # seconds: "no, ..." this soon after is about the run before

_WRONG = re.compile(
    r"^\W*(?:no|nope|wrong|undo|not (?:that|this|what)|(?:you|it|that) (?:didn'?t|did not|wasn'?t|isn'?t)|that'?s (?:not|wrong)|"
    r"why (?:did|are|would) you|try (?:it |that )?again|you'?re (?:still|not)|still (?:not|open|there)|put (?:it|that) back|open it back)\b", re.I)


def corrects(said: str) -> bool:
    """Does this sound like the last thing went wrong?"""
    return bool(_WRONG.search(said.replace("’", "'")))


def reasons(run: Path) -> list[str]:
    """What looks like a mistake in a run's own log."""
    out: list[str] = []
    clicks: list[str] = []
    turns = 0
    try:
        lines = [json.loads(line) for line in (run / "log.jsonl").read_text().splitlines()]
    except (OSError, ValueError):
        return []
    for o in lines:
        e = o.get("event")
        if e == "turn":
            turns += 1
            # the control it hit, however it was worded
            clicks += [c for n in o.get("notes") or [] for c in re.findall(r"^click\((\d+,\d+)\)", str(n))]
        elif e == "steer" and o.get("final") and corrects(str(o.get("text", ""))):
            out.append(f"corrected: {o['text'][:80]}")
        elif e in ("verify_failed", "stray_quit", "wrong_app", "wrong_window", "parse_error"):
            out.append(e.replace("_", " "))
    near = lambda a, b: all(abs(int(p) - int(q)) <= 8 for p, q in zip(a.split(","), b.split(",")))
    if any(sum(near(a, b) for b in clicks) >= 3 for a in clicks):
        out.append("clicked the same thing three times")
    if turns >= 10:
        out.append(f"{turns} steps")
    return list(dict.fromkeys(out))


def keep(run: Path, why: list[str], heard: list[tuple[float, dict]] = ()) -> Path | None:
    """Copy a run to kept/, or add to why it's there."""
    if not why or not run.is_dir():
        return None
    KEPT.mkdir(mode=0o700, exist_ok=True)
    to = KEPT / run.name
    old = json.loads((to / "why.json").read_text()) if (to / "why.json").exists() else []
    if not to.exists():
        shutil.copytree(run, to)
    (to / "why.json").write_text(json.dumps(list(dict.fromkeys(old + why))))
    if heard:
        (to / "heard.jsonl").write_text("".join(json.dumps({"t": round(t, 3), **m}) + "\n" for t, m in heard))
    prune()
    return to


def prune() -> None:
    size = lambda d: sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    runs = sorted((d for d in KEPT.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
    total = 0
    for d in runs:
        total += size(d)
        if total > KEEP_BYTES and d != runs[0]:
            shutil.rmtree(d, ignore_errors=True)


def main() -> None:
    for d in sorted(KEPT.glob("2*")) if KEPT.exists() else []:
        said = [o.get("goal") or o.get("text") for o in map(json.loads, (d / "log.jsonl").read_text().splitlines()) if o["event"] == "start" or o["event"] == "steer" and o.get("final")]
        print(f"{d.name}\n  said: {' | '.join(said)[:200]}\n  why:  {', '.join(json.loads((d / 'why.json').read_text()))}")


if __name__ == "__main__":
    sys.exit(main())
