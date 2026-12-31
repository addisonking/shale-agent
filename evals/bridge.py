"""Drives agent.py the way Shale does, over pipes. Screen and hands are faked; the model is real."""
import json, os, queue, subprocess, threading, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
SHIM = r'''
import sys, runpy, Quartz
sys.path.insert(0, sys.argv[1])
import sky
from pathlib import Path
jpg = Path(sys.argv[2]).read_bytes()
class Still:
    def __init__(self, *a, **k): pass
    def capture(self): return jpg, 1440, 931, 1440.0, 931.0, 0.0, 0.0
    def recover(self): pass
sky.ScreenCapturer = Still
sky.get_os_context = lambda *a: 'App: Safari | Window: "Shop" | 2 windows'
sky.label_at = lambda x, y: ""
sky.open_windows = lambda: 'Safari "Shop"'
sky.default_browser = lambda: "Safari"
sky.closes_window_at = lambda x, y: ""
sky.enter_sends = lambda: False
sky.open_app = lambda n: f"opened {n}"
sky.open_url = lambda u, a="": f"opened {u}"
sky._front_title = lambda: "Shop"
sky._host_pids = lambda: set()
sky.system_prompt = lambda: False
sky.windowless_front = lambda: ""
Still.hidden = [1]
sky.wait_title_settle = lambda *a, **k: None
import AppKit
sky.exec_action.__globals__["os"].environ["SKY_DRY"] = "1"
Quartz.CGPreflightScreenCaptureAccess = lambda: True
sys.argv = [sys.argv[1] + "/agent.py"]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
p = subprocess.Popen([R / ".venv/bin/python", "-c", SHIM, str(R), str(R / "evals/lamps.jpg")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
                     env={**os.environ, "HOME": "/tmp"})
say = lambda **m: (p.stdin.write(json.dumps(m) + "\n"), print("  ->", m, flush=True))
lines = queue.Queue()
threading.Thread(target=lambda: [lines.put(l) for l in p.stdout], daemon=True).start()


def get(t0, wait=45):
    """The next message that isn't a step. None when nothing comes."""
    while True:
        try:
            m = json.loads(lines.get(timeout=wait))
        except queue.Empty:
            return None
        if m["state"] == "models":
            continue
        print(f"  <- {m}  {time.time() - t0:.1f}s", flush=True)
        if m["state"] != "step":
            return m


def ends(state, has="", within=45.0):
    m = get(time.time(), within)
    assert m and m["state"] == state and has in m["text"], (state, has, m)


now = time.time
print("a question"); say(say="how much is the Reed lamp?"); ends("working"); ends("done", "75")
print("stop"); say(say="add every lamp on the page to the cart, one at a time"); ends("working"); time.sleep(1.5)
t = now(); say(stop=True); ends("stopped"); assert now() - t < 1
print("change course"); say(say="add every lamp on the page to the cart, one at a time"); ends("working"); time.sleep(1.2)
say(listen=True); time.sleep(.6); say(say="actually never mind that, just tell me the price of the Pixel lamp"); ends("done", "19")
print("starts mid-sentence"); say(listen=True); say(hear="Scroll down and then"); ends("working", within=2); time.sleep(1.2)
say(say="Scroll down and then tell me what the Dome lamp costs"); ends("done", "32")
print("taken back once it began"); say(listen=True); say(hear="Open my mail and then"); ends("working", within=2); say(stop=True); ends("stopped", within=2)
print("taken back before it began: no ending, and the next one is fine")
say(listen=True); say(stop=True); assert get(now(), 1) is None; say(say="how much is the Arc lamp?"); ends("working"); ends("done", "48")
t = now(); p.stdin.close(); p.wait(3); print("exits on eof", round(now() - t, 2), "s")
