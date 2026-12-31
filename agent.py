"""The process Shale starts: instructions in on stdin, progress out on stdout, one JSON object per line.

in:   {"hear": "open my mail and"}  what has been said so far, while the button is down: start on what's clear
      {"say": "open my mail"}   the whole of it. do this, or while something is running: change course
      {"listen": true|false}    the button is down (pause and wait for what's said) / nothing was said, carry on
      {"stop": true}            drop everything
      {"pasted": true}          a dictation just went in: "undo" now means that
      {"use": {"provider": "claude", "model": "claude-haiku-5-5", "effort": "low"}}   who thinks, from the next command on
      {"verbose": true|false}   say everything (console.py)
out:  {"state": "working"}  {"state": "step", "text": "Opening Finder"}, any number of them, then one ending:
      {"state": "done"|"waiting"|"stopped"|"error", "text": "..."}   waiting: it needs an ok it wasn't given
while verbose, any number of {"state": "log", "kind": "heard", "text": "...", "dim": "...", "t": 1.2, "again": false}, in between and before the ending.
again: it replaces the last one
and whenever it has one: {"state": "models", "providers": [{id, name, models: [{id, name, efforts, effort}]}], "using": {...}}

Closing stdin ends it. It runs as a child of Shale so macOS asks for (and shows) one app's permissions: Shale's.
"""
import json
import os
import shutil
import threading
import time
import traceback
from contextlib import nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEEP_RUNS = 15  # each run holds screenshots of whatever was on screen

# stdout belongs to the protocol; everything sky prints goes to a private log
OUT = os.fdopen(os.dup(1), "w", buffering=1)
(ROOT / "runs").mkdir(exist_ok=True, mode=0o700)
_log_path = ROOT / "agent.log"
_log_flags = os.O_CREAT | os.O_WRONLY | (os.O_TRUNC if _log_path.exists() and _log_path.stat().st_size > 1_000_000 else os.O_APPEND)
LOG = os.open(_log_path, _log_flags, 0o600)
os.dup2(LOG, 1)
os.dup2(LOG, 2)

import httpx  # noqa: E402
import Quartz  # noqa: E402
from ApplicationServices import AXIsProcessTrusted  # noqa: E402

import backend  # noqa: E402
import controls  # noqa: E402
import guard as guards  # noqa: E402
import hands  # noqa: E402
import keep  # noqa: E402
import player  # noqa: E402
import pointer  # noqa: E402
import sky  # noqa: E402
import speech  # noqa: E402
from button import Button  # noqa: E402
from console import Console  # noqa: E402

OUT_LOCK = threading.Lock()


def write(line: dict) -> None:
    with OUT_LOCK:
        try:
            OUT.write(json.dumps(line) + "\n")
        except (BrokenPipeError, ValueError):
            os._exit(0)


CONSOLE = Console(write)


def tell(state: str, text: str = "") -> None:
    CONSOLE.ended(state, text)
    if state in ("done", "waiting", "stopped", "error"):
        pointer.over()
    write({"state": state, "text": text})


class Brain:
    """The provider, model and thinking level in use. Settings can change it any time; a running task keeps what it began with."""

    def __init__(self) -> None:
        self.want = {**backend.DEFAULT, **({"model": m, "effort": None} if (m := os.environ.get("SKY_MODEL")) else {})}
        self.have: dict | None = None
        self.client: httpx.Client | None = None

    def use(self, choice: dict) -> None:
        if choice.get("provider") in backend.NAMES and choice.get("model"):
            self.want = {"provider": choice["provider"], "model": str(choice["model"]), "effort": str(choice.get("effort") or "")}
            print(f"[agent] using {self.want}", flush=True)
            self.warm()

    def warm(self) -> None:
        if p := backend.PROGRAMS.get(self.want["provider"]):
            def go() -> None:
                try:
                    p.warm()
                except Exception as e:
                    print(f"[agent] {e!r}", flush=True)
            threading.Thread(target=go, daemon=True).start()

    def get(self) -> tuple[httpx.Client, str]:
        want = dict(self.want)
        if self.client is None or want != self.have:
            if self.have and self.have["provider"] != want["provider"] and (p := backend.PROGRAMS.get(self.have["provider"])):
                p.drop()
            self.client, self.have = backend.client(want["model"], want["provider"]), want
        sky.EFFORT = want["effort"]
        return self.client, backend.wire(want["model"], want["provider"])

    @property
    def name(self) -> str:
        return backend.NAMES[(self.have or self.want)["provider"]]


def offer(brain: Brain) -> None:
    """Tell Settings what there is to choose from. The last list shows at once, a fresh one follows."""
    kept = ROOT / "models.json"
    try:
        tell_models(json.loads(kept.read_text()), brain)
    except (OSError, ValueError):
        pass
    if now := backend.choices():
        tell_models(now, brain)
        tmp = ROOT / f"models.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(now))
        tmp.replace(kept)
    # asking for their lists started them
    for id, p in backend.PROGRAMS.items():
        if id != brain.want["provider"]:
            p.drop()


def tell_models(providers: list, brain: Brain) -> None:
    write({"state": "models", "providers": providers, "using": brain.want})


def why(e: Exception, who: str = "OpenCode Go") -> str:
    """Whose fault it was. Blaming the model for a bug of ours sends everyone looking in the wrong place."""
    if isinstance(e, RuntimeError):
        return str(e)
    if isinstance(e, httpx.HTTPStatusError):
        return {401: f"Sign in to {who} again", 402: f"{who} limit reached", 429: f"{who} limit reached"}.get(
            e.response.status_code, "The model is having trouble")
    return "Couldn't reach the model" if isinstance(e, httpx.HTTPError) else "Shale's agent hit a bug"


def step(text: str) -> None:
    text = text.strip(" .")
    if text and len(text) <= 60:  # longer than that is the model thinking out loud, not a step
        tell("step", text[0].upper() + text[1:])


def prune() -> None:
    runs = sorted((p for p in (ROOT / "runs").iterdir() if p.is_dir() and p.name[:2] == "20" and not p.is_symlink()), key=lambda p: p.name)
    for p in runs[:-KEEP_RUNS]:
        shutil.rmtree(p, ignore_errors=True)


def note(run: Path, why: list[str], heard: list = ()) -> None:
    try:
        keep.keep(run, why, heard)
    except OSError as e:  # a full disk is no reason to stop working
        print(f"[keep] {e!r}", flush=True)


class Eyes:
    """The screen, from the first press on. Not from the start: only one Shale at a time gets the fast way to look (sky.claim_capture),
    and that should be the one in use."""

    def __init__(self) -> None:
        self._capturer, self._lock = None, threading.Lock()

    def get(self) -> sky.ScreenCapturer:
        with self._lock:
            self._capturer = self._capturer or sky.ScreenCapturer()
            return self._capturer

    def open(self) -> None:
        if self._capturer is None and Quartz.CGPreflightScreenCaptureAccess():
            threading.Thread(target=self.get, daemon=True).start()


def main() -> None:
    sky.LIVE = player.LIVE = controls.LIVE = not os.environ.get("SKY_DRY")  # these hands are for the real desktop (evals/bridge.py runs this too)
    brain, eyes = Brain(), Eyes()
    button = Button()
    button.on_use, button.on_press = brain.use, lambda: (CONSOLE.pressed(), eyes.open(), brain.warm(), sky.LIVE and pointer.warm())
    button.on_verbose, button.on_heard, button.on_final = lambda on: setattr(CONSOLE, "on", on), CONSOLE.heard, CONSOLE.final
    threading.Thread(target=button.read, daemon=True).start()
    threading.Thread(target=offer, args=(brain,), daemon=True).start()
    messages = [{"role": "system", "content": sky.SYSTEM_PROMPT}]
    last, last_run = 0.0, None
    print(f"[agent] {brain.want['model']}, host={sky.HOST_NAME!r}, screen={Quartz.CGPreflightScreenCaptureAccess()}, "
          f"accessibility={AXIsProcessTrusted()}, post={Quartz.CGPreflightPostEventAccess()}", flush=True)
    while True:
        text, partial = button.next()
        sky.STOP_EVENT.clear()
        button.steer.clear()
        # with something running "pause" is for the agent. with nothing running there's only the music
        if sky._is_stop_phrase(text) and not player.asked(text) or not speech.says_something(text):
            tell("stopped")
            continue
        tell("working")
        CONSOLE.busy = True
        began = time.time()
        if last_run and not partial and not (sky.pasted and sky.undo_asked(text)) and keep.corrects(text) and time.monotonic() - last < keep.SOON:
            note(last_run, [f"corrected: {text[:80]}"])
        why_kept: list[str] = []
        try:
            if not Quartz.CGPreflightScreenCaptureAccess():
                Quartz.CGRequestScreenCaptureAccess()
                tell("error", "Allow Screen Recording for Shale, then try again")
                # macOS only tells a new process about a new grant
                time.sleep(0.2)
                os._exit(0)
            capturer = eyes.get()
            capturer.recover()
            if not capturer.hidden and not capturer._use_cli:  # the island wasn't up yet the last time it looked
                capturer._init_sck()
            client, model = brain.get()
            # "that" and "it" mean the last few minutes, not this morning
            if time.monotonic() - last > 600:
                del messages[1:]
            sky._compact_history(messages)
            with hands.hold(2.0, voice=True) if sky.LIVE else nullcontext():  # an agent that came in through mcp_server.py finishes its move first
                result = sky.run_task(text, capturer, client, model, max_turns=25, messages=messages, voice_monitor=button, steer_event=button.steer,
                                      started_from_partial=partial, on_step=step, on_log=CONSOLE.event)
        except Exception as e:
            traceback.print_exc()
            tell("error", why(e, brain.name))
            why_kept.append(f"crashed: {e!r}"[:120])
        else:
            if sky.STOP_EVENT.is_set() or result.startswith(("Aborted", "Stopped")):
                tell("stopped")
                why_kept.append("stopped")
            elif guards.is_question(result) or result == sky.ASKING:
                tell("waiting", result)
            elif result == sky.PANEL_UNCERTAIN or (result and result in guards.AGAIN.values()):
                tell("error", result)
                why_kept.append(result)
            elif result.startswith("Reached max turns"):
                tell("error", "Gave up, that took too many steps")
            else:
                tell("done", result)
        CONSOLE.busy = False
        last = time.monotonic()
        last_run = (ROOT / "runs" / "last").resolve()
        note(last_run, why_kept + keep.reasons(last_run), [x for x in button.lines if x[0] > began - 20])
        prune()


if __name__ == "__main__":
    main()
