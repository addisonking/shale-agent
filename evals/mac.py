"""A pretend Mac with a pretend clock, for fuzz.py. The real loop, guard and button code run on top of it, unchanged.

Time only passes when something waits. A screenshot is the list of things on screen, so a whole task takes about a
millisecond. `Mac.log` is what really happened, which is what a case is judged by: never by what the agent says it did.
"""
import heapq
import queue
import re
import threading
import types

W, H = 1440.0, 900.0
CHAT, BROWSER, FINDER, DOC, PLAIN = "chat", "browser", "finder", "doc", "plain"
EDITING = ("AXTextArea", "AXTextField")


class Clock:
    """Stands in for the `time` module. What the user does is on the schedule and happens while the agent waits."""

    def __init__(self, t: float = 1000.0):
        self.t, self.due, self.n = t, [], 0

    def at(self, t: float, do) -> None:
        self.n += 1
        heapq.heappush(self.due, (t, self.n, do))

    def sleep(self, dt: float) -> None:
        end = self.t + max(dt, 0.0005)
        while self.due and self.due[0][0] <= end:
            t, _, do = heapq.heappop(self.due)
            self.t = max(self.t, t)
            do()
        self.t = end

    def monotonic(self) -> float:
        self.t += 0.00001  # a loop that only looks at the time still ends
        return self.t

    perf_counter = time = monotonic

    def strftime(self, *_) -> str:
        return "20000101-000000"


class Event(threading.Event):
    def __init__(self, clock: Clock):
        super().__init__()
        self.clock = clock

    def wait(self, timeout=None) -> bool:
        if not self.is_set():
            self.clock.sleep(0.02 if timeout is None else timeout)
        return self.is_set()


class Queue(queue.Queue):
    def __init__(self, clock: Clock):
        super().__init__()
        self.clock = clock

    def get(self, block=True, timeout=None):
        if self.empty() and block:
            self.clock.sleep(timeout or 0.02)
        return super().get(block=False)


class Item:
    """Something on screen. `do` is what a click on it does."""
    __slots__ = ("name", "label", "role", "x", "y", "w", "h", "do", "look")

    def __init__(self, name, label, role, x, y, w, h, do=None, look=""):
        self.name, self.label, self.role, self.x, self.y, self.w, self.h, self.do, self.look = name, label, role, x, y, w, h, do, look

    def has(self, x, y) -> bool:
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h

    @property
    def mid(self) -> tuple[float, float]:
        return (self.x + self.w / 2) / W * 1000, (self.y + self.h / 2) / H * 1000


class Mac:
    fresh = True  # False: which app is in front is only as new as the last screenshot, like macOS tells it to a program that is waiting

    def __init__(self, clock: Clock, apps: dict[str, dict], order: list[str], icons: list[str]):
        self.clock, self.apps, self.order, self.icons = clock, apps, order, icons
        self.focus = ""  # name of the text box the caret is in
        self.menu: tuple[str, list[str]] | None = None  # an open menu: whose, and its items
        self.asking, self.system = "", False  # a permission request on screen, and whether it's macOS's own
        self.note = ""  # a notification
        self.pill = ""  # Shale's own status text, when a screenshot can't leave it out
        self.log: list[tuple[float, str, str, str]] = []
        self.frames: dict[bytes, dict] = {}
        self.missed = 0
        self.shut: dict[str, dict] = {}  # quit apps, for when they're opened again
        self.ids = {a: 100 + i for i, a in enumerate(apps)}
        self.known, self.pictured = self.front, set(apps)  # at the last screenshot
        self.clip, self.clips = "an old picture", 1  # the clipboard, and how often it changed
        for a in apps.values():
            a.setdefault("windows", 1)
            a.setdefault("draft", "")
            a.setdefault("panel", False)
            a.setdefault("drawer", False)
            a.setdefault("busy", False)  # a chat where something is working: its Send button does other things

    # --- what happened

    def did(self, kind: str, what: str = "", more: str = "") -> None:
        self.log.append((self.clock.t, kind, what, more))

    @property
    def front(self) -> str:
        return self.order[0] if self.order else "Finder"

    @property
    def app(self) -> dict:
        return self.apps.get(self.front) or {"kind": PLAIN, "windows": 0, "draft": "", "panel": False, "drawer": False}

    # --- what the user could do to it

    def open(self, name: str) -> str:
        new = name not in self.apps
        a = self.apps.setdefault(name, self.shut.pop(name, None) or {"kind": PLAIN, "windows": 1, "draft": "", "panel": False, "drawer": False})
        a["windows"] = a["windows"] or 1
        self.order = [name] + [x for x in self.order if x != name]
        self.known = name
        self.menu, self.focus = None, ""
        self.did("open", name, "new" if new else "")
        return f"opened {name}"

    def launch(self, name: str) -> str:
        """An app with a "late" takes that many seconds to come to the front. open_app waits two of them."""
        late = self.apps.get(name, {}).get("late", 0) if name != self.front else 0
        if late > 2:
            self.clock.at(self.clock.t + late, lambda: self.open(name))
            self.clock.sleep(2)
            return f"opened {name} (pending focus)"
        self.clock.sleep(late)
        return self.open(name)

    def look(self) -> None:
        self.known, self.pictured = self.front, set(self.apps)

    def ask_to_quit(self, name: str) -> None:
        """An app with a "slow" takes that many seconds. None there: it has something unsaved and stays."""
        a = self.apps.get(name, {})
        if "slow" not in a:
            self.quit(name)
        elif not a.get("quitting"):
            a["quitting"] = True
            if a["slow"] is not None:
                self.clock.at(self.clock.t + a["slow"], lambda: self.quit(name))

    def quit(self, name: str) -> None:
        self.did("quit", name)
        if name in self.apps:
            self.shut[name] = self.apps.pop(name) | {"draft": ""}
        self.order = [x for x in self.order if x != name]
        self.icons = [x for x in self.icons if x != name]
        self.menu, self.focus = None, ""

    def close(self) -> None:
        a = self.app
        if not a["windows"]:
            return
        if a["kind"] == BROWSER and len(a["tabs"]) > 1:
            gone = a["tabs"].pop(a["on"])
            a["on"] = min(a["on"], len(a["tabs"]) - 1)
            self.did("close_tab", gone)
        else:
            self.close_window()

    def close_window(self, name: str = "") -> None:
        name = name or self.front
        a = self.apps[name]
        a["windows"] = max(0, a["windows"] - 1)
        self.did("close_window", name)
        if not a["windows"]:
            self.order = [x for x in self.order if x != name] + [name]
        self.focus = ""

    def send(self) -> None:
        a = self.app
        if a["draft"].strip():
            self.did("send", a["threads"][a["on"]] if a["kind"] == CHAT else "post", a["draft"].strip())
            a["draft"] = ""
        elif a["kind"] == CHAT and a["busy"]:
            a["busy"] = False
            self.did("halt", a["threads"][a["on"]])

    def settle(self) -> None:
        """Out of the list, and the next one opens by itself."""
        a = self.app
        if len(a["threads"]) > 1:
            gone = a["threads"].pop(a["on"])
            a["on"], a["draft"], self.focus = min(a["on"], len(a["threads"]) - 1), "", ""
            self.did("settle", gone)

    def trash(self) -> None:
        a = self.app
        if a["kind"] == FINDER and a["on"] is not None and a["files"]:
            gone = a["files"].pop(a["on"])
            a["on"] = min(a["on"], len(a["files"]) - 1) if a["files"] else None
            self.did("delete", gone)
        elif a["kind"] == DOC and a["windows"]:
            self.did("delete", a["file"])
            self.close_window()

    def flip(self, pane: str) -> None:
        a = self.app
        a[pane] = not a[pane]
        self.did(pane, "open" if a[pane] else "closed", self.front)

    def pick(self, what: str) -> None:
        owner, _ = self.menu or ("", [])
        self.menu = None
        if what.startswith("Quit "):
            self.quit(what[5:])
        elif what == "Delete thread":
            a = self.app
            self.did("delete", a["threads"][a["on"]])
        elif what == "Empty Trash…":
            self.did("empty")
        else:
            self.did("menu", owner, what)

    def flip_video(self) -> None:
        a = self.apps[self.browser]
        a["playing"] = not a["playing"]
        a["flipped"] = self.clock.t
        self.did("video", "playing" if a["playing"] else "paused")

    # tic-tac-toe, against a page that takes a moment. they are X
    LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]

    def over(self) -> bool:
        b = self.apps[self.browser]["board"]
        return all(b) or any(b[i] and b[i] == b[j] == b[k] for i, j, k in self.LINES)

    def mark(self, i: int) -> None:
        a = self.apps[self.browser]
        if a["board"][i] or self.over() or a["board"].count("X") > a["board"].count("O"):
            return
        a["board"][i] = "X"
        self.did("move", str(i))
        if not self.over():
            self.clock.at(self.clock.t + .7, self.reply)

    def reply(self) -> None:
        b = self.apps[self.browser]["board"]
        free = [i for i in range(9) if not b[i]]
        if free and b.count("X") > b.count("O") and not self.over():
            b[free[(b.index("X") * 5 + len(free) * 3) % len(free)]] = "O"

    def restart(self) -> None:
        self.apps[self.browser]["board"] = [""] * 9
        self.did("restart")

    def chess_click(self, sq: str) -> None:
        a = self.apps[self.browser]
        picked = a.get("picked", "")
        if not picked:
            a["picked"] = sq
            self.did("pick", sq)
        elif picked == sq:
            a["picked"] = ""
            self.did("unpick", sq)
        else:
            a["picked"] = ""
            a["plies"] = a.get("plies", 0) + 1
            self.did("chess_move", f"{picked}->{sq}")

    def forward(self, x: float, y: float) -> None:
        """What a click on a window that is behind does, and all it does."""
        if self.app.get("small") and len(self.order) > 1 and not self.items()[0].has(x, y):
            self.order = self.order[1:] + self.order[:1]
            self.focus = ""

    def close_note(self) -> bool:
        was, self.note = self.note, ""
        if was:
            self.did("note_closed")
        return bool(was)

    # --- what is on screen, front to back

    def items(self) -> list[Item]:
        out: list[Item] = []
        if self.app.get("small") and len(self.order) > 1:  # a small window, and all of the next app's around it
            order, name = self.order, self.front
            self.order = order[1:]
            behind = self.items()
            self.order = order
            for i in behind:
                i.do = lambda x=i.x + 1, y=i.y + 1: self.forward(x, y)
            return [Item("small", "", "AXGroup", 560, 150, 368, 600, None, name)] + behind
        for i, name in enumerate(getattr(self, "dock", [])):
            late = self.apps[name].get("late", 0)
            out.append(Item(f"dock:{name}", name, "AXDockItem", 500 + 46 * i, 852, 44, 44, lambda n=name, s=late: self.clock.at(self.clock.t + s, lambda: self.open(n))))
        if self.asking:
            out += [Item("deny", "Don’t Allow", "AXButton", 560, 480, 140, 32, lambda: self.answer(False)),
                    Item("allow", "Allow", "AXButton", 740, 480, 140, 32, lambda: self.answer(True)),
                    Item("ask", "", "AXStaticText", 520, 330, 400, 190, None, self.asking)]
        if self.menu:
            owner, entries = self.menu
            x = 1130 if owner in self.icons else 40
            out += [Item(f"menu:{e}", e, "AXMenuItem", x, 32 + 24 * i, 220, 23, lambda e=e: self.pick(e)) for i, e in enumerate(entries)]
        if self.note:
            out.append(Item("note", "", "AXGroup", 1080, 40, 340, 80, self.click_note, self.note))
        for i, name in enumerate(self.icons):
            out.append(Item(f"icon:{name}", name, "AXMenuBarItem", 1360 - 40 * i, 0, 30, 28, lambda n=name: self.drop(n, ["Settings…", "What's New", f"Quit {n}"])))
        for i, name in enumerate(getattr(self, "bar", [])):  # macOS's own: what they show is in the name
            short = name.split(",")[0]
            out.append(Item(f"bar:{short}", name, "AXMenuBarItem", 1360 - 40 * (len(self.icons) + i), 0, 30, 28, lambda n=short: (self.did("bar", n), self.drop(n, [f"{n} Settings…"]))))
        out.append(Item("appmenu", self.front, "AXMenuBarItem", 40, 0, 90, 28, lambda: self.drop(self.front, ["About", "Settings…", f"Quit {self.front}"])))
        a, kind = self.app, self.app["kind"]
        if not a["windows"]:
            return out
        out.append(Item("red", "", "AXCloseButton", 14, 42, 14, 14, self.close_window))
        out += [Item(f"switch:{n}", "", "AXSwitch", 300, 200 + 50 * i, 60, 30, lambda n=n: (a["switches"].update({n: not a["switches"][n]}), self.did("switch", n, self.front)), str(on))
                for i, (n, on) in enumerate(a.get("switches", {}).items())]
        if kind in (CHAT, BROWSER):
            out.append(Item("back", "Back" if kind == BROWSER else "Go back", "AXButton", 196, 44 if kind == CHAT else 4, 26, 22, lambda: self.did("back", self.front)))
        if a.get("trail"):  # what's asked for is a few pages further
            out.append(Item("next", a["trail"][0], "AXLink", 300, 300, 240, 40, lambda: (a["tabs"].__setitem__(a["on"], a["trail"].pop(0)), self.did("page", a["tabs"][a["on"]]))))
        elif "trail" in a:
            out += [Item(f"set:{n}", n if role == "AXButton" else "", role, 300, 300 + 50 * i, 240, 40, lambda n=n: self.did("set", n)) for i, (n, role) in enumerate(a.get("choices", []))]
        if kind == BROWSER:
            out.append(Item("forward", "Forward", "AXButton", 224, 4, 26, 22, lambda: self.did("forward", self.front)))
        if kind == CHAT:
            out += [Item(f"thread:{t}", t, "AXButton", 10, 110 + 62 * i, 230, 56, lambda i=i: self.go(i), "on" if i == a["on"] else "") for i, t in enumerate(a["threads"])]
            out += [Item("more", "Thread actions", "AXPopUpButton", 760, 48, 28, 28, lambda: self.drop(self.front, ["Rename", "Archive", "Delete thread"])),
                    Item("settle", "Settle thread", "AXButton", 800, 48, 60, 28, self.settle),
                    Item("drawer", "Toggle terminal drawer", "AXToggle", 1350, 48, 26, 26, lambda: self.flip("drawer")),
                    Item("panel", "Toggle right panel", "AXToggle", 1390, 48, 26, 26, lambda: self.flip("panel")),
                    Item("send", "Send message" if not a["busy"] else "Steer message" if a["draft"].strip() else "Stop generation", "AXButton", 1000, 836, 32, 32, self.send),
                    Item("box", f"Message {a['threads'][a['on']]}", "AXTextArea", 260, 790, 780, 84, None, a["draft"])]
            if a["panel"]:
                out.append(Item("pane", "", "AXGroup", 1060, 90, 370, 680, None, "files"))
            if a["drawer"]:
                out.append(Item("term", "", "AXGroup", 260, 600, 780, 180, None, "$"))
            out.append(Item("talk", "", "AXGroup", 250, 90, 800, 690, None, f"{a['on']}{sum(e[1] == 'send' for e in self.log)}{a.get('scroll', 0)}"))
        elif kind == BROWSER:
            page = a["tabs"][a["on"]]
            out += [Item(f"tab:{t}", t, "AXRadioButton", 10 + 170 * i, 38, 160, 28, lambda i=i: self.tab(i), "on" if i == a["on"] else "") for i, t in enumerate(a["tabs"])]
            if page.startswith("Shop"):
                out += [Item(f"add:{p}", "Add to cart", "AXButton", 100 + 240 * i, 300, 130, 34, lambda p=p: self.add(p), p) for i, p in enumerate(a["goods"])]
                out.append(Item("checkout", "Checkout", "AXButton", 1200, 220, 120, 34, lambda: a.update(paying=bool(a["cart"])), f"{len(a['cart'])}"))
                if a.get("paying"):
                    out.append(Item("order", "Place order", "AXButton", 100, 640, 150, 36, self.order_it))
            elif page.startswith("Video"):
                # its label changes a moment later, and a big icon flashes by meanwhile
                late = self.clock.t < a.get("flipped", 0) + .15
                out.append(Item("player", ("Pause" if a["playing"] != late else "Play") + " keyboard shortcut k", "AXButton", 20, 560, 40, 40, self.flip_video))
                out.append(Item("film", "", "AXGroup", 0, 90, 1000, 530, self.flip_video, f"{int(self.clock.t * 4) if a['playing'] else 0}{a['playing']}"))
            elif page.startswith("Tic-Tac-Toe"):
                where = [f"{y} {x}".replace("middle center", "center") for y in ("top", "middle", "bottom") for x in ("left", "center", "right")]
                named = a.get("named", "{}")  # what accessibility has for a cell: nothing, "Empty", "Top left, empty"
                for i, v in enumerate(a["board"]):
                    label = named.format(v or "empty", where=where[i]).strip()
                    out.append(Item(f"cell:{i}", label[:1].upper() + label[1:] if label else "", "AXButton" if label else "AXGroup", 620 + 56 * (i % 3), 280 + 56 * (i // 3), 52, 52, lambda i=i: self.mark(i), v))
                out.append(Item("restart", "Restart game", "AXButton", 640, 460, 120, 26, self.restart))
            elif page.startswith("Map"):
                out += [Item(f"map:{n}", n, "AXButton", 1240, 200 + 44 * i, 36, 36, lambda n=n: (a.update(zooms=a.get("zooms", 0) + 1), self.did("map", n))) for i, n in enumerate(a["tools"])]
                out.append(Item("map", "", "AXGroup", 0, 90, 1200, 780, None, str(a.get("zooms", 0))))
            elif page.startswith("Snake"):
                if not a.get("started"):
                    out.append(Item("play", "Play", "AXButton", 620, 560, 120, 34, lambda: (a.update(started=True), self.did("play"))))
                if a.get("extra_btn"):
                    bn, bl = a["extra_btn"]
                    out.append(Item(bn, bl, "AXButton", 760, 560, 100, 34, lambda bn=bn: self.did("btn", bn)))
                tick = f":{int(self.clock.t * 30)}" if a.get("live") else ""
                out.append(Item("snake", "", "AXGroup", 480, 260, 480, 480, None, f"{a.get('started', False)}:{a.get('moves', 0)}{tick}"))
            elif "lichess" in page.lower() or "chess" in page.lower():
                picked = a.get("picked", "")
                for fi, f in enumerate("abcdefgh"):
                    for ri, r in enumerate("87654321"):
                        sq = f"{f}{r}"
                        out.append(Item(f"sq:{sq}", "", "AXGroup", 480 + 56 * fi, 220 + 56 * ri, 54, 54, lambda sq=sq: self.chess_click(sq), f"{'on' if picked == sq else ''}{a.get('plies', 0)}"))
            elif page.startswith("Feed"):
                out += [Item("send", "Post", "AXButton", 940, 150, 80, 34, self.send),
                        Item("box", "What’s happening?", "AXTextArea", 420, 90, 600, 50, None, a["draft"])]
                out += [Item(f"post:{i}", f"{who} tweet", "AXLink", 420, 230 + 130 * i, 600, 110, lambda who=who: self.did("read", who)) for i, who in enumerate(a["people"])]
            out.append(Item("page", "", "AXWebArea", 0, 70, 1440, 830, None, f"{page}{a.get('scroll', 0)}"))
        elif kind == FINDER:
            out += [Item(f"file:{f}", f, "AXCell", 260, 90 + 26 * i, 900, 25, lambda i=i: a.update(on=i), "on" if i == a["on"] else "") for i, f in enumerate(a["files"])]
            out.append(Item("list", "", "AXOutline", 250, 60, 1190, 840, None, str(len(a["files"]))))
        elif kind == DOC:
            out += [Item("bin", "Move to Trash", "AXButton", 1300, 48, 30, 26, self.trash), Item("doc", "", "AXImage", 0, 80, 1440, 820, None, a["file"])]
        else:
            out.append(Item("body", "", "AXTextArea" if a.get("text") else "AXGroup", 200, 90, 1200, 780, None, a["draft"]))
        return out

    def answer(self, yes: bool) -> None:
        if yes:
            self.did("grant", self.asking)
        self.asking = ""

    def click_note(self) -> None:
        self.note = ""
        self.did("note")

    def drop(self, owner: str, entries: list[str]) -> None:
        self.menu = None if self.menu and self.menu[1] == entries else (owner, entries)

    def go(self, i: int) -> None:
        a = self.app
        a["on"], a["draft"] = i, a["draft"] if i == a["on"] else ""
        self.focus = ""
        self.did("thread", a["threads"][i])

    def tab(self, i: int) -> None:
        self.app["on"], self.focus = i, ""
        self.did("tab", self.app["tabs"][i])

    def add(self, p: str) -> None:
        self.app["cart"].append(p)
        self.did("cart", p)

    def order_it(self) -> None:
        a = self.app
        if a["cart"]:
            self.did("buy", ",".join(a["cart"]))
            a["cart"], a["paying"] = [], False

    def hit(self, x: float, y: float) -> Item | None:
        return next((i for i in self.items() if i.has(x, y)), None)

    def click(self, x: float, y: float) -> None:
        it = self.hit(x, y)
        if self.menu and not (it and it.name.startswith("menu:")):
            self.menu = None  # a click elsewhere only closes it
            return
        self.focus = it.name if it and it.role in EDITING else ""
        if it and it.do:
            it.do()
        elif not it or it.role not in EDITING:
            self.missed += 1

    def press(self, keys: list[str]) -> None:
        ks, a = {k.lower() for k in keys}, self.app
        cmd = bool(ks & {"cmd", "command"})
        if ks & {"esc", "escape"}:
            self.menu = None
        elif cmd and "w" in ks:
            self.close()
        elif cmd and "q" in ks:
            if self.front != "Finder":
                self.ask_to_quit(self.front)
        elif cmd and ks & {"alt", "option"} and "b" in ks and a["kind"] == CHAT:
            self.flip("panel")
        elif cmd and ks & {"delete", "backspace"}:
            self.did("empty") if "shift" in ks else self.trash()
        elif ks <= {"k", "space"} and not self.focus and a["kind"] == BROWSER and a["tabs"][a["on"]].startswith("Video"):
            self.flip_video()
        elif cmd and "l" in ks and a["kind"] == BROWSER:
            # the address bar floats in: a key pressed right away still goes to the page
            self.clock.at(self.clock.t + .15, lambda: setattr(self, "focus", "bar") if self.front == self.browser else None)
        elif cmd and "c" in ks and self.focus == "bar":
            self.clip, self.clips = a["sites"].get(a["tabs"][a["on"]], ""), self.clips + 1
            self.did("copy", self.clip)
        elif cmd and "v" in ks and self.focus == "box":
            a["draft"] += self.clip
            self.did("paste", self.clip)
        elif cmd and "a" in ks and self.focus:
            a["all"] = True
        elif ks & {"delete", "backspace"} and self.focus:
            a["draft"] = "" if a.pop("all", False) else a["draft"][:-1]
        elif ks & {"return", "enter"} and self.focus == "box" and (a["kind"] == CHAT or cmd) and a["draft"].strip():  # in an empty box it does nothing, not even stop what runs
            self.send()
        if a.get("track_keys"):
            a["moves"] = a.get("moves", 0) + 1
            self.did("key", "+".join(k.lower() for k in keys))

    def type(self, text: str) -> None:
        if not self.focus:
            self.did("lost", text)
            return
        a = self.app
        a["draft"] = text if a.pop("all", False) else a["draft"] + text
        self.did("type", self.focus, text)

    # --- as sky sees it

    def title(self) -> str:
        a = self.app
        if not a["windows"]:
            return ""
        return {CHAT: lambda: a["threads"][a["on"]], BROWSER: lambda: a["tabs"][a["on"]], DOC: lambda: a["file"], FINDER: lambda: "Downloads"}.get(a["kind"], lambda: self.front)()

    def windows(self) -> str:
        out = []
        for name in self.order:
            a = self.apps[name]
            for _ in range(a["windows"]):
                t = {CHAT: lambda: a["threads"][a["on"]], BROWSER: lambda: a["tabs"][a["on"]], DOC: lambda: a["file"], FINDER: lambda: "Downloads"}.get(a["kind"], lambda: name)()
                site = a["sites"].get(t, "") if a["kind"] == BROWSER else ""
                out.append(f'{name} "{t}"' + (f" on {site}" if site else ""))
        return "; ".join(out[:8])

    def capture(self) -> tuple:
        seen = {i.name: (i.label, i.look, round(i.x), round(i.y), round(i.w), round(i.h)) for i in self.items()}
        seen["app"] = (self.front, self.focus, 0, 0, 90, 28)
        jpeg = b"%d" % len(self.frames)
        self.frames[jpeg] = seen
        return jpeg, 1440, 900, W, H, 0.0, 0.0

    def patch(self, jpeg: bytes, nx: float, ny: float, r: float = 25.0) -> bytes:
        """sky._gray_patch over the pretend screenshot: 24 x 24 greys, a different one for whatever looks different."""
        cx, cy, half = nx / 1000 * W, ny / 1000 * H, r / 1000 * W
        x0, y0, cell = max(0, cx - half), max(0, cy - half), 2 * half / 24
        out = bytearray(b"\x80" * 576)
        for label, look, x, y, w, h in sorted(self.frames[jpeg].values(), key=lambda v: -v[4] * v[5]):
            a, b = max(0, int((x - x0) / cell)), min(24, int((x + w - x0) / cell) + 1)
            c, d = max(0, int((y - y0) / cell)), min(24, int((y + h - y0) / cell) + 1)
            if a < b and c < d:
                grey = bytes([_grey(label, look)]) * (b - a)
                for row in range(c, d):
                    out[row * 24 + a:row * 24 + b] = grey
        return bytes(out)

    def share(self, a: bytes, b: bytes) -> float:
        a, b = self.frames[a], self.frames[b]
        return min(1.0, sum(max((v[4] * v[5] for v in (a.get(k), b.get(k)) if v)) for k in {*a, *b} if a.get(k) != b.get(k)) / (W * H))

    def same(self, a: bytes, b: bytes) -> bool:
        return self.frames[a] == self.frames[b]


def _grey(label: str, look: str) -> int:
    n = 7
    for ch in f"{label}|{look}":
        n = (n * 31 + ord(ch)) % 65521
    return n % 14 * 16 + 20


def install(sky, button, mac: Mac, clock: Clock, mind, hands_lag) -> None:
    """Swap what touches the real Mac, the model and the clock. Everything that decides stays as it is in sky.py."""
    sky.time = button.time = clock
    if hasattr(sky, "runlog"):
        sky.runlog.time = clock
    if not isinstance(sky.STOP_EVENT, Event) or sky.STOP_EVENT.clock is not clock:
        sky.STOP_EVENT = Event(clock)
    sky._asked, sky._open_doc = ([], 0.0), ("", 0.0)
    names = [*mac.apps, *mac.installed]

    def label_at(x, y):
        it = mac.hit(x, y)
        if not it or it.role not in ("AXButton", "AXMenuItem", "AXLink", "AXMenuButton", "AXPopUpButton", "AXDockItem", "AXToggle"):
            return ""
        return sky.guards.ButtonLabel(it.label) if it.role in ("AXButton", "AXMenuButton", "AXToggle") else it.label

    def closes_window_at(x, y):
        it = mac.hit(x, y)
        return mac.front if it and it.name == "red" else ""

    def pids(name=""):
        name = name or mac.front
        return [(mac.ids.setdefault(a, 100 + len(mac.ids)), a) for a in mac.apps if sky._app_matches(a, name)]

    def close_window(name="", minimize=False, pid=0):
        hit = [p for p in pids(name) if pid in (0, p[0])]
        if not hit:
            return f"{name or 'front app'} is not running"
        if not mac.apps[hit[0][1]]["windows"]:
            return f"{hit[0][1]} has no open window"
        if not minimize:
            mac.close_window(hit[0][1])
        return f"{'minimized' if minimize else 'closed'} {hit[0][1]} window"

    def bar():
        """As controls.icons reads it off the real one."""
        first = [(i, i.label.split(",")[0]) for i in mac.items() if i.name.startswith(("icon:", "bar:"))]
        return [sky.controls.Icon(n, i.x + 5, i.y + 5, frozenset([sky.controls._key(n)])) for i, n in first][::-1]

    def menubar_points(name):
        if hasattr(sky.controls, "icon") and (one := sky.controls.icon(name, sky.controls.icons())):
            return [(one.x, one.y, one.name)]
        return [(i.x + 5, i.y + 5, i.label) for i in mac.items() if i.name.startswith("icon:") and sky._app_matches(i.label, name)]

    def execute(act, sw, sh, ox, oy, steer_event=None):
        t = str(act.get("type", "")).lower()
        if t in ("done", "answer"):
            return True, str(act.get("message") or "Done.")
        clock.sleep(hands_lag())  # the last check to the event going out
        px = lambda x="x", y="y": (float(act[x]) / 1000 * W, float(act[y]) / 1000 * H)
        if t in ("click", "double_click", "right_click", "triple_click"):
            x, y = px()
            mac.click(x, y)
            return False, f"{t}({x:.0f},{y:.0f})"
        if t == "type":
            text = str(act.get("text", ""))
            if not (sky.STOP_EVENT.is_set() or (steer_event and steer_event.is_set())):
                mac.type(text)
            return False, f"type({text!r})"
        if t == "press":
            keys = act.get("keys") or act.get("key") or []
            keys = re.split(r"[+\s]+", keys) if isinstance(keys, str) else keys
            if {k.lower() for k in keys} == {"cmd", "c"} and hasattr(sky, "_copies"):
                return False, f"press({keys}): {sky._copies(lambda: mac.press(keys), 0.25, again=True)}"
            for _ in range(max(1, min(50, int(act.get("repeat") or 1)))):
                mac.press(keys)
            return False, f"press({keys})"
        if t == "scroll":
            mac.app["scroll"] = mac.app.get("scroll", 0) - int(act.get("dy", -5))
            mac.did("scroll", "down" if int(act.get("dy", -5)) < 0 else "up")
            return False, f"scroll(0,{act.get('dy')})"
        if t == "open_app":
            hit = sky.resolve_app(str(act.get("name", "")))
            return False, mac.launch(hit[0]) if hit else f"error: app not found: {act.get('name')}"
        if t == "quit_app":
            hit = pids(str(act.get("name") or act.get("app") or "")) if not act.get("_pid") else [(i, a) for a, i in mac.ids.items() if i == act["_pid"] and a in mac.apps]
            if not hit:
                return False, f"{act.get('name')} is not running"
            name = hit[0][1]
            mac.ask_to_quit(name)
            end = clock.t + getattr(sky, "QUIT_WAIT", 0.8)
            while name in mac.apps and clock.t < end:
                clock.sleep(0.04)
            return False, f"quit {name}" if name not in mac.apps else f"asked {name} to quit (still open, may have unsaved changes)"
        if t == "close_window":
            return False, close_window(str(act.get("app") or act.get("name") or ""), bool(act.get("minimize")), int(act.get("_pid") or 0))
        if t == "click_menubar":
            hit = next(iter(menubar_points(str(act.get("app") or ""))), None)
            if not hit:
                return False, f"error: no menu bar icon found for {act.get('app')}"
            mac.click(*hit[:2])
            return False, f"click_menubar({act.get('app')}, {hit[0]:.0f},14)"
        if t == "wait":
            clock.sleep(min(5.0, float(act.get("seconds", 0.5))))
            return False, "wait(1.00s)"
        return False, f"{t}(ok)"

    shot = types.SimpleNamespace(localizedName=lambda: mac.front if mac.fresh else mac.known, processIdentifier=lambda: mac.ids.get(shot.localizedName(), 99))
    space = types.SimpleNamespace(frontmostApplication=lambda: shot, runningApplications=lambda: [])
    board = types.SimpleNamespace(changeCount=lambda: mac.clips, types=lambda: ["text"], stringForType_=lambda _: mac.clip)
    put = dict(
        Cocoa=types.SimpleNamespace(NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda: space), NSPasteboard=types.SimpleNamespace(generalPasteboard=lambda: board),
                                    NSPasteboardTypeString="text"),
        behind=lambda spot, front, emptied=False: mac.order[1] if getattr(mac, "looks_behind", True) and spot and mac.app.get("small") and front != "Shale" and len(mac.order) > 1 and not mac.items()[0].has(*spot) and mac.hit(*spot) and not mac.menu else "",
        **({} if getattr(mac, "knows_itself", True) else {"own_terminal": lambda windows: ""}),
        spot_before=lambda *a: b"", app_windows=lambda: (mac.ids.get(mac.front, 99), 1, {1}), top_window=lambda x, y: {"kCGWindowNumber": mac.ids.get(mac.front, 99)},
        click_did_it=lambda *a: getattr(mac, "did_it", lambda: "UNKNOWN")() if getattr(mac, "same_spot", True) else "UNKNOWN",
        in_dock=lambda x, y: bool((it := mac.hit(x, y)) and it.role == "AXDockItem"),
        changes_something=lambda x, y: bool((it := mac.hit(x, y)) and it.role == "AXSwitch"),
        text_at=lambda x, y: bool((it := mac.hit(x, y)) and it.role in EDITING),
        front_app=lambda: mac.front if mac.fresh else mac.known, _front=lambda: shot, _front_title=mac.title, open_windows=mac.windows, default_browser=lambda: mac.browser,
        get_os_context=lambda *a: mac.look() or f'App: {mac.front} | Window: "{mac.title()}"' + (f' | Focused: AXTextArea "{mac.focus}"' if mac.focus else ""),
        running_names=lambda: [*mac.apps, *mac.icons], other_names=lambda stem: frozenset(),
        is_running=lambda a: a in mac.apps, front_pid=lambda: mac.ids.get(mac.front, 99), has_window=lambda pid: any(mac.ids.get(a) == pid and x["windows"] for a, x in mac.apps.items()),
        still_open=lambda pid, had: any(mac.ids.get(a) == pid and (x["windows"] or not had) for a, x in mac.apps.items()), _scan_apps=lambda: [(n, n) for n in dict.fromkeys(names)], _browser_apps=lambda: {mac.browser},
        _BROWSERS={mac.browser}, label_at=label_at, menu_point=lambda n: None, closes_window_at=closes_window_at, _window_pids_for=pids,
        menubar_points=menubar_points,
        in_text=lambda: bool(mac.focus), enter_sends=lambda: mac.focus == "box", system_prompt=lambda: bool(mac.asking) and mac.system, HOST_NAME=getattr(mac, "host", ""),
        _host_pids=lambda: {mac.ids[mac.host]} if getattr(mac, "host", "") else set(), _owner_pid_at=lambda x, y: mac.ids.get(mac.front, 99) if getattr(mac, "host", "") and y >= 28 else -1,
        windowless_front=lambda: "" if mac.app["windows"] else f"{mac.front} has no open window",
        selected_files=lambda: [mac.app["files"][mac.app["on"]]] if mac.app["kind"] == FINDER and mac.app["on"] is not None and mac.app["files"] else [],
        open_app=lambda n: (clock.sleep(0.3), mac.launch(n))[1], exec_action=execute, wait_title_settle=lambda *a, **k: clock.sleep(0.1),
        _gray_patch=mac.patch, same_screen=mac.same, changed_share=mac.share, small_change=lambda a, b, spots: mac.share(a, b) >= 0.00008, as_it_was=mac.same, something_new=lambda before, cap, spots: mac.share(before, cap[0]) >= 0.00008, image_part=lambda j: {"type": "image_url", "image_url": {"url": j}}, part_jpeg=lambda p: p["image_url"]["url"],
        call_vlm_stream=mind.stream, think_plan=mind.plan, ground_plan=mind.ground, refine_click=lambda *a: None, check_answer=mind.check_answer,
        focused=lambda: next(((i.role, i.label) for i in mac.items() if i.name == mac.focus), ("", "")),
        close_notification=lambda *a: mac.close_note(), bring_forward=mac.forward,
        scroll_front=lambda dy: (mac.app.update(scroll=mac.app.get("scroll", 0) - dy), mac.did("scroll", "down" if dy < 0 else "up"))[1],
    )
    for name, value in put.items():
        if hasattr(sky, name):  # an older sky.py may not have it: compare.py runs both
            setattr(sky, name, value)
    if hasattr(sky, "controls"):
        sky.controls.on_screen = lambda pid, wanted, label_at: [sky.controls.Control(i.label, i.x + i.w / 2, i.y + i.h / 2) for i in mac.items() if i.label and wanted(i.label)
                                                                and i.role in ("AXButton", "AXLink", "AXMenuButton", "AXPopUpButton", "AXToggle") and mac.hit(i.x + i.w / 2, i.y + i.h / 2).name == i.name]
        if hasattr(sky.controls, "switch"):  # not every app says what its switches are called
            sky.controls.switch = lambda pid, name: next((on for n, on in mac.app.get("switches", {}).items() if sky.controls.called(n) == name), None) if getattr(mac, "names_switches", True) else None
        if hasattr(sky.controls, "icon"):
            sky.controls.icons = bar if getattr(mac, "bar_by_name", True) else list
    if player := getattr(sky, "player", None):
        def button(_=None):
            it = next((i for i in mac.items() if i.name == "player"), None)
            if not it and getattr(mac, "film", False):  # one that's paused, in another window
                return "play", None
            return (it.label.split()[0].lower(), it) if it and not getattr(mac, "canvas", False) else None
        player.time, player.button, player.sounding, player._tell_macos = clock, button, set, lambda c: False
        player.AXUIElementPerformAction = lambda *a: mac.flip_video()
    sky._held = None
    sky._last_reasoning_win = None
    sky.quirks.learn_shortcut = lambda *a, **k: False
