from sky import needs_verify, only_lacks_proof

WORKED = ["1. Clicking Kiwi -> click() => now App: Safari", "2. Clicking Fig -> click() => screen changed"]


def test_no_proof_is_not_a_failure_once_the_steps_worked():
    assert only_lacks_proof("No clicked Kiwi/Fig result visible", WORKED)
    assert only_lacks_proof("Sent reply not visible in chat", WORKED)
    # something is actually wrong
    assert not only_lacks_proof("Bread is still unchecked", WORKED)
    assert not only_lacks_proof("Email field is empty", WORKED)
    # or a step didn't take
    assert not only_lacks_proof("No result visible", WORKED + ["3. Clicking Send -> click() => no visible change"])
    assert not only_lacks_proof("No result visible", [])


def test_needs_verify_skips_redundant_pass_but_keeps_risky_ones():
    # single-step goal where the model already saw the post-action screen and emitted done
    assert not needs_verify("Open that Until Relieved thread", ["1. Selecting thread -> click() => now App: T3 Code"], False, None, [], "")
    # confirmed send/delete/buy: never ask the model to re-verify and risk a retry
    assert not needs_verify("Go to shale thread and send hi", WORKED, False, None, [("send", "hi")], "")
    # batched [action, done] never had a dedicated post-action turn: always verify
    assert needs_verify("Open the app", WORKED, True, None, [], "")
    # zero actions taken, missed step, multi-clause goal, or mid-task steer: always verify
    assert needs_verify("Open the app", [], False, None, [], "")
    assert needs_verify("Click save", ["1. Click -> click() => no visible change"], False, None, [], "")
    assert needs_verify("Add milk, eggs, bread. Then check off eggs.", WORKED, False, None, [], "")
    assert needs_verify("Also close the sidebar", WORKED, False, None, [], "Open Yab")
