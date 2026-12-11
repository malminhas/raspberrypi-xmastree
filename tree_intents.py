"""
tree_intents.py
===============

Turns what the microphone heard into something the vision tree can act on:
a command ("change colour to red" -> red), a name ("I'm Sarah" -> Sarah) or
a question for the LLM. Pure text processing, no hardware, so it can be
tested on any machine:

    python tree_intents.py "change colour to red" "what's the tallest tree?"

Two modes:

* explicit: the person said "christmas tree ..." first. Anything that isn't
  a recognised command can still go to the LLM as a question or chat.
* implicit: a recognised person in front of the camera said something
  without the wake word. People chat near the tree, so a command needs a
  colour or command word *and* a sign that it is a request ("make it red",
  "red please"), and only real questions go to the LLM.
"""

from __future__ import annotations

import re
import sys
from datetime import date, datetime
from typing import Optional

# Must match SUPPORTED_COLOURS in offline_voice_tree.py.
COLOURS = ["red", "green", "blue", "yellow", "orange", "purple", "white", "pink", "brown", "black"]
LIGHT_COMMANDS = ["disco", "phase", "gb"]
AUDIO_COMMANDS = ["speak", "sing", "generate", "joke", "flatter"]
CONTROL_COMMANDS = ["stop"]
FACE_COMMANDS = ["name", "forget"]
ASK = "ask"                     # a question or chat for the LLM
SPOTIFY = "spotify"             # "play <something>": extra is what to play
VOLUME = "volume"               # extra is "up", "down" or a percentage ("40")

WAKE = re.compile(r"\bchristmas\s*(?:tree|trees|three)\b\s*(.*)")

# Words Moonshine tends to hear in place of the command words. Used when the
# command comes first, the way the original "christmas tree <command>" works.
ALIASES = {
    "jokes": "joke", "tell me a joke": "joke", "tell us a joke": "joke", "tell a joke": "joke",
    "flattery": "flatter", "flatter me": "flatter",
    "faze": "phase", "phases": "phase", "say": "generate",
    "g b": "gb", "gee bee": "gb", "great britain": "gb", "union jack": "gb",
    "sing a song": "sing", "sing me a song": "sing", "grey": "white", "gray": "white", "read": "red",
    "be quiet": "stop", "quiet": "stop", "shush": "stop", "shh": "stop",
    "enough": "stop", "stop it": "stop", "stop singing": "stop", "shut up": "stop",
    "my name is": "name", "my name's": "name", "call me": "name",
    "forget me": "forget", "forget my face": "forget",
}
# Aliases that are ordinary words in conversation ("read me a story",
# "say that again"): only used after the wake word.
EXPLICIT_ONLY_ALIASES = {"say", "read"}

# Colour words anywhere in a sentence, including near-synonyms.
COLOUR_WORDS = {c: c for c in COLOURS}
COLOUR_WORDS.update({
    "grey": "white", "gray": "white", "silver": "white",
    "gold": "yellow", "golden": "yellow", "amber": "orange",
    "violet": "purple", "lilac": "purple", "lavender": "purple", "magenta": "pink",
    "crimson": "red", "scarlet": "red", "emerald": "green", "turquoise": "blue",
    "navy": "blue", "off": "black", "dark": "black",
})
MODE_PHRASES = [
    (r"\b(?:disco|party)\b", "disco"),
    (r"\b(?:phase|rainbow|cycle|cycling)\b", "phase"),
    (r"\b(?:union jack|gb|great britain|british flag|flag)\b", "gb"),
]
STOP_PHRASES = {"stop", "stop it", "stop that", "stop the music", "stop singing", "stop talking",
                "be quiet", "quiet", "quiet please", "shush", "shh", "enough", "shut up",
                "that's enough", "pause", "stop please", "please stop"}

# Stop and volume requests have to match the whole line, so chat and lyrics that
# only mention the volume don't count. Polite words may go in front or behind.
_LEAD = (r"(?:(?:please|can you|could you|would you|will you|can we|i want you to|i'd like you to|"
         r"i would like you to|i said|just|now|and|no|so|okay|ok)\s+)*")
_TAIL = (r"(?:\s+(?:please|now|thanks|thank you|for me|for us|for a (?:bit|moment|minute|second)|"
         r"a (?:bit|little bit|little|lot|touch)|slightly|more|some more))*")
_MUSIC = r"(?:(?:the|this|that|your)\s+)?(?:music|song|track|spotify|sound|radio|volume)"
_IT = rf"(?:{_MUSIC}(?:\s+volume)?|it|that|this|your voice)"
_BY = r"(?:(?:a|bit|little|lot|touch|much|way|right|even|slightly)\s+)*"

# "please pause", "can you stop the music", "turn the music off".
STOP_REQUEST = re.compile(
    rf"{_LEAD}(?:(?:stop|pause)(?:\s+(?:playing|singing|talking))?(?:\s+{_IT})?|"
    rf"(?:turn|switch)\s+(?:{_MUSIC}\s+off|off\s+{_MUSIC})){_TAIL}")
# One-word lines Moonshine writes for "pause".
PAUSE_MISHEARD = {"paws", "ors"}


def _volume_pattern(particle: str, verbs: str, louder: str, too: str) -> re.Pattern:
    """Ways to ask for one direction: "turn it down", "lower the volume",
    "volume down", "a bit quieter", "that's too loud"."""
    return re.compile(
        rf"{_LEAD}(?:"
        rf"(?:turn|bring|put|take|pump|crank)\s+(?:{_IT}\s+{_BY}{particle}|{particle}\s+{_IT})|"
        rf"(?:{verbs})\s+{_IT}|"
        rf"(?:the\s+)?volume\s+{_BY}{particle}|"
        rf"(?:(?:make|play|sing|speak|talk|have|get)\s+)?(?:{_IT}\s+)?{_BY}(?:{louder})|"
        rf"(?:(?:it|that|this|{_MUSIC})(?:'s|\s+is)\s+)?{_BY}(?:{too})"
        rf"){_TAIL}")


VOLUME_DOWN = _volume_pattern("down", "lower|reduce|decrease|drop", "quieter|softer|less loud",
                              "too loud|not so loud")
VOLUME_UP = _volume_pattern("up", "raise|increase|boost", "louder", "too quiet")
VOLUME_LEVELS = {"ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
                 "seventy": 70, "eighty": 80, "ninety": 90, "a hundred": 100, "one hundred": 100,
                 "half": 50, "full": 100, "maximum": 100, "max": 100}
# "set the volume to 40 percent", "volume fifty", "turn it down to 20".
VOLUME_SET = re.compile(
    rf"{_LEAD}(?:(?:set|turn|put|change|lower|reduce|raise|increase)\s+)?"
    rf"(?:(?:the\s+)?(?:(?:music|spotify)\s+)?volume(?:\s+(?:up|down))?(?:\s+(?:to|at))?|"
    rf"{_IT}\s+(?:up|down)\s+to)\s+"
    rf"(\d{{1,3}}|{'|'.join(VOLUME_LEVELS)})(?:\s+(?:percent|per cent))?{_TAIL}")


def volume_change(text: str) -> Optional[str]:
    """"up", "down" or a percentage if the whole line asks for that, else None."""
    m = VOLUME_SET.fullmatch(text)
    if m:
        return str(min(100, int(VOLUME_LEVELS.get(m.group(1), m.group(1)))))
    if VOLUME_DOWN.fullmatch(text):
        return "down"
    if VOLUME_UP.fullmatch(text):
        return "up"
    return None


# A sign that a sentence with a colour in it is a request, not chat.
REQUEST_CUES = re.compile(
    r"\b(?:change|make|turn|set|switch|go|goes|colour|color|colours|colors|lights?|tree|"
    r"want|wanna|can|could|would|please|let's|lets|try|show)\b")
QUESTION_START = re.compile(
    r"^(?:what|what's|whats|why|who|who's|where|where's|when|how|how's|which|whose|"
    r"is|are|was|were|do|does|did|can|could|will|would|should|have|has|"
    r"tell me|explain|guess)\b")

# "play fairytale of new york", "can you play some music please", "put on mariah carey".
# Only at the start of what was said, so "the kids want to play outside" isn't a request.
# Lead-ins can be stacked: "hello tree, can you please play ...".
PLAY_REQUEST = re.compile(
    r"^(?:(?:hey|hay|hi|high|hello|hullo|hiya|ok|okay|so|right|now|please|\w*tree\w*|"
    r"christmas tree|dear tree|there|can you|could you|would you|will you|would you mind|"
    r"i want to hear|let's hear|lets hear|i'd like to hear|i would like to hear)\s+)*"
    r"(?:play|put on|play me|play us)\b\s*(.*)")
# ... or anywhere after "can you": "high tree, can you play omadon please" (misheard "hi").
ASKED_TO = r"\b(?:(?:can|could|would|will) you|i'd like you to|i would like you to|i want you to)"
PLAY_ASKED = re.compile(ASKED_TO + r"\s+(?:please\s+|just\s+)?(?:play|put on)\s+(.+)")
# "I'd like to hear driving home for christmas" (no "play" needed).
PLAY_HEAR = re.compile(r"^(?:\S+\s+){0,3}?(?:i want to hear|i'd like to hear|i would like to hear|"
                       r"i'd love to hear|let's hear|lets hear|can we hear|can i hear)\s+"
                       r"(?!(?:the |a |some |another )?(?:news|weather|forecast|joke|story|time)\b)(.+)")
# "hightree, please play fairytale of new york": "please play" anywhere.
PLAY_PLEASE = re.compile(r"\bplease\s+(?:play|put on)\s+(.+)")
# "I would like you to play." with the rest in the next line (a pause splits it).
PLAY_DANGLING = re.compile(ASKED_TO + r"\s+(?:please\s+|just\s+)?(?:play|put on)$")
# "ommadawn by mike oldfield on spotify" (the "play" got lost).
ON_SPOTIFY = re.compile(r"^(.+?)\s+(?:on|from|off|in)\s+spotify$")
# ... or "... play X on spotify" anywhere: never the LLM explaining how to use Spotify.
PLAY_ON_SPOTIFY = re.compile(r"\b(?:play|put on)\s+(.+?)\s+(?:on|from|off)\s+spotify\b")
PLAY_TRAILING = re.compile(r"\s+(?:please|for me|for us|on spotify|from spotify|thanks|thank you)$")

# Name answers: "my name is sarah", "i'm sarah", "it's sarah", "sarah".
NAME_CUES = re.compile(
    r"\b(?:my name is|my name's|my names|name is|name's|call me|they call me|"
    r"i am|i'm|im|it is|it's|its|this is)\s+(.*)")
NAME_STOP = {"and", "please", "thanks", "thank", "okay", "ok", "nice", "from", "here", "too",
             "the", "a", "an", "by", "but", "so", "what", "how", "your", "yours", "to", "meet",
             "you", "if", "is", "christmas", "tree"}
NOT_NAMES = NAME_STOP | {
    "hello", "hi", "hey", "yes", "yeah", "no", "nope", "sorry", "pardon", "um", "uh", "er", "erm",
    "hmm", "oh", "well", "me", "i", "my", "name", "not", "nothing", "nobody", "who", "why",
    "merry", "happy", "good", "fine", "great", "sure", "stop", "quiet",
    "going", "just", "really", "very", "here", "there", "it", "that", "this",
} | set(COLOURS) | set(LIGHT_COMMANDS) | set(AUDIO_COMMANDS)
NAME_LEADING_FILLER = {"hello", "hi", "hey", "oh", "um", "uh", "er", "erm", "well", "yes", "yeah",
                       "sure", "okay", "ok", "so", "hiya"}


def normalise(text: str) -> str:
    """Lowercase and drop punctuation: Moonshine's casing and punctuation vary."""
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


def wake_split(text: str) -> tuple[bool, str]:
    """(said "christmas tree", the words after it, or the whole line if not)."""
    m = WAKE.search(text)
    return (True, m.group(1).strip()) if m else (False, text)


def _first_word_command(words: list[str], explicit: bool) -> Optional[tuple[str, str]]:
    """The original "christmas tree <command> [words]" form."""
    for n in (4, 3, 2, 1):                       # longest alias first
        phrase = " ".join(words[:n])
        if len(words) >= n and phrase in ALIASES:
            if not explicit and phrase in EXPLICIT_ONLY_ALIASES:
                continue
            return ALIASES[phrase], " ".join(words[n:])
    if words and words[0] in COLOURS + LIGHT_COMMANDS + AUDIO_COMMANDS + CONTROL_COMMANDS:
        if not explicit and words[0] in ("generate", "speak"):
            return None
        return words[0], " ".join(words[1:])
    return None


def is_question(text: str, raw: str = "") -> bool:
    return bool(QUESTION_START.match(text)) or raw.rstrip().endswith("?")


def has_request_cue(text: str) -> bool:
    return bool(REQUEST_CUES.search(text))


# Greetings and misheard "tree"s at the start of a line.
ADDRESS = re.compile(r"^(?:(?:hey|hay|hi|high|hello|hullo|hiya|oi|ok|okay|three|\w*trees?)\s+)+")


def play_target(text: str) -> str:
    """What to play, without "please", "on spotify" and the like around it."""
    text = re.sub(r"^(?:please|um|er|erm|uh|it's|its|it is|so)\s+", "", text.strip())
    while PLAY_TRAILING.search(text):
        text = PLAY_TRAILING.sub("", text)
    return text.strip()


def play_after(text: str) -> str:
    """For a play request the rules missed (the LLM said "play"): the words
    after the last "play", or "" for some Christmas music."""
    m = re.search(r".*\b(?:play|put on|hear|hearing|listen to|listening to)\s+(.+)", text)
    return play_target(m.group(1)) if m else ""


# "play" that means a game, not music: the LLM's "play" doesn't count for these.
PLAY_GAME = re.compile(
    r"\bplay(?:s|ing)?\s+(?:outside|out|with|games?|a game|football|cards|tag|nicely|together|"
    r"in the|on the|at|hide and seek)\b")


def llm_play_ok(text: str) -> bool:
    """May an LLM "play" answer start Spotify? Not for "the kids want to play outside"."""
    return not PLAY_GAME.search(text)


def worth_asking_llm(text: str, explicit: bool) -> bool:
    """Should a line the rules couldn't place go to the LLM to classify? Only
    if it looks like a request (or followed "christmas tree"), and not when
    "play" means a game: a small model then guesses something ("flatter")."""
    return (explicit or has_request_cue(text)) and llm_play_ok(text)


def wants_more(text: str) -> bool:
    """Did the line stop at "play", so what to play may come in the next line?"""
    return bool(re.search(r"\b(?:play|put on)$", text))


def interpret(text: str, explicit: bool, raw: str = "") -> Optional[tuple[str, str]]:
    """
    (command, extra) for a normalised line (the words after the wake word,
    if any), or None. command is a colour, a light/audio/control/face
    command, or ASK with the question as extra. None means "not sure": the
    caller may ask the LLM to classify it.
    """
    # "Tree red.", "Three stop.", "Hi tree, disco": drop the greeting in front
    # (Moonshine hears "christmas tree" in many ways), and "yellows" -> "yellow".
    rest = ADDRESS.sub("", text)
    text = rest if rest else text
    said = text                                  # unchanged, for song titles ("the blues brothers")
    text = " ".join(w[:-1] if w.endswith("s") and w[:-1] in COLOURS else w for w in text.split())
    words = text.split()
    if not words:
        return None
    short = len(words) <= 3

    # Stop and face commands win wherever they appear.
    if (text in STOP_PHRASES or text in PAUSE_MISHEARD or STOP_REQUEST.fullmatch(text)
            or (words[0] in ("stop", "pause") and short)):
        return "stop", ""
    change = volume_change(text)                 # before play: "play it louder"
    if change:
        return VOLUME, change
    if re.search(r"\bforget (?:me|my face|who i am)\b", text):
        return "forget", ""
    m = re.search(r"\b(?:my name is|my name's|call me)\b\s*(.*)", text)
    if m:
        return "name", m.group(1)

    # "play fairytale of new york": Spotify (the tree falls back to its own song).
    if PLAY_DANGLING.search(said) and not re.match(r"(?:what|which|who|how|why|where|when)\b", said):
        return SPOTIFY, ""                       # "what games can you play" is a question
    m = (PLAY_REQUEST.match(said) or PLAY_ASKED.search(said) or PLAY_PLEASE.search(said)
         or PLAY_HEAR.match(said)
         or PLAY_ON_SPOTIFY.search(said) or ON_SPOTIFY.match(said))
    if m:
        return SPOTIFY, play_target(m.group(1))

    # "christmas tree red", "disco", "red please".
    if explicit or short:
        cmd = _first_word_command(words, explicit)
        if cmd:
            return cmd

    question = is_question(text, raw)
    asks_change = re.search(r"\b(?:change|make|turn|set|switch|go)\b", text)

    # Things to do anywhere in a sentence.
    if re.search(r"\bjokes?\b|\bmake me laugh\b|\bsomething funny\b", text):
        return "joke", ""
    if re.search(r"\b(?:flatter|compliment)\w*\b|\bsay something nice\b", text):
        return "flatter", ""
    if re.search(r"\bsing\b", text):
        return "sing", ""

    # Colours and modes need a request cue unless the wake word was said, and
    # a plain question ("what colour is a robin?") is a question, not a request.
    if explicit or (has_request_cue(text) or short) and not (question and not asks_change):
        for pattern, mode in MODE_PHRASES:
            if re.search(pattern, text):
                return mode, ""
        found = {COLOUR_WORDS[w] for w in words if w in COLOUR_WORDS}
        if "off" in words and not re.search(r"\b(?:turn|switch|lights?)\b", text):
            found.discard("black")               # "off" only counts as "lights off"
        if len(found) == 1:
            return found.pop(), ""

    # "can you make it look like a fire engine": a request the rules can't
    # place, so leave it to the LLM to classify rather than answer.
    if question and re.match(r"(?:can|could|would|will) you (?:please )?(?:make|turn|change|set|switch|go)\b", text):
        return None
    if question:
        return ASK, text
    return None


def extract_name(text: str) -> Optional[str]:
    """A name from an answer to "what's your name?", or None.

    Keeps at most two words ("Mary Jane"), stops at filler words, and
    rejects words that aren't names (yes, no, hello, colours...).
    """
    words = text.split()
    while words and words[0] in NAME_LEADING_FILLER:
        words = words[1:]
    m = NAME_CUES.search(" ".join(words))
    if m:
        words = m.group(1).split()
    elif len(words) > 3:                         # a sentence without "I'm ..." isn't a name
        return None
    name = []
    for w in words:
        w = w.strip("'")
        if w in NAME_STOP or len(name) == 2:
            break
        name.append(w)
    if not name or any(w in NOT_NAMES or not w.isalpha() for w in name):
        return None
    return " ".join(w.capitalize() for w in name)


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _spoken_time(now: datetime) -> str:
    part = ("in the morning" if now.hour < 12 else "in the afternoon" if now.hour < 18
            else "in the evening")
    hour = now.hour % 12 or 12
    return f"{hour} o'clock {part}" if now.minute == 0 else f"{hour}:{now.minute:02d} {part}"


def local_answer(question: str, now: Optional[datetime] = None) -> Optional[str]:
    """
    An answer the tree can give without the LLM, or None.

    The LLM runs offline on the Hailo, so it can't know the news, the weather
    or the time, and a small model will happily make them up. Those questions
    are answered here instead: honestly for news and weather, from the clock
    for the time, the date and the countdown to Christmas.
    """
    now = now or datetime.now()
    q = question
    if re.search(r"\b(?:news|headlines?|current events|what's happening in the world)\b", q):
        return ("I'm afraid I can't get the news. I don't have an internet connection, "
                "I'm just a Christmas tree! You could ask me a question, or for a joke.")
    if (re.search(r"\b(?:weather|forecast|temperature outside)\b", q)
            or re.search(r"\b(?:going to|gonna|will it|is it going to) (?:rain|snow)\b", q)):
        return ("I can't check the weather, because I don't have an internet connection. "
                "Have a look out of the window for me!")
    if re.search(r"\b(?:what's the time|what is the time|what time is it|tell me the time|"
                 r"got the time)\b", q):
        return f"It's {_spoken_time(now)}."
    if re.search(r"\b(?:sleeps|days?|long)\b.*\b(?:till|until|til|to|before) christmas\b", q):
        days = (date(now.year, 12, 25) - now.date()).days
        if days < 0:
            days = (date(now.year + 1, 12, 25) - now.date()).days
        if days == 0:
            return "It's Christmas Day! Merry Christmas!"
        if days == 1:
            return "Just one more sleep until Christmas!"
        return f"There are {days} sleeps until Christmas!"
    if re.search(r"\b(?:what's the date|what is the date|what date is it|today's date|"
                 r"what day is it|what's today|what is today)\b", q):
        return f"Today is {now:%A} the {_ordinal(now.day)} of {now:%B}."
    return None


def is_echo(heard: str, said: str, threshold: float = 0.6) -> bool:
    """Is a heard (normalised) line probably the tree's own voice?"""
    heard_words = heard.split()
    said_words = set(normalise(said).split())
    if not heard_words or not said_words:
        return False
    overlap = sum(w in said_words for w in heard_words) / len(heard_words)
    return overlap >= threshold


if __name__ == "__main__":
    for line in sys.argv[1:] or ["change colour to red"]:
        t = normalise(line)
        explicit, rest = wake_split(t)
        print(f"{line!r}: explicit={explicit} intent={interpret(rest, explicit, line)} "
              f"name={extract_name(rest)}")
