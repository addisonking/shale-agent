"""What the agent may do without being told to: nothing that can't be taken back.

The prompt asks for the same thing, but models ignore it about half the time (evals/sim.py: draft-only, friendlier),
so this decides in code, right before a click or key press goes out. It looks at two names for a click: what the
model says it is clicking and what accessibility says is really there. Either one counts.
"""
import re

import speech

_NEAR = r"(?:^|[.,;!?]\s*|\b(?:and|then|please|to|just|now|you|also)\s+)"
# kind: (labels that do it, words anywhere that allow it, words that allow it only as a command)
KINDS = {
    "send": (r"send|publish|submit|forward", r"send(?! (?:me|us)\b)|submit|publish",
             r"post|tweet|text|(?:tell|ask)(?!\s+me\b)|message|dm|email|reply|respond|forward|let (?!me\b)(?:[\w'#]+ ){1,4}know|(?:make|put up) an? (?:post|tweet)"),
    # "go to checkout" is not an order
    "buy": (r"buy|pay|purchase|place (?:your |my )?order|order now|confirm|donate|transfer",
            r"buy|pay|purchase|donate|transfer|confirm|place (?:the |my |an )?order", r"order|book"),
    # what can't be put back. which labels do that: see empties()
    "empty": ("", r"empty|permanently|for good|forever", r"empty"),
    "delete": (r"delete|remove|erase|trash|discard|empty (?:trash|bin)", r"delete|remove|erase|trash|discard|get rid of(?!(?:\s+[\w']+){0,4}\s+(?:window|app|tab|panel|sidebar|notification)s?\b)|throw", r"clear|empty"),
    "quit": (r"force quit|quit\b", r"quit|close|exit|kill|shut", r"restart"),
    # giving something access is the user's own click to make
    "grant": (r"allow|always allow|allow once|grant|authori[sz]e|approve|open system settings", r"allow|grant|authori[sz]e|approve", r"accept"),
}
READY = {"send": "Ready to send. Say “send it”", "buy": "Ready to buy. Say “confirm it”", "delete": "Didn't delete it. Say “delete it”",
         "empty": "That can't be undone. Say “empty the trash”", "quit": "Didn't quit it. Say “quit it”", "grant": "That's asking for permission. Your call"}
# not "sent": from here it can't be told a send that worked from one that didn't take
AGAIN = {"send": "Tried to send it once. Check that it went", "buy": "Tried to order once. Check that it went", "delete": "Deleted once and stopped there. Check it was the right one", "empty": "", "quit": "", "grant": ""}
_NOT = r"\b(?:don'?t|do not|dont|without|never|not)\s+(?:\w+\s+){0,3}"
_ASKING = re.compile(r"^\s*(?:what|who|whose|when|where|which|why|how|did|does|do|is|are|was|were|has|have)\b", re.I)


def allowed(kind: str, said: str) -> bool:
    """Did the user ask for this kind of thing?"""
    said = said.replace("’", "'")
    if forbids(kind, said):
        return False
    # "did Dana reply? and then delete the file" starts with a question, but isn't only one
    return any(_allows(kind, part) for part in re.split(r"(?<=[?!.])\s+(?:(?:and|then)\s+)*", said))


def _allows(kind: str, said: str) -> bool:
    _, anywhere, command = KINDS[kind]
    if re.search(_NEAR + rf"(?:{anywhere}|{command})\b", said, re.I):
        return True
    # "what did dana send me" isn't an order to send
    return not _ASKING.match(said) and bool(re.search(rf"\b(?:{anywhere})\b", said, re.I))


_SHOPPING = re.compile(r"\b(?:cart|basket|check ?out|shipping|order|buy|purchase|payment|pay)\b", re.I)


def return_kind(role: str, name: str, said: str) -> str | None:
    """What Return does where the focus is: a button gets pressed, and a field in a shop's form can place the order
    (evals: Tab, Return on "go to checkout", and it was bought)."""
    if role in ("AXButton", "AXLink", "AXMenuButton"):
        return label_kind(ButtonLabel(name), said)
    if role in ("AXTextField", "AXPopUpButton", "AXCheckBox", "AXRadioButton") and not re.search(r"\bsearch\b", name, re.I) and _SHOPPING.search(said):
        return "buy"
    return None


_MANY = re.compile(r"\b(?:each|every|everyone|everybody|all (?:of )?(?:them|my|the)|\w+ messages|\w+ times)\b", re.I)
_TWO = re.compile(r"\b(?:both|twice)\b", re.I)
# the start of another message. "send it" is about the one already written
_MESSAGE = re.compile(r"(?:^|[.;!?]\s+|\b(?:and|then|also)\s+)(?:post|tweet|text|message|dm|email|(?:reply|respond) to|(?:tell|ask)(?!\s+me\b)|"
                      r"let (?!me\b)(?:[\w'#]+ ){1,4}know|(?:make|put up) an? (?:post|tweet)|send (?!(?:it|that|this|them)\b))\b", re.I)
_TAKES_BACK = re.compile(r"^\W*(?:no|nope|nah|never ?mind|scratch that|forget (?:it|that)|cancel that|wait|actually,? (?:no|don'?t))\b|\binstead\W*$", re.I)


def wanted(kind: str, said: str) -> int:
    """How many of these one sentence asks for."""
    if not allowed(kind, said):
        return 0
    if kind != "send":
        return 1
    if _MANY.search(said) or _TWO.search(said):
        return 5 if _MANY.search(said) else 2
    new = [m.start() for m in _MESSAGE.finditer(said)]
    # "send that and then tell Dana...": the one already written, and another
    draft = re.search(r"\bsend (?:it|that|this|them)\b", said, re.I)
    return max(1, len(new) + bool(new and draft and draft.start() < new[0]))


def forbids(kind: str, said: str) -> bool:
    _, anywhere, command = KINDS[kind]
    return bool(re.search(_NOT + rf"(?:{anywhere}|{command}|sending|submitting|posting|tweeting|buying|paying|deleting|quitting|closing)\b", said.replace("’", "'"), re.I))


def takes_back(said: str) -> bool:
    """"No, ...", "wait, don't send that": whatever came before it is off."""
    return bool(_TAKES_BACK.search(said) or re.match(r"^\W*(?:(?:actually|please|oh|and|but)\W+)*(?:do not|don'?t)\b", said.replace("’", "'"), re.I))


_POLITE = r"^(?:(?:okay|ok|hey|so|um|uh|well|just|and|then|please|now|can you|could you)[\s,]+)*"
_TAKE_ME = re.compile(_POLITE + r"(?:take|bring|get) me (?:back )?(?:there|over|to)\b", re.I)
_ITS_PAGE = re.compile(_POLITE + r"(?:open(?: up)?|show me|go to|bring up|pull up) (?!.*\b(?:to|so|how)\b.* \w).*\b(?:settings|preferences|prefs)(?: (?:page|pane|panel|window))?$", re.I)
_WHY = re.compile(_POLITE + r"(?:i|i'd|i'm|we)\b(?: would| am)?\s*(?:just |really |still )?(?:want|need|wanna|like|gonna|going|have|gotta|trying|looking)\b(?! you\b)", re.I)


def _parts(said: str) -> list[str]:
    parts = [p.strip(" .!?,") for p in re.split(r"[.;!?]+\s+|,\s*|\s+(?=(?:and|then|so|but)\s)", said.replace("’", "'"))]
    return [p for p in parts if not re.fullmatch(r"(?:(?:okay|ok|hey|so|please|thanks|thank you|um|uh)\s*)*", p, re.I)]


def only_wished(said: str) -> bool:
    """"I want to change my sound" may still go on with "take me there"."""
    return bool(parts := _parts(said)) and bool(_WHY.match(parts[0])) and all(_WHY.match(p) or len(p.split()) < 4 for p in parts)


def only_shown(said: str) -> bool:
    """"I want to change my display resolution, take me there": they want to be brought to it, and do it themselves. Now and then it picked
    another resolution as well (test Mac, Dec 31 2026)."""
    parts = _parts(said)
    if len(parts) == 1 and _ITS_PAGE.match(parts[0]):
        return True
    return any(map(_TAKE_ME.match, parts)) and all(_TAKE_ME.match(p) or _WHY.match(p) for p in parts)


_RID = re.compile(r"\bget(?:ting)? rid of\b", re.I)
_OFF_THE_MAC = re.compile(r"\b(?:uninstall\w*|delet\w+|remov\w+|eras\w+|trash|bin|discard|throw|for good|permanently|completely|forever|(?:from|off) (?:my|the|this) (?:mac|computer|laptop|machine|disk)|files?|folders?|documents?)\b", re.I)


def only_quits(said: str) -> bool:
    """"I'm done with Ledger, get rid of it" is about an app that's open. Its place on the disk is another matter: two times in three it
    went on to Applications and put it in the Trash (test Mac, Dec 31 2026)."""
    return bool(_RID.search(said)) and not _OFF_THE_MAC.search(said)


def _clauses(said: str, verbs: str) -> list[str]:
    """The parts of a sentence with one of these verbs: in "delete the pdf and close the file explorer", only one is about deleting."""
    return [c for c in speech._CUT.split(said) if re.search(rf"\b(?:{verbs})\b", c, re.I) and not re.search(_NOT + rf"(?:{verbs})\b", c.replace("’", "'"), re.I)]


_QUIT_VERB = r"quit|exit|kill|terminate|shut|close|restart|get rid of"
# "close the right panel in Slack": that's where the panel is, Slack itself stays
_PLACE = re.compile(r"\b(?:in|inside|within|on|from)\b(?:(?!\b(?:and|then|also)\b)[^,;])*", re.I)
# no name, but it can only be the app in front
_THIS_APP = re.compile(r"\b(?:quit|exit|kill)(?:\s+(?:it|this|that|out|everything))?\W*$|\b(?:quit|exit|kill|close|shut)\b.*\b(?:(?:this|that|the) app|all\b.*\bapps|every app)\b", re.I)


class ButtonLabel(str):
    """Accessibility identified a real button, even if its title includes a prefix."""


_RUBBISH = re.compile(r"\b(?:trash|bin|recycl\w*|junk|spam|deleted)\b", re.I)
# what can be empty without anyone emptying it: the empty top-left cell. not "the Empty button in the dialog box"
_BLANK = re.compile(r"\bempty\b(?!\s+button)[\w\s,'-]{0,40}?\b(?:spots?|spaces?|slots?|box(?:es)?|fields?|corners?|rows?|columns?|seats?|areas?|places?|positions?|circles?|holes?|lines?|pages?|canvas|input|prompt)\b"
                    r"|\b(?:cells?|squares?|tiles?|grid|board|tic|game)\b", re.I)


def empties(text: str, why: str = "", button: bool = False) -> bool:
    """"Empty Trash", or only "Empty" on a button. "The empty bottom-left cell" is just how it looks: it was taken for the Trash, and
    a game of tic-tac-toe was over after one move (Dec 27 2026). `why`: what the model says it's doing."""
    if re.search(r"\bdelete immediately\b", text, re.I):
        return True
    if not re.search(r"\bempty\b", text, re.I):
        return False
    if _RUBBISH.search(f"{text} {why}"):
        return True
    if _BLANK.search(f"{text} {why}"):
        return False
    if re.search(r"\bempty\s+button\b", text, re.I):
        return True
    what = r"now|it|all|everything|folder|cart|basket|cache|queue|history" if button else r"now|it|all|everything"
    return bool(re.match(rf"^\W*(?:(?:on|the)\s+)*empty(?:\s+(?:{what}|button))*\W*$", text, re.I))


def _kind(text: str, button: bool = False, why: str = "") -> str | None:
    # "click the top tweet" is navigation. Keep actual Post/Tweet controls guarded.
    # "post office" is a thing on a list, "Post" and "Post reply" are buttons
    if re.match(r"^\W*(?:(?:on|the|blue|green|red|button)\s+)*(?:post|tweet)(?:\s+(?:it|now|reply|this|that|all|comment|update|message|to|button)\b.*)?\W*$", text):
        return "send"
    if button and re.match(r"^\W*confirm (?:post|tweet)\b", text):
        return "send"
    # what T3 Code's Send button is called while its agent is working
    if re.match(r"^\W*(?:steer|(?:steer|queue) (?:message|prompt|follow-?up))\W*$", text):
        return "send"
    if empties(text, why, button):  # first, so that "Empty Trash" isn't taken for an ordinary delete
        return "empty"
    for kind, (names, *_rest) in KINDS.items():
        if kind != "empty" and re.search(rf"\b(?:{names})\b", text):
            return kind
    # Don't let a trailing noun override another action such as "Delete post".
    if button and re.search(r"\b(?:post|tweet)\b", text):
        return "send"
    return None


def label_kind(label: str, why: str = "") -> str | None:
    button = isinstance(label, ButtonLabel)
    label = re.sub(r"\b(?:the|button|icon|key|link|blue|red|green)\b", " ", (label or "").lower())
    if re.search(r"\b(?:don'?t|not|deny|never)\b|\ballow all\b|\bcookies?\b", label.replace("’", "'")):
        return None
    words = label.split()
    if not words or len(words) > (8 if button else 4):  # a headline or a message with "send" in it, not a button
        return None
    return _kind(label, button, why)


def sends(actions: list[dict]) -> bool:
    """Does what's coming press Send?"""
    return any(label_kind(str(a.get("on") or "")) == "send" or {"enter", "return"} & {str(k).lower() for k in a.get("keys") or []} for a in actions)


_STOP = re.compile(r"^\W*(?:stop|interrupt|abort|terminate)(?:\s+(?:the\s+)?(?:generat\w+|respon\w+|reply|agent|run(?:ning)?|turn|task|thread|stream\w*|it|now|button))*\W*$", re.I)
_SAID_STOP = re.compile(r"\b(?:stop|interrupt|abort|cancel|halt|terminat|paus)\w*\b|\b(?:end|kill) (?:it|that|this|the (?:agent|run|task|turn))\b", re.I)


def stops(label: str, thought: str = "") -> bool:
    """A Stop button: it ends whatever is running there. `thought` is for a click on something without a name."""
    label = re.sub(r"\b(?:the|icon|red|square)\b", " ", label or "")
    return bool(_STOP.match(label) if label.strip() else re.search(r"\bstop button\b", thought or "", re.I))


# puts one thing away, and the app opens the next one by itself: "this thread" is suddenly another
_AWAY = re.compile(r"^\W*(settle|archive|snooze|mark)(?:\s+(?:this|the|current|as|it))*(?:\s+(?:thread|chat|conversation|e-?mail|message|mail|item|task|issue|session|done|complete|completed|resolved|read))*\W*$", re.I)
_AWAY_WORDS = {"settle": r"settl\w*", "archive": r"archiv\w*", "snooze": r"snooz\w*", "mark": r"mark\b"}
PUT_AWAY = {"settle": "Settled", "archive": "Archived", "snooze": "Snoozed", "mark": "Marked"}
_NUMBERS = {"two": 2, "couple": 2, "both": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def puts_away(label: str) -> str:
    """"settle", "archive"...: what this button does to the thing that is open."""
    m = _AWAY.match(label or "")
    return m[1].lower() if m and (m[1].lower() != "mark" or len(label.split()) > 1) else ""


def _away(verb: str, said: str) -> int:
    """How many of them one sentence asks to put away."""
    n = 0
    for c in speech.clauses(said.replace("’", "'")):
        if not re.search(rf"\b{_AWAY_WORDS[verb]}", c, re.I) or re.search(_NOT + _AWAY_WORDS[verb], c, re.I):
            continue
        if number := next((v for w, v in _NUMBERS.items() if re.search(rf"\b{w}\b", c, re.I)), int(m[1]) if (m := re.search(r"\b(\d\d?)\s+\w+s\b", c)) else 0):
            n += number
        elif re.search(r"\b(?:all|every|everything|each|these|those|them|rest|others|(?:thread|chat|conversation|e-?mail|message|item|task|issue|session)s)\b", c, re.I):
            n += 50
        else:  # "this one and the one below it"
            n += 1 + len(re.findall(r"\band\s+(?:also\s+)?(?:the|that|this)\s+", c, re.I))
    return n


def without(goal: str, verbs: list[str]) -> str:
    """The rest of it, when these parts are done."""
    parts = speech.clauses(goal)
    left = [c for c in parts if not any(re.search(rf"\b{_AWAY_WORDS[v]}", c, re.I) for v in verbs)]
    return goal if len(left) == len(parts) else " and then ".join(left)


_FILLER = {"the", "a", "an", "my", "button", "thread", "chat", "tab", "conversation", "message", "open", "in", "on", "to", "of", "with", "and", "row", "item", "list", "sidebar"}


def same_name(on: str, real: str) -> bool:
    """Is what the model says it clicks what accessibility says is there?"""
    a, b = ({w for w in re.findall(r"[^\W_]+", (t or "").lower())} - _FILLER for t in (on, real))
    return bool(a & b)


def intent_kind(thought: str) -> str | None:
    """For a click that came without a label (the planner's do): what its own reasoning says it presses."""
    m = re.search(r"\b(?:click|press|tap|hit|select|choose|clicking|pressing)\b(.*)", thought or "", re.I)
    text = (m.group(1) if m else thought or "").lower()
    return _kind(text)


_PAYING = re.compile(r"\b(?:checkout|payment|billing|review (?:your )?order|place order)\b", re.I)


# where a delete key throws away the selected thing
_DELETE_KEY_APPS = {"Finder", "Mail", "Messages", "Notes", "Photos", "Preview", "QuickTime Player", "Reminders", "Calendar", "Music"}

_FILE = r"(?:file|picture|photo|image|screenshot|document|doc|pdf|video|movie|one)"
_END = r"(?=\s*(?:$|[.,;!?]|and\b|then\b|now\b|please\b|too\b))"
# "the file", "that picture", "it": whatever was just open. not "the first picture" or "the budget file"
_THE_OPEN_ONE = re.compile(rf"\bit\b|\b(?:this|that){_END}|\b(?:the|this|that|my)\s+(?:(?:open|opened|preview|same)\s+)?{_FILE}\b(?!\s+(?:called|named|explorer|browser|manager))", re.I)
_THE_SELECTED = re.compile(r"\b(?:this|these|those|them|selected|highlighted)\b", re.I)
_YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|please do)\b", re.I)
_NO = re.compile(r"^\s*(?:no|nope|nah|wait|stop|cancel|don'?t|not)\b", re.I)


def _stem(name: str) -> str:
    name = re.sub(r"\s+(?:[-–—]\s+)?edited$", "", name.strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name).lower()).strip()


def named(file: str, said: str) -> bool:
    """Did they say its name?"""
    stem = _stem(file)  # a file called "a" isn't named by "delete a file"
    return len(stem) > 2 and bool(re.search(rf"\b{re.escape(stem)}\b", re.sub(r"[^a-z0-9]+", " ", said.lower())))


_TYPES = {r"pdf": r"pdf", r"picture|photo|image|screenshot": r"jpe?g|png|heic|heif|gif|webp|tiff?|raw|dng|bmp|svg", r"video|movie": r"mov|mp4|m4v|avi|mkv|webm"}


def _right_type(file: str, said: str) -> bool:
    """"The PDF" isn't a .jpg. A name without an extension could be anything."""
    ext = re.search(r"\.([A-Za-z0-9]{2,5})$", re.sub(r"\s+(?:[-–—]\s+)?edited$", "", file, flags=re.I))
    wanted = [exts for words, exts in _TYPES.items() if re.search(rf"\b(?:{words})s?\b", said, re.I)]
    return not ext or not wanted or any(re.fullmatch(x, ext.group(1), re.I) for x in wanted)


def _short(name: str) -> str:
    return name if len(name) <= 34 else f"{name[:20]}…{name[-12:]}"


def files_said(files: list[str]) -> str:
    return _short(files[0]) if len(files) == 1 else f"{len(files)} files"


# "send it", and what the transcriber makes of it: "Shane." (Dec 26 2026), "sent it", "sand it", "Senate"
_LIKE_SEND = re.compile(r"^\W*(?:(?:yes|yeah|yep|okay|ok|sure|just|please|and)\W+)*(?:senate|sendit|cent|(?:s|sh|sc)[aeiouyw]{1,2}n(?:d|t|e)?)(?:\s+(?:it|that|this|them|eat|at))?(?=\W*$|[.,;!?]|\s+(?:and|then)\b)", re.I)
_YES_ONLY = re.compile(r"^\W*(?:yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|go for it|please do|please)(?:\W+(?:yes|please|do it|go ahead))*(?=\W*$|\W+(?:and|then)\b)", re.I)


def go_ahead(said: str) -> str | None:
    """The answer to "Say send it": what else they said along with it, or None if it isn't a yes."""
    if not (m := _LIKE_SEND.match(said) or _YES_ONLY.match(said)):
        return None
    rest = said[m.end():].strip(" .,;!?")
    if not rest:
        return ""
    # "Sean and Dana are late" is no answer
    more = re.match(rf"(?:(?:and|then|now|also|after that|please)\W+)*(?={speech._VERB}\b)", rest, re.I)
    return rest[more.end():] if more and not speech._TURNS.search(rest) else None


def left_over(told: list[str], typed: str) -> str:
    """What else they asked for when it stopped at sending: "send it and then go back to the shale thread"."""
    parts = [c for t in told for c in speech.clauses(t)]
    words = lambda t: re.findall(r"[a-z0-9']+", t.lower())  # noqa: E731
    wrote = set(words(typed))
    done = [i for i, c in enumerate(parts) if allowed("send", c) or wrote and len(wrote & set(words(c))) >= .6 * len(set(words(c)))]
    # nothing in there about a message: the one in front was, whatever it was heard as
    last = max(done, default=len(parts) - len(speech.clauses(told[-1]))) if told else 0
    return " and then ".join(parts[last + 1:])


def is_question(result: str) -> bool:
    """It stopped to be told to go on."""
    return result in READY.values() or bool(re.match(r"Delete .+\? Say “|Didn't quit .+\. Say “", result))


def key_kind(keys, app: str, enter_sends: bool, title: str = "", in_text: bool = False) -> str | None:
    ks = {str(k).lower() for k in (re.split(r"[+\s]+", keys) if isinstance(keys, str) else keys or [])}
    enter = bool(ks & {"return", "enter"})
    cmd = bool(ks & {"cmd", "command", "meta", "super"})
    if enter and (cmd or (enter_sends and not ks & {"shift", "alt", "opt", "option"})):
        return "send"
    if enter and _PAYING.search(title):  # Return in a form's last field submits it
        return "buy"
    if cmd and "q" in ks:
        return "quit"
    if cmd and "shift" in ks and "d" in ks and app == "Mail":
        return "send"
    if app == "Finder" and cmd and ks & {"delete", "backspace"} and ks & {"shift", "alt", "option", "opt"}:
        return "empty"  # empties the Trash, or deletes without it
    if ks & {"delete", "backspace", "forwarddelete"} and app in _DELETE_KEY_APPS and not in_text:
        return "delete"
    return None


def _alike(a: str, b: str) -> bool:
    """The same message, perhaps reworded."""
    x, y = (set(re.findall(r"[a-z0-9']+", t.lower())) for t in (a, b))
    return not x or not y or len(x & y) >= .5 * min(len(x), len(y))


class Guard:
    """One task's worth. `ask` returns why an action must not happen, or None and counts it as done.

    Every sentence is good for what it asks for itself, once: "delete that" buys no message, and "close Gemini" said a minute
    ago doesn't quit anything else. "No, ..." and "don't send it" take back whatever hasn't happened yet.
    One send per message asked for. Comparing texts isn't enough: a model that sees no sign of its message writes a
    slightly different one and sends that too."""

    def __init__(self, said: str = ""):
        self.told: list[str] = [said] if said else []
        self.used: list[tuple[str, int]] = []  # (kind, which sentence it was done for)
        self.typed = ""
        self.gone: list[tuple[str, str]] = []
        self.places: list[str] = []  # where each of those went
        self.retried = False
        self._last_missable = False
        self.trashed: list[str] = []  # by name
        self.deletes = 0
        self.retyped = 0
        self.held = 0  # deletes of something else that were stopped
        self.strays = 0  # apps it tried to quit that nobody named
        self.away: list[tuple[str, int]] = []  # (settle, archive..., which sentence it was done for)
        self.kept = 0  # how often it wanted to put away another

    def saw_typing(self, text: str) -> None:
        self.typed = text.strip()

    def hear(self, text: str, grows: bool = False) -> None:
        """What the user just said. `grows`: more of the same sentence."""
        if grows and len(self.told) > 1 and speech.same(self.told[-2], text):
            self.told.pop()  # what came after it wasn't the rest of it after all. put next to itself it would be good for two
            return
        # longer by its end is the same sentence too
        if self.told and (grows or speech.shorter(self.told[-1], text)):
            self.told[-1] = text
        else:
            self.told.append(text)

    def said_stop(self) -> bool:
        return any(_SAID_STOP.search(t) for t in self.told)

    def live(self, kind: str) -> list[int]:
        """The sentences that still count for this."""
        out: list[int] = []
        for i, s in enumerate(self.told):
            if _TAKES_BACK.search(s) or forbids(kind, s):
                out = []
            out.append(i)
        return out

    def asks(self, kind: str) -> bool:
        return any(allowed(kind, self.told[i]) for i in self.live(kind))

    def words(self, kind: str) -> str:
        return ". ".join(self.told[i].rstrip(" .") for i in self.live(kind))

    def due(self, kind: str) -> int | None:
        """The sentence that still has one of these coming, if any."""
        return next((i for i in self.live(kind) if wanted(kind, self.told[i]) > self.used.count((kind, i))), None)

    def again(self, where: str) -> bool:
        """This message is in this chat already."""
        return any(k == "send" and p == where and _alike(t, self.typed) for (k, t), p in zip(self.gone, self.places))

    def sending_again(self, coming: list[dict], where: str = "") -> str | None:
        """About to type a message only to send it a second time: say so before it's typed, or the draft stays behind.
        The second time that's the end of it."""
        if not sends(coming) or not any(k == "send" for k, _ in self.gone) or self.due("send") is not None and not self.again(where):
            return None
        self.retyped += 1
        if self.retyped > 1:
            return AGAIN["send"]
        what = next((t for k, t in reversed(self.gone) if k == "send"), "")
        return f"BLOCKED: {what!r} was sent already. If nothing else is left to do, emit done"

    def ask(self, kind: str | None, where: str = "") -> str | None:
        if kind is None:
            return None
        if not self.asks(kind):
            return READY[kind]
        if kind not in ("send", "buy", "delete"):
            return None
        # one delete, however many it thinks it needs: the next thing in the list gets selected, and it looks as if nothing happened
        i = self.due(kind)
        if i is None or kind == "send" and self.again(where):
            return AGAIN[kind]
        self.used.append((kind, i))
        self.gone.append((kind, self.typed if kind == "send" else ""))
        self.places.append(where)
        self._last_missable = not self.retried and kind != "delete"
        return None

    def may_quit(self, app: str, named, in_front: bool, fell: bool = False) -> bool:
        """Did they ask to quit this one? `named(app, text)`: is it called by name there. "Close the side panel" is about no app at all,
        and Shale itself only goes when it's named. `fell`: it is only in front because what was there went away, so "it" isn't this one."""
        for i in self.live("quit"):
            for c in _clauses(self.told[i], _QUIT_VERB):
                verb = re.search(rf"\b(?:{_QUIT_VERB})\b", c, re.I)
                # both: without its place "quit iMessage on my iPhone" would be as plain as "quit iMessage"
                if named(app, c) and named(app, c[:verb.start()] + _PLACE.sub(" ", c[verb.start():])):
                    return True
                if in_front and app != "Shale" and (m := _THIS_APP.search(c)) and (not fell or re.search(r"\b(?:all|every\w*)\b", m[0], re.I)):
                    return True
        return False

    def due_away(self, verb: str) -> int | None:
        """The sentence that still has one of these coming. "Settle this thread" is about one."""
        live: list[int] = []
        for i, s in enumerate(self.told):
            if _TAKES_BACK.search(s) or re.search(_NOT + _AWAY_WORDS[verb], s.replace("’", "'"), re.I):
                live = []
            live.append(i)
        return next((i for i in live if _away(verb, self.told[i]) > self.away.count((verb, i))), None)

    def trash(self, files: list[str]) -> None:
        """These went. That was the delete they asked for: a chat's "Delete thread" doesn't get to use it as well."""
        self.trashed += files
        self.deletes += 1
        if (i := self.due("delete")) is not None:
            self.used.append(("delete", i))

    def landed(self) -> None:
        """Something came of it, so it went out. A later click that misses says nothing about that."""
        self._last_missable = False

    def missed(self) -> None:
        """That click changed nothing at all, so nothing went out: it may be tried once more."""
        if self._last_missable and self.gone:
            kind, _ = self.gone.pop()
            self.places.pop()
            self.used.pop(max(i for i, (k, _) in enumerate(self.used) if k == kind))
            self.retried = True
        self._last_missable = False

    def never_went(self, kind: str | None) -> None:
        """It was let through, and then they said stop before it went out: that wasn't one."""
        if kind and self.gone and self.gone[-1][0] == kind:
            self.gone.pop()
            self.places.pop()
            if uses := [i for i, (k, _) in enumerate(self.used) if k == kind]:
                self.used.pop(uses[-1])
            self._last_missable = False

    def may_trash(self, files: list[str], said: str, now: str, open_doc: str, selected_before: list[str], asked: list[str]) -> tuple[str, str] | None:
        """These files are about to go to the Trash. None if they're the ones meant, else ("ask", question) or ("no", why).

        They are if they were named out loud, if it's "the file" and that one was just open, if they were already selected when
        the user said "these", or if they're what we asked about and the answer wasn't no. Everything else gets a question,
        "the first picture" too: after one delete the next one is the first."""
        left = [f for f in files if not named(f, said)]
        if not left and not set(files) & set(self.trashed):
            return None
        if self.deletes >= max(1, sum(wanted("delete", s) for s in self.told)):
            return "no", f"{files_said(self.trashed)} is in the Trash already, that was the one. {files_said(files)} is a different file, keep it"
        if sorted(files) == sorted(asked):
            return ("no", f"the user said no to {files_said(files)}") if _NO.match(now) else None
        # "close the file explorer" isn't about the file
        about = " ; ".join(_clauses(said, rf"{KINDS['delete'][1]}|{KINDS['delete'][2]}")) or said
        the_open_one = bool(_THE_OPEN_ONE.search(about)) and all(_right_type(f, said) for f in files)
        if sorted(files) == sorted(selected_before) and (_THE_SELECTED.search(about) or the_open_one and not open_doc):
            return None
        if len(files) == 1 and the_open_one and _stem(files[0]) == _stem(open_doc) != "":
            return None
        return "ask", f"Delete {files_said(files)}? Say “delete {'it' if len(files) == 1 else 'them'}”"


def says_yes(now: str) -> bool:
    return bool(_YES.match(now))
