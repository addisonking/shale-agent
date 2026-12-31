# evals

five layers, cheapest first. run the first two after any change, the third after touching the prompt, the loop or the guard.

| | what it is | cost |
|---|---|---|
| `fuzz.py` | the real loop, guard and button code on a pretend mac (`mac.py`), with a pretend clock and a stand-in for the model that misbehaves on purpose | nothing. 50,000 sessions a minute |
| `issues.py` | everything that went wrong in real use, as many cases of each as you like. same pretend mac, but the stand-in makes the mistakes the real model made | nothing. 1000 of each in 10 s |
| `many.py` | generated tasks for the real model: other names, words, themes, sizes, things in the way | about 1% of a 5-hour go window per 50 tasks |
| `sim.py` | 51 fixed tasks, most of them something that went wrong once | the same |
| `bridge.py` | the pipe between shale and the agent | a few requests |

not built yet: the real mac (accessibility, focus, screen capture, real apps) in a vm.

```
uv run python evals/fuzz.py                                 # what must never happen, however bad the model is
uv run python evals/fuzz.py --noise 0                       # does it get things done when the model is good
uv run python evals/fuzz.py --against origin/main           # the same cases on an older agent
uv run python evals/fuzz.py --show 3412 --loud              # one case, blow by blow
uv run python evals/issues.py -n 1000                       # everything reported so far
uv run python evals/issues.py -n 1000 --noise .35           # and with a clumsy model: nothing may break
uv run python evals/issues.py --prove                       # again with each fix switched off: it has to notice
uv run python evals/issues.py --show settles_everything:17  # one case, blow by blow
uv run python evals/many.py -n 100 --against origin/main    # the same, with the real model, in pairs
uv run --with pillow python evals/film.py out.mp4 --against origin/main   # a thousand of them at once, to look at
```

- `tests/test_fuzz.py` runs a small helping with the unit tests, and switches safeguards off one at a time to check that it notices
- `tests/test_issues.py` does a hundred of each issue, clean, clumsy and with the fix switched off
- fix things on `--set dev`. `holdout` has other names and phrasings: look at it last, or it stops meaning anything
- `fuzz.py` can only say the code around the model is safe. how good the model is at reading a screen is `many.py`'s job
- a page's title says what became of it, for the check. it must never reach the model: it did for a while, and it flattered everyone

## from a mistake to a test

runs that look wrong (you corrected it, stopped it, it clicked one thing three times, a check failed) are kept in `kept/` next to the
installed agent, with what the button sent and when. up to 200 MB, on this mac only. nothing uploads them; replaying one against a hosted model would.

```
"$HOME/Library/Application Support/shale-agent/.venv/bin/python" "$HOME/Library/Application Support/shale-agent/keep.py"
```

then, before fixing it:

1. a function in `issues.py`: what was on screen, a handful of ways to say it, what the model took it for, and what should have happened. at least a hundred different cases come out of it
2. how to switch the fix off, in `ISSUES`. if the cases still pass without it, they aren't testing it
3. a family in `many.py` if it depends on what the model makes of the screen, and run 20 of those against the commit before the fix
4. what must never happen whatever was asked: a rule in `fuzz.py`'s `judge`

never commit a screenshot of a real desktop.
