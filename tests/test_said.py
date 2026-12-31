"""Things that went wrong on Dec 26 2026, all in one afternoon of moving a link into a chat."""
import guard as g
import sky
import speech
from button import Button


def talk(b: Button, *takes: str, say: str = "") -> str:
    b.feed({"listen": True})
    for t in takes:
        b.feed({"hear": t})
    b.feed({"say": say or takes[-1]})
    return b.drain_utterances()[-1]


def test_an_opening_the_transcriber_wavers_about():
    b = Button()
    said = talk(b, "Tell it to just use", "Tell it to just use something industry standard", "So let's just use something industry standard",
                "Tell it to just use something industry standard, don't do", "So let's just use something industry standard, don't do anything",
                say="So let's just use something industry standard, don't do anything too fancy, but also check for dupes before making the PR.")
    assert said.startswith("Tell it to just use something industry standard, don't") and said.endswith("before making the PR."), said
    assert g.allowed("send", said)
    # the next one starts over
    assert talk(b, "So let's just use something industry standard") == "So let's just use something industry standard"


def test_an_opening_that_really_changed_stays():
    takes = ["Tell it to just use something standard"] * 3
    for s in ("Don't tell it to just use something standard", "No, just use something standard", "I told it to just use something standard",
              "Should it just use something standard", "Open the settings", "Close it"):
        assert speech.reheard(s, takes) == s, s
    assert speech.reheard("So let's just use something standard", takes[:1]) == "So let's just use something standard", "once is a slip"
    assert speech.reheard("just use something standard", takes) == "Tell it to just use something standard"
    assert speech.reheard("Say I'm late for dinner", ["Tell Dana I'm late for dinner"] * 2) == "Tell Dana I'm late for dinner"


def test_send_it_however_it_is_heard():
    for s in ("Send it", "Shane.", "Sent it.", "Yes", "yeah, send it", "Okay send that.", "Senate.", "sand it", "go ahead", "Yes please"):
        assert g.go_ahead(s) == "", s
    assert g.go_ahead("Shane and then go back to that shale thread") == "go back to that shale thread"
    assert g.go_ahead("Yes, and then open Safari") == "open Safari"
    for s in ("Sean and Dana are late", "No", "Shane, actually don't", "Yes but change the first line", "Okay now go to the next thread", "Can you make it shorter",
              "Send me the file", "Shane's thread", "Sandy", "Open Safari", "Wait"):
        assert g.go_ahead(s) is None, s


def test_what_is_left_after_the_send():
    assert g.left_over(["Shane and then go back to that shale thread that's working right now."], "") == "go back to that shale thread that's working right now"
    assert g.left_over(["Tell it to fix the bug and open a PR"], "Fix the bug and open a PR") == ""
    assert g.left_over(["Tell it to fix the bug and then go back to the shale thread"], "Fix the bug") == "go back to the shale thread"
    assert g.left_over(["Open T3", "write that it works, and then open Safari"], "It works") == "open Safari"
    assert g.left_over(["Tell it to use something standard. Don't do anything fancy"], "Use something standard. Don't do anything fancy") == ""


def test_the_answer_goes_on_where_it_stopped():
    b = Button()
    sky.hold_back("go back to the shale thread")
    b.feed({"listen": True})
    b.feed({"listen": False})  # a tap isn't an answer
    assert talk(b, "Shane.") == "Send it and then go back to the shale thread"
    assert talk(b, "Send it.") == "Send it.", "only once"
    sky.hold_back("go back to the shale thread")
    assert talk(b, "Shane and then open Safari.") == "Send it and then open Safari"
    sky.hold_back("")
    assert talk(b, "Shane.") == "Send it"
    sky.hold_back("open Safari")
    assert talk(b, "Shane is my neighbor.") == "Shane is my neighbor."
    assert talk(b, "Shane.") == "Shane.", "they said something else in between"


def test_the_instruction_is_not_the_message():
    for goal, typed, want in (
        ("Tell it with computer is a lot better.", "Tell it with computer is a lot better.", "With computer is a lot better."),
        ("Tell it to make a PR", "Tell it to make a PR", "Make a PR"),
        ("Tell him not to make the PR", "Tell him not to make the PR", "Don't make the PR"),
        ("Open T3 and tell Dana that I'm late", "tell Dana that I'm late", "I'm late"),
        ("Tell it to make a PR", "Make a PR", "Make a PR"),
        ("Type tell it to stop", "tell it to stop", "tell it to stop"),
        ("Write \"tell her I'm late\" in the note", "tell her I'm late", "tell her I'm late"),
        ("Tell it to tell Dana I'm late", "Tell Dana I'm late", "Tell Dana I'm late"),
        ("Tell it", "Tell it", "Tell it"),
    ):
        assert speech.message(typed, goal) == want, (goal, typed, speech.message(typed, goal))


def test_buttons():
    button = g.ButtonLabel
    assert g.label_kind(button("Steer message")) == g.label_kind("Queue message") == "send"
    assert g.label_kind("Queue") is None and g.label_kind(button("Steering wheel")) is None
    assert g.label_kind(button("The user says it kept asking them to send it and forgot the rest")) is None
    for s in (button("Stop generation"), button("Stop"), button("Interrupt"), "red stop button", button("Stop response")):
        assert g.stops(s), s
    for s in (button("Stop sharing my location with Dana"), "Bus stop", button("Next"), "Send", "non-stop flights"):
        assert not g.stops(s), s
    assert g.stops("", "click the red stop button at the bottom right of the message input")
    assert g.Guard("stop the agent").said_stop() and not g.Guard("tell it to use something standard").said_stop()
    assert not g.Guard("quit Tailscale").said_stop() and not g.Guard("kill Rectangle").said_stop() and g.Guard("kill that").said_stop()
    assert g.allowed("delete", "get rid of the budget file") and not g.allowed("delete", "get rid of the Obsidian window")


def test_a_notification_and_something_else():
    assert sky.notification_asked("Close that notification.") and sky.notification_asked("dismiss the software update notification")
    assert not sky.notification_asked("Close Yab and then close that notification.")


class Board:
    """A clipboard, and an address bar that opens late."""

    def __init__(self, opens: int):
        self.n, self.presses, self.opens, self.text = 7, 0, opens, "old"

    def generalPasteboard(self):
        return self

    def changeCount(self):
        return self.n

    def types(self):
        return ["public.utf8-plain-text"]

    def stringForType_(self, _):
        return self.text

    def press(self):
        self.presses += 1
        if self.presses > self.opens:
            self.n, self.text = self.n + 1, "https://github.com/acme/qr"


def test_a_copy_that_did_not_happen_is_noticed(monkeypatch):
    for opens, want, presses in ((0, 'copied "https://github.com/acme/qr"', 1), (1, 'copied "https://github.com/acme/qr"', 2), (9, sky.NOT_COPIED, 2)):
        board = Board(opens)
        monkeypatch.setattr(sky.Cocoa, "NSPasteboard", board)
        assert sky._copies(board.press, 0.02, again=True) == want and board.presses == presses, opens


def test_no_second_copy_after_stop(monkeypatch):
    import threading
    for how in ("stop", "steer"):
        board, steer = Board(9), threading.Event()
        monkeypatch.setattr(sky.Cocoa, "NSPasteboard", board)
        press = lambda: (board.press(), sky.STOP_EVENT.set() if how == "stop" else steer.set())
        got = sky._copies(press, 0.02, again=True, steer_event=steer)
        sky.STOP_EVENT.clear()
        assert got == sky.NOT_COPIED and board.presses == 1, how


def test_third_is_thread():
    for heard, meant in (("Settle this third", "Settle this thread"), ("Go to the top third and tell it that it sold.", "Go to the top thread and tell it that it sold."),
                         ("go back to that shale third that's working", "go back to that shale thread that's working"), ("Settle one third.", "Settle one thread."),
                         ("Go to the home printer third.", "Go to the home printer thread."), ("settle these thirds", "settle these threads")):
        assert speech.threads(heard) == meant
    for s in ("Go to the third thread down", "Open the third tab", "the third.", "Click the third one", "Read the top third of the page", "It costs a third of that", "Tell Dana two thirds are done",
              "Open the third"):
        assert speech.threads(s) == s, s


def test_putting_one_thing_away():
    for s, verb in (("Settle", "settle"), ("Settle thread", "settle"), ("Archive this chat", "archive"), ("Mark as done", "mark"), ("Snooze", "snooze"), ("Archive", "archive")):
        assert g.puts_away(s) == verb, s
    for s in ("Settled", "Unsettle thread", "Settle the payment bug", "Archive old invoices script", "Mark", "Bookmark", "Mark Johnson", "Marked as done", "", "Settings"):
        assert g.puts_away(s) == "", s
    for s, n in (("Settle this thread", 1), ("Settle this thread and go to the top thread", 1), ("Settle this thread and the one below it", 2), ("settle both of these", 2), ("Settle the top 3 threads", 3),
                 ("settle all of them", 50), ("Don't settle this", 0), ("go to the top thread", 0), ("Go to the printer thread and settle it", 1), ("settle two threads", 2)):
        assert g._away("settle", s) == n, (s, g._away("settle", s))


def test_one_per_thing_said():
    guard = g.Guard("Settle this thread")
    assert guard.due_away("settle") == 0 and guard.due_away("archive") is None
    guard.away.append(("settle", 0))
    assert guard.due_away("settle") is None
    guard.hear("Settle this thread and go to the top thread", grows=True)
    assert guard.due_away("settle") is None, "more of the same sentence"
    guard.hear("Now settle this one too")
    assert guard.due_away("settle") == 1
    guard.hear("No, don't settle it")
    assert guard.due_away("settle") is None


def test_a_sentence_that_goes_on_is_still_one():
    guard = g.Guard("Okay go ahead and settle this one")
    guard.hear("Okay go ahead and settle this one and then tell Dana I'm late")
    assert len(guard.told) == 1
    guard.away.append(("settle", guard.due_away("settle")))
    assert guard.due_away("settle") is None and guard.ask("send") is None and guard.ask("send")
    guard.hear("Settle this one")  # said again: another one
    assert guard.due_away("settle") == 1
    # a quick re-press looked like more of it at first, and wasn't
    guard = g.Guard("Tell Dana I'm late")
    guard.hear("Pull up Mom")
    guard.hear("Tell Dana I'm late", grows=True)
    assert guard.told == ["Tell Dana I'm late"] and guard.ask("send") is None and guard.ask("send")


def test_what_is_done_is_out_of_the_goal():
    assert g.without("Settle this thread and go to the top thread", ["settle"]) == "go to the top thread"
    assert g.without("Settle this thread and go to the top thread", []) == "Settle this thread and go to the top thread"
    assert g.without("Settle this thread", ["settle"]) == ""


def test_the_instruction_after_okay():
    for goal in ("Okay, tell it that make a PR.", "Okay tell it that make a PR", "Go to Dana. Tell it that make a PR", "can you tell it that make a PR"):
        assert speech.message("Tell it that make a PR", goal) == "Make a PR", goal
