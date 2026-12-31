"""The agent's own pointer: a blue one that shows where it is working, so its moves can be told from yours.

Drawing takes a process of its own (this file, run as a program): AppKit wants the main thread, which is busy here. It draws one small
window that lets clicks through, fades when there's nothing going on, and ends with the pipe it reads from, so whatever happens to the
agent, no pointer is left behind.

The clicks are still the real mouse: menus, title bars and anything that waits for a hover ignore clicks that are only sent to their app
(tried on a test Mac, Dec 31 2026). It is borrowed, out of sight, and goes back to where the user had it."""
import ctypes
import functools
import math
import os
import subprocess
import sys
import threading
import time

import Quartz

LAYER = 1717  # above open menus, below the lock screen. Nothing else is there, so sky.top_window knows it by this
SIZE = 80  # of its window. The tip is in the middle: there has to be room for the ring and the glow
BLUE = "2f95ff"  # what commands are on the island
VOICE_IDLE, IDLE = 30.0, 10.0  # fades by itself after this long. A spoken command says when it's over, an agent on MCP never does
QUIT = 60.0  # nothing shown for this long: the process goes too
BACK, BACK_RIGHT = 0.15, 0.6  # when the mouse goes back after a click. Some apps open their context menu where the mouse is by then
LANDS = 0.6  # the longest a click waits for the pointer. The first one may find it still starting
NOTICE = 0.05  # macOS needs a moment before it says the mouse is where we just put it

idle = VOICE_IDLE
_lock = threading.RLock()
_drawing: subprocess.Popen | None = None
_news = threading.Condition()
_shown = _landed = 0  # moves asked for, and the last one that got there
_mute = False  # it didn't say so in time. No more waiting until it does
_home: tuple[float, float] | None = None  # where the user had the mouse, while we have it
_left: tuple[tuple[float, float], float] = ((0.0, 0.0), 0.0)  # where we put it, and when
_back: threading.Timer | None = None
_hidden = False


# ---------------------------------------------------------------------------
# Showing it
# ---------------------------------------------------------------------------


def warm() -> None:
    """Have it ready: it takes a moment to start."""
    global _drawing, _mute
    with _lock:
        if _drawing is None or _drawing.poll() is not None:
            if _drawing:
                _drawing.stdin.close()
            _drawing = subprocess.Popen([sys.executable, os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)  # what goes wrong there is in our log
            os.set_blocking(_drawing.stdin.fileno(), False)
            _mute = False
            threading.Thread(target=_listen, args=(_drawing,), daemon=True).start()


def _listen(it: subprocess.Popen) -> None:
    """It says which move got there."""
    global _landed, _mute
    for line in it.stdout:
        with _news:
            _landed, _mute = max(_landed, int(line)), False
            _news.notify_all()
    it.stdout.close()


def _tell(line: str, start: bool = False) -> None:
    """Never worth an error or a wait: without a pointer the click is just as good."""
    with _lock:
        try:
            if start:
                warm()
            if _drawing and _drawing.poll() is None:
                os.write(_drawing.stdin.fileno(), f"{line}\n".encode())
        except OSError:
            pass


def show(x: float, y: float, press: bool = False) -> int:
    global _shown
    fx, fy = _home or _mouse()  # the first time it comes from where the user's own is
    _shown += 1
    _tell(f"to {x:.1f} {y:.1f} {int(press)} {idle:g} {fx:.1f} {fy:.1f} {_shown}", start=True)
    return _shown


def lands(move: int, given_up=lambda: False) -> None:
    """Wait until it's there: a click while it's still on its way looks like it happened somewhere else. Never for long, and not at all
    for one that isn't drawn."""
    global _mute
    until = time.monotonic() + LANDS
    with _news:
        while _landed < move and not _mute and _drawing and _drawing.poll() is None and not given_up():
            if (left := until - time.monotonic()) <= 0:
                _mute = True
                break
            _news.wait(min(left, 0.02))


def reach(x: float, y: float, given_up=lambda: False) -> None:
    lands(show(x, y), given_up)


def stay() -> None:
    """Still busy, only not with the mouse."""
    _tell(f"stay {idle:g}")


def over() -> None:
    """That was it. A mouse that was moved somewhere as the last thing stays: that's what they asked for."""
    global _home
    with _lock:
        if _back is None:
            _home = None
    _tell("over")


# ---------------------------------------------------------------------------
# Borrowing the mouse
# ---------------------------------------------------------------------------


def _mouse() -> tuple[float, float]:
    at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return float(at.x), float(at.y)


def _hide(on: bool) -> None:
    """The user's arrow would jump to the click and back. Only ever while a timer runs that shows it again, and macOS shows it by itself
    when this process ends. Hiding it from behind another app takes a private switch: without that it's only seen jumping."""
    global _hidden
    if on == _hidden:
        return
    try:
        if on:
            _may_hide()
        (Quartz.CGDisplayHideCursor if on else Quartz.CGDisplayShowCursor)(Quartz.CGMainDisplayID())
        _hidden = on
    except Exception as e:  # never worth a click
        print(f"[pointer] {e!r}", flush=True)


@functools.cache
def _may_hide() -> None:
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFStringCreateWithCString.restype, cf.CFStringCreateWithCString.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cg.CGSSetConnectionProperty.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    me, key = cg._CGSDefaultConnection(), cf.CFStringCreateWithCString(None, b"SetsCursorInBackground", 0x08000100)  # utf-8
    cg.CGSSetConnectionProperty(me, me, key, ctypes.c_void_p.in_dll(cf, "kCFBooleanTrue"))


def _moved() -> tuple[float, float]:
    """How far the user moved it since we put it somewhere."""
    now, (put, when) = _mouse(), _left
    by = now[0] - put[0], now[1] - put[1]
    return (0.0, 0.0) if time.monotonic() - when < NOTICE or max(map(abs, by)) <= 2 else by


def _home_now() -> tuple[float, float]:
    """Where they had it, plus how far they moved it while it was ours."""
    dx, dy = _moved()
    to = _home[0] + dx, _home[1] + dy
    return to if Quartz.CGGetDisplaysWithPoint(to, 1, None, None)[2] else _home


def borrow(hide: bool = True) -> None:
    """Before the first event of a move. Always followed by `give_back`."""
    global _home, _back
    with _lock:
        if _back:
            _back.cancel()
            _back = None
            _home = _home_now()
        elif _home is None or _moved() != (0, 0):  # left somewhere to hover, and they took it from there: it's theirs again
            _home = _mouse()
        _hide(hide)


def give_back(x: float, y: float, after: float | None) -> None:
    """It's at x, y now, and goes home `after` that many seconds. None: it stays until the next move, for what only shows under a mouse."""
    global _left, _back
    with _lock:
        _left = (x, y), time.monotonic()
        if after is not None and _home is not None:
            _back = threading.Timer(after, _return)
            _back.daemon = True
            _back.start()
        else:
            _hide(False)


def settle() -> None:
    """Before this process ends: a click that just went out still has the mouse. `shale "do this"` quits the moment it's done."""
    if back := _back:
        back.join(BACK_RIGHT + 0.1)


def _return() -> None:
    global _home, _back
    with _lock:
        if _back is not threading.current_thread() or _home is None:
            return  # borrowed again just now
        try:
            Quartz.CGWarpMouseCursorPosition(_home_now())
            Quartz.CGAssociateMouseAndMouseCursorPosition(True)  # else macOS ignores the real mouse for a quarter of a second
        finally:
            _home = _back = None
            _hide(False)


# ---------------------------------------------------------------------------
# Drawing it, in the other process
# ---------------------------------------------------------------------------


def drawing(scale: float):
    """(all of it, the arrow, the ring, what lights up). The tip is at 0, 0 of the arrow, so it leans and shrinks towards the spot it presses."""
    import objc

    kind = lambda name: objc.lookUpClass(name).layer()  # noqa: E731
    colour = lambda rgb, a=1.0: Quartz.CGColorCreateSRGB(*(int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4)), a)  # noqa: E731

    # an arrowhead with every corner rounded, the same on both sides of its diagonal
    corners = [((0, 0), 1.6), ((23, -8.4), 1.5), ((10.8, -10.8), 2.2), ((8.4, -23), 1.5)]
    path = Quartz.CGPathCreateMutable()
    Quartz.CGPathMoveToPoint(path, None, 4.2, -11.5)
    for i, ((x, y), r) in enumerate(corners):
        nx, ny = corners[(i + 1) % 4][0]
        Quartz.CGPathAddArcToPoint(path, None, x, y, nx, ny, r)
    Quartz.CGPathCloseSubpath(path)

    def shape(fill, rim: float = 0):
        it = kind("CAShapeLayer")
        it.setPath_(path)
        it.setFillColor_(fill)
        it.setStrokeColor_(fill if rim else None)
        it.setLineWidth_(rim * 2)
        it.setLineJoin_("round")
        it.setContentsScale_(scale)
        return it

    def shadow(it, rgb: str, opacity: float, radius: float, down: float) -> None:
        it.setShadowColor_(colour(rgb))
        it.setShadowOpacity_(opacity)
        it.setShadowRadius_(radius)
        it.setShadowOffset_((0, -down))

    everything, arrow = kind("CALayer"), kind("CALayer")
    everything.setFrame_(((0, 0), (SIZE, SIZE)))
    arrow.setPosition_((SIZE / 2, SIZE / 2))
    glow = shape(colour(BLUE), 1)
    shadow(glow, BLUE, 0.55, 7, 1)
    white = shape(colour("ffffff"), 1.5)
    shadow(white, "04122b", 0.3, 1.6, 1)
    blue = kind("CAGradientLayer")
    blue.setFrame_(((0, -24), (24, 24)))
    blue.setColors_([colour("6cc4ff"), colour(BLUE), colour("1262ff")])
    blue.setStartPoint_((0.05, 0.95))
    blue.setEndPoint_((0.75, 0.25))
    cut = shape(colour("000000"))
    cut.setPosition_((0, 24))
    blue.setMask_(cut)
    blue.setContentsScale_(scale)
    for it in (glow, white, blue):
        arrow.addSublayer_(it)

    ring = kind("CAShapeLayer")
    ring.setPath_(Quartz.CGPathCreateWithEllipseInRect(((-20, -20), (40, 40)), None))
    ring.setPosition_((SIZE / 2, SIZE / 2))
    ring.setFillColor_(colour(BLUE, 0.22))
    ring.setStrokeColor_(colour("63bdff", 0.95))
    ring.setLineWidth_(1.5)
    ring.setOpacity_(0)
    ring.setContentsScale_(scale)
    everything.addSublayer_(ring)
    everything.addSublayer_(arrow)
    return everything, arrow, ring, glow


def main() -> None:
    import Cocoa
    import objc
    from PyObjCTools import AppHelper

    app = Cocoa.NSApplication.sharedApplication()
    app.setActivationPolicy_(Cocoa.NSApplicationActivationPolicyProhibited)  # no Dock icon, never in front, and in nobody's list of apps

    panel = Cocoa.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        ((0, 0), (SIZE, SIZE)), Cocoa.NSWindowStyleMaskBorderless | Cocoa.NSWindowStyleMaskNonactivatingPanel, Cocoa.NSBackingStoreBuffered, False)
    panel.setLevel_(LAYER)
    panel.setOpaque_(False)
    panel.setBackgroundColor_(Cocoa.NSColor.clearColor())
    panel.setHasShadow_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setHidesOnDeactivate_(False)
    panel.setAnimationBehavior_(Cocoa.NSWindowAnimationBehaviorNone)
    panel.setCollectionBehavior_(Cocoa.NSWindowCollectionBehaviorCanJoinAllSpaces | Cocoa.NSWindowCollectionBehaviorFullScreenAuxiliary
                                 | Cocoa.NSWindowCollectionBehaviorStationary | Cocoa.NSWindowCollectionBehaviorIgnoresCycle)
    # in no screenshot, like the island: every two would look different, and it hides what it points at. SHALE_POINTER_FILM=1 to film it
    if not os.environ.get("SHALE_POINTER_FILM"):
        panel.setSharingType_(Cocoa.NSWindowSharingNone)
    view = panel.contentView()
    view.setWantsLayer_(True)
    everything, arrow, ring, glow = drawing(max(float(s.backingScaleFactor()) for s in Cocoa.NSScreen.screens()))
    view.layer().addSublayer_(everything)

    def animate(layer, key: str, a: float, b: float, secs: float, spring: float = 0, keep: bool = False) -> None:
        it = objc.lookUpClass("CASpringAnimation" if spring else "CABasicAnimation").animationWithKeyPath_(key)
        it.setFromValue_(a)
        it.setToValue_(b)
        if spring:
            it.setStiffness_(420)
            it.setDamping_(spring)
            secs = it.settlingDuration()
        else:
            it.setTimingFunction_(objc.lookUpClass("CAMediaTimingFunction").functionWithName_("easeOut"))
        it.setDuration_(secs)
        if keep:
            it.setFillMode_("forwards")
            it.setRemovedOnCompletion_(False)
        layer.addAnimation_forKey_(it, key)

    def pressed() -> None:
        animate(arrow, "transform.scale", 0.74, 1, 0, spring=17)
        animate(ring, "transform.scale", 0.12, 1, 0.45)
        animate(ring, "opacity", 1, 0, 0.45)
        animate(glow, "shadowOpacity", 1, 0.55, 0.45)

    def there(move: int) -> None:
        try:
            os.write(1, f"{move}\n".encode())
        except OSError:  # nobody is listening any more
            pass

    at = {"now": (0.0, 0.0), "from": (0.0, 0.0), "to": (0.0, 0.0), "began": 0.0, "secs": 0.0, "press": False, "shown": False, "alone": False, "move": 0}
    timers: dict[str, object] = {}

    def stop(name: str) -> None:
        if t := timers.pop(name, None):
            t.invalidate()

    def later(name: str, secs: float, do, again: bool = False) -> None:
        stop(name)
        timers[name] = Cocoa.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(secs, again, lambda _: do())

    def place(x: float, y: float) -> None:
        at["now"] = x, y
        top = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.height  # AppKit counts from the bottom of the main screen
        panel.setFrameOrigin_((x - SIZE / 2, top - y - SIZE / 2))

    def lean(angle: float) -> None:
        objc.lookUpClass("CATransaction").begin()
        objc.lookUpClass("CATransaction").setDisableActions_(True)
        arrow.setAffineTransform_(Quartz.CGAffineTransformMakeRotation(angle))
        objc.lookUpClass("CATransaction").commit()

    def fade(to: float, secs: float, done=None) -> None:
        Cocoa.NSAnimationContext.beginGrouping()
        Cocoa.NSAnimationContext.currentContext().setDuration_(secs)
        panel.animator().setAlphaValue_(to)
        Cocoa.NSAnimationContext.endGrouping()
        if done:
            later("faded", secs + 0.05, done)

    def frame() -> None:
        """Along a slight curve, leaning into it, like a hand would."""
        t = min(1.0, (time.monotonic() - at["began"]) / at["secs"]) if at["secs"] else 1.0
        k = 1 - (1 - t) ** 3
        (ax, ay), (bx, by) = at["from"], at["to"]
        dx, dy, bow = bx - ax, by - ay, math.sin(math.pi * k)
        far = math.hypot(dx, dy) or 1.0
        side = min(28.0, far * 0.07) * (1 if dx >= 0 else -1)
        place(ax + dx * k + dy / far * side * bow, ay + dy * k - dx / far * side * bow)
        lean(-0.2 * dx / far * min(1.0, far / 300) * math.sin(math.pi * t))
        if t >= 1:
            stop("frame")
            there(at["move"])
            if at["press"]:
                at["press"] = False
                pressed()
            if then := at.pop("then", None):
                glide(*then)

    def hide() -> None:
        stop("idle")
        if at["shown"]:
            at["shown"] = False
            animate(arrow, "transform.scale", 1, 0.6, 0.22, keep=True)
            fade(0, 0.22, lambda: panel.orderOut_(None))
        if not at["alone"]:
            later("quit", QUIT, lambda: os._exit(0))

    def go(x: float, y: float, press: bool, secs: float, fx: float, fy: float, move: float) -> None:
        stop("quit")
        stop("faded")
        if not at["shown"]:
            place(fx, fy)
            panel.setAlphaValue_(0)
            panel.orderFrontRegardless()
            at["shown"] = True
            animate(arrow, "transform.scale", 0.5, 1, 0, spring=24)
        fade(1, 0.1)
        later("idle", secs, hide)
        if at["press"]:
            at["then"] = x, y, press, int(move)  # first there, then on: a drag, or two quick clicks. With more than that it skips some, not to fall behind
        else:
            glide(x, y, press, int(move))

    def glide(x: float, y: float, press: bool, move: int) -> None:
        still = Cocoa.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
        far = math.hypot(x - at["now"][0], y - at["now"][1])
        # quick: the click waits for it
        at.update({"from": at["now"], "to": (x, y), "began": time.monotonic(), "secs": 0 if still or far < 1 else min(0.22, 0.1 + far / 8000), "press": press, "move": move})
        if at["secs"]:
            later("frame", 1 / 120, frame, again=True)
        else:
            frame()

    def hear(line: str) -> None:
        what, *n = line.split()
        if what == "to":
            go(float(n[0]), float(n[1]), n[2] == "1", *map(float, n[3:7]))
        elif what == "stay" and at["shown"]:
            later("idle", float(n[0]), hide)
        elif what == "over" and at["shown"]:
            later("idle", 0.8, hide)  # long enough to see the last click land

    def read() -> None:
        for line in sys.stdin:
            if line.strip():
                AppHelper.callAfter(hear, line)
        AppHelper.callAfter(gone)

    def gone() -> None:
        """The agent is, however that went. The last click may be from just now, so it fades like always."""
        at["alone"] = True
        if at["shown"]:
            later("idle", 0.3, hide)
        later("quit", 0.7 if at["shown"] or "faded" in timers else 0, lambda: os._exit(0))

    threading.Thread(target=read, daemon=True).start()
    later("quit", QUIT, lambda: os._exit(0))
    app.run()


if __name__ == "__main__":
    main()
