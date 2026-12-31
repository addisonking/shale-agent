# shale-agent

computer use for the mac: fast, predictable hands over whatever apps you already use. it does two jobs with the same hands and the same guard:

- **for shale**: spoken commands. look, ask a vision model for the next few actions, do them, check, repeat
- **for other agents**: an MCP server, so claude code, codex or anything else that speaks MCP can use your apps

macos only. needs [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/addisonking/shale-agent && cd shale-agent
./install.sh      # ~/Library/Application Support/shale-agent, with its own python
```

## for other agents (MCP)

```
claude mcp add --scope user shale -- "$HOME/Library/Application Support/shale-agent/mcp"
codex mcp add shale -- "$HOME/Library/Application Support/shale-agent/mcp"
```

give the app your agent runs in (the terminal, the editor) **Accessibility** and **Screen Recording** in System Settings › Privacy & Security, and restart it. shale doesn't have to be running, or installed.

the tools have the names and parameters of the computer use that came with chatgpt for mac: `list_apps`, `get_app_state`, `click`, `perform_secondary_action`, `set_value`, `select_text`, `scroll`, `drag`, `press_key`, `type_text`. `get_app_state` gives the window as numbered elements and a screenshot, the rest go by element number or by pixel. the agent that calls does the looking and the thinking: no other model is asked, and it needs no key.

- pressing a button, setting a value and selecting text go through accessibility: no mouse, and your front app stays in front. typing, keys, dragging and clicks on a pixel need the app in front, so they bring it there
- a blue pointer of its own shows where it works, also when it needs no mouse for that. it fades 10 s after the last call
- sending, posting, buying, deleting, quitting and giving access are held until the agent passes `asked`: your words that ask for it. that's a seatbelt for a careless agent, not a lock for a dishonest one, so keep your client's own permission prompts on for the ones that act
- it never touches the app it runs in (it could answer its own permission prompts), password fields, or macos's permission dialogs
- one pair of hands (`hands.py`): while a spoken command runs, the others wait, and after one they have to look again
- `mcp_server.py` has it all. `tests/test_mcp.py` runs it on a pretend app

## for shale

shale starts `~/Library/Application Support/shale-agent/run` by itself when it's installed (unless **Commands** is **Off** in its settings, or `command` in `prefs.json` names another one) and runs it as its child, so it uses shale's permissions. one json object per line each way over stdin and stdout, the top of `agent.py` has the protocol: anything that can start a process can use it.

**design principle:** computer-use orchestration over agentic apps. zero lock-in to any personal stack, hand off to whatever app is in front via clean OS primitives (`open_app`, `click_menubar`, `close_window`, `quit_app`) and that app's own UI. yes to better motor control (latency, sharper clicks, OS primitives, instant barge-in/stop, hard `guard.py` safety rails). no to assistant creep (no personal memory/profiles, no conversational back-and-forth, no long background autonomy, and it doesn't use MCP servers itself: it only is one).

## how it works

- `sky.py` the loop · `button.py` + `speech.py` what's been said and how much of it to start on · `guard.py` what it may not do unasked (send, buy, delete, quit, grant access), in code because models ignore the prompt about it · `quirks.py` front-app menu shortcuts and safe per-app/macOS memory (`quirks.json`) · `backend.py` the model, through OpenCode Go, OpenCode, Claude Code, Codex or Antigravity
- "open x", "go to x" and "open my browser" at the start of a sentence are done in code the moment they're clear, no screenshot, no model. words that only add to later clauses don't interrupt what's under way, words that change it do (`speech.adds`) and cancel any in-flight request right away
- a new press pauses commands immediately. before typing a message or sending, wait for the final transcript and allow 0.9 s from that transcript for a quick re-press. navigation can continue during that interval
- for a single panel dismissal, compare the pane before and after each layout change. success is silent. an immediate correction keeps the previous panel request
- every step also gets the open windows (with the site, for browsers), running user/menu-bar apps without windows, the default browser, which apps macOS says are closed, and the front app's safe menu shortcuts + remembered quirks. `click_menubar` clicks any menu-bar status icon directly via `AXExtrasMenuBar` (prioritizing this Shale process's icon), `close_window` closes or minimizes a window directly via macOS Accessibility (even on menu-bar apps without `⌘W`), and `quit_app` quits only apps the user explicitly named (blocking bulk Force Quit / `⌘A` in `loginwindow`). ScreenCaptureKit hides only Shale's floating windows (the island and the console), leaving its dropdown and Settings visible. if it times out, the island is painted over in a temporary screencapture, and macOS leaves the console out by itself. a name can be an app or a page that's open: what's open wins unless they say "the x app". `closes_the_wrong_one` stops a close that would hit another app
- long text (>20 chars, outside Calculator) pastes via a transient clipboard entry (same as Shale's dictation paste) and restores the previous clipboard afterwards
- deleting files: it asks finder what is selected and goes ahead only if that file was named, was just open ("the file"), was already selected ("these") or is the answer to its own question. anything else gets "Delete x? Say “delete it”". one per thing said, never with a menu or a drag, and it says which file went. `tests/test_delete.py` replays the run that took one too many
- every step sends a screenshot to the model you picked in Shale's settings. `backend.py` runs it on OpenCode Go (default `muse-ember-1.1`: closed weights, requests kept 30 days; `glm-5.3-flash`: open weights, nothing kept), any other OpenCode provider, Claude Code, Codex or Antigravity (Gemini only)
- the last three are the programs you're signed in to, on your own plan. they get the screenshot and the question, no tools, no files, none of your settings. antigravity runs isolated (`--include-default-customizations=false`, empty temp `--gemini-dir`), warms up in the background, and refuses anything it asks leave for
- `sky.PROFILES` has what each model needs: how much thinking, and whether it answers in pixels. an untried model gets its family's
- the last 15 runs and their screenshots stay in `runs/` next to the installed copy, for working out what went wrong. ones that look like a mistake are copied to `kept/` (`keep.py`: 200 MB at most, never leaves the mac)
- every sentence pays for what it asks itself, once (`guard.Guard`): "delete that" buys no message, "close gemini" quits nothing else, "no, ..." takes back what hasn't happened yet. quitting takes the app's name
- a quick re-press that goes on with the sentence ("tell dana it reopens" / "when i close the chat") is joined to it (`speech.joined`)
- after "say send it", whatever sounds like that is a yes ("Shane.", `guard.go_ahead`), and what else the held sentence asked for comes after the send (`guard.left_over`)
- the transcript wavers about how a sentence began ("tell it to…", "so let's…"): two versions with the instruction outvote a last one without it (`speech.reheard`). an instruction that got typed along with the message is taken off again (`speech.message`)
- cmd+c is checked against the clipboard and pressed once more if nothing came of it (address bars open late). the step says what was copied or pasted, or "nothing was copied", and then the rest of that batch is off
- a Stop button is only pressed when they said stop
- settle, archive, snooze and "mark as done" happen once per thing they asked for (`guard.due_away`). the app opens the next one by itself, and "this thread" was suddenly that one: it settled three. "this" means what was open when they said it, and the model is told when that's no longer on screen
- "pause it" and "play it" need no model (`player.py`): a click or `k` only turns a video over, but the player's button says which way it would go, and accessibility can press it. asking twice changes nothing. for a player in another tab or app macOS passes the pause on, and it only says "paused" once something went quiet. with nothing running a bare "pause" is for the music, not for the agent
- a click on a window that's behind brings it forward first (`bring_forward`): the first click on one never reaches what's under it
- "click the zoom out button" and "go to roadmap" need no picture when exactly one control in the front window is called that (`controls.py`): it's clicked by name, past the same guard, and a plain click is over once the screen changed. two with that name, a "Toggle…" that may already be the right way, an earlier request still going, anything that sends, deletes, stops or puts away: the model looks, like before
- icons in the menu bar go by name (`controls.icons`): macos says what is where ("Wi-Fi, connected, 3 bars"), in 0.1 s. to the model they look alike: asked for the wifi it clicked the battery three times, then control center (23 s). with a cable in, the wifi icon isn't even the wifi icon. "click the wifi icon" needs no model, a click it aims at one lands on the one it says, and `click_menubar` takes those names too
- pages of system settings open by name (`settings_page`, from what's installed): a nearly right or old id does too. "open the bluetooth settings" needs no model. names that apps have as well ("notification settings") are for the model to see. no other kind of link is opened: one can call someone, past the guard
- the same thought three times is going in circles, and then it stops to plan (`in_circles`). not when the last step got it to a window it hadn't been in: that cost 18 of 34 s on the way to the airpods
- planned keyboard presses ("press the right arrow key", "press cmd+l") dispatch directly in `dispatch_plan` (`plan_keys`) instead of going through the click grounder (`is_click_plan`), which previously clicked Yab's Forward arrow and stopped at "Ready to send"
- two-click planned steps (`click X, then click Y`) ground both clicks on one zoomed crop (`click_targets`), stationary UI regions (grids, tables, sidebars, toolbars, canvases) cache their zoom box per window until a miss or window change, reasoning mode stays sticky across mid-task steers and follow-ups on the same window (`wants_reasoning`), and `wait_screen_settle` exits early on continuously animating screens instead of burning its full timeout every turn
- it has its own pointer (`pointer.py`), blue, gliding along a slight curve, with a ring where it presses (with **Reduce motion** on it's there at once). a small click-through window in a process of its own, in no screenshot (`SHALE_POINTER_FILM=1` to film it). it fades when a command ends, after 30 s without a move, and with the agent, however that ends. a click waits until it's there: 0.1 to 0.2 s, and never more than 0.6
- the clicks are still the real mouse: menus, title bars and hovers ignore clicks that are only sent to their app. the mouse is borrowed, and 0.15 s later it's back where you had it (0.6 s after a right click: some apps open the menu where the mouse is), plus whatever you moved it meanwhile. while it's away your arrow is hidden, or it would be seen jumping there and back; macOS shows it again by itself if the agent dies right then. after a `move` it stays until the next one, or for good if that was all you asked
- the pointer is on top of every spot that gets clicked, so `top_window` skips it (by its layer). without that, `behind` never sees a window behind
- `LIVE` in `sky.py` and `player.py` is off until `agent.py` turns it on, for anything that acts on the real mac without going through `exec_action`. an eval that forgot to fake it opened Music and played it
- `console.py` says what goes on in here for the command console (`{"verbose": true}`). the loop reports through `on_log`, the same events that go to `log.jsonl` and a few more
- it doesn't type and send in the same go as clicking on who to send it to, unless accessibility says that's really them
- scrolling, plain directional arrow commands ("up", "go left, then down"), and closing a macos notification take no screenshot and no model; rapid separate arrow presses run immediately in order instead of cancelling each other
- "undo" and "scratch that" right after a dictation press the undo key, no model (`undo_asked`). shale says when one went in (`pasted`). once a command has run since, "undo" is about that, and the model looks
- only one shale at a time uses screencapturekit, the first one you press the button of (`sky.claim_capture`): two of them flood macos's capture service (`replayd`) and nobody gets a picture. the other uses `screencapture`, 150 ms slower
- "quit yab" needs no picture and no model either (`app_to_quit`), when that's all they said and it's a name the app really has. macos knows more of those than its title: messages is also imessage and sms (`other_names`)
- a request without a word after 5 s gets a second one, and the first answer counts (`SLOW`)
- a click on a dock icon becomes `open_app` for the app it was meant for (`dock_app`). the window a command was typed in is off limits: plain clicks only when they want something done in that app (`works_in`), typing only by its exact name, and going for it twice in a row ends the task. the same text isn't entered a third time. keys after `open_app` wait until that app is in front
- when a click changed something small right where it was, the model gets that spot from before the click as a second picture (`spot_before`). told in words only, it clicked again: 37 of 55 right against 55 of 55. the picture after a click also waits until that spot stops moving (`SPOT_STILL`): a switch is too small to count as a moving screen, and halfway its fade it looks on
- a click in the window behind the front one is blocked (`behind`; the dock has an invisible window as big as the screen, that one is skipped), unless they name that app or `open_app` comes first
- cmd+q never goes out as keys: it becomes `quit_app` for the app that was checked (`aimed_quit`). keys go to whatever is in front when they land, and "quit out of yab" quit t3 code that way, because yab took more than a second. quitting gets 3 s. "quit it" is never about an app that only came up because the one before it went away (`InFront`), and neither is "close this window" (`closes_too_much`)
- macos only says which app is in front *now* while a run loop runs, so ask `front_app()`/`_front()`, never `frontmostApplication()` itself. if another app came up since the screenshot (`front_moved`), the model looks again before anything is clicked, typed or pressed
- when a click changed only something small (`small_change`: a switch, one digit), the model is told so and asked to look before clicking again. told flatly that it missed, it flips the switch back. it stays a "maybe": anything can change on a screen, so it never counts as proof that the click worked, and two in a row still end it
- about to click the same spot again, it first compares the screen before and after the last click (`click_did_it`): if that did it, the click is blocked. any wording, no word lists. it's about that one click only and never ends a command
- "it", "that", "one more": the model is told what they said before, what it did then, how that ended and which window was in front when they spoke (`before_this`). in its first answer it says what the command means in full (`means`), and that stays for the whole task. what it *may* do still goes by their own words, never by `means`
- "hide the panel" when it's hidden already: the press that opened it is taken back (`put_back`), only in that very window
- after a double-click it doesn't type over a word nobody mentioned (`selected_word`)
- nothing changed after a click or a shortcut? it looks up to 0.6 s longer (`wait_for_a_change`) before the model hears "no visible change": that makes it press again
- a screenshot that's one flat color is no screen (`one_colour`): it's taken again with `screencapture`
- typed in a terminal, a command is on the screen as well. the model is told that this text is its own and has arrived (`own_terminal`), or it tries to submit it
- nothing runs before the model's whole answer is in. starting on the first steps early saved about 0.1 s and let a click get around the guard, so don't bring it back
- when macos's capture service hangs, `screencapture` takes over with shale's island painted over, and it checks once a minute whether the fast way is back

```
./install.sh                                   # ~/Library/Application Support/shale-agent. shale's bundle.sh does this too
uv run pytest -q
uv run python evals/fuzz.py                    # 20,000 made-up sessions with a misbehaving stand-in for the model. free, half a minute
uv run python evals/many.py -n 50              # generated tasks: real model. evals/README.md has the rest
uv run python evals/sim.py [-k name]           # whole tasks in a hidden browser: real model, nothing on your screen
evals/repeat.sh muse-ember-1.1 4 'send|draft'  # the risky ones, several times over
uv run python evals/bridge.py                  # what shale says to it and back: stop, change course, start early
```

run them after touching the prompt, the loop or the guard. add `NO_LABEL=1` for apps that hide their button names.

## license

[MIT](LICENSE)
