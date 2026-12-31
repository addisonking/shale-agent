from pathlib import Path

import player
import pytest


def test_what_only_asks_for_pause_or_play():
    for s in ("Pause it.", "pause", "Pause the video", "Okay, pause that please.", "The video isn't paused, pause it.", "It's still playing. Pause it.", "stop the music",
              "Can you pause YouTube", "hit pause", "stop playing", "you unpaused it, pause it again", "No, pause it"):
        assert player.asked(s) == "pause", s
    for s in ("Unpause it", "play", "resume the video", "Play it.", "press play", "keep playing", "un-pause that", "play the video again"):
        assert player.asked(s) == "play", s
    for s in ("Play something", "Play Weekly mix", "play the next video", "Go to YouTube and pause the video", "stop", "stop it", "pause the download", "open the video", "don't pause it",
              "Tell it to pause the video", "how do I pause it?", "turn the video off", "play a random video", "pause the timer", "The video is paused", "Open Spotify and play music"):
        assert player.asked(s) == "", s


def test_as_part_of_something_longer():
    assert player.wanted("Go to YouTube and pause the video") == "pause"
    assert player.wanted("Bring the Plex window to the front and unpause it.") == "play"
    assert player.wanted("Open YouTube and find a song") == ""


def test_a_players_own_button():
    for s, want in (("Play keyboard shortcut k", "play"), ("Pause keyboard shortcut k", "pause"), ("Pause (k)", "pause"), ("Play", "play"), ("Pause video", "pause"), ("play", "play"),
                    ("Play (Space)", "play")):
        assert player.does(s) == want, s
    for s in ("Autoplay is off", "Save to playlist", "Play all", "Play Weekly mix", "Play/Pause", "Playback speed", "Play next", "", "Pause notifications", "Replay"):
        assert player.does(s) == "", s


class Player:
    """A button that takes a moment to change its name."""

    def __init__(self, playing, works=True):
        self.playing, self.works, self.presses = playing, works, 0

    def button(self, _=None):
        return ("pause" if self.playing else "play"), self

    def press(self, *_):
        self.presses += 1
        self.playing ^= self.works


@pytest.mark.parametrize("want, playing, says, presses", [("pause", True, "paused", 1), ("pause", False, "already paused", 0), ("play", False, "playing", 1), ("play", True, "already playing", 0)])
def test_asking_twice_never_turns_it_back(monkeypatch, want, playing, says, presses):
    p = Player(playing)
    monkeypatch.setattr(player, "button", p.button)
    monkeypatch.setattr(player, "AXUIElementPerformAction", p.press)
    monkeypatch.setattr(player, "sounding", set)
    assert player.turn(want) == says and p.presses == presses
    assert player.turn(want).startswith("already") and p.presses == presses


def test_a_button_that_does_nothing_isnt_success(monkeypatch):
    p = Player(True, works=False)
    monkeypatch.setattr(player, "button", p.button)
    monkeypatch.setattr(player, "AXUIElementPerformAction", p.press)
    assert player.turn("pause") == "" and p.presses == 1


def test_in_another_tab_or_app(monkeypatch):
    told, loud = [], [{50, 60}]

    def tell(command):
        told.append(command)
        if command == 1:
            loud[0] = loud[0] - {60}  # 50 keeps its stream open for nothing
        return True

    monkeypatch.setattr(player, "button", lambda _=None: None)
    monkeypatch.setattr(player, "sounding", lambda: loud[0])
    monkeypatch.setattr(player, "_tell_macos", tell)
    monkeypatch.setattr(player, "_alive", lambda pid: pid == 60)
    monkeypatch.setattr(player, "_ours", (0, 0.0))
    now = [5000.0]
    monkeypatch.setattr(player.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(player.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    assert player.turn("play") == "" and told == [], "macOS would open Music"
    assert player.turn("pause") == "paused" and told == [1]
    assert player.turn("pause") == "", "nothing went quiet, so it doesn't say so"
    assert player.turn("play") == "playing" and told == [1, 1, 0]
    assert player.turn("play") == "" and told == [1, 1, 0], "once"
    # a paused video in front, and music from somewhere else
    loud[0] = {50, 60}
    monkeypatch.setattr(player, "button", lambda _=None: ("play", None))
    assert player.turn("pause") == "paused" and told[-1] == 1
    # what we paused was quit since
    monkeypatch.setattr(player, "button", lambda _=None: None)
    monkeypatch.setattr(player, "_alive", lambda pid: False)
    assert player.turn("play") == "" and told[-1] == 1


def test_only_the_installed_helper_touches_the_real_mac(monkeypatch):
    """Not a switch an eval has to remember: one that forgot opened Music and played it."""
    import sky
    assert not player.LIVE and not sky.LIVE
    monkeypatch.setattr(player, "_pids", lambda: pytest.fail("that is the real desktop"))
    monkeypatch.setattr(player.ctypes, "CDLL", lambda *a: pytest.fail("that is the real desktop"))
    assert player.button() is None and not player._tell_macos(1)
    monkeypatch.setattr(sky, "_owner_pid_at", lambda *a: 1)
    monkeypatch.setattr(sky, "AXUIElementCreateApplication", lambda *a: pytest.fail("that is the real desktop"))
    sky.bring_forward(10, 10)
    source = (Path(player.__file__).parent)
    assert [p.name for p in source.rglob("*.py") if ".venv" not in p.parts and "player.LIVE = " in p.read_text() and p.name != "test_player.py"] == ["agent.py"]


def test_playing_a_game_is_not_playing_a_video():
    game = player.about_a_game
    assert game("Play again", "Play a game of tic-tac-toe", "") and game("Keep playing", "", "Tic-Tac-Toe - Google Search") and game("Play it", "Play a round against the computer", "")
    assert not game("Play it", "", "Base showcase - YouTube") and not game("Play the video", "Play a game of chess", "") and not game("Unpause it", "Play the next move", "")
    assert not game("Play it", "", "Chess finals - YouTube") and not game("Play it", "Go to YouTube", "Yab")
