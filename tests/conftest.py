"""No test sees the windows that are open on this Mac: four delete tests failed because T3 Code was behind the pretend Finder. One that needs
windows brings its own."""
import pytest
import sky


@pytest.fixture(autouse=True)
def no_real_windows(monkeypatch):
    monkeypatch.setattr(sky.Quartz, "CGWindowListCopyWindowInfo", lambda *a: [])
    monkeypatch.setattr(sky, "click_did_it", lambda *a: "UNKNOWN")  # and no model to ask
