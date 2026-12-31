import subprocess
import sys

import sky

HOLD = "import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR); fcntl.flock(fd, fcntl.LOCK_EX); print('held', flush=True); sys.stdin.read()"


def test_one_shale_at_a_time_uses_screencapturekit(monkeypatch, tmp_path):
    """Two of them flood macOS's capture service until neither gets a picture."""
    monkeypatch.setattr(sky, "CLAIM", str(tmp_path / "lock"))
    monkeypatch.setattr(sky, "_claim", None)
    monkeypatch.setattr(sky.ScreenCaptureKit, "SCShareableContent", None)  # touching it is an error
    other = subprocess.Popen([sys.executable, "-c", HOLD, sky.CLAIM], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline() == "held\n"
    c = sky.ScreenCapturer.__new__(sky.ScreenCapturer)
    c.max_edge, c._use_cli, c.hidden = 1440, False, []
    c._init_sck()
    assert c._use_cli and c._screen_w > 0
    other.communicate("")  # it quit: the next one to look gets it, and keeps it
    assert sky.claim_capture() and sky.claim_capture()


def test_shales_own_windows():
    """What it looks like on macOS 27 (Dec 26 2026): the visible panel has no name, a hidden host has it."""
    assert sky._floats("", 25, 560, 130) and sky._floats("", 25, 430, 350) and sky._floats("shale-log", 3, 430, 350) and sky._floats("shale-capsule", 3, 560, 130)
    for w in (("", 25, 36, 37), ("Item-0", 25, 36, 37), ("Shale", 0, 368, 671), ("", 101, 240, 180), ("", 25, 1800, 1169)):
        assert not sky._floats(*w), w


def test_the_console_is_left_out_as_soon_as_it_shows(monkeypatch):
    """It appears with its first line, long after the filter was made."""
    from types import SimpleNamespace as N
    up, inits = [(7, True, (0, 0, 560, 130))], []
    c = sky.ScreenCapturer.__new__(sky.ScreenCapturer)
    c._use_cli, c.hidden, c._lock = False, [N(windowID=lambda: 7)], sky.threading.Lock()
    monkeypatch.setattr(sky, "floating", lambda: up)
    monkeypatch.setattr(c, "_init_sck", lambda: (inits.append(len(up)), setattr(c, "hidden", [N(windowID=lambda n=n: n) for n, *_ in up])))
    monkeypatch.setattr(c, "_shoot", lambda _: "picture")
    monkeypatch.setattr(c, "_encode", lambda cg: cg)
    monkeypatch.setattr(sky, "one_colour", lambda shot: False)
    assert c.capture() == c.capture() == "picture" and inits == []
    up.append((9, False, (1370, 819, 430, 350)))
    c.capture(), c.capture()
    assert inits == [2] and len(c.hidden) == 2
    up.append((11, True, (0, 0, 560, 130)))
    monkeypatch.setattr(c, "_init_sck", lambda: inits.append("again"))  # macOS doesn't list it: no use asking every time
    c.capture(), c.capture()
    assert inits == [2, "again"]


def _flat(grey, menu_bar=False):
    import Quartz
    ctx = Quartz.CGBitmapContextCreate(None, 1440, 900, 8, 1440 * 4, Quartz.CGColorSpaceCreateDeviceRGB(), Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetRGBFillColor(ctx, grey, grey, grey, 1)
    Quartz.CGContextFillRect(ctx, ((0, 0), (1440, 900)))
    if menu_bar:
        Quartz.CGContextSetRGBFillColor(ctx, 0, 0, 0, 1)
        Quartz.CGContextFillRect(ctx, ((60, 880), (50, 9)))
    return Quartz.CGBitmapContextCreateImage(ctx)


def test_an_empty_picture_is_no_screen(monkeypatch):
    c = sky.ScreenCapturer.__new__(sky.ScreenCapturer)
    c._use_cli, c.hidden, c._lock, c.quality = False, [], sky.threading.Lock(), 0.68
    c._screen_w, c._screen_h, c._origin_x, c._origin_y = 1440.0, 900.0, 0.0, 0.0
    monkeypatch.setattr(sky, "floating", lambda: [])
    pictures = {"kit": _flat(1), "cli": _flat(1, menu_bar=True)}
    monkeypatch.setattr(c, "_shoot", lambda _: pictures["kit"])
    monkeypatch.setattr(c, "_capture_cli", lambda: c._encode(pictures["cli"]))
    assert c.capture() == c._encode(pictures["cli"]) and c._use_cli  # and it stays with what works, until recover() finds the other is back
    c._use_cli, pictures["cli"] = False, _flat(0)
    assert c.capture() == c._encode(pictures["kit"]) and not c._use_cli  # both the same: that's what's on screen
    pictures["kit"] = _flat(1, menu_bar=True)
    monkeypatch.setattr(c, "_capture_cli", lambda: 1 / 0)  # not needed
    assert c.capture() == c._encode(pictures["kit"])


def test_without_screencapturekit_only_what_can_be_seen_is_painted_over(monkeypatch):
    monkeypatch.setattr(sky, "floating", lambda: [(7, True, (620.0, 0.0, 560.0, 130.0)), (9, False, (1370.0, 819.0, 430.0, 350.0))])
    monkeypatch.setattr(sky.subprocess, "run", lambda argv, **k: open(argv[-1], "wb").close())
    monkeypatch.setattr(sky.Quartz, "CGImageSourceCreateWithURL", lambda *a: None)
    monkeypatch.setattr(sky.Quartz, "CGImageSourceCreateThumbnailAtIndex", lambda *a: None)
    monkeypatch.setattr(sky.Quartz, "CGImageGetWidth", lambda _: 1440)
    painted = []
    monkeypatch.setattr(sky, "paint_over", lambda cg, boxes: painted.extend(boxes))
    c = sky.ScreenCapturer.__new__(sky.ScreenCapturer)
    c.max_edge, c._screen_w, c._origin_x, c._origin_y = 1440, 1440.0, 0.0, 0.0
    monkeypatch.setattr(c, "_encode", lambda cg: cg)
    c._capture_cli()
    assert painted == [(620.0, 0.0, 560.0, 130.0)]
