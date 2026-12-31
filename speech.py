"""How much of a sentence that is still being said is safe to start on."""
import collections
import re

_VERB = (r"(?:open|close|go|click|press|tap|type|write|search|google|find|look|scroll|play|pause|un-?pause|skip|(?:un)?settle|(?:un)?archive|snooze|send|reply|respond|tell|ask|text|message|email|"
         r"make|select|pick|choose|copy|paste|cut|delete|remove|show|hide|pull|bring|turn|set|check|uncheck|create|start|stop|switch|move|drag|"
         r"add|put|save|download|upload|read|take|change|rename|sort|zoom|run|launch|quit|exit|minimi[sz]e|maximi[sz]e|double|right|then|do)")
# a sentence ended and another began, or a joining word (or comma) with the next instruction behind it.
# "salt and pepper" and "milk, eggs, bread" are not places to cut
_CUT = re.compile(rf"[.;!?]+\s+(?=\w)|(?:,\s*|\s+)(?:and\s+then|and\s+also|after\s+that|and|then|also|next)\s+(?={_VERB}\b)|,\s*(?={_VERB}\b)", re.I)
# nobody stops here: the word that matters is still coming
_DANGLING = re.compile(r"\b(?:a|an|the|my|your|his|her|their|this|that|to|for|from|in|on|at|of|with|by|and|or|then|saying|says|say|named|called|about|"
                       r"into|is|are|it's|i|i'm|i'll|actually|no|wait|um|uh|like|please|can you|could you|"
                       r"never|always|not|don'?t|won'?t|can'?t|should|would|could|will|just|really|very|also|still|only|even|such|as|because|whether|tell|ask)$", re.I)
# "and start": the thing to start is still coming
_BARE_VERB = re.compile(rf"(?:^|[.,;!?]\s*|\b(?:and|then|also|next)\s+){_VERB}$", re.I)
# what follows takes back what came before it
_TURNS = re.compile(r"\b(?:actually|no|nope|wait|instead|not|but|don'?t|except|never ?mind|sorry|i mean|rather|unless|without|stop|cancel)\b", re.I)
_END = " \t\n.,;:!?…-"


def _words(text: str) -> list[tuple[str, int]]:
    """(word, where it ends), without "uh" and the second of "a a": transcribers change their mind about those."""
    out: list[tuple[str, int]] = []
    for m in re.finditer(r"[a-z0-9]+", text.lower()):
        if re.fullmatch(r"u+h+|u+m+|e+r+", m[0]):
            continue
        if out and out[-1][0] == m[0]:
            out[-1] = (m[0], m.end())
        else:
            out.append((m[0], m.end()))
    return out


def same(a: str, b: str) -> bool:
    wa, wb = [w for w, _ in _words(a)], [w for w, _ in _words(b)]
    return wa == wb or (bool(wa) and "".join(wa) == "".join(wb))


def shorter(a: str, b: str) -> bool:
    """Is `a` just the beginning of `b`?"""
    x, y = ([w for w, _ in _words(t)] for t in (a, b))
    return len(x) < len(y) and y[: len(x)] == x


def _tail(text: str) -> str:
    t = text.strip(_END)
    fp = first_part(t)
    return t[len(fp):] if fp and t.startswith(fp) else ""


def _turns(text: str) -> list[str]:
    return [m.lower() for m in _TURNS.findall(text)]


def adds(text: str, before: str) -> bool:
    """`text` keeps the first instruction intact and only adds/refines later clauses without taking it back."""
    if not before:
        return False
    if shorter(before, text):
        rest = text[_words(text)[len(_words(before)) - 1][1]:]
        if _CUT.match(rest) and not _TURNS.search(rest):
            return True
    # once clause 1 is closed by a cut, growing or ASR-wavering in clause 2+ keeps clause 1 valid
    fa, fb = first_part(text), first_part(before)
    if fa and fb and same(fa, fb) and not same(fa, text) and not same(text, before):
        if _turns(_tail(text)) == _turns(_tail(before)):
            return True
    return False


# what nobody starts an instruction with
_GOES_ON = re.compile(r"^\W*(?:and|but|or|so|because|cause|cuz|since|when|whenever|every time|each time|while|if|unless|until|after|before|as soon as|where|which|who|that|with|for|to|about)\b", re.I)


def joined(first: str, rest: str) -> str:
    """A button that came up mid-thought: "Tell Dana it reopens." "When I close the chat." is one sentence. "" if it isn't."""
    start = " ".join(rest.split()[:3])  # "so don't worry about it" is part of what to say, "so don't send it" isn't
    if not _GOES_ON.match(rest) or rest.rstrip().endswith("?") or _TURNS.search(re.sub(rf"\b(?:don'?t|not)\s+(?!{_VERB}\b)", "", start, flags=re.I)):
        return ""
    rest = rest.strip()
    return f"{first.strip().rstrip('.!, ')} {rest if rest.split()[0] in ('I', 'I\'m') else rest[0].lower() + rest[1:]}"


# telling someone something: "tell it to", "ask Dana"
_PASS_ON = re.compile(r"^\W*((?:(?:please|and|then|now|also|okay|ok)\W+)*(?:tell|ask)\s+(?!(?:me|us|you)\b)[\w'#]+(?:\s+(?:to|that))?)\s+", re.I)
_NO_ORDER = re.compile(r"\b(?:told|asked|said|did|if|should|would|could|who|why|what|how|when)\b", re.I)


def reheard(text: str, takes: list[str]) -> str:
    """Transcribers waver about how a sentence began: "Tell it to just use X", "So let's just use X", and back again. If it
    ends up without the instruction, take it from the earlier versions (`takes`): two of them, with the same words after it."""
    words = _words(text)
    if len(words) < 4 or _PASS_ON.match(text):
        return text
    votes: collections.Counter = collections.Counter()
    for t in takes:
        if m := _PASS_ON.match(t):
            rest = [w for w, _ in _words(t[m.end():])][:4]
            at = next((k for k in range(5) if len(rest) > 2 and [w for w, _ in words[k:k + len(rest)]] == rest), None)
            if at is not None:
                votes[m[1], at] += 1
    if not votes or votes.most_common(1)[0][1] < 2:
        return text
    (opening, at), _ = votes.most_common(1)[0]
    cut = words[at - 1][1] if at else 0
    if _TURNS.search(text[:cut]) or _NO_ORDER.search(text[:cut]):
        return text
    rest = text[cut:].lstrip(" ,.")
    return f"{opening} {rest if re.match(r'I\b', rest) else rest[0].lower() + rest[1:]}"


# "thread" comes out as "third" a lot. only where a third of something makes no sense: "this third", "go to the home printer third"
_THIRD = re.compile(r"\b((?:this|that|these|those|my|new|top|bottom|last|next|same|pin|pinned|current|other|shale|shell)|"
                    r"(?:go(?:\s+back)?\s+to|open|switch\s+to|(?:un)?settle|archive|snooze|pin)\s+(?:(?:the|that|my)\s+(?:[\w'-]+\s+){0,3}[\w'-]+|one|a|two|three))\s+third(s?)"
                    r"(?=\W*$|[.,;:!?]|\s+(?:and|then|that|that'?s|is|in|now|please|for|about|so|again|to|which|with)\b)", re.I)


def threads(text: str) -> str:
    return _THIRD.sub(r"\1 thread\2", text)


def clauses(text: str) -> list[str]:
    return [c for c in (c.strip(_END) for c in _CUT.split(text)) if c]


_TELL = re.compile(r"^\W*tell\s+(?!(?:me|us|you)\b)[\w'#]+\s+(?:(not to|to|that)\s+)?", re.I)


def message(typed: str, goal: str) -> str:
    """The message itself, when the instruction is still in front of it: "Tell it to make a PR" is typed as "Make a PR"."""
    m = _TELL.match(typed)
    if not m or m.end() >= len(typed):
        return typed
    opening, said = (" ".join(re.findall(r"[a-z0-9']+|[.;!?,:]", t.lower())) for t in (m[0], goal))
    # "type tell it to stop": there it is part of the words
    if not re.search(rf"(?:^|[.;!?,]\s+|\b(?:and|then|also|please|now|just|so|okay|ok|well|can you|could you)\s+){re.escape(opening)}\b", said):
        return typed
    rest = typed[m.end():].lstrip()
    if (m[1] or "").lower() == "not to":
        return "Don't " + rest
    return rest[0].upper() + rest[1:] if typed.lstrip()[0].isupper() else rest


def commit(text: str, before: str) -> str:
    """The part of a growing transcript to act on now: everything before the last finished instruction's end, or all
    of it when it hasn't changed since the last look (`before`), which means a pause."""
    text = text.strip(_END)  # transcribers put a full stop after whatever they have
    if not text:
        return ""
    if same(text, before) and not _DANGLING.search(text) and not _BARE_VERB.search(text):
        out = text
    else:
        cuts = list(_CUT.finditer(text))
        out = text[: cuts[-1].start()].strip(_END) if cuts else ""
    return out if len(out.split()) >= 2 and not _DANGLING.search(out) else ""


def first_part(text: str) -> str:
    """The first instruction in it."""
    text = text.strip(_END)
    cut = _CUT.search(text)
    return (text[: cut.start()] if cut else text).strip(_END)


def says_something(text: str) -> bool:
    """Not just "uh", "hmm" or a cough's worth of it."""
    return bool(re.sub(r"\b(?:u+h+|u+m+|e+r+|h+m+|a+h+|o+h+|mm+|huh|like|so|okay|ok|well|yeah)\b|[^a-z0-9]+", "", text.lower()))
