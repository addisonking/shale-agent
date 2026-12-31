"""Pause and play. On a page both are the same button, and a click on the video or the k key only turns it over: from a picture there is
no telling which way, and "pause it" went on, off and on again (Dec 26 2026). But the button says what it will do ("Play": so it's
paused), accessibility can press it without the pointer or the window in front, and macOS can tell whatever is playing to pause."""
import ctypes
import os
import re
import struct
import time

import Quartz
from ApplicationServices import (
    AXUIElementCopyAttributeValue,
    AXUIElementCopyParameterizedAttributeValue,
    AXUIElementCreateApplication,
    AXUIElementPerformAction,
)

import speech

_THING = r"(?:video|movie|film|show|episode|music|songs?|track|album|playlist|podcast|audio|clip|stream|playback|youtube(?:\s+video)?|spotify|plex|netflix)"
_WHAT = rf"(?:it|that|this|(?:(?:the|this|that|my)\s+)?{_THING})"
_REST = r"(?:\s+(?:again|now|please|for me|real quick|for a (?:second|sec|minute|moment)|back up))*"
_PAUSE = re.compile(rf"^(?:(?:pause|(?:hit|press|click)(?:\s+on)?\s+pause)(?:\s+{_WHAT})?|stop\s+(?:playing(?:\s+{_WHAT})?|(?:(?:the|this|that|my)\s+)?{_THING}))(?:\s+from playing)?{_REST}$", re.I)
_PLAY = re.compile(rf"^(?:(?:un-?pause|resume|play|(?:hit|press|click)(?:\s+on)?\s+(?:play|resume)|(?:keep|continue|start)\s+playing)(?:\s+{_WHAT})?){_REST}$", re.I)
_LEAD = re.compile(r"^(?:(?:okay|ok|hey|so|now|please|(?:can|could|would|will) you|just|then|and|also|actually|no|nope|wait|uh|um)[\s,.]+)*", re.I)
# "the video isn't paused, pause it"
_COMPLAINT = re.compile(r"\b(?:isn'?t|is not|not|still|didn'?t|did not|un-?paused|again)\b.*\b(?:paus|play|stop|work|go)\w*|\byou\s+(?:just\s+)?(?:un-?paused|started|resumed|played)\b", re.I)
# a player's own button. not "Play all", "Autoplay" or "Play Weekly mix"
_BUTTON = re.compile(r"^(play|pause)(?:\s+(?:video|audio|music|song|track|episode|movie|button))?(?:\s*\((?:\w|space(?:bar)?)\)|\s+keyboard shortcut\s+\S+)?$", re.I)


def asked(goal: str) -> str:
    """"pause" or "play" when that's all it asks."""
    parts = [p for p in speech.clauses(goal.replace("’", "'")) if _LEAD.sub("", p + " ").strip()]  # "Okay, pause it"
    if len(parts) == 2 and _COMPLAINT.search(parts[0]) and not re.search(r"\bdon'?t\b", parts[0], re.I):
        parts = parts[1:]
    if len(parts) != 1:
        return ""
    words = _LEAD.sub("", parts[0]).strip(" .!?,")
    return "pause" if _PAUSE.match(words) else "play" if _PLAY.match(words) else ""


def wanted(goal: str) -> str:
    """The same as a part of something longer: "go to YouTube and pause the video"."""
    for part in reversed(speech.clauses(goal.replace("’", "'"))):
        if want := asked(part):
            return want
    return ""


_GAME = r"tic[- ]?tac|noughts|chess|checkers|sudoku|wordle|solitaire|minesweeper|connect (?:4|four)|blackjack|2048|snake|pac-?man"


def about_a_game(goal: str, said: str, title: str) -> bool:
    """"Play again" and "keep playing" are about the game, if that's what is going on: not a word about the video that's paused in another window.
    `said`: what they said before this. `title`: the window in front."""
    if re.search(_THING, goal, re.I) or re.search(r"\bpause\b|\bun-?pause\b", goal, re.I):
        return False
    return bool(re.search(rf"\b(?:{_GAME}|games?|rounds?|against (?:the computer|it|you|me)|(?:next|your|my|a) (?:move|turn))\b", said, re.I) or re.search(rf"\b(?:{_GAME})\b", title, re.I) and not re.search(r"\b(?:youtube|netflix|plex|twitch|spotify)\b", title, re.I))


def does(label: str) -> str:
    """What this button would do, if it's a player's: "pause" means it's playing."""
    m = _BUTTON.match((label or "").strip())
    return m[1].lower() if m else ""


def _ax(node, key: str):
    return AXUIElementCopyAttributeValue(node, key, None)[1] if node is not None else None


def _label(node) -> str:
    return str(next((v for k in ("AXTitle", "AXDescription", "AXHelp") if (v := _ax(node, k))), ""))


def _buttons(window, until: float) -> list[tuple[str, object]]:
    """Play and pause buttons in a window. Pages can be asked for them, everything else gets walked."""
    out, todo, n = [], [window], 0
    while todo and n < 1500 and time.monotonic() < until:
        node, n = todo.pop(0), n + 1
        role = _ax(node, "AXRole")
        if role == "AXWebArea":
            for word in ("Pause", "Play"):
                err, found = AXUIElementCopyParameterizedAttributeValue(node, "AXUIElementsForSearchPredicate", {
                    "AXSearchKey": "AXButtonSearchKey", "AXSearchText": word, "AXResultsLimit": 24, "AXDirection": "AXDirectionNext"}, None)
                out += [(does(_label(b)), b) for b in (found or [] if err == 0 else []) if does(_label(b))]
            continue
        if role in ("AXButton", "AXCheckBox", "AXMenuButton") and does(_label(node)):
            out.append((does(_label(node)), node))
        todo += _ax(node, "AXChildren") or []
    return out


LIVE = False  # agent.py turns this on, nothing else. An eval that forgot to turn it off opened Music and played it (Dec 26 2026)


def _pids() -> list[int]:
    """Apps with a window on screen, front to back."""
    wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID) or []
    return list(dict.fromkeys(int(w["kCGWindowOwnerPID"]) for w in wins if w.get("kCGWindowLayer", 0) == 0 and (w.get("kCGWindowBounds") or {}).get("Height", 0) > 100))[:4]


def button(pids: list[int] | None = None) -> tuple[str, object] | None:
    """The player's button: (what it would do, it). One that's playing goes first, then the front-most."""
    if not LIVE and pids is None:
        return None
    until, idle = time.monotonic() + 0.6, None
    for pid in _pids() if pids is None else pids:
        app = AXUIElementCreateApplication(pid)
        for window in (_ax(app, "AXWindows") or [])[:3]:
            found = _buttons(window, until)
            if hit := next((b for b in found if b[0] == "pause"), None):
                return hit
            # with several of them, the player itself is the one with a shortcut, or the bar at the end
            if found and idle is None:
                idle = next((b for b in found if "shortcut" in _label(b[1]) or "(" in _label(b[1])), found[-1])
    return idle


def sounding() -> set[int]:
    """Which processes have sound going out. Some keep it open with nothing to hear (T3 Code), so only one that stops means something."""
    class Address(ctypes.Structure):
        _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]
    try:
        audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")

        def get(obj: int, name: bytes) -> bytes:
            at, n = Address(int.from_bytes(name, "big"), int.from_bytes(b"glob", "big"), 0), ctypes.c_uint32()
            if audio.AudioObjectGetPropertyDataSize(obj, ctypes.byref(at), 0, None, ctypes.byref(n)):
                return b""
            buf = ctypes.create_string_buffer(n.value)
            return b"" if audio.AudioObjectGetPropertyData(obj, ctypes.byref(at), 0, None, ctypes.byref(n), buf) else buf.raw[:n.value]

        ids = get(1, b"prs#")  # every process that has to do with sound
        return {int.from_bytes(get(i, b"ppid"), "little") for i in struct.unpack(f"<{len(ids) // 4}I", ids) if any(get(i, b"piro"))}
    except Exception:
        return set()


def _tell_macos(command: int) -> bool:
    """What a headset's button does, except that play and pause are two different ones: 0 and 1."""
    if not LIVE:
        return False
    try:
        return bool(ctypes.CDLL("/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote").MRMediaRemoteSendCommand(command, None))
    except (OSError, AttributeError):
        return False


_ours = (0, 0.0)  # the process that went quiet when we last had macOS pause it, and when


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return pid > 0


def turn(want: str, pids: list[int] | None = None) -> str:
    """Make it so. What came of it, or "" if there's nothing here to pause or play."""
    global _ours
    now = button(pids)
    if now and now[0] == want:
        AXUIElementPerformAction(now[1], "AXPress")
        until = time.monotonic() + 1.0
        while time.monotonic() < until:
            time.sleep(0.05)
            if (after := button(pids)) and after[0] != want:
                return "paused" if want == "pause" else "playing"
        return ""
    if want == "pause" and (loud := sounding()) and _tell_macos(1):  # in another tab, or an app without a window
        until = time.monotonic() + 2.5
        while time.monotonic() < until:
            time.sleep(0.1)
            if quiet := loud - sounding():
                _ours = (min(quiet), time.monotonic())
                return "paused"
    if want == "play" and not now and time.monotonic() - _ours[1] < 3600 and _alive(_ours[0]) and _tell_macos(0):
        # only what we paused, and only while it's there: with nothing to go on with, macOS opens Music
        _ours = (0, 0.0)
        return "playing"
    return f"already {'paused' if want == 'pause' else 'playing'}" if now else ""
