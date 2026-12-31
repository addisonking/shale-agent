"""Who does the thinking: OpenCode (Go, its free models, your own), Claude Code, Codex or Antigravity.

The loop in sky.py speaks one format, OpenAI's /chat/completions. OpenCode's providers speak it already. The other three are
the programs you're signed in to: `Program` runs them and answers in that format, so the loop can't tell. Each request is a
new conversation (old screenshots make clicks drift) and none of them gets tools, files or your settings: all they do is look
at a picture and say what to click. Their own sign-in and limits apply. Nothing here reads their credentials.
"""
import atexit
import base64
import json
import os
import pwd
import queue
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

import httpx

GO = "https://opencode.ai/inference/go/openai/v1"
DEFAULT = {"provider": "opencode-go", "model": "muse-ember-1.1", "effort": "minimal"}
DEFAULT_MODEL = DEFAULT["model"]
# the real home: secondary Shale profiles can run with HOME pointed elsewhere
HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
# an app started by macOS gets a bare PATH
PATHS = [HOME / ".local/bin", HOME / ".bun/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), HOME / ".opencode/bin", HOME / ".npm-global/bin"]
ROOM = Path(os.environ.get("TMPDIR", "/tmp")) / "shale-agent-room"  # an empty folder to run them in
AGY_DIR = ROOM / ".gemini"  # isolated so agy doesn't load user skills/MCPs or pollute ~/.gemini history
_CANCEL = object()


class Cancel:
    """Thread-safe abort handle: set() runs every registered hook once, right away, even during TTFT."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done = False
        self._hooks: list[Callable[[], None]] = []

    def is_set(self) -> bool:
        return self._done

    def on_cancel(self, fn: Callable[[], None]) -> None:
        with self._lock:
            run = self._done
            if not run:
                self._hooks.append(fn)
        if run:
            try:
                fn()
            except Exception:
                pass

    def set(self) -> None:
        with self._lock:
            if self._done:
                return
            self._done = True
            hooks, self._hooks = self._hooks, []
        for fn in hooks:
            try:
                fn()
            except Exception:
                pass


class Refused(RuntimeError):
    """The provider said no, in words for the island."""


def program(name: str) -> str | None:
    return shutil.which(name, path=os.pathsep.join([*map(str, PATHS), os.environ.get("PATH", "")]))


def environment() -> dict[str, str]:
    """The basics only. Whatever started us (a terminal, a coding agent) leaves things in ours that change what they do:
    keys that bill someone else, certificates, "you're running inside another Claude"."""
    env = {k: v for k, v in os.environ.items() if k in ("USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "SSH_AUTH_SOCK", "__CF_USER_TEXT_ENCODING") or k.upper().endswith("_PROXY")}
    return {**env, "HOME": str(HOME), "PATH": os.pathsep.join([*map(str, PATHS), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])}


def refusal(text: str, who: str) -> Refused:
    """Their error in a few words. Limits and sign-ins are the ones that happen."""
    low = text.lower()
    if re.search(r"usage.?limit|rate.?limit|limit reached|hit your .*limit|quota|exhausted|too many requests|\b429\b", low):
        return Refused(f"{who} limit reached")
    if re.search(r"log ?in|sign ?in|logged out|unauthori[sz]ed|authenticat|\b401\b", low):
        return Refused(f"Sign in to {who} again")
    if re.search(r"model.{0,40}(?:not (?:found|supported|available)|does not exist|doesn't exist|invalid)", low):
        return Refused(f"{who} doesn't have that model")
    return Refused(f"{who} is having trouble")


# ---------------------------------------------------------------------------
# a program that answers like a server
# ---------------------------------------------------------------------------


def split(messages: list[dict[str, Any]]) -> tuple[str, str, list[tuple[str, bytes]]]:
    """(system prompt, everything said as one text, [(type, bytes)] of the newest pictures)."""
    system, said, pictures = "", [], []
    turns = [m for m in messages if m["role"] != "system"]
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    for i, m in enumerate(turns):
        parts = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        text = "\n".join(p["text"] for p in parts if p.get("type") == "text")
        if any(p.get("type") == "image_url" for p in parts):  # a question about a screenshot can come after it, in a message of its own
            urls = [p["image_url"]["url"].split(",", 1) for p in parts if p.get("type") == "image_url"]
            pictures = [(head[5:].split(";")[0], base64.b64decode(data)) for head, data in urls]
        if i == len(turns) - 1:
            said.append(text)
        else:
            said.append(f"[{'you answered' if m['role'] == 'assistant' else 'earlier'}] {text}")
    return system, "\n\n".join(said), pictures


class _Stream(httpx.SyncByteStream):
    def __init__(self, pieces: Iterator[str]):
        self.pieces = pieces

    def __iter__(self) -> Iterator[bytes]:
        for text in self.pieces:
            yield b"data: " + json.dumps({"choices": [{"delta": {"content": text}}]}).encode() + b"\n\n"
        yield b"data: [DONE]\n\n"

    def close(self) -> None:
        self.pieces.close()  # type: ignore[attr-defined]  # runs the generator's finally: the program is told to stop


class Program(httpx.BaseTransport):
    """Subclasses yield the answer in pieces, and stop the work when closed or cancelled early."""
    who = ""

    def ask(self, model: str, effort: str | None, system: str, text: str, pictures: list[tuple[str, bytes]], cancel: Cancel | None = None) -> Iterator[str]:
        raise NotImplementedError

    def warm(self) -> None:
        """Get the slow part of the next answer over with: the button just went down."""

    def drop(self) -> None:
        """Nobody needs it for now."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "POST":
            return httpx.Response(200, json={})
        p = json.loads(request.content)
        cancel = (request.extensions or {}).get("cancel")
        pieces = self.ask(p["model"], p.get("reasoning_effort"), *split(p["messages"]), cancel=cancel)
        if p.get("stream"):
            return httpx.Response(200, stream=_Stream(pieces))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "".join(pieces)}}]})


class Lines:
    """A child process that talks json lines both ways."""

    def __init__(self, argv: list[str]):
        ROOM.mkdir(parents=True, exist_ok=True)
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=ROOM, env=environment())
        _children.add(self.p)
        self.lock = threading.Lock()

    def send(self, m: dict[str, Any]) -> None:
        with self.lock:
            try:
                self.p.stdin.write(json.dumps(m).encode() + b"\n")
                self.p.stdin.flush()
            except (BrokenPipeError, ValueError):
                pass  # it's gone: reading says so

    def read(self) -> Iterator[dict[str, Any]]:
        for line in self.p.stdout:
            try:
                yield json.loads(line)
            except ValueError:
                continue

    def alive(self) -> bool:
        return self.p.poll() is None

    def kill(self) -> None:
        try:
            self.p.kill()
        except OSError:
            pass
        try:
            self.p.wait()
        except Exception:
            pass
        _children.discard(self.p)


_children: set[subprocess.Popen] = set()


@atexit.register
def quit_all() -> None:
    for p in list(_children):
        p.kill()


class Claude(Program):
    """`claude -p`, one process per answer because a process remembers. The next one is started ahead, so nobody waits for it."""
    who = "Claude Code"

    IDLE = 300  # an unused one goes after this long, it's a few hundred MB

    def __init__(self) -> None:
        self.spare: tuple[tuple, Lines] | None = None
        self.last: tuple | None = None
        self.lock = threading.Lock()
        self.timer: threading.Timer | None = None

    def start(self, key: tuple) -> Lines:
        model, effort, system = key
        exe = program("claude")
        if not exe:
            raise Refused("Install Claude Code first")
        return Lines([exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                      "--model", model, *(["--effort", effort] if effort else []), "--system-prompt", system or "Answer briefly.",
                      "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence"])

    def take(self, key: tuple) -> Lines:
        with self.lock:
            spare, self.spare = self.spare, None
        if spare and spare[0] == key and spare[1].alive():
            return spare[1]
        if spare:
            spare[1].kill()
        return self.start(key)

    def warm(self) -> None:
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(self.IDLE, self.drop)
            self.timer.daemon = True
            self.timer.start()
            if not self.last or self.spare and self.spare[0] == self.last and self.spare[1].alive():
                return
            old, self.spare = self.spare, (self.last, self.start(self.last))
        if old:
            old[1].kill()

    def drop(self) -> None:
        with self.lock:
            old, self.spare = self.spare, None
        if old:
            old[1].kill()

    def ask(self, model, effort, system, text, pictures, cancel=None):
        if cancel and cancel.is_set():
            return
        c = self.take((model, effort, system))
        if len(system) > 2000:  # the one it steps with, not a one-off check
            self.last = (model, effort, system)
        if cancel:
            cancel.on_cancel(c.kill)
        try:
            if cancel and cancel.is_set():
                return
            c.send({"type": "user", "parent_tool_use_id": None, "session_id": "", "message": {"role": "user", "content": [
                *({"type": "image", "source": {"type": "base64", "media_type": t, "data": base64.b64encode(b).decode()}} for t, b in pictures),
                {"type": "text", "text": text}]}})
            for m in c.read():
                if cancel and cancel.is_set():
                    return
                if m.get("type") == "stream_event" and (m["event"].get("delta") or {}).get("type") == "text_delta":
                    yield m["event"]["delta"]["text"]
                elif m.get("type") == "result":
                    if m.get("is_error"):
                        raise refusal(str(m.get("result") or m.get("errors") or m.get("subtype")), self.who)
                    return
            if cancel and cancel.is_set():
                return
            raise Refused("Claude Code quit")
        finally:
            threading.Thread(target=c.kill, daemon=True).start()
            threading.Thread(target=self.warm, daemon=True).start()


class Server(Program):
    """One long-running program, a new conversation per answer."""
    argv: list[str] = []

    def __init__(self) -> None:
        self.c: Lines | None = None
        self.lock = threading.RLock()
        self.n = 0
        self.waiting: dict[Any, queue.Queue] = {}  # by request id or conversation id

    def up(self) -> Lines:
        with self.lock:
            if self.c is None or not self.c.alive():
                exe = program(self.argv[0])
                if not exe:
                    raise Refused(f"Install {self.who} first")
                self.c = Lines([exe, *self.argv[1:]])
                threading.Thread(target=self.listen, args=(self.c,), daemon=True).start()
                self.hello()
            return self.c

    def drop(self) -> None:
        with self.lock:
            c, self.c = self.c, None
        if c:
            c.kill()

    def hello(self) -> None:
        raise NotImplementedError

    def conversation(self, m: dict[str, Any]) -> Any:
        raise NotImplementedError

    def asked(self, m: dict[str, Any]) -> dict[str, Any]:
        """It wants something of us, such as leave to run a command: no."""
        raise NotImplementedError

    def listen(self, c: Lines) -> None:
        for m in c.read():
            if "id" in m and "method" in m:
                c.send({"jsonrpc": "2.0", "id": m["id"], **self.asked(m)})
            else:
                to = m["id"] if "id" in m else self.conversation(m)
                if q := self.waiting.get(to):
                    q.put(m)
        for q in list(self.waiting.values()):
            q.put(None)

    def send(self, method: str, params: dict[str, Any], to: Any = None) -> int:
        with self.lock:
            self.n += 1
            n = self.n
        if to is not None:
            self.waiting[n] = to
        self.c.send({"jsonrpc": "2.0", "id": n, "method": method, "params": params})
        return n

    def call(self, method: str, params: dict[str, Any], timeout: float = 30) -> dict[str, Any]:
        q: queue.Queue = queue.Queue()
        n = self.send(method, params, q)
        try:
            m = q.get(timeout=timeout)
        except queue.Empty:
            raise Refused(f"{self.who} isn't answering") from None
        finally:
            self.waiting.pop(n, None)
        if m is None:
            raise Refused(f"{self.who} quit")
        if "error" in m:
            raise refusal(json.dumps(m["error"]), self.who)
        return m.get("result") or {}


class Codex(Server):
    """`codex app-server`. An isolated thread has no tools, no MCP servers and none of the instructions in ~/.codex."""
    who, argv = "Codex", ["codex", "app-server"]

    def hello(self):
        self.call("initialize", {"clientInfo": {"name": "shale", "version": "1"}, "capabilities": {"experimentalApi": True}})
        self.c.send({"method": "initialized"})

    def conversation(self, m):
        return (m.get("params") or {}).get("threadId")

    def asked(self, m):
        return {"result": {"decision": "decline"}} if "pproval" in m["method"] else {"error": {"code": -32601, "message": "not here"}}

    def warm(self):
        self.up()

    def ask(self, model, effort, system, text, pictures, cancel=None):
        if cancel and cancel.is_set():
            return
        self.up()
        t = self.call("thread/start", {"model": model, "ephemeral": True, "isolatedDynamicTools": True, "dynamicTools": [], "baseInstructions": system or "Answer briefly.",
                                       "developerInstructions": "Answer in the format asked for, nothing else.", "sandbox": "read-only", "approvalPolicy": "never",
                                       "cwd": str(ROOM), "environments": []})["thread"]["id"]
        q: queue.Queue = queue.Queue()
        self.waiting[t] = q
        if cancel:
            cancel.on_cancel(lambda: q.put(_CANCEL))
        turn = None
        try:
            if cancel and cancel.is_set():
                return
            turn = self.call("turn/start", {"threadId": t, "model": model, **({"effort": effort} if effort else {}), "input": [
                *({"type": "image", "url": f"data:{k};base64,{base64.b64encode(b).decode()}"} for k, b in pictures), {"type": "text", "text": text}]})["turn"]["id"]
            if cancel and cancel.is_set():
                return
            while m := q.get(timeout=120):
                if m is _CANCEL:
                    return
                kind, p = m.get("method"), m["params"]
                if kind == "item/agentMessage/delta":
                    yield p["delta"]
                elif kind == "turn/completed":
                    turn = None
                    if p["turn"].get("status") == "failed":
                        raise refusal(json.dumps(p["turn"].get("error")), self.who)
                    return
            raise Refused("Codex quit")
        except queue.Empty:
            raise Refused("Codex isn't answering") from None
        finally:
            self.waiting.pop(t, None)
            if turn:
                self.send("turn/interrupt", {"threadId": t, "turnId": turn})


class Antigravity(Server):
    """`agy acp` isolated from user skills/MCPs. Every permission it asks for is refused and it sits in an empty folder."""
    who = "Antigravity"
    argv = ["agy", "acp", "--include-default-customizations=false", "--disable-telemetry",
            "--gemini-dir", str(AGY_DIR), "--app-data-dir", "shale-acp"]

    def __init__(self) -> None:
        super().__init__()
        self._warm_lock = threading.Lock()
        self._warmed_c: Lines | None = None

    def up(self) -> Lines:
        AGY_DIR.mkdir(parents=True, exist_ok=True)
        was_down = self.c is None or not self.c.alive()
        c = super().up()
        if was_down:
            shutil.rmtree(AGY_DIR / "shale-acp" / "brain", ignore_errors=True)
        return c

    def hello(self):
        self.call("initialize", {"protocolVersion": 1, "clientCapabilities": {}})

    def conversation(self, m):
        return (m.get("params") or {}).get("sessionId")

    def asked(self, m):
        return {"result": {"outcome": {"outcome": "cancelled"}}} if m["method"] == "session/request_permission" else {"error": {"code": -32601, "message": "not here"}}

    def warm(self):
        # `agy acp` lazy-boots its backend, keyring auth and flags on the first session/new (~3.9s).
        # Run one throwaway session here so Turn 1 never eats cold boot.
        c = self.up()
        with self._warm_lock:
            if self._warmed_c is c:
                return
            s = self.call("session/new", {"cwd": str(ROOM), "mcpServers": []})["sessionId"]
            self.send("session/close", {"sessionId": s})
            self._warmed_c = c

    def _pick_model(self, s: str, model: str, effort: str | None) -> None:
        if effort:
            try:
                self.call("session/set_model", {"sessionId": s, "modelId": f"{model}-{effort}"})
                return
            except Refused:
                pass
        self.call("session/set_config_option", {"sessionId": s, "configId": "model", "value": model})
        if effort:
            self.call("session/set_config_option", {"sessionId": s, "configId": "thought_level", "value": effort})

    def ask(self, model, effort, system, text, pictures, cancel=None):
        if cancel and cancel.is_set():
            return
        c = self.up()
        s = self.call("session/new", {"cwd": str(ROOM), "mcpServers": [], "_meta": {"antigravity": {"systemPrompt": {
            "append": f"{system}\n\nDon't use tools. Answer directly, in the format asked for."}}}})["sessionId"]
        self._warmed_c = c
        q: queue.Queue = queue.Queue()
        self.waiting[s] = q
        if cancel:
            cancel.on_cancel(lambda: q.put(_CANCEL))
        done = None
        try:
            if cancel and cancel.is_set():
                return
            self._pick_model(s, model, effort)
            if cancel and cancel.is_set():
                return
            done = self.send("session/prompt", {"sessionId": s, "prompt": [
                *({"type": "image", "mimeType": k, "data": base64.b64encode(b).decode()} for k, b in pictures), {"type": "text", "text": text}]}, q)
            if cancel and cancel.is_set():
                return
            while m := q.get(timeout=120):
                if m is _CANCEL:
                    return
                if m.get("id") == done:
                    self.waiting.pop(done, None)
                    done = None
                    if "error" in m:
                        raise refusal(json.dumps(m["error"]), self.who)
                    return
                u = (m.get("params") or {}).get("update") or {}
                if u.get("sessionUpdate") == "agent_message_chunk" and (u.get("content") or {}).get("type") == "text":
                    yield u["content"]["text"]
            raise Refused("Antigravity quit")
        except queue.Empty:
            raise Refused("Antigravity isn't answering") from None
        finally:
            if done:
                self.waiting.pop(done, None)
                if c.alive():
                    c.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": s}})
            self.waiting.pop(s, None)
            if self.c is c and c.alive():
                self.send("session/close", {"sessionId": s})


# ---------------------------------------------------------------------------
# what there is to choose from
# ---------------------------------------------------------------------------

NAMES = {"opencode-go": "OpenCode Go", "opencode": "OpenCode", "claude": "Claude Code", "codex": "Codex", "antigravity": "Antigravity"}
PROGRAMS: dict[str, Program] = {"claude": Claude(), "codex": Codex(), "antigravity": Antigravity()}
ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
# what did best on evals/ goes first (Dec 26 2026), the rest in the provider's own order
FIRST = ["muse-ember-1.1", "claude-haiku-5-5", "gemini-4-hydrogen", "glm-5.3-flash", "gpt-6-luna", "deepseek-v4.1-flash-fast"]
_places: dict[str, tuple[str, str]] = {}  # OpenCode model: (address, key)


def key() -> str:
    if k := os.environ.get("OPENCODE_API_KEY"):
        return k
    try:
        return json.loads((HOME / ".local/share/opencode/auth.json").read_text())["opencode-go"]["key"]
    except (OSError, KeyError, ValueError):
        raise Refused("Sign in to OpenCode Go first") from None


def entry(id: str, name: str, efforts: list[str], effort: str | None = None) -> dict[str, Any]:
    efforts = [e for e in ORDER if e in efforts]
    return {"id": id, "name": name, "efforts": efforts, "effort": effort if effort in efforts else (efforts or [""])[0]}


def _go() -> list[dict[str, Any]]:
    k = key()
    r = httpx.get(f"{GO}/models", headers={"Authorization": f"Bearer {k}", "User-Agent": "desktop-agent/1.0"}, timeout=15)
    r.raise_for_status()
    out = []
    for m in r.json()["data"]:
        if m.get("type") != "chat" or not any("image" in x for x in m["modalities"]["input"]):
            continue
        reasoning = m["capabilities"].get("reasoning") or {}
        efforts = list(reasoning.get("effort") or [])
        # match OpenCode's own variants: only add "none" when the model supports toggling reasoning off
        if efforts and reasoning.get("toggle") and not m["id"].startswith("deepseek-"):
            efforts = ["none", *efforts]
        out.append(entry(m["id"], m["name"], efforts,
                         {"claude-haiku-5-5": "low", "deepseek-v4.1-flash-fast": "low", "kimi-k3.1-pro-fast": "low"}.get(m["id"])))
    return out


def _opencode() -> list[dict[str, Any]]:
    """Everything else opencode knows: its free models and the providers in your opencode.jsonc."""
    exe = program("opencode")
    if not exe:
        return []
    for _ in range(4):  # empty until its server has warmed up
        r = subprocess.run([exe, "api", "GET", "/api/model?location%5Bdirectory%5D=" + str(HOME).replace("/", "%2F")], capture_output=True, timeout=25, env=environment(), cwd=HOME)
        try:
            data = json.loads(r.stdout)["data"]
        except (ValueError, KeyError):
            data = []
        if data:
            break
        time.sleep(1.5)
    out = []
    for m in data:
        s = m.get("settings") or {}
        if m["providerID"] == "opencode-go" or not m.get("enabled", True) or "image" not in ((m.get("capabilities") or {}).get("input") or []):
            continue
        if "openai" not in m.get("package", "") or not s.get("baseURL"):
            continue  # speaks something else
        id = f"{m['providerID']}/{m['id']}"
        _places[id] = (s["baseURL"], s.get("apiKey") or "")
        name = m["name"] if m["providerID"] == "opencode" else f"{m['name']} ({m['providerID']})"
        out.append(entry(id, name, [v["id"] for v in m.get("variants") or []]))
    return out


def _claude() -> list[dict[str, Any]]:
    exe = program("claude")
    if not exe:
        return []
    c = Lines([exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config", "--setting-sources", ""])
    stop = threading.Timer(20, c.kill)
    stop.start()
    try:
        c.send({"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}})
        got = next((m["response"].get("response") or {} for m in c.read() if m.get("type") == "control_response"), {})
    finally:
        stop.cancel()
        c.kill()
    if not got.get("account"):
        return []
    out = {}
    for m in got.get("models") or []:
        if m["value"] != "default":
            out.setdefault(m["resolvedModel"], entry(m["resolvedModel"], m["displayName"], m.get("supportedEffortLevels") or [], "low"))
    return list(out.values())


def _codex() -> list[dict[str, Any]]:
    if not program("codex"):
        return []
    c = PROGRAMS["codex"]
    c.up()
    if not c.call("account/read", {}).get("account"):
        return []
    return [entry(m["model"], m["displayName"], [e["reasoningEffort"] for e in m["supportedReasoningEfforts"]], "low")
            for m in c.call("model/list", {})["data"] if "image" in m.get("inputModalities", []) and not m.get("hidden")]


def _antigravity() -> list[dict[str, Any]]:
    if not program("agy"):
        return []
    c = PROGRAMS["antigravity"]
    c.up()
    s = c.call("session/new", {"cwd": str(ROOM), "mcpServers": []})
    c.send("session/close", {"sessionId": s["sessionId"]})
    # "gemini-4-neon-high": one model per thinking level. its Claude models are better had from Claude Code
    out: dict[str, dict] = {}
    for m in s["models"]["availableModels"]:
        base, _, effort = m["modelId"].rpartition("-")
        if base.startswith("gemini") and effort in ORDER:
            e = out.setdefault(base, {"name": re.sub(r"\s*\(.*\)$", "", m["name"]), "efforts": []})
            e["efforts"].append(effort)
    return [entry(k, v["name"], v["efforts"], "low") for k, v in out.items()]


LISTS = {"opencode-go": _go, "claude": _claude, "codex": _codex, "antigravity": _antigravity, "opencode": _opencode}


def choices() -> list[dict[str, Any]]:
    """[{id, name, models}] of the providers that are installed and signed in. Costs nothing: only lists are asked for."""
    found: dict[str, list] = {}

    def look(p: str) -> None:
        try:
            found[p] = LISTS[p]()
        except Exception as e:
            print(f"[models] {p}: {e!r}"[:300], flush=True)
    threads = [threading.Thread(target=look, args=(p,), daemon=True) for p in LISTS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(40)
    rank = lambda m: FIRST.index(m["id"]) if m["id"] in FIRST else len(FIRST)
    return [{"id": p, "name": NAMES[p], "models": sorted(found[p], key=rank)} for p in LISTS if found.get(p)]


def wire(model: str, provider: str) -> str:
    """What the provider itself calls it."""
    return model.split("/", 1)[1] if provider == "opencode" else model


def client(model: str, provider: str = "opencode-go") -> httpx.Client:
    timeout = httpx.Timeout(60, connect=8)
    if provider in PROGRAMS:
        return httpx.Client(base_url="http://program", transport=PROGRAMS[provider], timeout=timeout)
    base, k = GO, ""
    if provider == "opencode":
        if model not in _places:
            _opencode()
        if model not in _places:
            raise Refused("OpenCode doesn't have that model")
        base, k = _places[model]
    else:
        k = key()
    # one session id per conversation: that is what keeps the long system prompt cached
    return httpx.Client(base_url=base, timeout=timeout, headers={
        **({"Authorization": f"Bearer {k}"} if k else {}), "User-Agent": "desktop-agent/1.0", "x-opencode-session": str(uuid.uuid4())})
