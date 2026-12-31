from speech import adds, commit, joined, same, says_something, shorter


def test_starts_on_a_finished_instruction():
    assert commit("Open Finder and then open my", "Open Finder and") == "Open Finder"
    assert commit("Open Finder, then go to", "") == "Open Finder"
    assert commit("Open Finder and then go to Downloads and click", "") == "Open Finder and then go to Downloads"
    assert commit("Open my mail. Find the", "") == "Open my mail"


def test_waits_for_the_rest():
    for t in ["Open", "Open Finder.", "Search Google for salt and pepper.", "Add milk, eggs, bread", "Write a reply saying yes and thanks", "", "..."]:
        assert commit(t, "") == "", t


def test_a_pause_counts_as_finished_unless_it_dangles():
    assert commit("Open the second one.", "Open the second one") == "Open the second one"
    assert commit("Write a reply saying", "Write a reply saying") == ""
    assert commit("Open my", "Open my") == "" and commit("Search for the", "Search for the.") == ""


def test_same():
    assert same("Open Finder.", "open finder") and not same("Open Finder", "Open Finder now")


def test_filler_is_not_an_instruction():
    assert not any(map(says_something, ["Uh", "Um.", "Hmm, uh...", "Okay so", ""]))
    assert says_something("Uh, open Finder") and says_something("Undo")


def test_nothing_to_start_yet():
    assert commit("Go to T3 code and start", "Go to T3 code and start.") == "Go to T3 code"
    assert commit("Open", "Open") == ""


def test_more_to_do_leaves_the_first_part_alone():
    assert adds("Go to T3 code and tell it that", "Go to T3 code") and adds("Open Finder. Open the first picture", "open finder")
    # finishing the same instruction, or taking it back
    assert not adds("Open Plex in my browser", "Open Plex") and not adds("Click the Kiwi, actually no, click Fig", "Click the Kiwi")
    assert not adds("Open Finder. No, open Mail", "Open Finder") and not adds("Open Finder", "Open Finder") and not adds("Open Mail and go", "Open Finder")
    # "a, a tab" and "a tab" are the same words; space-split ASR compounds match too
    assert same("I had a, uh, a tab open", "I had a tab open") and same("OpenCode Go", "open code Go") and same("Antigravity", "anti-gravity")
    assert shorter("Open Finder", "Open Finder and go") and not shorter("Open Mail", "Open Finder and go")


def test_clause_two_growth_and_asr_jitter_do_not_interrupt_clause_one():
    a = "Can you open up a no project T3 code thread and tell it to add to my agents.md to never run like frontier AI lab models through OpenCode Go"
    b = "Can you open up a no project T3 code thread and tell it to add to my agents.md to never run like frontier mo AI lab models through open code Go such as Haiku"
    assert adds(b, a)
    assert not adds("Can you open up a no project T3 code thread, actually never mind, open Finder", a)
    assert not adds("Open Finder. Cancel", "Open Finder. Don't open Chrome")
    # pausing on a dangling adverb like "never" stays at the last complete clause
    dangling = "Can you open up a no project T3 code thread and tell it to add to my agents.md to never"
    assert commit(dangling, dangling) == "Can you open up a no project T3 code thread"


def test_two_presses_one_sentence():
    assert joined("Tell Dana the panel reopens.", "When I close the side chat.") == "Tell Dana the panel reopens when I close the side chat."
    assert joined("Text Marco dinner is at eight.", "And bring the blue folder.") == "Text Marco dinner is at eight and bring the blue folder."
    assert joined("Tell Dana I paid the rent.", "So don't worry about it.") == "Tell Dana I paid the rent so don't worry about it."
    for new in ("So don't send it.", "Open my mail.", "When does it close?", "Actually don't send it.", "But don't send it", "No, the other one."):
        assert joined("Tell Dana hi.", new) == ""
