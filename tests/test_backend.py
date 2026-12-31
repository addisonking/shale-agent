"""The programs that do the thinking, played by stand-ins: what they're started with, what they're told, and stopping them."""
import json
import sys
import time

import pytest

import backend
import sky

PIC = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="
ASK = {"model": "m1", "reasoning_effort": "low", "stream": True, "messages": [
    {"role": "system", "content": "Be quick."}, {"role": "user", "content": "Earlier task: open Mail"}, {"role": "assistant", "content": "done"},
    {"role": "user", "content": [{"type": "image_url", "image_url": {"url": PIC}}, {"type": "text", "text": "Goal: click Send"}]},
    {"role": "user", "content": "Is it really done?"}]}

HEAD = """#!%s
import json, os, sys, time
say = lambda m: print(json.dumps(m), flush=True)
log = open(%r, "a")
note = lambda **k: (log.write(json.dumps(k) + "\\n"), log.flush())
note(argv=sys.argv[1:], env=sorted(os.environ), cwd=os.getcwd())
"""
CLAUDE = """
for line in sys.stdin:
    m = json.loads(line); note(got=m)
    if "limit" in line: say({"type": "result", "is_error": True, "result": "You've hit your usage limit"}); break
    if "hang" in line: time.sleep(30); break
    for t in ("one ", "two"):
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}}); time.sleep(.05)
    if "slow" in line: time.sleep(30)
    say({"type": "result", "is_error": False, "result": "one two"}); break
"""
CODEX = """
for line in sys.stdin:
    m = json.loads(line); note(got=m); k = m.get("method"); i = m.get("id")
    if k == "thread/start": say({"id": i, "result": {"thread": {"id": "T"}}})
    elif k == "turn/start":
        say({"id": 77, "method": "item/commandExecution/requestApproval", "params": {"threadId": "T"}})
        say({"id": i, "result": {"turn": {"id": "U"}}})
        if "limit" in line:
            say({"method": "turn/completed", "params": {"threadId": "T", "turn": {"status": "failed", "error": {"codexErrorInfo": "usageLimitExceeded"}}}}); continue
        if "hang" in line: continue
        for t in ("one ", "two"): say({"method": "item/agentMessage/delta", "params": {"threadId": "T", "delta": t}})
        if "slow" not in line: say({"method": "turn/completed", "params": {"threadId": "T", "turn": {"status": "completed"}}})
    elif i is not None and k: say({"id": i, "result": {}})
"""
AGY = """
for line in sys.stdin:
    m = json.loads(line); note(got=m); k = m.get("method"); i = m.get("id")
    if k == "session/new": say({"id": i, "result": {"sessionId": "S"}})
    elif k == "session/prompt":
        say({"id": 78, "method": "session/request_permission", "params": {"sessionId": "S"}})
        if "limit" in line: say({"id": i, "error": {"message": "RESOURCE_EXHAUSTED: quota"}}); continue
        say({"method": "session/update", "params": {"sessionId": "S", "update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "hmm"}}}})
        if "hang" in line: continue
        for t in ("one ", "two"): say({"method": "session/update", "params": {"sessionId": "S", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": t}}}})
        if "slow" not in line: say({"id": i, "result": {"stopReason": "end_turn"}})
    elif i is not None and k: say({"id": i, "result": {}})
"""
KINDS = {"claude": ("claude", CLAUDE, backend.Claude), "codex": ("codex", CODEX, backend.Codex), "antigravity": ("agy", AGY, backend.Antigravity)}


@pytest.fixture(params=KINDS)
def fake(request, tmp_path, monkeypatch):
    exe, body, kind = KINDS[request.param]
    log = tmp_path / "log"
    (tmp_path / exe).write_text(HEAD % (sys.executable, str(log)) + body)
    (tmp_path / exe).chmod(0o755)
    monkeypatch.setattr(backend, "PATHS", [tmp_path])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "someone else's")
    monkeypatch.setenv("CLAUDECODE", "1")
    p = kind()
    monkeypatch.setitem(backend.PROGRAMS, request.param, p)
    p.id, p.seen = request.param, lambda: [json.loads(x) for x in log.read_text().splitlines()]
    yield p
    backend.quit_all()


def ask(p, word="", **more):
    a = json.loads(json.dumps({**ASK, **more}))
    a["messages"][-1]["content"] += word
    return backend.client("m1", p.id), a


def test_it_answers_like_a_server(fake):
    c, a = ask(fake)
    text, *_ = sky.call_vlm_stream(c, "m1", a["messages"])
    assert text == "one two"
    assert c.post("/chat/completions", json={**a, "stream": False}).json()["choices"][0]["message"]["content"] == "one two"


def test_it_sees_the_picture_and_everything_said_and_has_no_tools(fake):
    c, a = ask(fake)
    c.post("/chat/completions", json={**a, "stream": False})
    end = time.monotonic() + 3  # what it answers to "may I run this?" can be written down after the reply is here
    no = {"codex": "decline", "antigravity": "cancelled"}.get(fake.id, "")
    while (seen := fake.seen()) and no not in json.dumps(seen) and time.monotonic() < end:
        time.sleep(0.02)
    start, sent = seen[0], json.dumps([s["got"] for s in seen if "got" in s])
    assert "/9j/4AAQSkZJRg==" in sent  # though the last message had no picture of its own
    assert all(w in sent for w in ("open Mail", "click Send", "Is it really done?"))
    assert "Be quick." in sent + " ".join(start["argv"]) and "low" in sent + " ".join(start["argv"])
    assert "ANTHROPIC_API_KEY" not in start["env"] and "CLAUDECODE" not in start["env"] and start["cwd"].endswith("shale-agent-room")
    if fake.id == "claude":
        v = start["argv"]
        assert v[v.index("--tools") + 1] == "" and v[v.index("--setting-sources") + 1] == "" and "--strict-mcp-config" in v and "--no-session-persistence" in v
    if fake.id == "codex":
        t = next(s["got"]["params"] for s in seen if s.get("got", {}).get("method") == "thread/start")
        assert t["isolatedDynamicTools"] and t["ephemeral"] and t["sandbox"] == "read-only" and t["approvalPolicy"] == "never" and t["dynamicTools"] == []
        assert '"decision": "decline"' in sent
    if fake.id == "antigravity":
        assert '"outcome": "cancelled"' in sent
        assert "--include-default-customizations=false" in start["argv"] and "--disable-telemetry" in start["argv"] and "--gemini-dir" in start["argv"]


def test_barge_in_during_ttft_cancels_immediately(fake):
    import threading
    if hasattr(fake, "up"):
        fake.up()  # already running so the request reaches turn/start or session/prompt before steer fires
    c, a = ask(fake, " hang")
    steer = threading.Event()
    threading.Timer(0.15, steer.set).start()
    t0 = time.monotonic()
    text, _, _, _, steered = sky.call_vlm_stream(c, "m1", a["messages"], steer_event=steer)
    assert steered and text == "" and time.monotonic() - t0 < 1.5
    time.sleep(0.3)
    if fake.id == "claude":
        assert all(p.poll() is not None or fake.spare and p is fake.spare[1].p for p in backend._children)
    elif fake.id == "codex":
        assert any(s.get("got", {}).get("method") == "turn/interrupt" for s in fake.seen())
    else:
        methods = [s.get("got", {}).get("method") for s in fake.seen()]
        assert "session/cancel" in methods and "session/close" in methods


def test_antigravity_warm_runs_one_session(tmp_path, monkeypatch):
    log = tmp_path / "log"
    (tmp_path / "agy").write_text(HEAD % (sys.executable, str(log)) + AGY)
    (tmp_path / "agy").chmod(0o755)
    monkeypatch.setattr(backend, "PATHS", [tmp_path])
    p = backend.Antigravity()
    try:
        p.warm()
        p.warm()  # second warm is a no-op once booted
        time.sleep(0.1)
        methods = [json.loads(x).get("got", {}).get("method") for x in log.read_text().splitlines() if "got" in x]
        assert methods.count("session/new") == 1 and methods.count("session/close") == 1
    finally:
        p.drop()
        backend.quit_all()


def test_a_limit_is_said_in_words(fake):
    c, a = ask(fake, " limit")
    with pytest.raises(backend.Refused, match="limit reached"):
        sky.call_vlm_stream(c, "m1", a["messages"])


def test_new_words_stop_it(fake):
    c, a = ask(fake, " slow")
    t0 = time.monotonic()
    with c.stream("POST", "/chat/completions", json=a) as r:
        lines = (x for x in r.iter_lines() if x)
        assert "one" in next(lines) and "two" in next(lines)
    assert time.monotonic() - t0 < 5
    time.sleep(.3)
    if fake.id == "claude":
        assert all(p.poll() is not None or fake.spare and p is fake.spare[1].p for p in backend._children)
    else:
        assert any(s.get("got", {}).get("method") in ("turn/interrupt", "session/cancel") for s in fake.seen())


def test_the_next_claude_is_started_ahead(tmp_path, monkeypatch):
    (tmp_path / "claude").write_text(HEAD % (sys.executable, str(tmp_path / "log")) + CLAUDE)
    (tmp_path / "claude").chmod(0o755)
    monkeypatch.setattr(backend, "PATHS", [tmp_path])
    p = backend.Claude()
    long = "x" * 2001
    assert "".join(p.ask("m1", "low", long, "hi", [])) == "one two"
    time.sleep(.3)
    spare = p.spare[1]
    assert spare.alive() and "".join(p.ask("m1", "low", long, "hi", [])) == "one two" and p.spare is None or p.spare[1] is not spare
    p.drop()
    assert p.spare is None
    backend.quit_all()


def test_missing_programs(monkeypatch, tmp_path):
    monkeypatch.setattr(backend, "PATHS", [tmp_path])
    monkeypatch.setenv("PATH", "")
    with pytest.raises(backend.Refused, match="Install Codex first"):
        backend.client("m", "codex").post("/chat/completions", json=ASK)
    monkeypatch.setitem(backend.PROGRAMS, "codex", backend.Codex())
    assert backend._claude() == [] and backend._codex() == [] and backend._antigravity() == []


def test_what_providers_say_when_they_refuse():
    say = lambda t: str(backend.refusal(t, "Codex"))
    assert say("You've hit your usage limit. Try again at 2:37") == say('{"code":"rate_limit_reached"}') == say("429 Too Many Requests") == "Codex limit reached"
    assert say("Not logged in · Please run /login") == say("401 Unauthorized") == "Sign in to Codex again"
    assert say("The model gpt-9 does not exist") == "Codex doesn't have that model" and say("boom") == "Codex is having trouble"


def test_thinking_levels(monkeypatch):
    assert sky.effort("muse-ember-1.1") == {"reasoning_effort": "minimal"} and sky.effort("muse-ember-1.1", "low") == {"reasoning_effort": "low"}
    assert sky.max_tokens_for("muse-ember-1.1") == 700
    monkeypatch.setattr(sky, "EFFORT", "high")
    assert sky.effort("muse-ember-1.1", "low") == {"reasoning_effort": "high"}
    assert sky.max_tokens_for("muse-ember-1.1") >= 5000
    monkeypatch.setattr(sky, "EFFORT", "")  # it has no levels: don't send one
    assert sky.effort("mimo", "low") == {} and sky.max_tokens_for("mimo") == 700


def test_go_efforts_match_opencode_capabilities(monkeypatch):
    import httpx
    data = {"data": [
        {"id": "glm-5.3-flash", "name": "GLM", "type": "chat", "modalities": {"input": ["text", "image"]}, "capabilities": {"reasoning": {"supported": True, "effort": ["low", "high", "max"]}}},
        {"id": "claude-haiku-5-5", "name": "Haiku", "type": "chat", "modalities": {"input": ["text", "image"]}, "capabilities": {"reasoning": {"supported": True, "toggle": True, "effort": ["low", "medium", "high"]}}},
        {"id": "deepseek-v4.1-flash-fast", "name": "DS", "type": "chat", "modalities": {"input": ["text", "image"]}, "capabilities": {"reasoning": {"supported": True, "toggle": True, "effort": ["low", "high", "max"]}}},
        {"id": "mimo-v2.6-flash", "name": "MiMo", "type": "chat", "modalities": {"input": ["text", "image"]}, "capabilities": {}},
    ]}
    monkeypatch.setenv("OPENCODE_API_KEY", "k1")
    monkeypatch.setattr(backend.httpx, "get", lambda *a, **k: httpx.Response(200, json=data, request=httpx.Request("GET", "https://x")))
    got = {m["id"]: m["efforts"] for m in backend._go()}
    assert got == {
        "glm-5.3-flash": ["low", "high", "max"],
        "claude-haiku-5-5": ["none", "low", "medium", "high"],
        "deepseek-v4.1-flash-fast": ["low", "high", "max"],
        "mimo-v2.6-flash": [],
    }


def test_asking_for_pixels():
    from pathlib import Path
    jpg = (Path(__file__).parent.parent / "evals/lamps.jpg").read_bytes()
    w, h = sky._jpeg_size(jpg)
    m = [{"role": "system", "content": sky.SYSTEM_PROMPT}, {"role": "user", "content": [sky.image_part(jpg), {"type": "text", "text": "Goal: x"}]}]
    told = sky._in_pixels(m)
    assert f"{w}x{h}" in told[0]["content"] and "[0, 1000]" not in told[0]["content"] and "[0, 1000]" in m[0]["content"]
    assert [sky.profile(x)["scale"] for x in ("claude-opus-5-6", "gpt-6-luna", "glm-5.4", "muse-ember-1.1-free", "z-ai/glm-5.3-flash")] == ["told", "told", "pixel", "norm", "pixel"]


def go(monkeypatch, model, status=200, provider="opencode-go", say="hi"):
    """What an OpenCode provider is sent, and what we make of its answer."""
    import httpx
    got = {}

    def server(r):
        got.update(url=str(r.url), auth=r.headers.get("authorization"), session=r.headers.get("x-opencode-session"), body=json.loads(r.content))
        return httpx.Response(status, text="".join(f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n" for c in say) + "data: [DONE]\n\n")
    monkeypatch.setenv("OPENCODE_API_KEY", "k1")
    real = httpx.Client
    monkeypatch.setattr(backend.httpx, "Client", lambda **k: real(**k, transport=httpx.MockTransport(server)))
    c = backend.client(model, provider)
    return got, sky.call_vlm_stream(c, backend.wire(model, provider), ASK["messages"])[0]


def test_opencode_go_gets_what_it_always_got(monkeypatch):
    got, text = go(monkeypatch, "muse-ember-1.1")
    b = got["body"]
    assert text == "hi" and got["url"] == "https://opencode.ai/inference/go/openai/v1/chat/completions" and got["auth"] == "Bearer k1" and got["session"]
    assert (b["model"], b["reasoning_effort"], b["temperature"], b["max_tokens"], b["stream"]) == ("muse-ember-1.1", "minimal", 0.0, 700, True)
    assert b["messages"] == ASK["messages"]


def test_your_own_opencode_providers(monkeypatch):
    monkeypatch.setitem(backend._places, "maclocal/some/model", ("http://127.0.0.1:18092/v1", ""))
    monkeypatch.setattr(sky, "EFFORT", "")
    got, _ = go(monkeypatch, "maclocal/some/model", provider="opencode")
    assert got["url"] == "http://127.0.0.1:18092/v1/chat/completions" and got["body"]["model"] == "some/model"
    assert got["auth"] is None and "reasoning_effort" not in got["body"]  # Go's key goes to Go only


def _server(*plays):
    """A stand-in for the server: each request gets the next (seconds before it answers, its words or an error code)."""
    import httpx
    left, asked = list(plays), []

    def answer(request):
        wait, words = left.pop(0)
        asked.append(json.loads(request.content))
        time.sleep(wait)
        if isinstance(words, int):
            return httpx.Response(words)
        if isinstance(words, Exception):
            raise words
        return httpx.Response(200, text="".join(f'data: {json.dumps({"choices": [{"delta": {"content": w}}]})}\n\n' for w in words) + "data: [DONE]\n\n")
    return httpx.Client(base_url="http://x", transport=httpx.MockTransport(answer)), asked


def test_a_request_that_hangs_gets_a_second_one(monkeypatch):
    # Dec 29 2026: "quit Messages" sat there for 13 s without a word
    monkeypatch.setattr(sky, "SLOW", .15)
    sky.STOP_EVENT.clear()
    c, asked = _server((3, ["late"]), (0, ["one ", "two"]))
    t = time.monotonic()
    text, ttft, _, _, steered = sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])
    assert text == "one two" and not steered and time.monotonic() - t < 1 and ttft >= 150 and len(asked) == 2 and asked[0] == asked[1]
    c, asked = _server((0, ["quick"]))  # and one that doesn't, doesn't
    assert sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])[0] == "quick" and len(asked) == 1
    c, asked = _server((.4, ["first"]), (3, ["second"]))  # whichever is first
    assert sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])[0] == "first"
    c, asked = _server((.4, 500), (.6, ["second"]))  # one failing isn't both failing
    assert sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])[0] == "second"
    c, asked = _server((.3, 500), (.3, 429))
    with pytest.raises(Exception):
        sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])


def test_a_connection_that_drops_gets_a_second_one():
    # on the road, Dec 29 2026: "Server disconnected without sending a response" ended the whole command
    import httpx
    sky.STOP_EVENT.clear()
    gone = httpx.RemoteProtocolError("Server disconnected without sending a response.")
    c, asked = _server((0, gone), (0, ["there"]))
    assert sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])[0] == "there" and len(asked) == 2
    c, asked = _server((0, gone), (0, gone))  # no connection at all: it says so, and doesn't keep trying
    with pytest.raises(httpx.TransportError):
        sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])
    assert len(asked) == 2
    c, asked = _server((0, 401))  # a no is a no
    with pytest.raises(httpx.HTTPStatusError):
        sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"])
    assert len(asked) == 1


def test_stop_ends_both_requests(monkeypatch):
    import threading
    monkeypatch.setattr(sky, "SLOW", .1)
    c, asked = _server((2, ["a"]), (2, ["b"]))
    steer = threading.Event()
    threading.Timer(.3, steer.set).start()
    t = time.monotonic()
    text, *_, steered = sky.call_vlm_stream(c, "muse-ember-1.1", ASK["messages"], steer_event=steer)
    assert steered and not text and time.monotonic() - t < .6 and len(asked) == 2
