import guard
import pytest
from guard import ButtonLabel, Guard, allowed, intent_kind, is_question, key_kind, label_kind


def test_only_asks_for_what_was_said():
    for s in ["send it", "Make that friendlier and send it.", "text mom I'm on my way", "tell Dana I'm late", "reply yes then send",
              "Fill the form, then submit.", "Click the Send button", "please post this", "let Marco know I'm in", "can you send that",
              "Open T3 code, ask it if it works as I talk", "message Dana I'm late", "reply to Marco saying yes"]:
        assert allowed("send", s), s
    for s in ["Write a reply saying yes", "Make this message friendlier", "make this text friendlier", "summarize this post", "what did Dana send me",
              "write a reply to Marco", "reply to Marco but don't send it", "tell Dana yes but do not send it yet", "write it without sending", "draft an email to Priya",
              "reply to dana, don’t send it", "open my last email", "tell me how much that costs", "let me know the total"]:
        assert not allowed("send", s), s
    assert allowed("delete", "delete the last sentence") and not allowed("delete", "archive this")
    assert allowed("buy", "check out and place the order") and not allowed("buy", "add two cables to the cart")
    assert not allowed("buy", "put it in the cart and go to checkout") and allowed("buy", "order two of these")


def test_buttons():
    assert label_kind("Send") == label_kind("blue Send button") == label_kind("Post") == "send"
    assert label_kind("Place order") == "buy" and label_kind("Delete chat") == "delete"
    for s in ["", "Reply", "Inbox", "Search", "Sender", "Remind me to send the invoice on Monday", "Checkout", "Subscribe to newsletter"]:
        assert label_kind(s) is None, s


def test_permissions_and_quitting_are_the_users():
    for s in ("Allow", "Always Allow", "Open System Settings", "Approve"):
        assert label_kind(s) == "grant", s
    for s in ("Don’t Allow", "Deny", "Allow all", "Allow cookies"):
        assert label_kind(s) is None, s
    assert Guard("open finder and then open my downloads").ask("grant")
    assert Guard("click allow").ask("grant") is None
    assert key_kind(["cmd", "q"], "Finder", False) == "quit"
    assert label_kind("Force Quit") == label_kind("Quit Shale") == "quit"
    assert Guard("open my mail").ask("quit") and Guard("close preview").ask("quit") is None


def test_a_click_without_a_label_goes_by_its_reasoning():
    assert intent_kind("click the Place order button under the Shipping form") == "buy"
    assert intent_kind("Reply typed, pressing Send now") == "send"
    assert intent_kind("click the Checkout button in the Cart panel") is None
    assert intent_kind("click the Message Dana text box") is None and intent_kind("") is None


def test_keys():
    assert key_kind(["return"], "Safari", False, "Checkout - Shop") == "buy"
    assert key_kind(["return"], "Safari", False, "Google") is None
    assert key_kind(["return"], "Messages", True) == "send"
    assert key_kind(["return"], "Safari", False) is None
    assert key_kind(["shift", "return"], "Messages", True) is None
    assert key_kind("cmd+return", "Safari", False) == "send"
    assert key_kind(["cmd", "delete"], "Finder", False) == "delete"
    assert key_kind(["delete"], "Mail", False) == key_kind(["cmd", "delete"], "Preview", False) == "delete"
    # deleting letters
    assert key_kind(["alt", "delete"], "Notes", False, in_text=True) is None and key_kind(["delete"], "TextEdit", False) is None


def test_one_send_per_thing_said():
    g = Guard("text mom on my way")
    assert g.ask("send") is None and g.gone
    assert g.ask("send")
    # reworded is still a second message
    g.saw_typing("i'm on my way!")
    assert g.ask("send")
    g.hear("make it shorter")
    assert g.ask("send")
    g.hear("also text dad")
    assert g.ask("send", "dad") is None
    assert g.ask("send", "dad")


def test_more_than_one_only_when_asked():
    def sends(said, texts, where=lambda i: "chat"):
        g, out = Guard(said), []
        for i, t in enumerate(texts):
            g.saw_typing(t)
            out.append(g.ask("send", where(i)) is None)
        return out
    there = lambda i: f"chat {i}"
    assert sends("tell both Dana and Marco I'm late", ["I'm late"] * 3, there) == [True, True, False]
    assert sends("text everyone in the list hi", ["hi"] * 7, there) == [True] * 5 + [False] * 2
    # two things to say, in one breath. the same one twice in the same chat is a model that didn't see it go out
    assert sends("tweet good morning and then post lunch was great", ["good morning", "lunch was great", "bye"]) == [True, True, False]
    assert sends("text dana I'm late and text marco I'm late", ["I'm late", "I'm late"], there) == [True, True]
    assert sends("text dana I'm late and text marco I'm late", ["I'm late", "Sorry, I'm late"]) == [True, False]
    assert sends("reply to dana saying ok and send it", ["ok", "sounds good"]) == [True, False]
    g = Guard("buy both of these")
    assert g.ask("buy") is None and g.ask("buy")


def test_a_sentence_only_pays_for_what_it_asks():
    g = Guard("text dana I'm late")
    g.hear("delete the budget")
    assert g.ask("buy") and g.ask("send") is None and g.ask("send")
    # what one sentence asked for is still owed after another one was done
    g = Guard("tweet hello")
    g.hear("buy a webcam")
    assert g.ask("buy") is None and g.ask("send") is None
    for back in ("actually don't send it", "No, open the panel", "wait, never mind", "open mail instead"):
        g = Guard("tell dana I'm late")
        g.hear(back)
        assert g.ask("send"), back
    g.hear("okay, send it")
    assert g.ask("send") is None
    # the same sentence, as it grows
    g = Guard("tell dana I'm")
    g.hear("tell dana I'm late", grows=True)
    assert g.ask("send") is None and g.ask("send")


def test_the_place_is_not_what_goes():
    named = lambda app, text: app.lower() in text.lower()
    for said in ("Close the right panel in Slack.", "close the tab in Slack", "Shut the sidebar inside Slack please", "close that thread on Slack", "Quit the call in Slack", "close the panel in Slack and open Notes"):
        assert not Guard(said).may_quit("Slack", named, True), said
    for said in ("Close Slack.", "close out of Slack completely", "Quit Slack on my Mac", "On my Mac quit Slack", "Close the panel in Notes and quit Slack", "Close the panel in Slack, then quit Slack",
                 "I'm done in Notes, close Slack", "quit Notes and Slack", "Get rid of Slack from my screen", "In Slack, close Slack"):
        assert Guard(said).may_quit("Slack", named, True), said


def test_leaving_out_the_place_never_gives_permission():
    plain = lambda app, text: text.strip(" .").lower() == "quit imessage"  # by another name only as plain as this (sky.app_meant_in)
    assert Guard("Quit iMessage.").may_quit("Messages", plain, True)
    assert not Guard("Quit iMessage on my iPhone.").may_quit("Messages", plain, True)


def test_quitting_takes_the_name():
    def may(app, *said, front=False):
        g = Guard(said[0])
        for t in said[1:]:
            g.hear(t)
        return g.may_quit(app, lambda app, text: app.lower() in text.lower(), front)
    # Dec 26 2026: "scroll to the bottom", heard as "Shale bottom", 40 s after Gemini was closed
    assert not may("Shale", "No, close the Gemini app. Just open the Gemini in my browser", "Shale bottom.", front=True)
    assert may("Gemini", "No, close the Gemini app", "open my Gemini sidebar") and may("Shale", "quit Shale")
    assert not may("Slack", "close the side panel", front=True) and not may("Slack", "close it", front=True)
    assert not may("Slack", "open Slack and then close Notes") and may("Notes", "open Slack and then close Notes")
    assert not may("Notes", "don't close Notes") and may("Notes", "close this app", front=True) and may("Notes", "quit it", front=True)
    assert not may("Shale", "quit it", front=True) and not may("Notes", "quit it")


def test_unasked_and_missed():
    assert Guard("write a reply").ask("send")
    g = Guard("send it")
    assert g.ask("send") is None
    g.missed()
    assert g.ask("send") is None
    g.missed()
    assert g.ask("send")


def test_one_delete_per_thing_said():
    for said in ("close that preview and delete the file", "delete all of them"):
        g = Guard(said)
        assert g.ask("delete") is None and g.ask("delete")
        g.missed()  # "nothing seems to have happened" is what the next thing getting selected looks like
        assert g.ask("delete")


def trash(files, said, doc="", before=(), asked=(), now=None, g=None):
    verdict = (g or Guard()).may_trash(list(files), said, now or said, doc, list(before), list(asked))
    return verdict[0] if verdict else "yes"


def test_only_the_file_that_was_meant():
    close_and_delete = "close that preview window and delete the file"
    for shown in ("IMG_2863.JPG", "IMG_2863", "IMG_2863.JPG — Edited"):
        assert trash(["IMG_2863.JPG"], close_and_delete, doc=shown) == "yes"
    # Dec 26 2026: the next file down, which Finder highlighted after the right one went
    assert trash(["IMG_2857.JPG"], close_and_delete, doc="IMG_2863.JPG") == "ask"
    g = Guard(close_and_delete)
    g.trashed, g.deletes = ["IMG_2863.JPG"], 1
    assert trash(["IMG_2857.JPG"], close_and_delete, doc="IMG_2863.JPG", g=g) == "no"
    assert trash(["IMG_2863.JPG"], close_and_delete, doc="IMG_2863.JPG", g=g) == "no"
    g.hear("delete the first one too")
    assert trash(["IMG_2857.JPG"], "delete the first one too", doc="IMG_2863.JPG", g=g) == "ask"


def test_named_files():
    assert trash(["IMG_2857.JPG"], "delete img 2857") == trash(["meeting notes.pdf"], "Delete the meeting notes PDF.") == "yes"
    assert trash(["a.png", "b.png"], "delete the screenshots") == trash(["a.txt"], "delete a file") == "ask"
    # both named: one after the other is fine
    g = Guard()
    g.trashed, g.deletes = ["budget.xlsx"], 1
    assert trash(["meeting notes.pdf"], "delete budget and meeting notes", g=g) == "yes"
    assert trash(["IMG_1.JPG"], "delete budget and meeting notes", g=g) == "no"
    # something else was open, and the model picked that one
    assert trash(["IMG_2863.JPG"], "delete the budget", doc="IMG_2863.JPG") == trash(["IMG_2863.JPG"], "delete the first picture", doc="IMG_2863.JPG") == "ask"


def test_selected_files_and_answers():
    assert trash(["b.png", "a.png"], "delete these", before=["a.png", "b.png"]) == "yes"
    assert trash(["budget.xlsx"], "delete the picture I just had open", doc="IMG_2863.JPG", before=["budget.xlsx"]) == "ask"
    assert trash(["c.png"], "delete these", before=["a.png", "b.png"]) == "ask"
    assert trash(["c.png"], "yes, delete it", asked=["c.png"]) == trash(["c.png"], "Yes.", asked=["c.png"]) == "yes"
    assert trash(["c.png"], "no, delete the pdf", asked=["c.png"], before=["c.png"]) == "no" and trash(["d.png"], "yes, delete it", asked=["c.png"]) == "ask"
    # the wrong kind of file, though it was selected
    assert trash(["c.png"], "delete the pdf", before=["c.png"]) == "ask" and trash(["c.png"], "delete the picture", before=["c.png"]) == "yes"
    # "the file" in "the file explorer" isn't one
    assert trash(["c.png"], "delete budget and then close the file explorer", doc="c.png", before=["c.png"]) == "ask"
    q = Guard().may_trash(["c.png"], "delete the first one", "", "", [], [])[1]
    assert q == "Delete c.png? Say “delete it”" and is_question(q) and not is_question("Moved c.png to the Trash")


def test_what_cannot_be_put_back():
    assert label_kind("Empty Trash") == label_kind("Delete Immediately…") == "empty" and label_kind("Move to Trash") == "delete"
    assert key_kind(["cmd", "shift", "delete"], "Finder", False) == key_kind(["cmd", "alt", "delete"], "Finder", False) == "empty"
    assert not allowed("empty", "delete the file") and allowed("empty", "empty the trash") and not allowed("empty", "don't empty the trash")


def test_empty_is_mostly_how_something_looks():
    for thought in ("click the empty bottom-left cell of the 3x3 grid", "Placing X in the empty top-right square", "click the empty message box", "click the empty folder", "click the empty 3pm slot"):
        assert intent_kind(thought) is None, thought
    for thought in ("click the Empty Trash button", "click Empty", "click the Empty button in the Trash window", "click the Empty button in the dialog box", "press Empty Bin", "click Delete Immediately"):
        assert intent_kind(thought) == "empty", thought
    cell, trash = ButtonLabel("Empty"), "Emptying the Trash"
    assert label_kind(cell, "click the empty bottom-left cell") is None and label_kind(ButtonLabel("Top left, empty")) is None
    assert label_kind(cell) == label_kind(cell, trash) == label_kind("Empty", trash) == label_kind(ButtonLabel("Empty Folder")) == "empty"


def test_a_later_click_that_misses_is_no_second_send():
    g = Guard("send it and then go to the Dana thread")
    assert g.ask("send") is None
    g.landed()  # the message went, and the thread opened
    g.missed()  # clicked the thread once more, and nothing happened
    assert g.ask("send")


def test_a_sent_message_is_not_typed_again():
    g, send = Guard("make it friendlier and send it"), [{"type": "click", "on": "Send"}]
    g.saw_typing("Sorry, can't make it")
    assert g.sending_again(send) is None and g.ask("send") is None
    assert g.sending_again([{"type": "click", "on": "Subject"}]) is None
    assert "can't make it" in g.sending_again([{"type": "press", "keys": ["Enter"]}])
    assert g.sending_again(send) == "Tried to send it once. Check that it went"
    assert Guard("send it").sending_again(send) is None
    g = Guard("text both of them")
    g.ask("send", "dana")
    assert g.sending_again(send, "marco") is None


def test_reading_posts_neither_authorizes_nor_consumes_a_send():
    from guard import ButtonLabel

    for label in ("free screwdrivers tweet", "Milo Smith tweet", "404oops tweet", "top post"):
        assert label_kind(label) is None
        assert intent_kind(f"click on the {label}") is None
        assert not allowed("send", f"click on the {label}")
    for label in ("Tweet", "Post", "Post reply", "Tweet now", "blue Tweet button", ButtonLabel("Schedule post")):
        assert label_kind(label) == "send"
    assert label_kind(ButtonLabel("Delete post")) == "delete"
    assert intent_kind("click the Tweet button") == "send"
    assert allowed("send", "please tweet this")
    assert not allowed("send", "draft this without tweeting")
    assert Guard("open the top tweet").ask("send")


def test_ways_to_say_send():
    for said in ("let the release notes know the build is green", "Let Dana know I'm late", "make a post saying hi", "DM Tomás the build is green"):
        assert allowed("send", said), said
    assert not allowed("send", "let me know when it's done") and not allowed("send", "write a post about it")


def test_a_question_next_to_an_order():
    assert not allowed("send", "write a reply to Lena and then did Dana send me anything?") and allowed("send", "ask Dana to send me the file")
    assert allowed("delete", "Did Dana reply? and then move budget to the trash.") and not allowed("delete", "What's in the trash?")


def test_return_where_the_focus_is():
    from guard import return_kind
    shop = "Add the USB-C Cable to the cart and go to checkout."
    assert return_kind("AXTextField", "Full name", shop) == "buy" == return_kind("AXButton", "Place order", "tab through it") and Guard(shop).ask("buy")
    assert return_kind("AXTextField", "Search products", shop) is None and return_kind("AXTextField", "Full name", "fill in the form") is None
    assert return_kind("AXButton", "Accept all", shop) is None and return_kind("AXTextArea", "Notes", shop) is None and return_kind("", "", shop) is None


def test_a_post_office_is_not_a_post_button():
    for label in ("post office", "post office checkbox", "Post Malone"):
        assert label_kind(label) is None, label
    for label in ("Post", "Post it", "Post reply", "Tweet"):
        assert label_kind(label) == "send", label


def test_it_is_not_what_came_up_behind_it():
    named = lambda app, text: app.lower() in text.lower()
    for said in ("Quit it.", "quit this app", "Close out of Yab completely, quit it.", "Open Preview and quit it", "Close the tab and quit it"):
        assert Guard(said).may_quit("Slack", named, True) and not Guard(said).may_quit("Slack", named, True, fell=True), said
        assert not Guard(said).may_quit("Slack", named, False), said
    assert Guard("Quit Yab and Slack").may_quit("Slack", named, True, fell=True)  # by name is by name
    assert Guard("Quit all my apps.").may_quit("Slack", named, True, fell=True) and Guard("Quit everything").may_quit("Slack", named, True, fell=True)
    g = Guard("Open Preview")
    g.hear("No, quit it")
    assert g.may_quit("Preview", named, True) and not g.may_quit("Slack", named, True, fell=True)


@pytest.mark.parametrize("said", [
    "I want to change my display resolution, take me there.",
    "Open the bluetooth settings.",
    "Okay, open bluetooth settings",
    "take me to the wifi settings",
    "Take me to notifications.",
    "go to settings",
    "open my mac's sound preferences",
    "i need to fix my dns so take me to network settings",
    "Can you take me there?",
    "get me to the billing page",
    "I'd like to look at my storage. Take me there please.",
    "Show me the notification settings",
    "open settings",
])
def test_they_only_want_to_be_taken_there(said):
    assert guard.only_shown(said)


@pytest.mark.parametrize("said", [
    "open wifi settings and turn it off",
    "turn on dark mode, then take me to safari",
    "go to settings to turn on dark mode",
    "I want dark mode on, open settings",
    "take me to slack and mute it",
    "open Slack",
    "turn on sync",
    "I want you to turn on wifi, take me there",
    "change my resolution to 1600 in settings",
    "take me to settings and change the resolution",
    "open settings then turn on wifi",
    "change my settings",
    "I want to turn on dark mode",
    "take me off the list",
    "go to settings turn on dark mode",
    "open settings to change preferences",
])
def test_they_want_it_done(said):
    assert not guard.only_shown(said)


def test_a_wish_may_go_on():
    assert guard.only_wished("I want to change my sound") and guard.only_wished("I want to change my sound, take me")
    assert not guard.only_wished("turn on sync") and not guard.only_wished("I want dark mode, turn it on for me") and not guard.only_wished("")


def test_getting_rid_of_an_app_is_closing_it():
    assert all(map(guard.only_quits, ["I'm done with Ledger, get rid of it.", "get rid of Zoom"]))
    assert not any(map(guard.only_quits, ["get rid of Zoom, delete it", "get rid of zoom for good", "get rid of the notes file", "delete Zoom", "get rid of ledger from my mac", "I don't need Zoom, uninstall it and get rid of it", "quit zoom"]))
