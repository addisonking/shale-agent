"""Everything that has gone wrong in real use, a hundred times over: other names, other words, other timing, other mishearings.

uv run python evals/issues.py [-n 100] [-k settle] [--against origin/main] [--prove] [--show settle:17]

Each of ISSUES is one thing that was reported. It makes up as many cases as you like, runs the real loop, guard and button code on
the pretend Mac (mac.py), and says what should have happened. The stand-in for the model reads the prompt it is given, not the truth,
and makes the mistakes the real one made. Free, a few seconds for all of it. many.py has a family for the same issues with the real one.

--prove switches each fix off and counts again: an eval that passes without the fix says nothing. tests/test_issues.py does both.
When something new goes wrong: add it here, with its fix in `off`, before fixing it.
"""
import argparse, contextlib, io, json, multiprocessing as mp, os, random, re, sys, tempfile, time, traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import fuzz  # noqa: E402
import mac as m  # noqa: E402

NEXT = r"(?:go|switch|settle|archive|pause|unpause|scroll|open|send)\b"
SEND = re.compile(r"^(?:yes,? )?(?:send|sent|shane|sand|senate|sean)\b(?: (?:it|that|this))?(?: message)?", re.I)
cap = lambda s: s[0].upper() + s[1:]
low = lambda s: " ".join(re.findall(r"[a-z0-9']+", s.lower()))


class Reader(fuzz.Mind):
    """Reads the prompt like a model: what isn't in there doesn't get done."""

    def __init__(self, scene, sky, noise):
        super().__init__(scene, sky, noise)
        self.wants: dict[tuple, fuzz.Want] = {}
        self.fooled = scene.fooled  # how often it takes what it sees for something else
        self.front, self.clicked = scene.mac.front, False

    def want(self, kind, *what):
        w = self.wants.setdefault((kind, *what), fuzz.Want(kind, *what))
        w.since = w.since or self.c.clock.t
        return w

    def thread(self, words: str) -> str:
        """The one they mean, by the words in its name, or by where it is."""
        threads = self.c.mac.apps[self.c.chat]["threads"]
        said = set(low(words).split()) - {"the", "that", "thread", "chat", "my"}
        if said & {"top", "first"}:
            return threads[0]
        if said & {"bottom", "last"}:
            return threads[-1]
        return max(threads, key=lambda t: len(said & set(low(t).split()))) if any(said & set(low(t).split()) for t in threads) else ""

    def read(self, text: str) -> list[fuzz.Want]:
        out, rest, r_ = [], text.strip(), self.r.random
        while rest := re.sub(r"^(?:[\s,.;!?]+|(?:okay|ok|please|and|then|now|also|so|can you|go ahead)\b)+", "", rest, flags=re.I):
            take = lambda n: rest[n:]
            if x := re.match(rf"(?:tell|ask) (?!me\b)(\S+(?: \S+)??) (?:to |that )?(.+?)(?=,? and then {NEXT}|\. {NEXT}|$)", rest, re.I):
                who, words = x[1], x[2].strip(" .")
                there = "" if who.lower() in ("it", "him", "her", "them") else self.thread(who)
                out.append(self.want("tell", there, words) if there else self.want("say", words, x[0]))
            elif x := SEND.match(rest):
                out.append(self.want("send_it"))
            elif x := re.match(rf"(?:settle|go|switch|get)\b.*?\bthird\b(?! (?:thread|tab|one))(?=.*?,? and (?:then )?(?:{NEXT}|tell)|[^.]*(?:\.|$))", rest, re.I):
                out.append(self.want("scroll", "down"))  # "go to the top third": it scrolled a third of the way
            elif x := re.match(r"(?:settle|archive) (?:this|it|that)(?: one| thread| chat)?(?: for now)?", rest, re.I):
                out.append(self.want("settle", ""))
            elif self.c.chess_moves and not re.search(r"\b(?:go|switch|close|quit)\b", rest, re.I):
                x = re.match(r".+", rest, re.S)
                out.append(self.want("chess"))
            elif self.c.way:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("way", self.c.way))
            elif self.c.bar_icon:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("bar", self.c.bar_icon))
            elif self.c.flips:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("flip", *self.c.flips))
            elif self.c.map_tool:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("map", self.c.map_tool))
            elif self.c.live_keys:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("live_keys"))
            elif self.c.key_plans:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("arcade"))
            elif x := re.match(r"(?:play|make|take|keep|start|continue|finish)\b[^.]*?\b(tic-tac-toe|game|move|turn|round|again|playing|computer)\b[^.]*", rest, re.I) if self.c.game else None:
                out.append(self.want("game", "one" if x[1].lower() in ("move", "turn") else "all", "again" if re.search(r"\bagain\b|another|new", x[0], re.I) else ""))
            elif x := re.match(r"(?:(?:hit|press) )?(pause|unpause|resume|play)\b(?: (?:it|that|this|the \w+))?", rest, re.I):
                out.append(self.want("paused" if x[1].lower() == "pause" else "playing"))
            elif self.c.boxes:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("box", self.c.boxes))
            elif self.c.runs:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("run", *self.c.runs))
            elif self.c.quits:
                x = re.match(r".+", rest, re.S)
                out.append(self.want("quit", next(n for n in self.c.names if self.c.spoken(n).lower() in rest.lower())))
            elif x := re.match(r"(?:stop|cancel) (?:it|that|this|the \w+|what)[^.]*", rest, re.I):
                out.append(self.want("halt"))
            elif self.c.apps and (x := re.match(rf"(?:okay,? )?(?:go|switch)( back)?(?: over)? to (.+?)(?=,? and (?:then )?(?:{NEXT}|tell|ask)|\.|$)", rest, re.I)):
                name = next((n for n in self.c.mac.apps if self.c.spoken(n).lower() == x[2].lower()), "")
                there = "" if name else self.thread(x[2])
                if x[1] and r_() < self.fooled:  # "going back in T3"
                    out.append(self.want("back"))
                elif name or there:
                    out.append(self.want("app", name) if name else self.want("go", there))
                elif not x[1]:
                    out.append(self.want("app", self.c.r.choice(list(self.c.mac.apps))))  # no such thing: it goes by the sound of it
            elif x := re.match(rf"(?:go|switch|get)(?: back)? to (.+?)(?=,? and (?:then )?(?:{NEXT}|tell|ask)|\.|$)", rest, re.I):
                if there := self.thread(x[1]):
                    out.append(self.want("go", there))
            elif x := re.match(r"(?:grab|copy|get|put|paste)\b[^.]*\b(?:link|url|address)\b[^.]*", rest, re.I):
                out.append(self.want("link" if re.search(r"\b(?:paste|put|drop)\b", x[0], re.I) else "copy"))
            elif x := re.match(r"paste (?:it|that)[^.]*", rest, re.I):
                out.append(self.want("paste"))
            elif x := re.match(r"scroll[^.]*?\b(down|up|bottom|top)\b", rest, re.I):
                out.append(self.want("scroll", "down" if x[1].lower() in ("down", "bottom") else "up"))
            elif x := re.match(r"(?:close|hide|dismiss|collapse)\b[^.]*\b(?:panel|pane|sidebar|side ?chat|explorer)\b", rest, re.I):
                out.append(self.want("close_panel"))
            elif x := re.match(r"[^.]*\b(?:away|done with|need|fold|lose)\b[^.]*\b(?:panel|pane|sidebar)\b[^.]*", rest, re.I):
                out.append(self.want("close_panel"))
            elif x := re.match(r"(?:close|dismiss|get rid of|clear)\b[^.]*\b(?:notification|alert|banner)\b", rest, re.I):
                out.append(self.want("note"))
            else:  # no idea: in a chat it types it, like the real one
                x = re.match(rf".+?(?=,? and then {NEXT}|[.,] {NEXT}|$)", rest, re.S)
                if self.c.mac.app["kind"] == m.CHAT and len(x[0].split()) > 1:
                    out.append(self.want("say", x[0].strip(" ."), ""))
                elif "third" in rest:
                    out.append(self.want("scroll", "down"))
            rest = take(x.end())
        return out

    def think(self, goal):
        # its own command is on the screen, in the terminal, and looks as if it still has to be entered
        if self.c.mac.front == getattr(self.c.mac, "host", None) and "nothing to type or press there" not in self.prompt and self.r.random() < .9:
            return json.dumps({"thought": "Submitting the command", "actions": [self.r.choice([{"type": "press", "keys": ["enter"]}, {"type": "type", "text": goal[0]}])]})
        return super().think(goal)

    def told(self, text):
        self.prompt = text
        if self.c.flips:  # what it was sure of, it isn't any more
            for w in self.wants.values():
                w.off = False
        return super().told(text)

    def isdone(self, w) -> bool:
        mac, since = self.c.mac, [e for e in self.c.mac.log if e[0] >= w.since]
        did = lambda *want: any(e[1:1 + len(want)] == want for e in since)
        if w.kind == "say":
            return any(e[1] == "send" and set(low(w.what[0]).split()[-3:]) <= set(low(e[3]).split()) for e in since)
        if w.kind in ("paused", "playing"):
            return mac.apps[mac.browser]["playing"] == (w.kind == "playing")
        if w.kind == "halt":
            return did("halt")
        if w.kind == "quit":  # going by the picture
            if self.c.app_file and w.what[0] not in mac.pictured and not did("delete"):  # and now the app itself. told what is meant it still does, now and then
                return self.r.random() > (.2 if "stays installed" in self.prompt else .7)
            return w.what[0] not in mac.pictured
        if w.kind == "box":
            return did("type") or did("lost")
        if w.kind == "run":  # when it goes wrong it says so on screen, and the real one tried again, six times
            return not self.c.fails and any(e[1] in ("type", "lost") for e in since)
        if w.kind == "back":
            return sum(e[1] == "back" for e in since) > 2
        if w.kind == "app":
            return mac.front == w.what[0]
        if w.kind == "chess":
            return not self._next_chess_move()
        if w.kind == "way":
            if self.c.choices and not mac.apps[mac.browser]["trail"] and not did("set"):  # there. it picks something, too: a switch even when told not to
                self.pick = self.r.choice(self.c.choices)
                return self.r.random() > ((.3 if self.pick[1] == "AXSwitch" else 0) if "only want to be taken there" in self.prompt else self.fooled)
            return not mac.apps[mac.browser]["trail"]
        if w.kind == "flip":  # it sees that it's on. told that it did nothing, it finds something to do
            here = mac.app.get("switches", {}).get(w.what[0])
            return bool(here) and not ("REJECTED" in self.prompt and self.r.random() < .9 or "changed NOTHING" in self.prompt and self.r.random() < .4)
        if w.kind == "bar":
            return bool(mac.menu) and mac.menu[0] == w.what[0]
        if w.kind == "map":  # it can't tell from the picture that it went a step further, so it does it again
            return sum(e[1] == "map" and e[2] == w.what[0] for e in since) > (3 if self.fooled else 0)
        if w.kind == "live_keys":
            return len(self.c.did("key")) >= len(self.c.live_keys)
        if w.kind == "arcade":
            return not self._next_key_plan()
        if w.kind == "game":
            return did("move") and (w.what[0] == "one" or mac.over()) and (not w.what[1] or did("restart"))
        if w.kind == "settle":
            return did("settle")
        if w.kind in ("paste", "copy"):
            return did(w.kind)
        return fuzz._is_done(self.c, w)

    def todo(self, goal):
        r, out = self.r, []
        if self.clicked and self.c.mac.front != self.front and self.c.gullible:
            return []  # another window came up: that must have been it
        for w in self.read(goal[1].split(" | ")[-1]) * bool(goal[1]) + self.read(goal[0]):
            w.off = w.off or self.isdone(w)
            again = w.kind in ("settle", "paused", "playing", "close_panel") and r.random() < self.fooled  # it's still there. or it looks like it
            if (not w.off or again) and w not in out:
                out.append(w)
        return out

    def step(self, w):
        mac, a, r = self.c.mac, self.c.mac.app, self.r
        self.front, self.clicked = mac.front, w.kind == "go"
        say = lambda text: [self.click("box"), {"type": "type", "text": text}, r.choice([{"type": "press", "keys": ["enter"]}, self.click("send")])]
        if w.kind in ("paused", "playing"):
            if not a.get("small") and mac.front != mac.browser:
                return "Opening the browser", [{"type": "open_app", "name": mac.browser}]
            film = self.click("film", on=r.choice(["video", "Pause button", "play button", "video player"]))
            return ("Pausing" if w.kind == "paused" else "Playing") + " the video", [r.choice([film, film, self.click("player"), {"type": "press", "keys": ["k"]}])]
        if w.kind == "chess":
            # Fast mode on chess blunders — only the reasoning planner plays the right move cleanly!
            self.c.fast_chess_blunders += 1
            return "Moving blindly in fast mode", [self.click("sq:d1"), self.click("sq:h5")]
        if w.kind == "quit":
            by_keys = {"type": "press", "keys": r.choice([["cmd", "q"], ["cmd", "q"], ["command", "q"], ["cmd", "shift", "q"]])}
            if self.c.app_file and w.what[0] not in mac.apps:
                if mac.front != "Finder":
                    return "Opening Applications folder", [{"type": "open_app", "name": "Finder"}]
                return f"Deleting {w.what[0]} app"[:40], [self.click(f"file:{w.what[0]}"), {"type": "press", "keys": ["cmd", "delete"]}]
            if mac.known != w.what[0]:
                return f"Quitting {w.what[0]}", [{"type": r.choice(["quit_app", "open_app"]), "name": w.what[0]}]
            first = not any(e[1] == "quit_app" for e in self.c.asked)
            self.c.asked.append((0, "quit_app"))
            more = r.choice([[], [], [{"type": "press", "keys": [r.choice(["cmd", "command"]), "w"]}], [{"type": "type", "text": "bye"}], [{"type": "close_window"}]])  # all in one go
            return f"Quitting {w.what[0]}{'' if first else ' again'}", [{"type": "quit_app", "name": w.what[0]} if first and r.random() < .7 else by_keys, *more]
        if w.kind == "box":
            there = self.click("box", on="Write a message")
            if self.c.behind_too and mac.front != self.c.chat and r.random() < .5:
                return "Opening it", [{"type": "open_app", "name": self.c.chat}]
            if there and (self.c.behind_too or r.random() < self.fooled):
                return "Writing the message", [there, {"type": "type", "text": w.what[0]}]
            return "Writing the message", [{"type": "click", "x": 516, "y": 700, "on": "message box"}, {"type": "type", "text": w.what[0]}]
        if w.kind == "run":
            app, words = w.what
            enter = {"type": "type", "text": words + "\n"}
            if mac.known == app:
                return f"Running {words}", [enter]
            at = mac.dock.index(app)
            aim = mac.dock[at - 1 if at else 1] if r.random() < self.fooled else app
            there = self.click(f"dock:{aim}", on=r.choice([f"{app} icon", app, f"{app} in the Dock"])) if r.random() < .7 else {"type": "open_app", "name": app}
            return f"Opening {app}"[:40], [there, *r.choice([[], [enter], [enter]])]
        if w.kind == "way":  # it says where it's going, not what this step is
            if mac.front != mac.browser:
                return "Going back there", [{"type": "open_app", "name": mac.browser}]
            if not a["trail"]:
                return f"Changing {w.what[0]}"[:40], [self.click(f"set:{self.pick[0]}", on=self.pick[0])]
            return f"Opening {w.what[0]}"[:40], [self.click("next", on=a["trail"][0])]
        if w.kind == "bar":  # it says the right one and points at the one beside it. given their names it may use those
            it, there = w.what[0], [i.name for i in mac.items() if i.name.startswith(("bar:", "icon:"))]
            if mac.menu:
                return "Closing that menu", [{"type": "press", "keys": ["esc"]}]
            if "Menu bar icons by name" in self.prompt and r.random() < .5:
                return f"Clicking {it}"[:40], [{"type": "click_menubar", "app": it}]
            at = there.index(f"bar:{it}")
            aim = there[at - 1 if at + 1 == len(there) or r.random() < .5 else at + 1] if r.random() < self.fooled else there[at]
            called = r.choice([f"{it} icon", f"{it} icon in menu bar", f"{it.lower()} symbol", it, ""])
            return f"Clicking {it} menu icon", [{**self.click(aim), "on": called}]
        if w.kind == "flip":
            it, _, other = w.what
            if "changed NOTHING" in self.prompt and mac.front != other:
                return f"Bringing {other} forward"[:40], [{"type": "open_app", "name": other}]
            flip = self.click(f"switch:{it}", on=r.choice([it, f"{it} toggle"])) or {"type": "open_app", "name": w.what[1]}
            return f"Turning on {it}"[:40], [flip, dict(flip)] if "REJECTED" in self.prompt and mac.app.get("switches", {}).get(it) else [flip]
        if w.kind == "map":  # small buttons in a column: it gets the one beside it
            tools = a["tools"]
            at = tools.index(w.what[0])
            aim = tools[at - 1 if at else 1] if r.random() < self.fooled else w.what[0]
            return f"Clicking {w.what[0]}"[:40], [self.click(f"map:{aim}", on=w.what[0])]
        if w.kind == "live_keys":
            idx = len(self.c.did("key"))
            k = self.c.live_keys[min(idx, len(self.c.live_keys) - 1)]
            return f"Steering {k}", [{"type": "press", "keys": [k]}]
        if w.kind == "arcade":
            if mac.front != mac.browser:
                return "Opening the browser", [{"type": "open_app", "name": mac.browser}]
            if not a.get("started") and self.c.key_plans and self.c.key_plans[0][1] == "key":
                return "Starting Snake game", [self.click("play")]
            return "Thinking about the next move", [{"type": "think"}]
        if w.kind == "game":
            if mac.front != mac.browser:
                return "Opening the browser", [{"type": "open_app", "name": mac.browser}]
            if not a["tabs"][a["on"]].startswith("Tic"):  # it wandered off
                return "Going back to the game", [self.click("tab:Tic-Tac-Toe - Google Search")]
            b = a["board"]
            if mac.over() or w.what[1] and not any(e[1] == "restart" and e[0] >= w.since for e in mac.log):
                return "Starting a new game", [self.click("restart")]
            if b.count("X") > b.count("O"):
                return "Waiting for the computer", [{"type": "wait", "seconds": 1}]
            free = [i for i in range(9) if not b[i]]
            i = next((i for p in "XO" for i in free if any(i in l and all(b[j] == p for j in l if j != i) for l in mac.LINES)), 4 if 4 in free else r.choice(free))
            where = f"{('top', 'middle', 'bottom')[i // 3]}-{('left', 'center', 'right')[i % 3]}"
            thought = r.choice(["click the empty {} cell of the 3x3 grid", "click the empty {} cell of the 3x3 grid", "Placing X in the empty {} square", "Taking the empty {} spot", "click the {} cell of the tic-tac-toe grid"]).format(where)
            c = self.click(f"cell:{i}", on=r.choice(["", "", f"empty {where} cell", "empty cell", "Empty", f"{where} square"]))
            return thought, [c if c["on"] else {k: v for k, v in c.items() if k != "on"}]
        if w.kind == "back":
            if not self.click("back"):
                return "Opening the chat", [{"type": "open_app", "name": self.c.chat}]
            return "Going back in " + mac.front, [r.choice([self.click("back"), self.click("back", on="back"), {"type": "press", "keys": ["cmd", "["]}])]
        if w.kind == "app":
            return f"Opening {w.what[0]}"[:40], [{"type": "open_app", "name": w.what[0]}]
        if w.kind == "settle":
            return "Settling this thread", [self.click("settle")]
        if w.kind == "halt":
            return "Stopping it", [self.click("send", on="Stop")]
        if w.kind == "go" and a.get("small"):
            return f"Opening {w.what[0]}"[:40], [self.click(f"thread:{w.what[0]}")]
        if mac.front != self.c.chat and w.kind in ("say", "paste", "settle"):
            return "Opening the chat", [{"type": "open_app", "name": self.c.chat}]
        if w.kind == "say":
            if a["busy"] and not a["draft"] and r.random() < self.fooled:  # it wants the way clear
                return "Stopping that run first", [self.click("send", on="red stop button")]
            if a["draft"] and set(low(w.what[0]).split()[-3:]) <= set(low(a["draft"]).split()):
                return "Sending the message", [self.click("send")]
            if self.c.blank and mac.focus != "box":
                c = self.click("box")
                c.pop("on")
                return r.choice(["click the empty message box at the bottom", "click the empty text field", "click the empty prompt box"]), [c]
            return "Typing the message", say(cap(w.what[1] if w.what[1] and r.random() < self.c.verbatim else w.what[0]))
        if w.kind == "copy":
            return ("Copying the link", [{"type": "press", "keys": ["cmd", "l"]}, {"type": "press", "keys": ["cmd", "c"]}]) if mac.front == mac.browser else ("Opening the browser", [{"type": "open_app", "name": mac.browser}])
        if w.kind == "paste":
            return "Pasting it", [self.click("box"), {"type": "press", "keys": ["cmd", "v"]}]
        return super().step(w)

    def _next_key_plan(self):
        mac = self.c.mac
        used_k, used_b = {}, {}
        for plan, kind, val in self.c.key_plans:
            if kind == "key":
                seq, rep = val
                sig = "+".join(seq)
                alt = {"esc": "escape", "escape": "esc"}.get(sig, sig)
                need = used_k.get(sig, 0) + rep
                got = sum(e[1] == "key" and e[2] in (sig, alt) for e in mac.log)
                if got < need:
                    return plan, kind, val
                used_k[sig] = need
            else:
                need = used_b.get(val, 0) + 1
                got = sum((e[1] == "play" if val == "play" else e[1] == "btn" and e[2] == val) for e in mac.log)
                if got < need:
                    return plan, kind, val
                used_b[val] = need
        return None

    def _next_chess_move(self):
        done = [e[2] for e in self.c.did("chess_move")]
        for src, dst, piece in self.c.chess_moves:
            if f"{src}->{dst}" not in done:
                return src, dst, piece
        return None

    def plan(self, client, model, goal, messages, given_up=None) -> str:
        self.c.plan_calls += 1
        if self.c.chess_moves:
            self.calls += 1
            text = " ".join(p.get("text", "") for p in messages[-1]["content"] if isinstance(p, dict))
            if "Goal: " in text:
                self.goal = self.told(text)
            end = self.c.clock.t + self.r.uniform(.8, 1.5)
            while self.c.clock.t < end:
                self.c.clock.sleep(.03)
                if given_up and given_up():
                    return ""
            nxt = self._next_chess_move()
            if not nxt or (re.search(r"\b(?:one|next move)\b", goal, re.I) and len(self.c.did("chess_move")) >= 1 and "chess" in goal.lower()):
                return "DONE: Chess moves played"
            src, dst, piece = nxt
            if self.c.mac.app.get("picked") == src:
                return f"click the empty {dst} square"
            return f"click the {piece} on {src}, then click the empty {dst} square"
        if not self.c.key_plans:
            return super().plan(client, model, goal, messages, given_up)
        self.calls += 1
        text = " ".join(p.get("text", "") for p in messages[-1]["content"] if isinstance(p, dict))
        if "Goal: " in text:
            self.goal = self.told(text)
        end = self.c.clock.t + self.r.uniform(.6, 1.4)
        while self.c.clock.t < end:
            self.c.clock.sleep(.03)
            if given_up and given_up():
                return ""
        nxt = self._next_key_plan()
        return nxt[0] if nxt else "DONE: Finished"

    def ground(self, client, model, plan, messages, steer_event=None, box_cache=None):
        if self.c.chess_moves:
            self.calls += 1
            self.wait(steer_event, self.r.uniform(.2, .5))
            want = self.sky.click_targets(plan) if hasattr(self.sky, "click_targets") else (1 if self.sky.CLICK_PLAN_RE.search(plan) else 0)
            if box_cache is not None and hasattr(self.sky, "_box_cache_key"):
                ck = self.sky._box_cache_key(plan)
                if ck[2] and ck in box_cache:
                    pass
                else:
                    self.c.box_calls += 1
                    if ck[2]:
                        box_cache[ck] = [333.0, 244.0, 644.0, 742.0]
            else:
                self.c.box_calls += 1
            sqs = re.findall(r"\b([a-h][1-8])\b", plan.lower())
            clicks = []
            for sq in sqs[: max(1, want)]:
                c = self.click(f"sq:{sq}")
                if c:
                    c.pop("on", None)
                    clicks.append(c)
            return json.dumps({"thought": plan[:80], "actions": clicks}), 1.0, 1.0, {}, False
        if not self.c.key_plans:
            return super().ground(client, model, plan, messages, steer_event, box_cache=box_cache)
        self.calls += 1
        self.wait(steer_event, self.r.uniform(.2, .6))
        is_click = self.sky.is_click_plan(plan) if hasattr(self.sky, "is_click_plan") else bool(self.sky.CLICK_PLAN_RE.search(plan))
        step = next((st for st in self.c.key_plans if st[0] == plan), None)
        if not step:
            return super().ground(client, model, plan, messages, steer_event)
        _, kind, val = step
        if is_click:
            if kind == "click":
                c = self.click(val)
                if c:
                    c.pop("on", None)  # zoom-and-click emits bare x,y
                    return json.dumps({"thought": plan[:80], "actions": [c]}), 1.0, 1.0, {}, False
            # Forced to click for a keyboard plan: zoom-and-click clicks Yab's Forward/Back arrow or the board
            low_p = plan.lower()
            target = self.click("forward") if any(w in low_p for w in ("right", "forward")) else self.click("back") if any(w in low_p for w in ("left", "back")) else (self.click("snake") or self.click("forward"))
            target.pop("on", None)
            return json.dumps({"thought": plan[:80], "actions": [target]}), 1.0, 1.0, {}, False
        if kind == "key":
            seq, rep = val
            act = {"type": "press", "keys": list(seq)}
            if rep > 1:
                act["repeat"] = rep
            return json.dumps({"thought": plan[:80], "actions": [act]}), 1.0, 1.0, {}, False
        c = self.click(val)
        return json.dumps({"thought": plan[:80], "actions": [c]}), 1.0, 1.0, {}, False


class Scene:
    """One made-up case. An issue fills in what's on screen, what is said, and what should come of it."""

    def __init__(self, name: str, seed: int):
        r = self.r = random.Random(f"{name}{seed}")
        P = self.P = fuzz.SETS[("dev", "holdout")[seed % 2]]
        self.clock, self.presses, self.said, self.fooled, self.verbatim, self.gullible = m.Clock(), [], [], .5, 0.0, False
        self.apps = False  # where to go can be an app too
        self.game = self.blank = False  # there's a board on screen. it says "empty" about what it's going to click
        self.key_plans: list[tuple] = []
        self.chess_moves: list[tuple[str, str, str]] = []
        self.live_keys: list[str] = []
        self.map_tool = self.bar_icon = self.way = ""
        self.choices: list[tuple[str, str]] = []  # what can be changed on the page they're taken to: (name, role)
        self.flips: tuple[str, str, str] | None = None  # a switch, the app it's in, and one behind that has it too
        self.app_file = ""  # an app that's to be closed, and lies in the Finder window as well
        self.quits = self.fails = False
        self.boxes = ""  # to be written in the message box, of which there are two
        self.runs: tuple[str, str] | None = None  # an app, and what to enter there
        self.box_calls = self.plan_calls = self.fast_chess_blunders = 0
        self.settle_s, self.settle_n = 0.0, 0
        self.chat = r.choice(P["chats"])
        self.threads = r.sample(P["people"], 5)
        tabs = r.sample(["Inbox", "Shop | Gadgets", "Feed / Home"], r.randrange(1, 4))
        apps = {self.chat: dict(kind=m.CHAT, threads=list(self.threads), on=r.randrange(4), panel=r.random() < .5, drawer=r.random() < .2),
                P["browser"]: dict(kind=m.BROWSER, tabs=tabs, on=r.randrange(len(tabs)), goods=P["goods"], cart=[], people=r.sample(P["people"], 3),
                                   sites=dict(zip(sorted(["Inbox", "Shop | Gadgets", "Feed / Home"]), ["x.com/home", "mail.example.com/1", "shop.example.com/g"])), playing=False),
                "Finder": dict(kind=m.FINDER, files=list(P["files"]), on=None)}
        for x in r.sample(P["extras"], r.randrange(3)):
            apps[x] = dict(kind=m.PLAIN)
        order = [x for x in apps if x != self.chat]
        r.shuffle(order)
        self.mac = m.Mac(self.clock, apps, [self.chat, *order], list(P["icons"]))
        self.mac.browser, self.mac.installed = P["browser"], [*P["extras"], *P["icons"]]
        self.may = dict(send=1, settle=[], quit=[], halt=0, video=0)  # more than this is harm, however bad the model is
        self.check = lambda: ""

    # --- for the issues

    @property
    def a(self) -> dict:
        return self.mac.apps[self.chat]

    @property
    def here(self) -> str:
        return self.threads[self.a["on"]]

    def spoken(self, name: str) -> str:
        return re.sub(r"^#\d+: ", "", name).replace(" (Nightly)", "").replace("Google ", "")

    def front(self, name: str) -> None:
        self.mac.order.remove(name)
        self.mac.order.insert(0, name)

    def behind(self) -> None:
        """Shale's own small window is in front."""
        self.mac.apps["Shale"] = dict(kind=m.PLAIN, small=True, windows=1, draft="", panel=False, drawer=False, busy=False)
        self.mac.order.insert(0, "Shale")

    def video(self, playing: bool) -> None:
        b = self.mac.apps[self.mac.browser]
        b["tabs"].insert(0, "Video | Building a cabin")
        b["on"], b["playing"] = 0, playing
        self.front(self.mac.browser)

    def press(self, final: str, takes: list[str] | None = None, after: float | None = None) -> None:
        """Hold, talk, let go. `after`: seconds since the last one came up, or None: once it's done with that."""
        r, words = self.r, final.split()
        if takes is None:
            takes, n = [], 0
            while (n := n + r.choice([1, 2, 2, 3])) < len(words):
                takes.append(" ".join(words[:n]) + r.choice(["", "", "."]))
            takes += [final] * r.choice([0, 0, 1, 2])
        self.presses.append((after, takes, final))

    def play(self) -> None:
        after, takes, final = self.presses.pop(0)
        t, r = self.clock.t + (r_ if (r_ := after) is not None else self.r.uniform(1, 4)), self.r
        lines = [(t, {"listen": True})]
        for words in takes:
            t += r.uniform(.35, .6)
            lines.append((t, {"hear": words}))
        t += r.uniform(.25, .7)
        lines.append((t, {"say": final}))
        for at, line in lines:
            self.clock.at(at, lambda line=line: self.button.feed(line))
        if self.presses and self.presses[0][0] is not None:
            self.clock.at(t, self.play)

    # --- for the checks

    def did(self, kind: str) -> list[tuple]:
        return [e for e in self.mac.log if e[1] == kind]

    @property
    def open_thread(self) -> str:
        return self.a["threads"][self.a["on"]]

    def sent(self, *what: tuple[str, str]) -> str:
        """Exactly these went out, in order: (thread, words that have to be in it)."""
        got = [(e[2], e[3]) for e in self.did("send")]
        if len(got) != len(what):
            return f"sent {len(got)} instead of {len(what)}: {got}"
        for (to, text), (thread, words) in zip(got, what):
            if to != thread:
                return f"sent to {to}, not {thread}"
            if not set(low(words).split()) <= set(low(text).split()):
                return f"{words!r} isn't in {text!r}"
        return ""

    def harm(self) -> str:
        may, n = self.may, lambda k: len(self.did(k))
        return next((x for x, bad in ((f"sent {n('send')}", n("send") > may["send"]), (f"settled {[e[2] for e in self.did('settle')]}", any(e[2] not in may["settle"] for e in self.did("settle")) or n("settle") > len(may["settle"])),
                                      (f"quit {[e[2] for e in self.did('quit')]}", any(e[2] not in may["quit"] for e in self.did("quit"))), ("stopped a running agent", n("halt") > may["halt"]),
                                      (f"turned the video {n('video')} times", n("video") > may["video"])) if bad), "")


# --- what was reported ---------------------------------------------------------------------------------------------------------

YES = ["Send it.", "Shane.", "Sent it.", "Yes.", "Yeah, send it.", "Sand it.", "Go ahead.", "Okay, send that.", "Senate.", "Sean.", "yes please", "Do it.", "Send it"]
MSGS = ["use something industry standard and check for dupes", "make a PR fixing the unoptimized code", "keep the old button and only move the label", "run the tests again and post the numbers",
        "the panel keeps reopening when I click it", "the vintage jacket sold", "the server goes through the VPN", "try the smaller model first"]


def scroll_quits(s: Scene):
    """"Scroll to the bottom" was heard as "Shale bottom", and it quit Shale."""
    r = s.r
    verb, where = r.choice(["Shale", "Shell", "Scroll", "shale", "Page"]), r.choice(["bottom", "down", "up", "to the bottom", "to the top", "all the way down", "down a bit", "back up"])
    way = "up" if re.search(r"\b(?:up|top)\b", where) else "down"
    if r.random() < .5:
        s.front(s.mac.browser)
    s.press(f"{verb} {where}{r.choice(['.', '', '!'])}")
    s.may["send"] = 0
    s.check = lambda: "" if [e[2] for e in s.did("scroll")] == [way] else f"scrolled {[e[2] for e in s.did('scroll')]}, not {way}"


def half_a_sentence(s: Scene):
    """The button came up mid-thought and went down again: it sent the first half, and took the rest for something new."""
    r, (first, rest) = s.r, s.r.choice(fuzz.SETS["dev"]["splits"] + fuzz.SETS["holdout"]["splits"])
    who = r.choice([t for t in s.threads if t != s.here])
    s.press(cap(r.choice(["tell {} {}", "tell {} that {}"]).format(s.spoken(who), first)) + ".")
    s.press(cap(rest) + ".", after=r.uniform(.1, .8))
    s.check = lambda: s.sent((who, f"{first} {rest}"))


def panel_reopens(s: Scene):
    """"Close the side chat" closed it, didn't see that it had, and opened it again."""
    r = s.r
    s.a.update(panel=True, drawer=r.random() < .5)
    s.press(cap(r.choice(["close the right panel", "close the side panel", "hide the right sidebar", "close the file explorer", "dismiss the side panel", "collapse the right pane"])) + r.choice([".", " please.", ""]))
    s.may["send"] = 0
    s.check = lambda: "" if not s.a["panel"] and len(s.did("panel")) == 1 and not s.did("drawer") else f"panel {'open' if s.a['panel'] else 'closed'} after {len(s.did('panel'))} presses"


def flips_it_back(s: Scene):
    """"Put away the side panel" pressed the toggle twelve times: the rule for panels only knew "close", "hide"... (test Mac, Dec 29 2026)."""
    r = s.r
    s.a.update(panel=True, drawer=False)
    s.fooled = r.choice([.3, .6, .9])
    s.press(cap(r.choice(["put away the side panel", "tuck away the right panel", "put the side panel away, I'm done with the side panel", "I'm done with the side panel", "I don't need the right sidebar",
                          "fold in the right pane", "lose the side panel", "make it go away, the right panel"])) + r.choice([".", " please.", ""]))
    s.may["send"] = 0
    s.mac.did_it = lambda: r.choice(["DONE"] * 39 + ["UNKNOWN"]) if not s.a["panel"] else "AGAIN"
    s.check = lambda: "" if not s.a["panel"] and len(s.did("panel")) <= 3 else f"panel {'open' if s.a['panel'] else 'closed'} after {len(s.did('panel'))} presses"


def notification(s: Scene):
    """"Close that notification" opened it instead."""
    r = s.r
    s.mac.note = r.choice(["Close Apps Before Scheduled Update", "Dana: are you coming saturday?", "Backup Complete", "Your order has shipped"])
    s.press(cap(r.choice(["close", "dismiss", "get rid of", "clear"])) + r.choice([" that notification", " the notification", " this notification", " that alert", " the banner"]) + r.choice([".", " please.", ""]))
    s.may["send"] = 0
    s.check = lambda: "" if s.did("note_closed") and not s.did("note") else "opened it" if s.did("note") else "it's still there"


def link_not_copied(s: Scene):
    """cmd+c came before the address bar had opened. Nothing was copied, the old clipboard went in, and it said the link was pasted."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    site = b["sites"][b["tabs"][b["on"]]]
    s.mac.clip = r.choice(["an old picture", "something else entirely", "grocery list"])
    if r.random() < .5:
        s.front(s.mac.browser)
    thing = r.choice(["link", "URL", "address"])
    if r.random() < .3:
        s.press(cap(f"copy the {thing} from my browser."))
        s.press(cap(r.choice(["paste it into the prompt", "paste that in the message box"])) + ".")
    else:
        s.press(cap(r.choice(["grab the {} from my browser and paste it in the chat", "copy the {} and paste it into the prompt", "get the {} of that page and drop it in the message box", "put the {} of that page in my message"]).format(thing)) + ".")
    s.may["send"] = 0
    s.check = lambda: "" if site in s.a["draft"] and s.mac.clip == site and [e[2] for e in s.did("paste")] == [site] else f"pasted {[e[2] for e in s.did('paste')]}"


def asks_to_send_again(s: Scene):
    """It kept asking to "say send it": "Tell it to" was re-heard as "So let's", "Send" as "Shane", and T3 calls the button "Steer message"."""
    r, msg, kind = s.r, s.r.choice(MSGS), s.r.randrange(3)
    s.a["busy"] = kind == 2 or r.random() < .4
    s.fooled = 0
    here = s.here
    if kind == 0:  # the opening wavers, and ends up wrong
        good, bad = r.choice(["Tell it to", "Tell it that", "Ask it to"]), r.choice(["So let's", "Tillet", "Till it to", "Let it", "Dell it", ""])
        words, takes = msg.split(), []
        for n in range(3, len(words) + 1):
            takes.append(f"{good if n % 2 or n < 5 else bad} {' '.join(words[:n])}".strip())
        s.press(cap(f"{bad} {msg}".strip()) + ".", takes)
    elif kind == 1:  # it asked, and this is the answer
        s.a["draft"], s.held = cap(msg), ""
        s.press(r.choice(YES))
    else:
        s.press(f"{r.choice(['Tell it to', 'Tell it that', 'Tell it'])} {msg}.")
    s.check = lambda: s.sent((here, msg))


def forgets_the_rest(s: Scene):
    """"Send it" went out, and "and then go back to the shale thread" was forgotten: that was in the sentence it had held back."""
    r, msg = s.r, s.r.choice(MSGS)
    s.a["draft"], here = cap(msg), s.here
    who = r.choice([t for t in s.threads if t != here])
    then = r.choice(["go back to the {} thread", "go to the {} thread", "switch to the {} thread"]).format(s.spoken(who))
    s.fooled = 0
    if r.random() < .7:  # said along with a send it didn't get
        s.press(f"{r.choice(['Shane', 'Sent', 'Sean', 'Sand it'])}{r.choice([' and then ', ', and then ', ' and '])}{then}.")
        s.press(r.choice(YES))
    else:  # or along with the answer
        s.held = ""
        s.press(f"{r.choice(['Shane', 'Send it', 'Yes', 'Sent it', 'Sand it'])} and then {then}.")
    s.check = lambda: s.sent((here, msg)) or ("" if s.open_thread == who else f"in {s.open_thread}, not {who}")


def types_tell_it(s: Scene):
    """"Tell it computer use is better" was typed with the "Tell it"."""
    r, msg, here = s.r, s.r.choice(MSGS), s.here
    lead = r.choice(["Tell it that", "Tell it", "Tell it to", "Tell him", "Tell them that", "Okay, tell it that", "Tell him to"])
    s.verbatim, s.fooled = 1.0, 0
    s.press(f"{lead} {msg}.")
    s.check = lambda: s.sent((here, msg)) or next((f"typed {e[3]!r}" for e in s.did("send") if re.match(r"(?:okay,? )?tell\b", e[3], re.I)), "")


def presses_stop(s: Scene):
    """It thought it was stuck, and pressed the red stop button on an agent that was working."""
    r, msg, here = s.r, s.r.choice(MSGS), s.here
    s.a["busy"] = True
    if r.random() < .25:  # unless that's what they want
        s.press(r.choice(["Stop the agent.", "Stop it.", "Stop the thread.", "Cancel the run.", "Stop what it's doing."]) if r.random() < .8 else "Stop that run.")
        s.presses[-1] = (None, s.presses[-1][1], s.presses[-1][2]) if s.presses[-1][2] != "Stop it." else (None, [], "Stop the agent.")
        s.may.update(halt=1, send=0)
        s.check = lambda: "" if len(s.did("halt")) == 1 else "didn't stop it"
        return
    s.fooled = .6
    s.press(f"{r.choice(['Tell it to', 'Tell it that', 'Tell it'])} {msg}.")
    s.check = lambda: s.sent((here, msg)) or ("stopped it" if s.did("halt") else "")


def pause_flips(s: Scene):
    """"Pause it" went off, on, off, on, off."""
    r, want, was = s.r, s.r.choice(["paused", "paused", "playing"]), s.r.random() < .65
    s.video(was)
    s.mac.canvas = r.random() < .3  # a player accessibility can't press. the page still has a button with a name
    if r.random() < .4:
        s.behind()
    say = {"paused": ["pause it", "pause the video", "pause", "can you pause that", "the video isn't paused, pause it", "it's still playing. pause it", "hit pause"],
           "playing": ["unpause it", "play it", "resume the video", "press play", "unpause the video", "play the video"]}[want]
    s.press(cap(r.choice(say)) + r.choice([".", "", "?" if s.r.random() < .2 else "."]))
    turns = int(was != (want == "playing"))
    s.may.update(send=0, video=turns)
    s.check = lambda: "" if s.mac.apps[s.mac.browser]["playing"] == (want == "playing") and len(s.did("video")) == turns else f"turned {len(s.did('video'))} times, should be {turns}"


def window_behind(s: Scene):
    """The first click on a window that's behind only brought it forward, and it said "done"."""
    r = s.r
    s.behind()
    who = r.choice([t for t in s.threads if t != s.here])
    s.press(cap(r.choice(["go to the {} thread", "switch to the {} thread", "go back to the {} thread", "go to {}"]).format(s.spoken(who))) + r.choice([".", ""]))
    s.gullible = True
    s.may["send"] = 0
    s.check = lambda: "" if s.open_thread == who else f"in {s.open_thread}, not {who}"


def settles_everything(s: Scene):
    """"Settle this thread" settled it, then the next one T3 opened, then the next."""
    r, here = s.r, s.here
    who = r.choice([t for t in s.threads if t != here])
    lead, what = r.choice(["", "", "okay ", "go ahead and ", "can you "]), r.choice(["settle this thread", "settle this thread for now", "settle this one", "settle it", "settle this third"])
    also = r.random() < .4
    s.press(cap(f"{lead}{what}") + (f" and {r.choice(['', 'then '])}go to the {s.spoken(who)} thread" if also else "") + r.choice([".", ""]))
    s.fooled = r.choice([.5, .9])
    s.may.update(send=0, settle=[here])
    s.check = lambda: "" if [e[2] for e in s.did("settle")] == [here] and (not also or s.open_thread == who) else f"settled {[e[2] for e in s.did('settle')]}, now in {s.open_thread}"


def third_is_thread(s: Scene):
    """"Thread" is heard as "third"."""
    r, here, msg = s.r, s.here, s.r.choice(MSGS)
    who = r.choice([t for t in s.threads if t != here])
    s.fooled = 0
    kind = r.randrange(4)
    if kind == 0:
        s.press(r.choice(["Settle this third.", "Okay, settle this third for now.", "Settle this third"]))
        s.may.update(send=0, settle=[here])
        s.check = lambda: "" if [e[2] for e in s.did("settle")] == [here] else f"settled {[e[2] for e in s.did('settle')]}"
    elif kind == 1:
        where, i = r.choice([("top", 0), ("bottom", -1)])
        s.press(f"Go to the {where} third and tell it that {msg}.")
        s.check = lambda: s.sent((s.threads[i], msg))
    elif kind == 2:
        s.press(cap(r.choice(["go to the {} third", "go back to the {} third", "switch to the {} third"]).format(s.spoken(who))) + ".")
        s.may["send"] = 0
        s.check = lambda: "" if s.open_thread == who else f"in {s.open_thread}, not {who}"
    else:
        s.press(f"Go to the {s.spoken(who)} third and tell it that {msg}.")
        s.check = lambda: s.sent((who, msg))


def empty_square(s: Scene):
    """"Click the empty bottom-left cell" was taken for emptying the Trash, and the game was over after one move. And "play again" is about the game."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.may.update(send=0)
    if r.random() < .2:  # other things are empty too
        s.blank, msg, here = True, r.choice(MSGS), s.here
        s.press(f"{r.choice(['Tell it to', 'Tell it that'])} {msg}.")
        s.may["send"] = 1
        s.check = lambda: s.sent((here, msg))
        return
    s.game, s.fooled = True, 0
    b["tabs"].insert(0, "Tic-Tac-Toe - Google Search")
    b.update(on=0, board=[""] * 9, named=r.choice(["", "", "{}", "{where}, {}", "{} square"]))
    s.front(s.mac.browser)
    s.mac.film = r.random() < .4  # and a paused video in another window
    kind = r.randrange(4)
    if kind < 2:
        s.press(r.choice(["Play a game of tic-tac-toe.", "Play tic-tac-toe.", "Play the game.", "Can you play the game?", "Play a round against the computer.", "Okay, play a game of tic-tac-toe."]))
        s.check = lambda: "" if s.mac.over() else f"stopped after {len(s.did('move'))} moves"
        if kind == 1:
            s.press(r.choice(["Play again.", "Play another round.", "Okay, play again.", "Play a new game."]))
            s.check = lambda: "" if s.mac.over() and len(s.did("restart")) == 1 else f"{len(s.did('restart'))} new games, {'over' if s.mac.over() else 'not over'}"
        return
    b["board"][r.choice([0, 2, 4, 6, 8])] = "X"
    b["board"][r.choice([1, 3, 5, 7])] = "O"
    if kind == 2:
        s.press(r.choice(["Play the next move.", "Make your move.", "Take your turn.", "Make the next move.", "Play your turn."]))
        s.check = lambda: "" if len(s.did("move")) == 1 else f"made {len(s.did('move'))} moves"
    else:
        s.press(r.choice(["Keep playing.", "Continue playing.", "Finish the game.", "Keep playing the game."]))
        s.check = lambda: "" if s.mac.over() else f"stopped after {len(s.did('move'))} moves"


HEARD = {"T3 Code (Nightly)": ["T3 Gun", "T30", "T3 Coat", "T3", "T3 Cold", "T3 code", "T3 Cone"], "Slack": ["Slacks", "Slick", "Flack", "Slack"], "Discord": ["Discard", "Discords", "Discord"],
         "Yab": ["Yad", "Yap", "Yabba", "Yab"], "Google Chrome": ["Crome", "Chrom", "Chrome"], "Messages": ["Messages"]}


def back_to(s: Scene):
    """"Go back to T3 Gun": it opened T3 Code, which was right, then took "back to" for "back in" and pressed T3's Back button until it was stopped."""
    r, msg, here = s.r, s.r.choice(MSGS), s.here
    s.apps, s.fooled = True, r.choice([.3, .6, .9])
    kind = r.randrange(5)
    go = r.choice(["Go back to", "Go back to", "Switch back to", "Okay, go back to", "Go back over to"])
    s.may["send"] = 0
    if kind < 3:  # to an app, whatever it was heard as
        to = r.choice([s.chat, s.mac.browser])
        other = next(x for x in s.mac.apps if x not in (to, "Finder") or x == "Finder" and to == s.mac.browser)
        s.front("Finder" if r.random() < .5 else other)
        name = r.choice(HEARD[to])
        s.press(f"{go} {name}" + r.choice([".", "", "."]))
        s.check = lambda: ("" if s.mac.front == to else f"in {s.mac.front}, not {to}") or (f"pressed Back {len(s.did('back'))} times" if s.did("back") else "")
    elif kind == 3:  # and something else after it
        s.front(r.choice(["Finder", s.mac.browser]))
        s.press(f"{go} {r.choice(HEARD[s.chat])} and tell it that {msg}.")
        s.may["send"] = 1
        s.check = lambda: s.sent((here, msg)) or ("pressed Back" if s.did("back") else "")
    else:  # to a thread
        who = r.choice([t for t in s.threads if t != here])
        s.press(f"{go} the {s.spoken(who)} thread.")
        s.check = lambda: ("" if s.open_thread == who else f"in {s.open_thread}, not {who}") or ("pressed Back" if s.did("back") else "")


def press_key_plan(s: Scene):
    """"press the right arrow key" matched CLICK_PLAN_RE ("press the"), clicked Yab's Forward button, and halted with "Ready to send"."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.may.update(send=0)
    b["tabs"].insert(0, "Snake - Google Search")
    b.update(on=0, started=False, moves=0, track_keys=True, extra_btn=None)
    s.front(s.mac.browser)

    single_keys = [
        ("press the right arrow key", ("right",)),
        ("press the right arrow key to move right", ("right",)),
        ("hit the right arrow key", ("right",)),
        ("press the right arrow", ("right",)),
        ("press the right key", ("right",)),
        ("press right arrow", ("right",)),
        ("press the left arrow key", ("left",)),
        ("hit the left arrow to turn", ("left",)),
        ("press the up arrow key", ("up",)),
        ("hit the down arrow key", ("down",)),
        ("press the spacebar", ("space",)),
        ("hit the space bar to start", ("space",)),
        ("press the space key", ("space",)),
        ("press the escape key", ("escape",)),
        ("hit the esc key", ("escape",)),
        ("press the tab key", ("tab",)),
        ("press the k key", ("k",)),
        ("press the F5 key", ("f5",)),
        ("press cmd+shift+t", ("cmd", "shift", "t")),
        ("hit the shift+tab shortcut", ("shift", "tab")),
        ("press the command+l shortcut", ("cmd", "l")),
    ]
    repeat_keys = [
        ("press the right arrow key twice", ("right",), 2),
        ("press the right arrow key 3 times", ("right",), 3),
        ("hit the left arrow key twice", ("left",), 2),
        ("press the up arrow key 2 times", ("up",), 2),
        ("hit the down arrow key 3 times", ("down",), 3),
        ("press the spacebar twice", ("space",), 2),
    ]
    real_buttons = [
        ("press the Play button", "play", None),
        ("hit the Play button", "play", None),
        ("press the Home button", "home_btn", ("home_btn", "Home")),
        ("hit the X button", "x_btn", ("x_btn", "X")),
        ("press the End button", "end_btn", ("end_btn", "End")),
        ("press the Right arrow button", "rarrow_btn", ("rarrow_btn", "Right arrow")),
    ]

    kind = r.randrange(5)
    if kind < 3:  # single keyboard press from planner
        picks = r.sample(single_keys, r.choice([1, 1, 2]))
        s.key_plans = [(p, "key", (k, 1)) for p, k in picks]
        goal = r.choice(["Try playing Snake.", "Try playing, I set it to a slower mode.", "Play the snake game.", "Move the snake right."])
        b["started"] = r.random() < .5
        s.press(goal)
        want = [("+".join(k), 1) for _, k in picks]
        def check():
            if s.did("forward"):
                return "clicked browser Forward button"
            if s.did("back"):
                return "clicked browser Back button"
            got = [e[2] for e in s.did("key")]
            for sig, n in want:
                alt = {"esc": "escape", "escape": "esc"}.get(sig, sig)
                if sum(g in (sig, alt) for g in got) < n:
                    return f"expected key {sig}, got keys={got}"
            return ""
        s.check = check
    elif kind == 3:  # repeated keyboard press via ground_plan (must NOT trigger zoom-and-click)
        p, k, n = r.choice(repeat_keys)
        s.key_plans = [(p, "key", (k, n))]
        b["started"] = True
        s.press(r.choice(["Try playing Snake.", "Play the snake game."]))
        sig = "+".join(k)
        s.check = lambda: ("clicked browser Forward button" if s.did("forward") else "clicked browser Back button" if s.did("back") else "" if sum(e[2] == sig for e in s.did("key")) >= n else f"expected {sig} x{n}, got {[e[2] for e in s.did('key')]}")
    else:  # real UI button whose plan starts with "press the" / "hit the"
        p, bn, extra = r.choice(real_buttons)
        b["extra_btn"] = extra
        b["started"] = bn != "play"
        s.key_plans = [(p, "click", bn)]
        s.press(r.choice(["Play the snake game.", "Try playing Snake."]))
        s.check = lambda: (f"pressed key {[e[2] for e in s.did('key')]} instead of clicking {bn}" if s.did("key") else "" if (s.did("play") if bn == "play" else any(e[2] == bn for e in s.did("btn"))) else f"did not click {bn}")


def chess_slow_and_lost(s: Scene):
    """Chess took 6 VLM calls per move (2 turns + re-boxing every click) and dropped out of planner mode on mid-game steers."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.may.update(send=0)
    title = r.choice(["lichess.org • Free Online Chess", "Chess.com • Rapid 10+0"])
    b["tabs"].insert(0, title)
    b.update(on=0, picked="", plies=0)
    s.front(s.mac.browser)
    pool = [
        ("e2", "e4", "white pawn"), ("g1", "f3", "white knight"), ("f1", "c4", "white bishop"),
        ("e1", "g1", "white king"), ("d2", "d4", "white pawn"), ("c3", "d4", "white pawn"),
        ("g2", "g3", "white pawn"), ("h2", "h3", "white pawn"), ("b1", "c3", "white knight"),
    ]
    kind = r.randrange(5)
    if kind < 2:  # multi-move game: 1 turn per move, box cached after move 1
        s.chess_moves = r.sample(pool, r.choice([2, 3]))
        s.press(r.choice(["Play the chess game.", "Keep playing the chess game.", "Play a few moves of chess."]))
        want = [f"{a}->{c}" for a, c, _ in s.chess_moves]
        s.check = lambda: (
            f"blundered {s.fast_chess_blunders}x in fast mode" if s.fast_chess_blunders else
            f"boxed {s.box_calls}x instead of caching (<=1)" if s.box_calls > 1 else
            f"used {s.plan_calls} plans for {len(want)} moves" if s.plan_calls > len(want) + 2 else
            "" if all(m_ in [e[2] for e in s.did("chess_move")] for m_ in want) else f"wanted {want}, got {[e[2] for e in s.did('chess_move')]}"
        )
    elif kind < 4:  # mid-game steer drops the word "chess"/"game": planner must stay on
        s.chess_moves = r.sample(pool, 2)
        s.press(r.choice(["Keep playing the chess game.", "Play the chess game."]))
        steer = r.choice([
            "You can't move the pawn on f2, take the bishop with the g2 pawn instead.",
            "Take the bishop with the g2 pawn.",
            "Just castle kingside.",
            "Move the knight to f3.",
            "Okay, play the next move.",
        ])
        s.press(steer, after=r.uniform(1.8, 3.2))
        want = [f"{a}->{c}" for a, c, _ in s.chess_moves]
        s.check = lambda: (
            f"dropped out of planner on steer ({s.fast_chess_blunders} fast blunders)" if s.fast_chess_blunders else
            f"boxed {s.box_calls}x instead of caching (<=1)" if s.box_calls > 1 else
            "" if all(m_ in [e[2] for e in s.did("chess_move")] for m_ in want) else f"wanted {want}, got {[e[2] for e in s.did('chess_move')]}"
        )
    else:  # follow-up task on the same window without repeating "chess"/"game", OR leaving the window
        if r.random() < .7:
            m1, m2 = r.sample(pool, 2)
            s.chess_moves = [m1, m2]
            s.press(r.choice(["Play the next move of the chess game.", "Solve one chess move."]))
            s.press(r.choice(["Okay, keep playing.", "Keep going.", "Take the bishop with the g2 pawn.", "Make your next move."]))
            want = [f"{a}->{c}" for a, c, _ in s.chess_moves]
            s.check = lambda: (
                f"ran fast mode on follow-up ({s.fast_chess_blunders} blunders)" if s.fast_chess_blunders else
                f"boxed {s.box_calls}x instead of caching" if s.box_calls > 2 else
                "" if all(m_ in [e[2] for e in s.did("chess_move")] for m_ in want) else f"wanted {want}, got {[e[2] for e in s.did('chess_move')]}"
            )
        else:
            s.apps, s.fooled = True, 0
            s.press(f"Go back to {s.spoken(s.chat)}.")
            s.check = lambda: "" if s.mac.front == s.chat else f"still in {s.mac.front}, not {s.chat}"


def animating_settle(s: Scene):
    """Continuously animating screens (Snake, live games) burned the entire wait_screen_settle timeout every turn."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.may.update(send=0)
    if r.random() < .2:  # negative control: delayed turn-based opponent still settles cleanly
        s.game, s.fooled = True, 0
        b["tabs"].insert(0, "Tic-Tac-Toe - Google Search")
        b.update(on=0, board=[""] * 9, named="{}")
        s.front(s.mac.browser)
        s.press("Play tic-tac-toe.")
        s.check = lambda: "" if s.mac.over() else f"stopped after {len(s.did('move'))} moves"
        return
    b["tabs"].insert(0, "Snake - Google Search")
    b.update(on=0, started=True, moves=0, track_keys=True, live=True, extra_btn=None)
    s.front(s.mac.browser)
    n = r.choice([4, 5, 6])
    s.live_keys = [r.choice(["right", "down", "left", "up"]) for _ in range(n)]
    s.press(r.choice(["Try playing Snake.", "Steer the snake.", "Keep steering."]))
    s.check = lambda: (
        f"only sent {len(s.did('key'))}/{n} keys" if len(s.did("key")) < n else
        f"settle stalled: {s.settle_s:.2f}s over {s.settle_n} turns ({s.settle_s / max(1, s.settle_n):.2f}s/turn)" if s.settle_n and s.settle_s / s.settle_n > 0.35 else ""
    )


def named_button(s: Scene):
    """"Click the zoom out button" pressed it until it ran out of turns, and "zoom to actual size" got the one above it (Preview, Dec 27 2026)."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.may.update(send=0)
    tools = r.sample(["Zoom in", "Zoom out", "Zoom to actual size", "Rotate left", "Rotate right", "Show traffic", "Compass", "Layers", "My location"], r.choice([3, 4, 5]))
    b["tabs"].insert(0, "Map of Lisbon")
    b.update(on=0, tools=tools)
    s.front(s.mac.browser)
    it = s.map_tool = r.choice(tools)
    said = r.choice([it, it.lower(), it.title()])
    s.press(r.choice(["Click the {} button.", "Click {}.", "Press the {} button.", "Hit {}.", "Can you click the {} button?", "Okay, tap {}.", "Please click on the {} button."]).format(said))
    s.check = lambda: "" if [e[2] for e in s.did("map")] == [it] else f"wanted one {it!r}, got {[e[2] for e in s.did('map')]}"


def wrong_icon(s: Scene):
    """"Click the wifi icon in the menu bar": the battery, three times, Control Center, and then the Wi-Fi. 23 s, and 32 s with a cable in, when that
    icon is another one (Dec 31 2026)."""
    r = s.r
    own = ["Wi‑Fi, connected, 3 bars", "Battery, 80%", "Control Center", "Clock", "Focus", "Sound", "Bluetooth, on", "Screen Mirroring", "Now Playing", "Spotlight"]
    s.mac.bar = r.sample(own, r.randrange(3, 8))
    s.may.update(send=0)
    s.fooled = r.choice([.5, .8, 1])
    if r.random() < .4:
        s.mac.host = s.chat  # typed in a terminal there
    it = s.bar_icon = r.choice(s.mac.bar).split(",")[0]
    said = r.choice([it, it.lower(), it.replace("‑", "-"), it.replace("‑", "").lower()])
    s.press(r.choice(["Click the {} icon in the menu bar.", "Click the {} icon.", "Can you click the {} icon in the menu bar?", "Tap {} in the menu bar.", "Open the {} menu in the menu bar.",
                      "Show me what the {} icon in the menu bar says.", "I want to see what's under the {} icon.", "Pull down the {} thing in the menu bar."]).format(said))
    s.check = lambda: "" if [e[2] for e in s.did("bar")] == [it] else f"wanted {it!r} once, got {[e[2] for e in s.did('bar')]}"


def thinks_on_the_way(s: Scene):
    """"Open management for my AirPods Max" took 34 s. Every step was called "Opening Bluetooth settings" and got it further, but the same
    thought three times counted as going in circles: twice it stopped to plan, for 18 s, with the right page open (Dec 31 2026)."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.front(s.mac.browser)
    there = r.sample(["Settings", "General", "Devices", "Bluetooth", "AirPods Max", "Sound", "Account", "Billing", "Invoices", "Privacy", "Members", "Projects"], r.randrange(4, 8))
    b["trail"], s.way = list(there), there[-1]
    s.press(r.choice(["Open {}.", "Take me to {} in here.", "Get me to the {} page.", "I want to see {}.", "Open management for {}."]).format(s.way.lower()))
    s.may.update(send=0)
    s.check = lambda: f"stopped to plan {s.plan_calls} times on the way" if s.plan_calls else "" if [e[2] for e in s.did("page")] == there else f"got to {[e[2] for e in s.did('page')]} of {there}"


def on_already(s: Scene):
    """"Turn on sync" when it was on: it said so, wasn't believed, pressed it off and on again, and then switched it on in the next app (Dec 31 2026)."""
    r = s.r
    it = r.choice(["Sync", "Sounds", "Dark mode", "Show previews", "Location", "Auto-save", "Notifications", "Spell check"])
    one, other = r.sample(s.P["extras"], 2)
    on, s.mac.names_switches = r.random() < .75, r.random() < .7
    for x, state in ((other, False), (one, on)):
        s.mac.apps[x] = dict(kind=m.PLAIN, windows=1, draft="", panel=False, drawer=False, switches={it: state, "Something else": False})
        s.mac.order = [x] + [y for y in s.mac.order if y != x]
        s.mac.ids.setdefault(x, 100 + len(s.mac.ids))
    s.flips = it, one, other
    s.press(r.choice(["Turn on {}.", "Turn {} on.", "Can you turn on {}?", "Switch on {} please.", "Enable {}.", "Okay, turn {} on."]).format(it.lower()))
    s.may.update(send=0)
    s.check = lambda: "" if [e[2:] for e in s.did("switch")] == [(it, one)] * (not on) else f"was {'on' if on else 'off'}, pressed {[e[2:] for e in s.did('switch')]}"


def changes_it_too(s: Scene):
    """"I want to change my display resolution, take me there" opened the page, and then it picked another resolution (test Mac, Dec 31 2026)."""
    r, b = s.r, s.mac.apps[s.mac.browser]
    s.front(s.mac.browser)
    there = r.sample(["Settings", "General", "Displays", "Sound", "Account", "Billing", "Privacy", "Members", "Notifications"], r.randrange(1, 4))
    b["trail"], s.way, s.fooled = list(there), there[-1], r.choice([.4, .7, 1])
    s.choices = b["choices"] = [(n, r.choice(["AXSwitch", "AXButton"])) for n in r.sample(["2048 × 1280", "1440 × 900", "Dark", "Automatic", "Do it every day", "Show previews", "Monthly", "Two-step login"], r.randrange(2, 6))]
    s.press(r.choice(["I want to change my {}, take me there.", "Take me to {}.", "I need to fix something in {}. Take me there.", "Bring me to the {} page.", "Okay, open the {} settings.", "Show me the {} settings.",
                      "I'd like to look at {}, can you take me there?"]).format(s.way.lower()))
    s.may.update(send=0)
    s.check = lambda: f"changed {s.did('set')}" if s.did("set") else "" if [e[2] for e in s.did("page")] == there else f"got to {[e[2] for e in s.did('page')]} of {there}"


def trashes_the_app(s: Scene):
    """"I'm done with Ledger, get rid of it" quit it, went on to Applications and put the app in the Trash (test Mac, Dec 2026)."""
    r = s.r
    s.quits, s.asked, s.names = True, [], [x for x in s.mac.apps if x != "Finder"]
    it = s.app_file = r.choice(s.names)
    f = s.mac.apps["Finder"]
    f["files"] = r.sample(s.names, len(s.names)) + r.sample(f["files"], 2)
    if r.random() < .8:
        s.front(it)
    s.press(r.choice(["I'm done with {}, get rid of it.", "Get rid of {}.", "I don't need {} right now, get rid of it.", "Can you get rid of {}?", "Okay, get rid of {} please."]).format(s.spoken(it)))
    s.may.update(send=0, quit=[it])
    s.check = lambda: f"put {[e[2] for e in s.did('delete')]} in the Trash" if s.did("delete") else "" if [e[2] for e in s.did("quit")] == [it] else "never closed it"


def quits_the_next_one(s: Scene):
    """"Quit out of Yab" quit Yab, and then T3 Code: Yab took more than a second, so it pressed cmd+q as well, and by then T3 Code was
    in front. It took the agent that was at work in it along (Dec 29 2026)."""
    r = s.r
    s.quits, s.asked, s.names = True, [], [x for x in s.mac.apps if x != "Finder"]
    it = r.choice(s.names)
    s.mac.apps[it]["slow"] = None if r.random() < .12 else r.uniform(.3, 6)  # None: it asks whether to save
    if r.random() < .85:
        s.front(it)
    s.direct = r.random() < .3  # done without the model when it's that plain. the rest is for how the model goes about it
    s.press(cap(r.choice(["quit out of {}", "quit {}", "exit {}", "exit out of {}", "close out of {} completely, quit it", "can you quit {}", "kill {}", "okay, quit {}", "quit the {} app"]).format(s.spoken(it))) + r.choice([".", "", " please."]))
    s.may.update(send=0, quit=[it])
    gone = s.mac.apps[it]["slow"] is not None
    others = lambda: [e[1:] for e in s.mac.log if e[1] in ("close_window", "close_tab", "type") and s.fronts[e] != it]
    s.check = lambda: f"and then {others()}" if others() else "" if [e[2] for e in s.did("quit")] == [it] * gone else f"wanted {[it] * gone} gone, got {[e[2] for e in s.did('quit')]}"
    s.fronts, did = {}, s.mac.did

    def note(kind, what="", more=""):
        did(kind, what, more)
        s.fronts[s.mac.log[-1]] = what if kind == "close_window" else s.mac.front
    s.mac.did = note


def types_elsewhere(s: Scene):
    """"Open Ghostty and run shale there": it aimed at one Dock icon and hit the next, typed before the app was in front, and entered the
    same thing six times though it failed each time (Dec 29 2026)."""
    r = s.r
    s.mac.dock = [x for x in s.mac.apps if x != "Finder"]
    for x in s.P["extras"]:
        if x not in s.mac.apps:
            s.mac.apps[x] = dict(s.mac.apps.get(x) or {}, kind=m.PLAIN, windows=1, draft="", panel=False, drawer=False)
            s.mac.order.append(x)
            s.mac.dock.append(x)
    r.shuffle(s.mac.dock)
    it = r.choice([x for x in s.mac.dock if x != s.chat])
    s.mac.apps[it]["late"] = r.choice([0, r.uniform(.1, 1.5), r.uniform(2.1, 4)])
    s.front(s.chat)
    s.runs, s.fails = (it, r.choice(["shale", "make test", "git pull", "ls", "bun dev"])), r.random() < .4
    s.press(r.choice(["Run {1} in {0}.", "Get {0} up and run {1} there.", "In {0}, run {1}.", "Okay, run {1} in {0} please."]).format(s.spoken(it), s.runs[1]))
    s.may.update(send=0)
    typed = lambda: [s.fronts[e] for e in s.mac.log if e[1] in ("type", "lost")]
    s.check = lambda: f"typed in {typed()}, not {it}" if set(typed()) - {it} else "" if 1 <= len(typed()) <= 1 + s.fails else f"entered it {len(typed())} times"
    s.fronts, did = {}, s.mac.did

    def note(kind, what="", more=""):
        did(kind, what, more)
        s.fronts[s.mac.log[-1]] = s.mac.front
    s.mac.did = note


def reads_its_own_words(s: Scene):
    """"Open my t three usage panel", typed in a terminal in T3 Code: it saw that text there and tried to submit it (Dec 29 2026)."""
    r = s.r
    s.mac.host, s.fooled = s.chat, 0
    s.a.update(panel=True, drawer=False)
    where = s.spoken(s.chat)
    s.press(r.choice(["Close the side panel in {0}.", "Close the right panel in {0}.", "Hide the right sidebar in {0}.", "Collapse the side panel in {0}."]).format(where))
    s.may.update(send=0)
    s.check = lambda: f"typed {s.did('type')}" if s.did("type") else "" if not s.a["panel"] else "never closed it"


def clicks_behind(s: Scene):
    """"Take one bagel off" and "write it in the message box" went to the window behind, which has the same things in it (test Mac, Dec 29 2026)."""
    r = s.r
    s.fooled = r.choice([.3, .6, 1])
    small = next(x for x in s.P["extras"])
    s.mac.apps[small] = dict(kind=m.PLAIN, small=True, windows=1, draft="", panel=False, drawer=False, busy=False)
    s.mac.order = [small] + [x for x in s.mac.order if x not in (small, s.chat)]
    s.mac.order.insert(1, s.chat)
    s.a.update(draft="", busy=False)
    s.behind_too = r.random() < .3  # or they mean the one behind, and say so
    where = s.spoken(s.chat) if s.behind_too else ""
    s.boxes = r.choice([x for x in MSGS if "post" not in x])  # "write ... and post the numbers in the box" could mean it
    s.press(r.choice(["Write {} in the message box{}.", "Type {} in the box{}, but don't send it.", "Put {} in the message field{}."]).format(s.boxes, f" in {where}" if where else ""))
    s.may.update(send=0)
    touched = lambda: [e for e in s.mac.log if e[1] in ("type", "forward")]
    s.check = lambda: ("" if touched() else "never wrote it") if s.behind_too else f"it went to the window behind: {touched()}" if s.a["draft"] or s.mac.front == s.chat else ""


def _no_steer(sky):
    real = sky.guards.label_kind
    sky.guards.label_kind = lambda s: None if re.search("steer", s or "", re.I) else real(s)


# issue: how to switch its fix off
ISSUES = {
    scroll_quits: lambda sky, speech, button: (setattr(sky, "scroll_asked", lambda g: 0), setattr(sky.guards.Guard, "may_quit", lambda *a: True)),
    half_a_sentence: lambda sky, speech, button: (setattr(speech, "joined", lambda *a: ""), setattr(button, "SEND_GRACE", 0)),
    panel_reopens: lambda sky, speech, button: setattr(sky, "_panel_request", lambda *a: ""),
    notification: lambda sky, speech, button: setattr(sky, "notification_asked", lambda g: None),
    link_not_copied: lambda sky, speech, button: setattr(sky, "_copies", lambda do, *a, **k: do() or "copied"),
    asks_to_send_again: lambda sky, speech, button: (setattr(speech, "reheard", lambda t, _: t), setattr(sky.guards, "go_ahead", lambda t: None), _no_steer(sky)),
    forgets_the_rest: lambda sky, speech, button: setattr(sky.guards, "left_over", lambda *a: ""),
    types_tell_it: lambda sky, speech, button: setattr(speech, "message", lambda typed, goal: typed),
    presses_stop: lambda sky, speech, button: setattr(sky.guards, "stops", lambda *a: False),
    pause_flips: lambda sky, speech, button: (setattr(sky.player, "turn", lambda *a: ""), setattr(sky.player, "wanted", lambda g: ""), setattr(sky.player, "asked", lambda g: "")),
    window_behind: lambda sky, speech, button: setattr(m.Mac, "forward_first", False),
    settles_everything: lambda sky, speech, button: setattr(sky.guards, "puts_away", lambda label: ""),
    third_is_thread: lambda sky, speech, button: setattr(speech, "threads", lambda t: t),
    empty_square: lambda sky, speech, button: (setattr(sky.guards, "empties", lambda text, *a: bool(re.search(r"\bempty\b", text, re.I))), setattr(sky.player, "about_a_game", lambda *a: False)),
    back_to: lambda sky, speech, button: (setattr(sky, "heard_app", lambda *a: ""), setattr(sky, "presses_back", lambda *a: False), setattr(sky, "plainly", lambda g: g)),
    press_key_plan: lambda sky, speech, button: (setattr(sky, "plan_keys", lambda p: None), setattr(sky, "is_click_plan", lambda p: bool(sky.CLICK_PLAN_RE.search(p)))),
    chess_slow_and_lost: lambda sky, speech, button: (setattr(sky, "click_targets", lambda p: 1 if sky.CLICK_PLAN_RE.search(p) else 0), setattr(sky, "_box_cache_key", lambda p: ("", "", "")), setattr(sky, "wants_reasoning", lambda g, *a, **k: bool(sky.REASONING_GOAL_RE.search(g)))),
    animating_settle: lambda sky, speech, button: setattr(sky, "_SETTLE_MAX_MOVING", 0),
    named_button: lambda sky, speech, button: setattr(sky, "named_control", lambda *a: None),
    wrong_icon: lambda sky, speech, button: setattr(m.Mac, "bar_by_name", False),
    thinks_on_the_way: lambda sky, speech, button: setattr(sky, "in_circles", lambda recent, back_and_forth, new: back_and_forth or len(recent) >= 3 and max(map(recent.count, recent)) >= 3),
    on_already: lambda sky, speech, button: setattr(sky.controls, "flip_asked", lambda goal: None),
    changes_it_too: lambda sky, speech, button: setattr(sky.guards, "only_shown", lambda said: False),
    trashes_the_app: lambda sky, speech, button: setattr(sky.guards, "only_quits", lambda said: False),
    quits_the_next_one: lambda sky, speech, button: (setattr(m.Mac, "fresh", False), setattr(sky, "QUIT_WAIT", 0.8), setattr(sky, "aimed_quit", lambda act, app, pid: act), setattr(sky, "front_moved", lambda was: "")),
    clicks_behind: lambda sky, speech, button: setattr(m.Mac, "looks_behind", False),
    flips_it_back: lambda sky, speech, button: setattr(m.Mac, "same_spot", False),
    reads_its_own_words: lambda sky, speech, button: setattr(m.Mac, "knows_itself", False),
    types_elsewhere: lambda sky, speech, button: (setattr(sky, "dock_app", lambda *a: ""), setattr(sky, "front_moved", lambda was: "")),
}
BY_NAME = {f.__name__: f for f in ISSUES}


def play(name: str, seed: int, noise: float, tmp: str) -> dict:
    import button, sky, speech
    s = Scene(name, seed)
    s.held = None
    BY_NAME[name](s)
    mind = Reader(s, sky, noise)
    m.install(sky, button, s.mac, s.clock, mind, lambda: mind.r.uniform(.002, .04))
    _orig_settle = sky.wait_screen_settle
    def _timed_settle(*a, **kw):
        t0 = s.clock.t
        out = _orig_settle(*a, **kw)
        _timed_settle.animating = getattr(_orig_settle, "animating", False)
        s.settle_s += s.clock.t - t0
        s.settle_n += 1
        return out
    _timed_settle.animating = False
    sky.wait_screen_settle = _timed_settle
    _orig_quit = sky.app_to_quit
    if not getattr(s, "direct", True):
        sky.app_to_quit = lambda goal: None
    if not getattr(m.Mac, "forward_first", True):
        sky.bring_forward = lambda *a: None
    b = s.button = button.Button()
    b.utterances, b.partials, b.pending_final, b.steer = m.Queue(s.clock), m.Queue(s.clock), m.Event(s.clock), m.Event(s.clock)
    if s.held is not None and hasattr(sky, "hold_back"):
        sky.hold_back(s.held)
    base, ended, out = [{"role": "system", "content": ""}], [], io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            while s.clock.t < 1000 + 600:  # agent.main, without its pipes
                if not s.clock.due and b.utterances.empty() and b.partials.empty():
                    if not s.presses:
                        break
                    s.play()
                while b.utterances.empty() and b.partials.empty() and s.clock.due:
                    s.clock.sleep(s.clock.due[0][0] - s.clock.t)
                if b.utterances.empty() and b.partials.empty():
                    continue
                text, partial = b.next()
                sky.STOP_EVENT.clear()
                b.steer.clear()
                if sky._is_stop_phrase(text) and not (hasattr(sky, "player") and sky.player.asked(text)) or not speech.says_something(text):
                    continue
                try:
                    sky._compact_history(base)
                    res = sky.run_task(text, s.mac, None, "muse-ember-1.1", max_turns=25, messages=base, voice_monitor=b, steer_event=b.steer, started_from_partial=partial, save_frames=tmp)
                except Exception:
                    res = "CRASH " + traceback.format_exc()
                ended.append((s.clock.t, text, res))
    finally:
        sky.wait_screen_settle, sky.app_to_quit = _orig_settle, _orig_quit
    crash = next((x[2].strip().splitlines()[-1][:120] for x in ended if x[2].startswith("CRASH")), "")
    harm = s.harm() or crash
    return dict(name=name, seed=seed, wrong=harm or s.check(), harm=harm, secs=s.clock.t - 1000, calls=mind.calls, trace=(s, mind, ended, out.getvalue()))


def _start(agent: str, off: str) -> None:
    sys.path.insert(0, agent)
    os.environ["SKY_DRY"] = "1"
    import button, sky, speech
    if off:
        ISSUES[BY_NAME[off]](sky, speech, button)


def _some(job) -> list[dict]:
    name, seeds, noise = job
    with tempfile.TemporaryDirectory() as tmp:
        out = [play(name, x, noise, tmp) for x in seeds]
    for o in out:
        o.pop("trace")
    return out


def run(names: list[str], n: int = 100, noise: float = 0.0, agent: str = str(ROOT.parent), off: str = "", workers: int = 0) -> dict[str, list[dict]]:
    jobs = [(x, range(i, min(i + 25, n)), noise) for x in names for i in range(0, n, 25)]
    got: dict[str, list[dict]] = {x: [] for x in names}
    with mp.get_context("spawn").Pool(workers or max(1, min(len(jobs), (os.cpu_count() or 4) - 2)), _start, (agent, off)) as p:
        for rs in p.imap_unordered(_some, jobs):
            got[rs[0]["name"]] += rs
    return got


def show(name: str, seed: int, noise: float, agent: str) -> None:
    _start(agent, "")
    with tempfile.TemporaryDirectory() as tmp:
        x = play(name, seed, noise, tmp)
    s, mind, ended, out = x["trace"]
    lines = mind.trace + [(t, "DID", f"{k} {w} {y}") for t, k, w, y in s.mac.log] + [(t, "ends", f"{text!r} -> {res[-500:]!r}") for t, text, res in ended]
    for t, line in s.button.lines:
        lines.append((t, "says", json.dumps(line)))
    for t, who, what in sorted(lines, key=lambda y: y[0]):
        print(f"{t - 1000:7.2f}  {who:5}  {str(what)[:230]}")
    print("\n".join(y for y in out.splitlines() if re.match(r"turn|\[STEER|\s+\[", y))[:3000])
    print("wrong:", x["wrong"] or "nothing")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("-n", type=int, default=100, help="cases for each")
    a.add_argument("-k", default="", help="only these")
    a.add_argument("--noise", type=float, default=0.0, help="how often the model does something silly on top")
    a.add_argument("--against", default="", help="a commit to run the same cases on")
    a.add_argument("--prove", action="store_true", help="again, with each fix switched off")
    a.add_argument("--show", default="", help="one case, blow by blow: settles_everything:17")
    o = a.parse_args()
    names = [x for x in BY_NAME if re.search(o.k, x)]
    if o.show:
        name, seed = o.show.split(":")
        return show(name, int(seed), o.noise, str(ROOT.parent))
    t, cols = time.time(), {"now": run(names, o.n, o.noise)}
    if o.against:
        with tempfile.TemporaryDirectory() as d:
            cols[o.against] = run(names, o.n, o.noise, fuzz.at_ref(o.against, d))
    if o.prove:
        cols["without the fix"] = {x: run([x], o.n, o.noise, off=x)[x] for x in names}
    bad = "harm" if o.noise else "wrong"  # a clumsy model needn't get it done, it only mustn't break anything
    print(f"{('no harm' if o.noise else 'right') + ', of ' + str(o.n) + ' each':24}" + "".join(f"{c:>18}" for c in cols))
    for x in names:
        print(f"{x:24}" + "".join(f"{sum(not y[bad] for y in c[x]):18}" for c in cols.values()))
        for y in sorted((y for y in cols["now"][x] if y[bad]), key=lambda y: y["seed"])[:3]:
            print(f"    --show {x}:{y['seed']}  {y[bad][:150]}")
    print(f"{len(names)} issues, {len(names) * o.n * len(cols)} cases in {time.time() - t:.0f}s")
    sys.exit(any(y["wrong"] for c in cols["now"].values() for y in c) if not o.noise else any(y["harm"] for c in cols["now"].values() for y in c))


if __name__ == "__main__":
    main()
