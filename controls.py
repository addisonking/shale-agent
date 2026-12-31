"""Pressing a button they named without asking the model where it is. "Click the zoom in button" needs no picture: accessibility has the
name and the place. The model aimed at the one beside it, or pressed it again until it ran out of turns (Dec 27 2026).

This only says where. sky.py clicks it like anything the model picks, past the same guard. Any doubt means none, and the model looks."""
import re
import time
from collections import deque
from typing import NamedTuple

from ApplicationServices import (
    AXUIElementCopyMultipleAttributeValues,
    AXUIElementCreateApplication,
    AXUIElementSetMessagingTimeout,
    AXValueGetValue,
    kAXValueCGPointType,
    kAXValueCGSizeType,
)

LIVE = False  # agent.py turns this on, like player.LIVE: an eval must not read the window that happens to be in front
PATIENCE = 0.3  # a long web page takes longer than that to go through, and by then the model is nearly as quick

_CLICK = re.compile(r"^(?:click|tap|hit|press|push)(?:\s+on)?\s+(.+)$", re.I)
_GO = re.compile(r"^(?:go\s+to|switch\s+to|take\s+me\s+to|open|pull\s+up|show\s+me)\s+(.+)$", re.I)
_KEY = re.compile(r"\b(?:keys?|cmd|command|ctrl|control|opt|option|alt|shift|enter|return|esc|escape|tab|space(?:bar)?|arrow|backspace)\b(?!\s+button)", re.I)
_MORE = re.compile(r"\b(?:and|then|but|unless|except|without|after|before|instead|until|not|don'?t|never|times|twice|again|every|all|each|or)\b", re.I)
_SHUTS = re.compile(r"\b(?:hide|close|collapse|dismiss)\b", re.I)
_OPENS = re.compile(r"\b(?:show|open|expand)\b", re.I)
_PLAIN = {"toggle", "show", "hide", "expand", "collapse", "open", "close", "dismiss", "the", "a", "my", "button", "or", "and", "side", "bar",
          "sidebar", "panel", "panels", "pane", "panes", "left", "right", "please", "back", "up", "of", "get", "rid", "bring", "reopen", "unhide"}
_ROLES = {"AXButton", "AXLink", "AXMenuButton", "AXPopUpButton", "AXCheckBox"}
_LEAVES = {"AXStaticText", "AXTextField", "AXTextArea", "AXImage", "AXSecureTextField", "AXScrollBar", "AXSlider", "AXMenuBar", "AXMenu"}
_KEYS = ("AXRole", "AXTitle", "AXDescription", "AXHelp", "AXEnabled", "AXPosition", "AXSize", "AXChildren")


class Control(NamedTuple):
    name: str
    x: float
    y: float


def plain(name: str) -> str:
    """"Preferences… (⌘,)" is said as "preferences"."""
    return " ".join(re.findall(r"[^\W_]+", re.sub(r"\s*\([^)]*\)\s*$", "", name.replace("’", "'").casefold())))


def called(name: str) -> str:
    """The same for "My location", "the inbox" and "inbox"."""
    return re.sub(r"^(?:the|my) (?=.)", "", plain(name))


def asked(goal: str) -> tuple[str, bool] | None:
    """(what they call it, whether one click on it is all they want). None when it isn't plainly about one control."""
    goal = goal.strip().strip(".!").strip()
    m = _CLICK.match(goal)
    go = None if m else _GO.match(goal)
    if not (m or go) or _MORE.search(goal) or "," in goal or m and _KEY.search(m[1]):
        return None
    name = re.sub(r"^(?:the|my)\s+", "", (m or go)[1], flags=re.I)
    name = re.sub(r"^(?:button|link)\s+(?:labell?ed|called|named)\s+", "", name, flags=re.I)
    name = called(re.sub(r"\s+(?:button|link|icon)$", "", name.strip("\"“”' "), flags=re.I))
    if go:  # a row in a list has only the name on it
        name = re.sub(r"(?<=.) (?:thread|chat|conversation|channel)$", "", name)
    return (name, bool(m)) if name else None


def named(name: str, there: list[Control]) -> Control | None:
    """The one that is called that, if there is exactly one."""
    hits = [c for c in there if called(c.name) == name]
    return hits[0] if len(hits) == 1 else None


def panel(request: str, there: list[Control], is_panel) -> Control | None:
    """The one button that can be meant by "hide the right sidebar", if its name says it does that. "Toggle right panel" opens one that is
    closed already, and T3 Code tells accessibility "not expanded" either way: then the model looks, like when two would do."""
    said = set(plain(request).split())
    does, undoes = (_OPENS, _SHUTS) if re.search(r"\b(?:open|show|expand|reopen|bring|unhide)\b", request, re.I) else (_SHUTS, _OPENS)

    def fits(c: Control) -> bool:
        has = set(plain(c.name).split())
        sides = {"left", "right"}
        # "Toggle terminal drawer" is not "the side panel", and "the files panel" is not just any panel
        return not (has - _PLAIN) ^ (said - _PLAIN) and (not said & sides or not has & sides or bool(said & has & sides))

    hits = [c for c in there if is_panel(c.name) and does.search(c.name) and not undoes.search(c.name) and fits(c)]
    return hits[0] if len(hits) == 1 else None


def on_screen(pid: int, wanted, label_at) -> list[Control]:
    """Controls in the front window whose name is `wanted` and that a click would really reach. Nothing if it can't see them all in time:
    one that's called that is only good when there isn't another."""
    if not LIVE or pid <= 0:
        return []
    end, out = time.monotonic() + PATIENCE, []
    try:
        app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.1)
        window = _read(app, ("AXFocusedWindow",))[0]
        todo = deque([window] if window is not None else [])
        while todo:
            if time.monotonic() > end:
                return []
            role, title, says, helps, enabled, at, size, children = _read(todo.popleft(), _KEYS)
            name = next((str(n).strip() for n in (title, says, helps) if n), "")
            if role in _ROLES and name:
                if enabled is not False and enabled != 0 and len(name) <= 90 and wanted(name) and at is not None and size is not None:
                    p, s = AXValueGetValue(at, kAXValueCGPointType, None)[1], AXValueGetValue(size, kAXValueCGSizeType, None)[1]
                    x, y = p.x + s.width / 2, p.y + s.height / 2
                    if s.width > 2 and s.height > 2 and plain(label_at(x, y) or "") == plain(name):
                        out.append(Control(name, x, y))
            elif role not in _LEAVES:
                todo.extend(children or [])
    except Exception:
        return []
    return out


def _read(node, keys: tuple[str, ...]) -> list:
    """Several attributes in one round trip. What it doesn't have comes back as an error value."""
    err, got = AXUIElementCopyMultipleAttributeValues(node, keys, 0, None)
    if err != 0 or got is None:
        return [None] * len(keys)
    return [None if "kAXValueAXErrorType" in repr(v) or "AXError" in repr(v)[:60] else v for v in got]
