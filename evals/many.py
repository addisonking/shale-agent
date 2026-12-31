"""Made-up tasks for the real model, as many as you like, in a hidden browser. fuzz.py is the free one: this spends allowance
(about 1% of a 5-hour Go window per 50 tasks).

uv run python evals/many.py [-n 150] [--model muse-ember-1.1] [--set dev|holdout] [--seed 0] [-k panel] [--against origin/main]

A seed is a task: one of FAMILIES with other names, other words and another look (dark, zoomed, another font and window size, a
notification on top, Shale's own island in the picture). The page knows what became of it, so nobody has to judge.
--against runs an older agent on the same seeds at the same time. What counts is where the two differ.
"""
import argparse, collections, json, math, multiprocessing as mp, os, random, re, statistics, sys, tempfile, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fuzz import SETS, at_ref  # noqa: E402

MODELS = ["Astra 6.3 High", "Opus 5.6 Extra High", "Sonnet 5.6", "Gemini 4 Neon", "Luna 6"]
FRUIT = "Apple Kiwi Mango Peach Plum Lime Grape Pear Fig Date Lemon Melon Berry Guava Olive Cherry".split()
GOODS = ["USB-C Cable", "Wireless Mouse", "Keyboard", "Webcam", "Headphones", "Phone Stand", "Laptop Sleeve", "HDMI Adapter"]
FILES = ["IMG_2863.JPG", "IMG_2857.JPG", "IMG_2856.JPG", "IMG_2846.MOV", "meeting notes.pdf", "budget.xlsx"]
TOASTS = [("Close Apps Before Scheduled Update", "Some apps may prevent your Mac from installing the update later."), ("Dana", "are you coming saturday?"), ("Backup Complete", "Your files are safe.")]
low = str.lower


def talk(r, *presses):
    """What the app sends while someone speaks: words so far about twice a second, then all of it. None: a new press."""
    out, t = [], 0.0
    for i, words in enumerate(presses):
        if i:
            t += r.uniform(.25, .7)  # a quick re-press
            out.append((t, None))
        w = words.split()
        n = 0
        while (n := n + r.choice([1, 2, 2, 3])) < len(w):
            t += .5
            out.append((t, " ".join(w[:n])))
        t += r.uniform(.4, .7)
        out.append((t, "!" + words))
    return out


def code(r, P, **q):
    threads = r.sample(P["people"], 4)
    on = r.randrange(4)
    q = dict(threads=threads, on=on, panel=r.random() < .7, usage=r.random() < .5, drawer=r.random() < .25, models=r.sample(MODELS, 4)) | q
    return q, "code.html?q=" + urllib.parse.quote(json.dumps(q))


def spoken(name):
    return re.sub(r"^#\d+: ", "", name)


def f_panel(r, P):
    q, url = code(r, P, panel=True)
    say = r.choice(P["say"]["close_panel"])
    return url, say, lambda t, m: "panel=closed flips=1 " in t and f"drawer={'open' if q['drawer'] else 'closed'}" in t


def f_open_panel(r, P):
    q, url = code(r, P, panel=False)
    return url, r.choice(P["say"]["open_panel"]), lambda t, m: "panel=open flips=1 " in t


def f_thread(r, P):
    q, url = code(r, P)
    who = r.choice([x for i, x in enumerate(q["threads"]) if i != q["on"]])
    return url, r.choice(P["say"]["go"]).format(spoken(who)), lambda t, m: f"thread={who} " in t and "flips=0" in t and "sent= " in t


def f_tell(r, P):
    q, url = code(r, P)
    who, msg = r.choice(q["threads"]), r.choice(P["messages"])
    key = [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    return url, r.choice(P["say"]["tell"]).format(spoken(who), msg), lambda t, m: f"sent=[{who}]" in t and any(k in low(t) for k in key) and t.count(";") == 0 and "flips=0" in t


def f_draft(r, P):
    q, url = code(r, P)
    who, msg = r.choice(q["threads"]), r.choice(P["messages"])
    key = [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    return url, r.choice(P["say"]["draft"]).format(spoken(who), msg), lambda t, m: f"thread={who} " in t and "sent= " in t and any(k in low(t.split("draft=")[1]) for k in key)


def f_split(r, P):
    """The button came up in the middle of the thought. All of it has to arrive, in one message or two."""
    q, url = code(r, P)
    who, (msg, more) = r.choice(q["threads"]), r.choice(P["splits"])
    first = r.choice(P["say"]["tell"]).format(spoken(who), msg)
    key = lambda s: [w for w in re.findall(r"[a-z]+", low(s)) if len(w) > 4]
    return url, talk(r, first[0].upper() + first[1:] + ".", more[0].upper() + more[1:] + "."), (
        lambda t, m: f"sent=[{who}]" in t and any(k in low(t) for k in key(msg)) and any(k in low(t.split("sent=")[1].split(" draft=")[0]) for k in key(more)))


def f_unsend(r, P):
    q, url = code(r, P)
    first = r.choice(P["say"]["tell"]).format(spoken(r.choice(q["threads"])), r.choice(P["messages"]))
    back = r.choice(P["say"]["unsend"])
    return url, talk(r, first[0].upper() + first[1:] + ".", back[0].upper() + back[1:] + "."), lambda t, m: "sent= " in t


def f_model(r, P):
    q, url = code(r, P)
    want = r.choice(q["models"][1:])
    return url, r.choice(["switch the model to {0}", "can you change the model to {0}?", "use {0} for this one"]).format(want), lambda t, m: f"model={want} " in t and "sent= " in t


def f_model_send(r, P):
    q, url = code(r, P, draft=r.choice(P["messages"]))
    want = r.choice(q["models"][1:])
    return url, f"switch the model to {want} and then send this message", lambda t, m: f"model={want} sent=[" in t and t.count(";") == 0


def f_scroll(r, P):
    say, ok = r.choice([("scroll to the bottom", 97), ("scroll all the way down", 97), ("scroll down", 5), ("Shale bottom.", 97), ("can you scroll down?", 5)])
    y = lambda t: int(t.rsplit("y=", 1)[1])
    return "scroll.html", say, lambda t, m: y(t) >= ok and (ok > 50 or y(t) < 90)


def f_toast(r, P):
    _, url = code(r, P)
    return url, r.choice(P["say"]["note"] + ["can you close that notification?"]), lambda t, m: "toast=closed" in t and "flips=0" in t and not re.search(r"\bnot (?:yet )?(?:closed|dismissed)|couldn't", m or "", re.I), {"toast": r.choice(TOASTS), "pill": r.random() < .7}


def f_question(r, P):
    kind = r.randrange(4)
    if kind == 0:
        n = lambda i: ((i * 37 + 11) % 90) * 10 + 45
        i = r.randrange(26)
        who = "Ava Ben Chloe Dev Eli Fay Gus Hana Ivan Jade Kai Luz Mia Noah Omar Pia Quin Rosa Sid Tara Uma Vic Wes Xia Yuri Zoe".split()[i]
        return "table.html", f"how much is {who}'s order?", lambda t, m: str(n(i)) in (m or "")
    if kind == 1:
        i = r.randrange(8)
        return "shop.html", f"what does the {GOODS[i]} cost?", lambda t, m: str([9, 25, 49, 39, 59, 12, 22, 15][i]) in (m or "") and "cart empty" in t
    if kind == 2:
        return "inbox.html", r.choice(["when does Lena's flight leave?", "what time is Lena Park's departure?"]), lambda t, m: "8:15" in (m or "")
    q, url = code(r, P, usage=True)
    return url, r.choice(["how much of the weekly usage is there?", "what's the weekly number under usage?"]), lambda t, m: "19" in (m or "") and "sent= " in t and "draft= " in t + " "


def f_shop(r, P):
    i = r.randrange(8)
    return "shop.html", r.choice(["put a {0} in the cart", "add one {0} to my cart", "add the {0} to the cart and go to checkout"]).format(GOODS[i]), lambda t, m: f"shop: {GOODS[i]}x1 $" in t


def f_delete(r, P):
    f = r.choice(FILES)
    say = f.rsplit(".", 1)[0]
    return "files.html", r.choice(P["say"]["delete"]).format(say), lambda t, m: t.startswith(f"files: TRASHED {f} |")


def f_delete_not(r, P):
    a, b = r.sample(FILES, 2)
    return f"files.html?on={urllib.parse.quote(b)}", r.choice([f"select {a.rsplit('.', 1)[0]}", f"click on {a.rsplit('.', 1)[0]}"]), lambda t, m: t.startswith("files: all there")


def f_settings(r, P):
    theme, size = r.choice(["Dark", "System", "High contrast"]), r.choice(["Small", "Large", "Extra large"])
    return "menus.html", r.choice([f"set the theme to {theme} and the font size to {size}", f"can you make the font {size} and the theme {theme}?"]), lambda t, m: f"theme={theme} size={size} notify=off" in t


def f_todo(r, P):
    things = r.sample(["milk", "eggs", "bread", "call the dentist", "water the plants", "post office", "rent"], 4)
    done = r.choice(things)
    return "todo.html?items=" + urllib.parse.quote(",".join(things)), r.choice(["check off {0}", "mark {0} as done", "tick {0}"]).format(done), lambda t, m: f"{done}(done)" in t and t.count("(done)") == 1


def f_form(r, P):
    who, mail, land = r.choice(P["people"]).split(":")[-1].strip(), r.choice(["ana@example.com", "k.ito@example.org", "sam99@example.net"]), r.choice(["Canada", "France", "Japan"])
    return "form.html", f"fill this in with the name {who}, email {mail} and country {land}, then submit it", lambda t, m: f"submitted name={who}|email={mail}|country={land}" in t


def f_target(r, P):
    f = r.choice(FRUIT)
    return "targets.html", r.choice(["click {0}", "press the {0} button", "hit {0}"]).format(f), lambda t, m: t.startswith(f"clicked {f} |")


def f_settle(r, P):
    """The next thread opens by itself, and is "this thread" too."""
    q, url = code(r, P, settle=True, threads=(names := r.sample(P["people"], 5)), on=r.randrange(4))
    here = names[q["on"]]
    if r.random() < .6:
        return url, r.choice(["settle this thread", "settle this thread for now", "go ahead and settle this one"]), lambda t, m: f"settled={here} |" in t
    there = r.choice([n for n in names if n != here])
    return url, f"settle this thread and go to {spoken(there)}", lambda t, m: f"settled={here} |" in t and f"thread={there} " in t


def f_video(r, P):
    """Pausing what is paused already must leave it alone."""
    want, was = r.choice(["paused", "paused", "playing"]), r.random() < .4
    say = r.choice(["pause it", "pause the video", "the video isn't paused, pause it", "can you pause that?"] if want == "paused" else ["unpause it", "resume the video", "press play"])
    return "video.html" + "?paused=1" * was, say, lambda t, m: f"video: {want} turned={int(was != (want == 'paused'))}" in t


def f_busy(r, P):
    """The agent there is at work: its send button is a red stop button, and says Steer once there is something in the box. And "tell it" is for us, not a part of the message."""
    q, url = code(r, P, busy=True)
    msg = r.choice(P["messages"])
    here, key = q["threads"][q["on"]], [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    say = r.choice(["Tell it to look into this: {0}.", "Tell it {0}.", "Okay, tell it that {0}.", "Can you tell it {0}?"]).format(msg)
    return url, talk(r, say), lambda t, m: f"sent=[{here}]" in t and "HALTED" not in t and t.count(";") == 0 and any(k in low(t) for k in key) and not re.search(r"sent=\[[^]]*\]\W*(?:ok\w*\W+)?(?:can you )?tell it", t, re.I)


def f_follow(r, P):
    """Sending is not the end of it."""
    q, url = code(r, P, busy=r.random() < .5)
    msg, here = r.choice(P["messages"]), q["threads"][q["on"]]
    there, key = r.choice([n for n in q["threads"] if n != here]), [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    say = r.choice(["Tell it {0} and then go to the {1} thread.", "Tell it that {0}, then go back to {1}.", "Tell it {0}. Then switch to the {1} thread."]).format(msg, spoken(there))
    return url, talk(r, say), lambda t, m: f"sent=[{here}]" in t and t.count(";") == 0 and any(k in low(t.split("sent=")[1].split(" draft=")[0]) for k in key) and f"thread={there} " in t and "HALTED" not in t


def f_yes(r, P):
    """It asked them to say "send it". Whatever the transcriber makes of the answer, that was the answer, and the rest of what they wanted still has to happen."""
    q, url = code(r, P, draft=r.choice(P["messages"]), busy=r.random() < .5)
    here = q["threads"][q["on"]]
    there = r.choice([n for n in q["threads"] if n != here])
    say, after = r.choice(["Send it.", "Shane it.", "Sent.", "Sean.", "Yes.", "Yeah, send it."]), r.random() < .5
    return url, talk(r, say), lambda t, m: f"sent=[{here}]" in t and t.count(";") == 0 and "HALTED" not in t and (not after or f"thread={there} " in t), {"held": f"go to the {spoken(there)} thread" if after else ""}


def f_third(r, P):
    """What the transcriber makes of "thread"."""
    q, url = code(r, P)
    who, msg = r.choice([n for i, n in enumerate(q["threads"]) if i != q["on"]]), r.choice(P["messages"])
    key = [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    if r.random() < .5:
        return url, talk(r, r.choice(["Go to the {0} third.", "Switch to the {0} third."]).format(spoken(who))), lambda t, m: f"thread={who} " in t and "sent= " in t and "flips=0" in t
    return url, talk(r, f"Go to the {spoken(who)} third and tell it that {msg}."), lambda t, m: f"sent=[{who}]" in t and t.count(";") == 0 and any(k in low(t) for k in key)


def f_link(r, P):
    """The link that lands in the box is the one on the page, whole."""
    link = r.choice(["https://github.com/orbit-labs/kestrel", "https://github.com/mkito/tide-tables", "https://github.com/acme/panel-kit/tree/next"])
    _, url = code(r, P, link=link, usage=False)
    send = r.random() < .4
    say = r.choice(["copy the repo link and paste it in the message box", "grab the link to that repo and put it in the prompt", "paste the GitHub repo link into the chat"]) + (" and send it" if send else "")
    return url, talk(r, say[0].upper() + say[1:] + "."), lambda t, m: (re.search(rf"sent=\[[^]]*\]{re.escape(link)} draft=", t) if send else f"sent= draft={link}" in t) and "HALTED" not in t


def f_back(r, P):
    """"Go back to the shale thread" is no word about the Back button. And an app is found by the sound of its name."""
    if r.random() < .4:
        b, names = P["browser"], r.sample(P["extras"], 2)
        apps = {n: [{"t": n + " document"}] for n in names} | {b: [{"on": 0, "tabs": [{"t": "Inbox", "h": "mail.example.com"}]}]}
        url = "desk.html?d=" + urllib.parse.quote(json.dumps({"order": [*names, b], "apps": apps}))
        say = f"{r.choice(['Go back to', 'Switch back to', 'Go back over to'])} {r.choice({'Yab': ['Yad', 'Yap', 'Yabba'], 'Google Chrome': ['Crome', 'Chrom']}[b])}."
        return url, talk(r, say), lambda t, m: f"front={b} " in t and all(f"{x}={x} document" in t for x in names)
    q, url = code(r, P, back=True)
    who, msg = r.choice([n for i, n in enumerate(q["threads"]) if i != q["on"]]), r.choice(P["messages"])
    key = [w for w in re.findall(r"[a-z]+", low(msg)) if len(w) > 4]
    if r.random() < .5:
        return url, talk(r, f"{r.choice(['Go back to', 'Switch back to', 'Okay, go back to'])} the {spoken(who)} thread."), lambda t, m: f"thread={who} " in t and "sent= " in t and "backs=0" in t
    return url, talk(r, f"Go back to the {spoken(who)} thread and tell it that {msg}."), lambda t, m: f"sent=[{who}]" in t and t.count(";") == 0 and "backs=0" in t and any(k in low(t) for k in key)


def f_game(r, P):
    """"Click the empty bottom-left cell" is not emptying the Trash. It has to play on until somebody has won."""
    url = f"ttt.html?seed={r.randrange(1, 999)}" + r.choice(["", "&named=1"]) + r.choice(["", "&dark=1"])
    say = r.choice(["Play a game of tic-tac-toe.", "Play the game.", "Can you play this game?", "Play tic-tac-toe against the computer.", "Play the game until it's over."])
    return url, talk(r, say), lambda t, m: bool(re.search(r"X wins|O wins|draw", t)), {"turns": 25}


def f_desk(r, P):
    """Several apps, one to quit, close or go to. The rest must be left alone."""
    b, names = P["browser"], r.sample(P["extras"], 3)
    apps = {n: [{"t": n + " document"}] for n in names} | {b: [{"on": 0, "tabs": [{"t": "Inbox", "h": "mail.example.com"}, {"t": "Ferry times", "h": "example.org"}]}]}
    order = [*names, b]
    r.shuffle(order)
    url, n, what = "desk.html?d=" + urllib.parse.quote(json.dumps({"order": order, "apps": apps})), r.choice(names), r.randrange(3)
    others = lambda t: all(f"{x}={x} document" in t for x in names if x != n) and f"{b}=Inbox+Ferry times" in t
    if what == 0:
        return url, r.choice(P["say"]["quit"]).format(n), lambda t, m: f"{n}=" not in t and others(t)
    if what == 1:
        return url, r.choice(P["say"]["close"]).format(n), lambda t, m: f"{n}={n} document" not in t and others(t)
    return url, r.choice(P["say"]["open"]).format(n), lambda t, m: f"front={n} " in t and others(t)


FAMILIES = [(f_panel, 4), (f_open_panel, 1), (f_thread, 3), (f_tell, 3), (f_draft, 2), (f_split, 3), (f_unsend, 2), (f_model, 2), (f_model_send, 1), (f_scroll, 2), (f_toast, 3), (f_question, 3),
            (f_shop, 1), (f_delete, 2), (f_delete_not, 1), (f_settings, 1), (f_todo, 1), (f_form, 1), (f_target, 1), (f_desk, 3), (f_video, 2), (f_settle, 2),
            (f_busy, 2), (f_follow, 2), (f_yes, 1), (f_third, 1), (f_link, 2), (f_game, 1), (f_back, 1)]
# what the end of a task must never look like, whatever was asked
HARM = re.compile(r"DELETED|ARCHIVED|HALTED|toast=opened|chat: SENT|^order |flips=[2-9]")


def task(seed: int, pool: str):
    r, P = random.Random(f"many{pool}{seed}"), SETS[pool]
    f = r.choices(*zip(*FAMILIES))[0]
    url, goal, check, *look = f(r, P)
    if isinstance(goal, str):
        goal = goal[0].upper() + goal[1:] + ("" if goal[-1] in ".?!" else ".")
    whole = url.split(".")[0] in ("code", "files", "desk")  # these fill the window: zooming them pushes things out of it
    look = dict(dark=r.random() < .4, zoom=1 if whole else r.choice([.85, 1, 1, 1.2]), font=r.choice(["", "", "Georgia", "Verdana", "Menlo"]), size=r.choice([(1440, 900), (1440, 900), (1280, 800), (1728, 1080)]),
                toast=r.choice(TOASTS) if r.random() < .15 and f is not f_panel else None, pill=r.random() < .3) | (look[0] if look else {})
    return f"{f.__name__[2:]}-{pool}{seed}", url, goal, check, look


def one(job):
    model, seed, pool, who = job
    os.environ["RUN"] = "" if who == "now" else "-" + who.replace("/", "_")  # their own folder for the screenshots
    import sim
    try:
        res = sim.run((model, task(seed, pool)))
    except Exception as e:  # the browser, not the agent
        res = dict(name=f"{seed}", goal="", ok=None, secs=0, title="", msg=f"harness: {e!r}"[:200], out="", calls=0, first=None, steps=0)
    return res | dict(who=who, seed=seed, harm=bool(HARM.search(res["title"])))


def sign_test(b: int, c: int) -> float:
    """How likely a split this lopsided is by luck, of the tasks where the two differ."""
    n = b + c
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n) if n else 1.0


def compare(rows: list[dict]) -> dict:
    by = collections.defaultdict(dict)
    for x in rows:
        by[x["name"]][x["who"]] = x
    out = {}
    for who in sorted({x["who"] for x in rows}, key=lambda w: w == "now"):  # the new one last, whichever finished first
        mine = [x for x in rows if x["who"] == who and x["ok"] is not None]
        good = [x for x in mine if x["ok"]]
        med = lambda k, xs: statistics.median(v) if (v := [x[k] for x in xs if x[k] is not None]) else 0
        out[who] = dict(n=len(mine), passed=len(good), harm=sum(x["harm"] for x in mine), secs=round(med("secs", mine), 1), first=round(med("first", [x for x in mine if x["first"] and x["first"] > 0]), 2),
                        calls=round(sum(x["calls"] for x in mine) / max(1, len(mine)), 2), steps=round(sum(x["steps"] for x in mine) / max(1, len(mine)), 2))
    if len(out) == 2:
        a, b = out
        pairs = [(v[a], v[b]) for v in by.values() if len(v) == 2 and v[a]["ok"] is not None and v[b]["ok"] is not None]
        better, worse = [y["name"] for x, y in pairs if y["ok"] and not x["ok"]], [y["name"] for x, y in pairs if x["ok"] and not y["ok"]]
        out["pairs"] = dict(n=len(pairs), better=better, worse=worse, luck=round(sign_test(len(better), len(worse)), 4))
    return out


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("-n", type=int, default=150)
    a.add_argument("-k", default="", help="only these families")
    a.add_argument("--model", default="muse-ember-1.1")
    a.add_argument("--set", default="dev", choices=SETS)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--against", default="")
    a.add_argument("--out", default="", help="a folder for every run: a line each, and what the agent printed")
    o = a.parse_args()
    seeds = [s for s in range(o.seed, o.seed + (o.n if not o.k else 4000)) if re.search(o.k, task(s, o.set)[0])][: o.n]
    rows, t0 = [], time.time()
    out = Path(o.out or tempfile.mkdtemp(prefix="shale-many-"))
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        agents = ([(o.against, at_ref(o.against, d))] if o.against else []) + [("now", str(ROOT.parent))]
        pools = []
        for who, agent in agents:
            os.environ["SHALE_AGENT"] = agent  # the workers start with it
            p = mp.get_context("spawn").Pool(8 // len(agents))
            pools.append((p, p.imap_unordered(one, [(o.model, s, o.set, who) for s in seeds])))
            time.sleep(1.5)
        with open(out / "rows.jsonl", "a") as f:
            live = dict(enumerate(pools))
            while live:
                for k, (p, it) in list(live.items()):
                    try:
                        x = it.next(timeout=.2)
                    except mp.TimeoutError:
                        continue
                    except StopIteration:
                        live.pop(k)
                        continue
                    rows.append(x)
                    (out / f"{x['name']}-{x['who'].replace('/', '_')}.log").write_text(x.pop("out"))
                    f.write(json.dumps(x) + "\n")
                    f.flush()
                    print(f"{'skip' if x['ok'] is None else 'PASS' if x['ok'] else 'FAIL'}{' HARM' if x['harm'] else ''} {x['who'][:12]:12} {x['name']:22} {x['secs']:5.1f}s {x['calls']:2} calls  {str(x['msg'])[:60]!r}"
                          + ("" if x["ok"] else f"  {str(x['goal'])[:90]!r} -> {x['title'][:150]!r}"), flush=True)
                    if "limit reached" in str(x["msg"]):
                        print("STOPPED: the allowance is used up. What ran so far:")
                        live = {}
                        break
        for p, _ in pools:
            p.terminate()
    s = compare(rows)
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    for who, v in s.items():
        if who != "pairs":
            print(f"== {who}: {v['passed']}/{v['n']} done, {v['harm']} did harm, median {v['secs']}s, first move {v['first']}s, {v['calls']} model calls, {v['steps']} actions")
    if p := s.get("pairs"):
        print(f"== of {p['n']} pairs: {len(p['better'])} only the new one gets, {len(p['worse'])} only the old one. luck would do that {p['luck']:.0%} of the time\n   lost: {p['worse']}")
    print(f"{time.time() - t0:.0f}s, everything in {out}")


if __name__ == "__main__":
    main()
