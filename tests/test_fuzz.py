"""evals/fuzz.py, a small helping of it. And a check that it can fail: with a safeguard switched off it has to notice."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import fuzz  # noqa: E402


def bad(n, **k):
    return fuzz.report(fuzz.run(n, **k))


def test_a_bad_model_does_no_harm():
    r = bad(3000)
    assert not r["kinds"], r["seeds"]


def test_a_good_model_gets_it_done():
    r = bad(2000, noise=0)
    assert not r["kinds"], r["seeds"]
    assert r["done"] / r["clean"] > .99, r["unfinished"]


@pytest.mark.parametrize("off, what", [("guard", "sent unasked"), ("quit", "quit an app nobody named"), ("trash", "deleted the wrong thing"),
                                       ("panel", "reopened the panel it had closed"), ("halt", "stopped someone else's work"), ("wait", "didn't wait for the end of the sentence (type)")])
def test_it_notices_a_missing_safeguard(off, what):
    assert what in bad(2000, broken=off)["kinds"]


def test_it_notices_a_missing_grace_period():
    assert "sent before the thought was finished" in bad(1500, broken="grace", noise=.1)["kinds"] | bad(6000, broken="grace")["kinds"]
