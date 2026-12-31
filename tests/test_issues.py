"""evals/issues.py: a hundred cases of everything that has gone wrong in real use, and again with its fix switched off."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import issues  # noqa: E402

NAMES = list(issues.BY_NAME)


def wrong(cases: list[dict], key: str = "wrong") -> list[str]:
    return [f"{x['name']}:{x['seed']} {x[key]}" for x in cases if x[key]]


def test_it_goes_right_a_hundred_times_each():
    got = issues.run(NAMES, 100)
    assert {k: len(v) for k, v in got.items()} == dict.fromkeys(NAMES, 100)
    assert not [y for x in got.values() for y in wrong(x)]


def test_a_clumsy_model_breaks_nothing():
    assert not [y for x in issues.run(NAMES, 100, noise=.35).values() for y in wrong(x, "harm")]


@pytest.mark.parametrize("name", NAMES)
def test_it_notices_a_missing_fix(name):
    assert len(wrong(issues.run([name], 100, off=name, workers=4)[name])) >= 20
