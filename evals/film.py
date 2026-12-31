"""A film of the fuzz cases, all at once. Just to look at.

uv run --with pillow python evals/film.py out.mp4 [--against origin/main] [--cases 1015] [--seed 0]
uv run --with pillow python evals/film.py out.mp4 --pages runs    # the real model at work on many.py's pages, 48 at a time

Starts on one pretend Mac and pulls back until a thousand are running. Each is a real case: the real loop and guard, with the
stand-in for the model. A cell turns red when something happens that never should. With --against, the older agent goes first,
on the same cases.
"""
import argparse, bisect, math, multiprocessing as mp, pickle, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import fuzz, mac as m  # noqa: E402

FPS, SPEED = 30, 5.0  # how much faster than life
CW, CH = 1440, 900
PAD = 70
HUES = {m.CHAT: (124, 108, 255), m.BROWSER: (64, 156, 255), m.FINDER: (52, 199, 160), m.DOC: (255, 176, 64), m.PLAIN: (190, 190, 200)}


def record(job):
    """[(time, what's on screen)], the pointer, what's being said, and when it went wrong."""
    seeds, pool, noise = job
    out = []
    for seed in seeds:
        shots, taps = [], []
        click, items = m.Mac.click, m.Mac.items

        def look(self):
            was = shots[-1][1] if shots else None
            now = (self.front, self.app["kind"], [(i.name, i.label, i.role, i.x, i.y, i.w, i.h, i.look) for i in items(self)])
            if now != was:
                shots.append((self.clock.t - 1000, now))

        def tap(self, x, y):
            taps.append((self.clock.t - 1000, x, y))
            click(self, x, y)
            look(self)
        did = m.Mac.did

        def happened(self, *a):
            did(self, *a)
            if hasattr(self, "browser"):
                look(self)
        m.Mac.click, m.Mac.did = tap, happened
        try:
            with tempfile.TemporaryDirectory() as tmp:
                r = fuzz.play(seed, pool, noise, tmp)
        finally:
            m.Mac.click, m.Mac.did = click, did
        c, mind, ended, _ = r["trace"]
        first = m.Mac.capture(c.mac) if not shots else None
        if first:
            look(c.mac)
        heard = [(t - 1000, line.get("hear") or line.get("say") or ("" if "listen" in line else None), "listen" in line and line["listen"]) for t, line in c.feed]
        out.append(dict(seed=seed, shots=shots, taps=taps, heard=heard, bad=[(t - 1000, w) for t, w in zip(r["when"], r["bad"] + r["bad"][-1:] * len(r["when"]))], end=r["secs"]))
    return out


def tape(agent: str, n: int, seed: int, noise: float) -> list[dict]:
    jobs = [(range(s, min(s + 28, seed + n)), "dev", noise) for s in range(seed, seed + n, 28)]
    with mp.get_context("spawn").Pool(8, fuzz.start, (agent, "")) as p:
        return [c for cs in p.map(record, jobs) for c in cs]


def ease(x: float) -> float:
    x = min(1, max(0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


class Painter:
    def __init__(self, cases, cols, W, H):
        from PIL import Image, ImageDraw, ImageFont
        self.I, self.D, self.F = Image, ImageDraw, ImageFont
        self.cases, self.cols, self.W, self.H, self.cache, self.fonts = cases, cols, W, H, {}, {}
        self.times = [[t for t, _ in c["shots"]] for c in cases]

    def beat(self, i):
        """They don't all start at once. The one in the middle does right away."""
        return 0 if i == math.ceil(len(self.cases) / self.cols) // 2 * self.cols + self.cols // 2 else (i * 7919 % 100) / 100 * 9

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            f = self.F.truetype("/System/Library/Fonts/SFNS.ttf", size)
            try:
                f.set_variation_by_name("Bold" if bold else "Regular")
            except (OSError, ValueError):
                pass
            self.fonts[key] = f
        return self.fonts[key]

    def screen(self, i, k, w):
        """One Mac's screen, w pixels wide. The same picture is used until something changes on it."""
        if (i, k, w) in self.cache:
            return self.cache[i, k, w]
        front, kind, items = self.cases[i]["shots"][k][1]
        z, h = w / CW, round(w * CH / CW)
        hue = HUES[kind]
        small = w <= 240  # from far away: colours, not details
        mix = lambda a, f: tuple(int(20 + (c - 20) * min(1, f * (1.7 if small else 1))) for c in a)
        im = self.I.new("RGB", (w, h), mix(hue, .16) if small else (24, 24, 30))
        d = self.D.Draw(im)
        d.rectangle([0, 0, w, 28 * z], fill=(12, 12, 16))
        for name, label, role, x, y, iw, ih, look in reversed(items):
            box = [x * z, y * z, (x + iw) * z, (y + ih) * z]
            if box[2] - box[0] < 1 or box[3] - box[1] < 1:
                continue
            fill = {"AXButton": mix(hue, .42), "AXMenuItem": (58, 58, 70), "AXToggle": mix(hue, .6), "AXRadioButton": mix(hue, .35), "AXLink": mix(hue, .3), "AXCell": (34, 34, 42),
                    "AXTextArea": (44, 44, 54), "AXPopUpButton": mix(hue, .5), "AXCloseButton": (255, 95, 87), "AXMenuBarItem": (44, 44, 54)}.get(role, mix(hue, .24) if small else (32, 32, 40))
            if look == "on":
                fill = mix(hue, .85)
            if name == "send":
                fill = hue
            if name in ("note", "ask"):
                fill = (88, 88, 104)
            r = min(9 * z, (box[2] - box[0]) / 2, (box[3] - box[1]) / 2)
            d.rounded_rectangle(box, r, fill=fill) if r > 1 else d.rectangle(box, fill=fill)
            text = label or {"note": look, "ask": look, "talk": "Fixed and installed. All the checks passed."}.get(name, "")
            if name == "box" or name == "body":
                text = look or label
            size = round(15 * z)
            if size >= 5 and text and role != "AXCloseButton" and box[2] - box[0] > 40 * z:
                f = self.font(size)
                keep = max(1, int((box[2] - box[0] - 16 * z) / (size * .54)))
                d.text((box[0] + 10 * z, box[1] + min(ih * z / 2, 22 * z)), text[:keep], font=f, fill=(238, 238, 245), anchor="lm")
        self.cache[i, k, w] = im
        if len(self.cache) > 30000:
            self.cache.pop(next(iter(self.cache)))
        return im

    def frame(self, t, cam, title, tally):
        """cam: (x, y of the middle in cells, how many pixels a cell is wide)."""
        from PIL import Image
        cx, cy, cell = cam
        im = Image.new("RGB", (self.W, self.H), (8, 8, 11))
        d = self.D.Draw(im)
        gap = cell * .07
        pitch_x, pitch_y = cell, (cell - gap) * CH / CW + gap
        w = max(8, round(cell - gap))
        lod = next((s for s in (60, 120, 240, 480, 960, 1440, 1920) if s >= w), 1920)
        for i, c in enumerate(self.cases):
            x = self.W / 2 + (i % self.cols - cx) * pitch_x + gap / 2
            y = self.H / 2 + (i // self.cols - cy) * pitch_y + gap / 2
            h = w * CH / CW
            if x > self.W or y > self.H or x + w < 0 or y + h < 0:
                continue
            now = t - self.beat(i)
            k = max(0, bisect.bisect_right(self.times[i], now) - 1)
            shot = self.screen(i, k, lod)
            shot = shot.resize((w, round(h)), Image.BILINEAR) if lod != w else shot
            wrong = next(((b, why) for b, why in reversed(c["bad"]) if b <= now), None)
            if wrong:
                shot = Image.blend(shot, Image.new("RGB", shot.size, (255, 40, 50)), .28 + .5 * max(0, 1 - (now - wrong[0]) / 4))
            elif now > c["end"]:
                shot = Image.blend(shot, Image.new("RGB", shot.size, (22, 74, 58)), .5)
            im.paste(shot, (round(x), round(y)))
            z = w / CW
            if w >= 90:
                for at, tx, ty in c["taps"]:
                    if 0 <= now - at < 1.6:
                        r = (10 + 44 * (now - at) / 1.6) * z
                        d.ellipse([x + tx * z - r, y + ty * z - r, x + tx * z + r, y + ty * z + r], outline=(255, 255, 255), width=max(1, round(3 * z)))
            last = next(((said, at) for at, said, _ in reversed(c["heard"]) if at <= now and said), None)
            talking = next((on for at, said, on in reversed(c["heard"]) if at <= now and (said == "" or on)), False)
            if last and now - last[1] < 5 and w >= 220:
                size = max(9, round(26 * z))
                f = self.font(size, True)
                tw = min(d.textlength(last[0], font=f), w * .9)
                bx, by = x + w / 2, y + h - 60 * z
                d.rounded_rectangle([bx - tw / 2 - 18 * z, by - 26 * z, bx + tw / 2 + 18 * z, by + 26 * z], 26 * z, fill=(10, 60, 160) if talking else (30, 30, 38))
                d.text((bx, by), last[0], font=f, fill=(255, 255, 255), anchor="mm")
            if wrong and w >= 150:
                f = self.font(max(9, round(34 * z)), True)
                d.rounded_rectangle([x + 20 * z, y + 50 * z, x + 40 * z + d.textlength(wrong[1], font=f) + 20 * z, y + 110 * z], 10 * z, fill=(200, 20, 34))
                d.text((x + 40 * z, y + 80 * z), wrong[1], font=f, fill=(255, 255, 255), anchor="lm")
            if wrong and w < 150:
                d.rectangle([x, y, x + w, y + h], outline=(255, 70, 80), width=2)
                r = 46 * max(0, 1 - (now - wrong[0]) / 5)  # so it's seen from up here
                if r > 1:
                    d.rounded_rectangle([x - r, y - r, x + w + r, y + h + r], 6 + r / 2, outline=(255, 70, 80), width=2)
        d.rectangle([0, self.H - PAD, self.W, self.H], fill=(8, 8, 11))
        d.text((36, self.H - PAD / 2), title, font=self.font(28, True), fill=(245, 245, 250), anchor="lm")
        done, bad = tally
        right = f"{bad} went wrong"
        d.text((self.W - 36, self.H - PAD / 2), right, font=self.font(28, True), fill=(255, 84, 94) if bad else (80, 220, 150), anchor="rm")
        d.text((self.W - 60 - d.textlength(right, font=self.font(28, True)), self.H - PAD / 2), f"{done:,} finished", font=self.font(28), fill=(170, 170, 185), anchor="rm")
        return im


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--against", default="")
    a.add_argument("--cases", type=int, default=1015)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--noise", type=float, default=.35)
    a.add_argument("--secs", type=float, default=15)
    a.add_argument("--still", type=float, default=0, help="one frame at this second, as a picture")
    a.add_argument("--pages", default="", help="a folder of many.py's runs, instead of the pretend macs")
    o = a.parse_args()
    if o.pages:
        return pages(o.pages, o.out, bool(o.still))
    W, H = 1920, 1080
    with tempfile.TemporaryDirectory() as d:
        parts = ([("before", fuzz.at_ref(o.against, d))] if o.against else []) + [("now", str(fuzz.AGENT))]
        tapes = [(name, tape(agent, o.cases, o.seed, o.noise)) for name, agent in parts]
        # the one in the middle is where it starts: the one that goes wrong soonest in the first part, the same one after that
        cols = max(1, round(math.sqrt(o.cases * (W / (H - PAD)) * (CH / CW))))
        mid = math.ceil(o.cases / cols) // 2 * cols + cols // 2
        first = tapes[0][1]
        shale = [i for i, c in enumerate(first) if any(w == "quit Shale" for _, w in c["bad"]) and c["bad"][0][0] < 60]
        soon = min(shale or range(len(first)), key=lambda i: c[0][0] if (c := first[i]["bad"]) else 1e9)
        for _, cases in tapes:
            skip = max(0.0, first[soon]["bad"][0][0] - 6.5) if first[soon]["bad"] else 0
            late = dict(cases[soon])  # that one is shown from just before it happens
            late["shots"] = [(max(0.0, t - skip), x) for t, x in late["shots"]]
            late["taps"] = [(t - skip, x, y) for t, x, y in late["taps"]]
            late["heard"] = [(t - skip, x, on) for t, x, on in late["heard"]]
            late["bad"], late["end"] = [(t - skip, w) for t, w in late["bad"]], late["end"] - skip
            cases[soon], cases[mid] = cases[mid], late
        frames = [(p, f) for p in range(len(tapes)) for f in range(round(o.secs * FPS))]
        if o.still:
            film(tapes, [(len(tapes) - 1 if o.still > o.secs or len(tapes) == 1 else 0, round(o.still % o.secs * FPS))], o, W, H)[0].save(o.out)
            return
        # a worker per stretch of film, each its own clip, joined at the end
        n = 8
        cuts = [frames[i * len(frames) // n:(i + 1) * len(frames) // n] for i in range(n)]
        (Path(d) / "tapes").write_bytes(pickle.dumps(tapes))
        with mp.get_context("spawn").Pool(n) as pool:
            clips = pool.starmap(clip, [(f"{d}/tapes", c, vars(o), W, H, f"{d}/{i}.mp4") for i, c in enumerate(cuts)])
        Path(f"{d}/list").write_text("".join(f"file '{c}'\n" for c in clips))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", f"{d}/list", "-c", "copy", "-movflags", "+faststart", o.out], check=True)
    for name, cases in tapes:
        print(name, sum(bool(c["bad"]) for c in cases), "of", len(cases), "went wrong")


def film(tapes, frames, o, W, H):
    out, painters = [], {}
    for p, f in frames:
        name, cases = tapes[p]
        cols_ = max(1, round(math.sqrt(len(cases) * (W / (H - PAD)) * (CH / CW))))
        P = painters.setdefault(p, Painter(cases, cols_, W, H))
        rows = math.ceil(len(cases) / cols_)
        star = rows // 2 * cols_ + cols_ // 2
        s = f / FPS
        slow = 4.6  # close to life for the first seconds, to see what one of them is
        t = s * 2 if s < slow else slow * 2 + (s - slow) * 2 + (s - slow) ** 2 * .55
        z = ease((s - slow) / 6)
        whole = min(W / cols_, (H - PAD) / rows / (.93 * CH / CW + .07))
        cell = math.exp(math.log(W * .84) * (1 - z) + math.log(whole) * z)
        near = (star % cols_ + .5, star // cols_ + .5 + .02)
        far = (cols_ / 2, rows / 2 + PAD / 2 / (whole * (.93 * CH / CW + .07)))
        k = (1 / cell - 1 / (W * .84)) / (1 / whole - 1 / (W * .84)) if whole < W * .84 else 0
        cam = (near[0] + (far[0] - near[0]) * k, near[1] + (far[1] - near[1]) * k, cell)
        off = P.beat
        tally = sum(t - off(i) > c["end"] for i, c in enumerate(cases)), sum(bool(c["bad"]) and c["bad"][0][0] <= t - off(i) for i, c in enumerate(cases))
        out.append(P.frame(t, cam, f"Shale, {name}: {len(cases):,} sessions at once", tally))
    return out


def pages(folder: str, out: str, still: bool = False) -> None:
    """Screenshots from many.py, side by side, with where it clicked."""
    import json
    from PIL import Image, ImageDraw, ImageFont
    W, H, cols, rows = 1920, 1080, 8, 6
    runs = [d for d in sorted(Path(folder).glob("sim-*-dev[0-9]*"), key=lambda d: int(d.name.rsplit("dev", 1)[1]) * 7919 % 1009) if len(list(d.glob("turn_*.jpg"))) >= 2]
    kinds, picked = {}, []
    for d in runs:  # some of everything
        k = d.name.split("-")[-2]
        if kinds.get(k, 0) < 4:
            kinds[k] = kinds.get(k, 0) + 1
            picked.append(d)
    font = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 13)
    w, h = W // cols, H // rows
    cells = []
    for d in picked[:cols * rows]:
        log = [json.loads(x) for x in (d / "log.jsonl").read_text().splitlines()]
        last = max(i for i, x in enumerate(log) if x["event"] == "start")
        said = next((x["text"] for x in reversed(log[last:]) if x["event"] == "steer"), log[last]["goal"])
        taps = {x["turn"]: [(float(a), float(b)) for a, b in __import__("re").findall(r'"x": ([\d.]+), "y": ([\d.]+)', x["raw"])] for x in log[last:] if x["event"] == "turn"}
        shots = []
        for p in sorted(d.glob("turn_*.jpg"))[:8]:
            im = Image.open(p).convert("RGB")
            im.thumbnail((w - 6, h - 26))
            shots.append((im, taps.get(int(p.stem[5:]), [])))
        cells.append((said, shots))
    ff = None if still else subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    for f in range(100 if still else 0, 101 if still else 12 * FPS):
        im = Image.new("RGB", (W, H), (8, 8, 11))
        dr = ImageDraw.Draw(im)
        for i, (said, shots) in enumerate(cells):
            x, y = i % cols * w + 3, i // cols * h + 2
            t = f / FPS / 1.3 + (i * 7919 % 100) / 100
            k = int(t) % (len(shots) + 1)  # stays on the last one for a beat
            shot, taps = shots[min(k, len(shots) - 1)]
            ox = x + (w - 6 - shot.width) // 2
            im.paste(shot, (ox, y))
            if k < len(shots):
                for a, b in taps:
                    r = 3 + 13 * (t % 1)
                    dr.ellipse([ox + a / 1000 * shot.width - r, y + b / 1000 * shot.height - r, ox + a / 1000 * shot.width + r, y + b / 1000 * shot.height + r], outline=(255, 70, 90), width=2)
            while dr.textlength(said, font=font) > w - 14:
                said = said[:-2].rstrip("… ") + "…"
            dr.text((x + (w - 6) / 2, y + h - 15), said, font=font, fill=(205, 205, 218), anchor="mm")
        if still:
            return im.save(out)
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    ff.wait()


def clip(tapes, frames, o, W, H, to):
    tapes = pickle.loads(Path(tapes).read_bytes())
    o = argparse.Namespace(**o)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", to], stdin=subprocess.PIPE)
    for i in range(0, len(frames), 15):
        for im in film(tapes, frames[i:i + 15], o, W, H):
            p.stdin.write(im.tobytes())
    p.stdin.close()
    p.wait()
    return to


if __name__ == "__main__":
    main()
