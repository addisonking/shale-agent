"""Front-app menu shortcuts and a small local memory of per-app / macOS quirks.

Shortcuts come straight from macOS's Accessibility menu bar (cached per app+pid, ~30ms once, 0ms after).
Learned quirks stay in `quirks.json` next to this file: only verified, safe actions (never send/buy/delete/quit).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import Cocoa
from ApplicationServices import AXUIElementCopyAttributeValue, AXUIElementCreateApplication

import guard as guards

STORE = Path(__file__).resolve().parent / "quirks.json"
MAX_PER_APP = 8
MAX_SYSTEM = 8
MENU_TTL = 30.0

# Universal macOS shortcuts the model already knows (and destructive/window-closing ones we never advertise)
_SKIP_TITLE = re.compile(
    r"^(?:about|settings|preferences|services|hide|show all|quit|undo|redo|cut|copy|paste|select all|"
    r"minimize|zoom|bring all to front|close(?: window| tab| all)?|print|page setup|start dictation|emoji|"
    r"enter full screen|exit full screen|empty trash|delete|move to trash|log out|sign out)\b",
    re.I,
)
_GENERIC_KEYS = {
    "cmd+a", "cmd+c", "cmd+f", "cmd+h", "cmd+l", "cmd+m", "cmd+n", "cmd+p", "cmd+q", "cmd+r",
    "cmd+t", "cmd+v", "cmd+w", "cmd+x", "cmd+z", "cmd+,", "cmd+tab", "cmd+shift+z", "cmd+option+h",
    "cmd+delete", "cmd+backspace", "cmd+return", "cmd+enter", "ctrl+return", "ctrl+enter",
}
_VALID_KEY = set("abcdefghijklmnopqrstuvwxyz0123456789`-=[]\\;',./")
_STOP_WORDS = {"the", "my", "to", "in", "on", "of", "for", "and", "or", "it", "this", "that", "open", "close", "click", "press", "use", "can", "you"}

# (app_name, pid) -> (monotonic_t, [(title, chord)])
_MENU_CACHE: dict[tuple[str, int], tuple[float, list[tuple[str, str]]]] = {}


def _ax(node, attr: str):
    try:
        err, val = AXUIElementCopyAttributeValue(node, attr, None)
        return val if err == 0 else None
    except Exception:
        return None


def _chord(ch: str, mods: int) -> str:
    """Convert AXMenuItemCmdChar + AXMenuItemCmdModifiers bitmask to sky's `press` chord syntax."""
    key = ch.lower()
    if len(key) != 1 or key not in _VALID_KEY:
        return ""
    parts: list[str] = []
    if not (mods & 8):  # bit 3 = kMenuNoCommandModifier
        parts.append("cmd")
    if mods & 4:
        parts.append("ctrl")
    if mods & 2:
        parts.append("option")
    if mods & 1:
        parts.append("shift")
    if not parts:
        return ""
    parts.append(key)
    return "+".join(parts)


def normalize_keys(keys: list[str] | str) -> str:
    if isinstance(keys, str):
        raw = [k.strip().lower() for k in re.split(r"[+\s]+", keys) if k.strip()]
    else:
        raw = [str(k).strip().lower() for k in keys if str(k).strip()]
    aliases = {"command": "cmd", "meta": "cmd", "super": "cmd", "opt": "option", "alt": "option", "control": "ctrl"}
    raw = [aliases.get(k, k) for k in raw]
    mods = [m for m in ("cmd", "ctrl", "option", "shift") if m in raw]
    rest = [k for k in raw if k not in ("cmd", "ctrl", "option", "shift")]
    if not mods or len(rest) != 1:
        return ""
    return "+".join([*mods, rest[0]])


_RISKY_TEXT = re.compile(
    r"\b(?:send\w*|post\w*|publish\w*|submit\w*|forward\w*|buy\w*|pay\w*|purchas\w*|order\w*|donat\w*|transfer\w*|"
    r"delet\w*|remov\w*|eras\w*|trash\w*|discard\w*|empt\w*|quit\w*|allow\w*|grant\w*|authori[sz]\w*|approv\w*)\b",
    re.I,
)


def _safe_text(text: str) -> bool:
    return not guards.label_kind(text) and not guards.intent_kind(text) and not _RISKY_TEXT.search(text)


def read_menu_shortcuts(app_name: str, pid: int) -> list[tuple[str, str]]:
    """[(Menu Title, 'cmd+s')] for safe, app-specific menu items of `pid`, cached for 30s."""
    if not app_name or pid <= 0:
        return []
    key = (app_name, pid)
    now = time.monotonic()
    if (hit := _MENU_CACHE.get(key)) and now - hit[0] < MENU_TTL:
        return hit[1]
    out: list[tuple[str, str]] = []
    seen_chords: set[str] = set()
    bar = _ax(AXUIElementCreateApplication(pid), "AXMenuBar")
    if bar is not None:
        for top in (_ax(bar, "AXChildren") or [])[1:]:  # skip Apple menu
            top_title = str(_ax(top, "AXTitle") or "")
            if top_title in ("", "Help"):
                continue
            for sub in (_ax(top, "AXChildren") or [])[:1]:
                for item in (_ax(sub, "AXChildren") or [])[:45]:
                    title = str(_ax(item, "AXTitle") or "").strip().rstrip("…")
                    if not title or _ax(item, "AXEnabled") is False:
                        continue
                    if _SKIP_TITLE.match(title) or not _safe_text(title):
                        continue
                    ch = _ax(item, "AXMenuItemCmdChar")
                    if not ch:
                        continue
                    mods = int(_ax(item, "AXMenuItemCmdModifiers") or 0)
                    chord = _chord(str(ch), mods)
                    if not chord or chord in seen_chords or chord in _GENERIC_KEYS:
                        continue
                    seen_chords.add(chord)
                    out.append((title[:36], chord))
    _MENU_CACHE[key] = (now, out)
    return out


def pick_shortcuts(items: list[tuple[str, str]], goal: str, limit: int = 14) -> list[tuple[str, str]]:
    """Rank menu shortcuts matching words in `goal` first, then fill up to `limit`."""
    words = {w for w in re.findall(r"[a-z0-9]{3,}", goal.lower()) if w not in _STOP_WORDS}
    if not words:
        return items[:limit]

    def score(item: tuple[str, str]) -> int:
        tw = set(re.findall(r"[a-z0-9]{3,}", item[0].lower()))
        # partial stem match handles "sidebar"/"sidebars", "tab"/"tabs"
        return sum(1 for w in words if w in tw or any(t.startswith(w[:4]) or w.startswith(t[:4]) for t in tw if len(t) >= 4 and len(w) >= 4))

    ranked = sorted(enumerate(items), key=lambda x: (-score(x[1]), x[0]))
    return [item for _, item in ranked[:limit]]


def load(path: Path = STORE) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            return {"apps": dict(data.get("apps") or {}), "system": list(data.get("system") or [])}
    except (OSError, ValueError):
        pass
    return {"apps": {}, "system": []}


def save(data: dict[str, Any], path: Path = STORE) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")
    except OSError:
        pass


def remember(scope: str, note: str, keys: str = "", path: Path = STORE) -> bool:
    """Persist a short, safe quirk note under an app name or 'system'."""
    note = " ".join(note.split())[:80].strip()
    if not note or not _safe_text(note):
        return False
    data = load(path)
    if scope == "system":
        items = [x for x in data["system"] if str(x).lower() != note.lower()]
        items.append(note)
        data["system"] = items[-MAX_SYSTEM:]
    else:
        app_items = [x for x in data["apps"].get(scope, [])
                     if isinstance(x, dict) and (not keys or x.get("keys") != keys) and str(x.get("note", "")).lower() != note.lower()]
        app_items.append({"keys": keys, "note": note} if keys else {"note": note})
        data["apps"][scope] = app_items[-MAX_PER_APP:]
    save(data, path)
    return True


def learn_shortcut(app: str, keys: list[str] | str, thought: str, path: Path = STORE) -> bool:
    """Remember a non-generic modifier shortcut after it visibly worked in `app`."""
    chord = normalize_keys(keys)
    thought = " ".join(thought.split())[:50].strip(" .")
    if not app or not chord or chord in _GENERIC_KEYS or not thought or len(thought.split()) < 2:
        return False
    if not _safe_text(thought) or guards.key_kind(chord.split("+"), app, True, "", False):
        return False
    return remember(app, f"{thought}: press {chord}", keys=chord, path=path)


def context_lines(app_name: str, pid: int, goal: str, path: Path = STORE) -> str:
    """Compact prompt lines: front-app menu shortcuts + any saved quirks for this app / macOS."""
    lines: list[str] = []
    if shortcuts := pick_shortcuts(read_menu_shortcuts(app_name, pid), goal):
        lines.append("App shortcuts (prefer press over hunting icons): " + ", ".join(f"{t}={c}" for t, c in shortcuts))
    data = load(path)
    app_notes = [x["note"] for x in data["apps"].get(app_name, []) if isinstance(x, dict) and x.get("note")]
    sys_notes = [str(x) for x in data["system"] if x]
    if app_notes:
        lines.append(f"Remembered for {app_name}: " + "; ".join(app_notes[-MAX_PER_APP:]))
    if sys_notes:
        lines.append("Remembered for macOS: " + "; ".join(sys_notes[-MAX_SYSTEM:]))
    return "\n".join(lines)


def front_pid(expected_app: str) -> int:
    """PID of the frontmost app when it matches `expected_app` (avoids leaking host shortcuts in mocked tests)."""
    app = Cocoa.NSWorkspace.sharedWorkspace().frontmostApplication()
    if app and str(app.localizedName() or "") == expected_app:
        return int(app.processIdentifier())
    return 0
