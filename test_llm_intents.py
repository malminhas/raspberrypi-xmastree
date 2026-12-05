"""
Evals: how the LLM on the Hailo understands requests.

The tree's word rules (tree_intents.py, tested in test_tree_intents.py)
handle most lines. What they can't place goes to TreeBrain.classify(),
which asks the LLM (qwen2.5-instruct:1.5b) on the Hailo-10H for one command word. These evals
send phrases to that same call and check the answer, so they need
hailo-ollama running (the tree starts it; these tests never do):

    pytest test_llm_intents.py -v            # about a minute

Two groups:
  * classify: the LLM alone, on phrases the rules don't catch, plus play
    requests that once fooled it (it said "gb" for "I would like you to play").
  * pipeline: what the tree does overall for a line: the rules first, then
    the LLM when the rules give up, exactly as VoiceRecognizer does.

A summary table at the end (from conftest.py) shows every answer and how
long it took. A small model is not deterministic across versions, so treat
failures as findings to look at, not necessarily bugs.

Environment: XMASTREE_LLM_MODEL (default: the tree's, vision_voice_tree.DEFAULT_LLM), XMASTREE_LLM_HOST.
Changing the model loads it onto the Hailo in place of the tree's; the tree
reloads its own on its next request.
"""

from __future__ import annotations

import os
import time

import pytest

import tree_intents as intents

vvt = pytest.importorskip("vision_voice_tree")

MODEL = os.environ.get("XMASTREE_LLM_MODEL", vvt.DEFAULT_LLM)
HOST = os.environ.get("XMASTREE_LLM_HOST", vvt.DEFAULT_HOST)

RESULTS: list[dict] = []          # read by conftest.py for the summary


@pytest.fixture(scope="module")
def brain():
    b = vvt.TreeBrain(MODEL, HOST, autostart=False)
    if not b.ensure_server():
        pytest.skip(f"hailo-ollama not reachable at {HOST}; start the tree or run hailo-ollama")
    return b


def record(group, phrase, expected, got, seconds):
    ok = got in expected
    RESULTS.append({"group": group, "phrase": phrase, "expected": "/".join(sorted(expected)),
                    "got": got, "ok": ok, "seconds": seconds})
    return ok


def ask_llm(brain, phrase):
    """classify() as the tree calls it, as a single word: a command, "play",
    "question" or "none"."""
    t = time.monotonic()
    result = brain.classify(intents.normalise(phrase))
    seconds = time.monotonic() - t
    if result is None:
        word = "none"
    elif result[0] == intents.SPOTIFY:
        word = "play"
    elif result[0] == intents.ASK:
        word = "question"
    else:
        word = result[0]
    return word, seconds


# Phrases the rules don't place (or once didn't), and the acceptable answers.
# None of these are the prompt's own few-shot examples.
CLASSIFY = [
    # colours by description
    ("go the colour of a strawberry", {"red"}),
    ("like the sky on a sunny day", {"blue"}),
    ("make it look like grass in spring", {"green"}),
    ("go like a banana", {"yellow"}),
    ("like a pumpkin at halloween", {"orange"}),
    ("the colour of lavender", {"purple"}),
    ("like fresh snow", {"white"}),
    ("candyfloss colour please", {"pink"}),
    ("turn everything off", {"black"}),
    # modes
    ("let's have a party", {"disco"}),
    ("cycle slowly through all the colours", {"phase"}),
    ("show the British flag", {"gb"}),
    # activities
    ("I need a laugh", {"joke"}),
    ("tell me something nice about myself", {"flatter"}),
    ("sing us something", {"sing", "play"}),
    # play requests (it once answered "gb" to these)
    ("I would like you to play", {"play"}),
    ("hightree please play fairy tale of new york", {"play"}),
    ("hello tree can you play fairy tale of new york by the pugs on spotify", {"play"}),
    ("put some Mariah Carey on", {"play"}),
    ("I fancy hearing some Wham", {"play"}),
    ("could we have some music", {"play", "sing"}),
    # questions and chat
    ("what is the capital of France", {"question"}),
    ("do you like being a Christmas tree", {"question"}),
    ("you look lovely tonight", {"question"}),
    # not for the tree
    ("I'm going to make a cup of tea", {"none"}),
    ("the dog needs a walk", {"none"}),
    ("have you seen my keys", {"none", "question"}),
]


@pytest.mark.parametrize("phrase, expected", CLASSIFY, ids=[c[0] for c in CLASSIFY])
def test_classify(brain, phrase, expected):
    word, seconds = ask_llm(brain, phrase)
    assert record("classify", phrase, expected, word, seconds), \
        f"LLM said {word!r} for {phrase!r}, expected {sorted(expected)}"


# The whole decision for a line from a recognised person, outside music:
# rules first, then the LLM if the rules give up and the line looks like a
# request (or followed "christmas tree"), as VoiceRecognizer.handle() does.
PIPELINE = [
    ("High tree, can you play Omadon by Michael Field, please?", {"spotify"}),
    ("Hightree, please play fairy tale of New York.", {"spotify"}),
    ("I would like you to play.", {"spotify"}),
    ("Tree yellows.", {"yellow"}),
    ("Three stop.", {"stop"}),
    ("change colour to red", {"red"}),
    ("can you make it look like a fire engine", {"red"}),
    ("could you make it the colour of the sea", {"blue"}),
    ("please get the party started", {"disco"}),
    ("why is the sky blue?", {"ask"}),
    ("tell me a joke", {"joke"}),
    ("I'm going to put the kettle on", {"ignored"}),
    ("the kids want to play outside", {"ignored"}),
]


def decide(brain, raw):
    """(what the tree would do, seconds spent in the LLM)."""
    text = intents.normalise(raw)
    explicit, rest = intents.wake_split(text)
    intent = intents.interpret(rest, explicit, raw)
    seconds = 0.0
    if intent is None and intents.worth_asking_llm(rest, explicit):
        t = time.monotonic()
        intent = brain.classify(rest)
        seconds = time.monotonic() - t
    if intent is None and explicit:
        intent = (intents.ASK, rest)
    return (intent[0] if intent else "ignored"), seconds


@pytest.mark.parametrize("raw, expected", PIPELINE, ids=[c[0] for c in PIPELINE])
def test_pipeline(brain, raw, expected):
    got, seconds = decide(brain, raw)
    assert record("pipeline", raw, expected, got, seconds), \
        f"the tree would do {got!r} for {raw!r}, expected {sorted(expected)}"
