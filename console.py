"""What the console in the corner says while a command runs: a short line for everything it heard, thought, did and held back.
For whoever is working on Shale, and off unless Shale asks for it ({"verbose": true}). Shale's src/ui/console.rs draws it, in a window
that no screenshot has in it."""
import json
import re
import threading
import time
from typing import Any, Callable

import speech

_VERBS = {"click": "click", "double_click": "double-click", "right_click": "right-click", "triple_click": "triple-click", "move": "point at", "drag": "drag"}


def _short(text: str, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def did(act: dict[str, Any], note: str) -> tuple[str, str] | None:
    """An action and what came of it, in words. None for "done": how it ended gets a line of its own."""
    t = str(act.get("type", "")).lower()
    if t in ("done", "answer", "think"):
        return None
    if note.startswith("BLOCKED"):
        return "held", re.sub(r"^BLOCKED[^:]{0,24}:\s*", "", note)
    if note.startswith(("INVALID", "skipped", "error")) or "nothing was copied" in note:
        return "missed", note
    after = m[1] if (m := re.search(r"\)(?:\.|:)\s*(.+)$", note)) else ""
    if t in _VERBS:
        at = f"“{act['on']}”" if act.get("on") else f"{float(act.get('x') or 0):.0f}, {float(act.get('y') or 0):.0f}"
        return "did", f"{_VERBS[t]} {at}" + (f", {after}" if after else "")
    if t == "type":
        return "did", f"type “{_short(act.get('text', ''))}”"
    if t == "press":
        keys = act.get("keys") or act.get("key") or []
        times = f" x{act['repeat']}" if str(act.get("repeat") or 1) != "1" else ""
        return "did", f"press {keys if isinstance(keys, str) else '+'.join(map(str, keys))}{times}" + (f", {after}" if after else "")
    if t == "scroll":
        return "did", "scroll " + ("down" if float(act.get("dy") or -1) < 0 else "up")
    if t == "wait":
        return "did", f"wait {act.get('seconds', 0.5)}s"
    return "did", note


def thought(raw: str) -> str:
    """What the model said it's up to: the sentence in front of its answer if there is one, else its few words."""
    before, brace, rest = raw.partition("{")
    if len(before.split()) > 2:
        return _short(before)
    try:
        return _short(json.loads(re.search(r"\{.*\}", brace + rest, re.S).group(0)).get("thought", ""))
    except Exception:
        return ""


def line(e: dict[str, Any]) -> tuple[str, str, str] | None:
    """(kind, words, small print) for what the loop logs. None: nothing to say, or another line says it."""
    k = e.get("event")
    if k == "thought":
        words, secs = thought(str(e.get("raw", ""))), float(e.get("ms") or 0) / 1000
        return ("thinks", words, f"{secs:.1f}s" if secs else "") if words else None
    if k == "reasoning":
        return "thinks", _short(e.get("text", ""), 400), ""
    if k == "plan":
        return "thinks", f"plan: {_short(e.get('plan', ''))}", f"{float(e.get('ms') or 0) / 1000:.1f}s"
    if k == "did":
        got = did(e["action"], str(e["note"]))
        return got and (*got, "")
    if k == "opened":
        return "missed" if str(e.get("note", "")).startswith("error") else "did", str(e.get("note", "")), "no model"
    if k == "no_model":
        return ("did", str(e.get("note") or _short(e.get("did", "")).rstrip(".").lower()), "no model") if e.get("worked") else None
    if k == "click_missed":
        return "missed", "that click changed nothing", ""
    if k == "refine":
        return "did", "aims again, closer up", ""
    if k == "panel_check":
        return "checks", f"the panel is {str(e.get('state', '')).lower()}", ""
    if k == "verify":
        return ("checks", "it worked", f"{float(e.get('ms') or 0) / 1000:.1f}s") if e.get("ok") else ("missed", f"not done yet: {_short(e.get('missing', ''))}", "")
    if k == "answer_check" and e.get("verdict") != "ok":
        return "checks", _short(f"{'better answer' if e.get('verdict') == 'fix' else 'not sure'}: {e.get('text', '')}"), ""
    if k == "held_back":
        return "held", str(e.get("why", "")), ""
    if k == "rejected":
        return "held", str(e.get("why", "")), ""
    if k == "rejected_turn1":
        return "held", "it said done without doing anything", ""
    if k == "parse_error":
        return "missed", "couldn't read the model's reply", ""
    if k == "waits":
        return "held", "waits until you stop talking", ""
    if k == "interrupted":
        return "held", "stopped there, you went on talking", ""
    return None


class Console:
    """Turns all that into {"state": "log"} lines, with the seconds since you pressed the button."""

    def __init__(self, write: Callable[[dict], None]):
        self.write, self.on, self.busy = write, False, False
        self.lock = threading.Lock()
        self.began = time.monotonic()
        self.last = ("", "")
        self.used = True  # the last thing heard has been acted on, so the next one gets its own line
        self.said = ""

    def say(self, kind: str, text: str, dim: str = "", again: bool = False) -> None:
        """`again`: more of the last line, in its place."""
        text = " ".join(text.split())
        if not self.on or not text:
            return
        with self.lock:
            if text == self.last[1] and not again:
                return
            self.last = (kind, text)
            self.write({"state": "log", "kind": kind, "text": text, "dim": dim, "t": round(time.monotonic() - self.began, 1), "again": again})

    def pressed(self) -> None:
        if not self.busy:
            self.began, self.last = time.monotonic(), ("", "")
        self.used = True

    def heard(self, text: str) -> None:
        kind, before = self.last
        if kind == "heard" and speech.same(text, before):
            return
        grows = kind == "heard" and not self.used and speech.shorter(before, text)
        self.used = False
        self.say("heard", text, again=grows)

    def final(self, text: str, meant: str) -> None:
        kind, before = self.last
        grown = kind == "heard" and not self.used and (speech.same(before, text) or speech.shorter(before, text))
        self.said, self.used = meant, True
        self.say("final", text, again=grown)
        if not speech.same(text, meant):
            self.say("means", meant)

    def event(self, e: dict[str, Any]) -> None:
        if not self.on:
            return
        k = e.get("event")
        if k == "start" and e.get("early") or k == "steer" and not e.get("final"):
            # what it takes from a sentence that is still going
            goal = str(e.get("goal") or e.get("text") or "")
            here = self.last[0] == "heard" and speech.same(self.last[1], goal)
            self.used = True
            self.last = ("", "") if here else self.last
            self.say("starts", goal, again=here)
        elif k in ("start", "steer"):
            goal = str(e.get("goal") or e.get("text") or "")
            if not speech.same(goal, self.said):  # two halves of a sentence, put together
                self.say("means", goal)
        elif got := line(e):
            self.say(*got)

    def ended(self, state: str, text: str) -> None:
        kind = {"done": "done", "waiting": "asks", "error": "failed", "stopped": "stopped"}.get(state)
        if kind:
            self.say(kind, text or {"done": "done", "stopped": "stopped"}.get(state, ""))
