"""What sky's loop expects of a push-to-talk key, fed by the lines Shale writes (agent.py has the protocol)."""
import collections
import json
import os
import queue
import sys
import threading
import time

import backend
import guard as guards
import pointer
import sky
import speech

# A quick release and re-press can split a single message. Navigation and
# inference run during this interval. Only composing/sending waits for it.
SEND_GRACE = 0.9
REPRESS = 2.0  # and one this quick may be the rest of the same sentence


class Button:
    """What sky's loop expects of a push-to-talk key, fed by the lines Shale writes."""

    def __init__(self):
        self.utterances: queue.Queue[str | None] = queue.Queue()
        self.partials: queue.Queue[str] = queue.Queue()
        self.pending_final = threading.Event()
        self.last_final = 0.0
        self.steer = threading.Event()
        self.heard = self.started = ""
        self.takes: list[str] = []  # every version of what's being said
        self.waiting: str | None = None  # we asked them to say "send it": what's left to do after that
        self.repressed = False  # the button went down again right after it came up
        self.on_use = self.on_press = self.on_verbose = self.on_heard = self.on_final = lambda *_: None
        self.lines: collections.deque[tuple[float, dict]] = collections.deque(maxlen=600)  # what came in when, for keep.py

    @property
    def is_speaking(self) -> bool:
        return self.pending_final.is_set()

    def latest_partial(self) -> str:
        last = ""
        while True:
            try:
                last = self.partials.get_nowait()
            except queue.Empty:
                return last

    def rest_of(self, goal: str) -> bool:
        """Wait for the sentence to end. True if it ended as `goal`: carry on as planned, nothing changed."""
        while self.pending_final.is_set() and self.utterances.empty() and self.partials.empty() and not sky.STOP_EVENT.is_set():
            time.sleep(0.01)
        if self.utterances.qsize() == 1 and speech.same(self.utterances.queue[0] or "", goal):
            self.drain_utterances()
            self.steer.clear()
            return True
        return False

    def ready_to_act(self, sending: bool) -> bool:
        """A cleared interrupt isn't proof of silence. An older final and a
        newer button-down can arrive together while a screenshot is taken."""
        while True:
            if (sky.STOP_EVENT.is_set() or self.steer.is_set() or self.is_speaking
                    or not self.utterances.empty() or not self.partials.empty()):
                return False
            left = self.last_final + SEND_GRACE - time.monotonic()
            if not sending or left <= 0:
                return True
            self.steer.wait(min(left, 0.01))

    def next(self) -> tuple[str, bool]:
        """The next thing to start on, and whether it's only the beginning of it."""
        while True:
            try:
                if text := self.utterances.get(timeout=0.02):
                    self.latest_partial()
                    return text, False
            except queue.Empty:
                if text := self.latest_partial():
                    return text, True

    def drain_utterances(self) -> list[str]:
        out = []
        while True:
            try:
                if item := self.utterances.get_nowait():
                    out.append(item)
            except queue.Empty:
                return out

    def read(self) -> None:
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            self.feed(m)
        sky.STOP_EVENT.set()
        pointer.settle()
        backend.quit_all()  # os._exit skips atexit
        os._exit(0)

    def meant(self, text: str) -> str:
        """What was said, going by more than the transcriber's last guess."""
        text = speech.threads(speech.reheard(text, self.takes))
        if self.waiting is not None and (more := guards.go_ahead(text)) is not None:
            return "Send it" + (f" and then {more or self.waiting}" if more or self.waiting else "")
        return text

    def feed(self, m: dict) -> None:
        if "use" not in m and "verbose" not in m:
            self.lines.append((time.time(), m))
        if m.get("stop"):
            self.drain_utterances()
            self.latest_partial()
            self.pending_final.clear()
            sky.STOP_EVENT.set()
        elif isinstance(m.get("hear"), str):
            text = self.meant(m["hear"])
            self.on_heard(m["hear"])
            self.takes.append(m["hear"])
            now, self.heard = speech.commit(text, self.heard), text
            # never back to less of the same sentence: the transcript wavers, the user doesn't
            if now and not speech.same(now, self.started) and not speech.shorter(now, self.started):
                more, self.started = speech.adds(now, self.started), now
                self.partials.put(now)
                if not more:  # what's under way stays right, and the rest gets its turn after it
                    self.steer.set()
        elif m.get("pasted"):
            sky.pasted = True
        elif "verbose" in m:
            self.on_verbose(bool(m["verbose"]))
        elif isinstance(m.get("use"), dict):
            self.on_use(m["use"])
        elif "listen" in m:
            self.heard = self.started = ""
            if m["listen"]:
                self.takes, self.waiting = [], sky.held_back()
            elif self.waiting is not None and not self.takes:
                sky.hold_back(self.waiting)  # only a tap: it's still waiting for an answer
            if m["listen"]:
                self.repressed = time.monotonic() - self.last_final < REPRESS
            (self.pending_final.set if m["listen"] else self.pending_final.clear)()
            self.steer.set()
            if m["listen"]:
                self.on_press()
        elif isinstance(m.get("say"), str) and m["say"].strip():
            text = self.meant(m["say"].strip())
            self.on_final(m["say"].strip(), text)
            self.last_final = time.monotonic()
            self.utterances.put(text)
            self.pending_final.clear()
            # nothing new in it: whatever is under way is already the right thing
            if not speech.same(text, self.started) and not speech.adds(text, self.started):
                self.steer.set()
