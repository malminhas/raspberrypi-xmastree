"""
Tests for how the vision tree turns what it hears into commands.

Covers tree_intents.py (wake word, commands, play requests, names, echo
check, local answers) and the pure parts of spotify_player.py (title
matching and choosing what to play, against a fake Spotify). No hardware,
network or LLM needed:

    pytest test_tree_intents.py

Many cases are real lines from the tree's log, as Moonshine heard them.
The LLM side is in test_llm_intents.py.
"""

from __future__ import annotations

from datetime import datetime

import pytest

import tree_intents as intents
from tree_intents import ASK, SPOTIFY


def heard(raw: str):
    """What VoiceRecognizer does with a line: normalise, split off "christmas
    tree", interpret. Returns (command, extra) or None."""
    text = intents.normalise(raw)
    explicit, rest = intents.wake_split(text)
    return intents.interpret(rest, explicit, raw)


def command(raw: str):
    result = heard(raw)
    return result[0] if result else None


# --------------------------------------------------------------------------- #
# Play requests -> Spotify
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("raw, title", [
    # plain
    ("play Fairytale of New York", "fairytale of new york"),
    ("Play Last Christmas by Wham.", "last christmas by wham"),
    ("put on Mariah Carey", "mariah carey"),
    ("play the christmas hits playlist", "the christmas hits playlist"),
    ("play some christmas music", "some christmas music"),
    ("play Red by Taylor Swift please", "red by taylor swift"),        # a song, not a colour
    # polite lead-ins
    ("Can you play Last Christmas by Wham, please?", "last christmas by wham"),
    ("could you please play jingle bell rock", "jingle bell rock"),
    ("hi there could you please play last christmas", "last christmas"),
    ("I want you to play Mistletoe and Wine", "mistletoe and wine"),
    ("I'd like to hear Driving Home for Christmas", "driving home for christmas"),
    ("I would like to hear Driving Home for Christmas", "driving home for christmas"),
    ("lets hear some abba", "some abba"),
    # misheard greetings, from the log
    ("Hello, tree. can you play fairy tale of New York by the pugs on Spotify?",
     "fairy tale of new york by the pugs"),
    ("High tree, can you play Omadon by Michael Field, please?", "omadon by michael field"),
    ("Hightree, please play fairy tale of New York.", "fairy tale of new york"),
    ("High tree, please play fairy tale of New York.", "fairy tale of new york"),
    ("Christmastree play jingle bell rock", "jingle bell rock"),
    ("Please play Hummer Dawn by Michael Field.", "hummer dawn by michael field"),
    # after the wake word
    ("christmas tree play fairytale of new york", "fairytale of new york"),
    # "on Spotify", with or without "play"
    ("hello tree I would really like you to play tubular bells on spotify", "tubular bells"),
    ("Ommadawn by Mike Oldfield on Spotify", "ommadawn by mike oldfield"),
    # trailing words dropped
    ("play jingle bells please", "jingle bells"),
    ("play jingle bells for us thank you", "jingle bells"),
    ("play jingle bells from spotify", "jingle bells"),
    # titles keep their plurals (plural colours only fold for light commands)
    ("play the blues brothers", "the blues brothers"),
    ("put on greens and blues", "greens and blues"),
])
def test_play_request(raw, title):
    assert heard(raw) == (SPOTIFY, title)


@pytest.mark.parametrize("raw", ["I would like you to play.", "Hi tree, can you play", "play"])
def test_dangling_play_waits_for_the_title(raw):
    # Spotify with no title; wants_more() makes the tree wait for the next line.
    assert heard(raw) == (SPOTIFY, "")
    assert intents.wants_more(intents.normalise(raw))


@pytest.mark.parametrize("text, ok", [
    ("the kids want to play outside", False),
    ("can we play with the dog", False),
    ("lets play a game", False),
    ("they are playing football", False),
    ("i want to play cards", False),
    ("put some mariah carey on", True),
    ("i would like you to play", True),
    ("hightree please play fairy tale of new york", True),
])
def test_llm_play_answer_only_for_music(text, ok):
    # The LLM's "play" answer is ignored when "play" means a game.
    assert intents.llm_play_ok(text) is ok


@pytest.mark.parametrize("raw, ask", [
    ("the kids want to play outside", False),     # "play" means a game: never the LLM
    ("can you make it look like a fire engine", True),
    ("I'm going to put the kettle on", False),    # no request cue
])
def test_which_lines_go_to_the_llm(raw, ask):
    text = intents.normalise(raw)
    explicit, rest = intents.wake_split(text)
    assert heard(raw) is None
    assert intents.worth_asking_llm(rest, explicit) is ask


def test_play_with_a_title_doesnt_wait():
    assert not intents.wants_more(intents.normalise("play jingle bells"))


@pytest.mark.parametrize("raw, expected", [
    ("the kids want to play outside", None),
    ("what games can you play", (ASK, "what games can you play")),
    ("I like the blues", None),
    ("three little birds", None),
    ("I want to hear the news", None),                 # local answer, not Spotify
])
def test_not_a_play_request(raw, expected):
    assert heard(raw) == expected


def test_want_to_hear_a_joke_is_a_joke():
    assert heard("I want to hear a joke") == ("joke", "")


@pytest.mark.parametrize("text, expected", [
    ("please jingle bells", "jingle bells"),
    ("it's ommadawn by mike oldfield please", "ommadawn by mike oldfield"),
    ("um last christmas on spotify thanks", "last christmas"),
])
def test_play_target(text, expected):
    assert intents.play_target(text) == expected


@pytest.mark.parametrize("text, expected", [
    # When the LLM says "play", the title is whatever follows play/put on/hear/listen to.
    ("hey there please play driving home for christmas", "driving home for christmas"),
    ("i fancy hearing some abba", "some abba"),
    ("could the tree maybe play abba for us", "abba"),
    ("i'd love to listen to jingle bell rock", "jingle bell rock"),
    ("put some music on", ""),                          # nothing to search: Christmas music
])
def test_play_after_for_the_llm_fallback(text, expected):
    assert intents.play_after(text) == expected


# --------------------------------------------------------------------------- #
# Lights, misheard "tree", stop
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("raw, expected", [
    ("change colour to red", "red"),
    ("Change colour to red, please.", "red"),
    ("make it blue", "blue"),
    ("red please", "red"),
    ("lights off", "black"),
    ("christmas tree red", "red"),
    ("make it go disco", "disco"),
    ("show me the Union Jack", "gb"),
    # misheard "tree" in front, from the log
    ("Tree blue.", "blue"),
    ("Tree green.", "green"),
    ("Tree red.", "red"),
    ("Hi tree, disco", "disco"),
    ("Disco.", "disco"),
    # plurals
    ("Tree yellows.", "yellow"),
    ("make it reds", "red"),
])
def test_lights(raw, expected):
    assert command(raw) == expected


@pytest.mark.parametrize("raw", [
    "I like your red jumper", "I'm going to put the kettle on", "the tree is pretty", "Tree.",
])
def test_chat_is_not_a_command(raw):
    assert heard(raw) is None


@pytest.mark.parametrize("raw", [
    "can you make it look like a fire engine",
    "could you make it the colour of the sea",
    "would you turn it the colour of a tomato",
])
def test_can_you_make_it_goes_to_the_llm(raw):
    # A request the rules can't place, not a question to answer: None, so the LLM classifies it.
    assert heard(raw) is None


def test_can_you_make_it_red_is_still_red():
    assert command("can you make it red?") == "red"
    assert command("would you turn it into a rainbow") == "phase"


def test_colour_question_is_a_question():
    assert command("what colour is a robin?") == ASK


@pytest.mark.parametrize("raw", ["Stop.", "Please stop.", "Three stop.", "be quiet", "stop the music",
                                 # from the log, while Spotify played
                                 "Please pause.", "Pause.", "Ors.",
                                 "can you pause the music please", "Could you stop playing?",
                                 "I want you to pause the song", "pause it for a minute",
                                 "turn the music off", "christmas tree please pause"])
def test_stop(raw):
    assert heard(raw) == ("stop", "")


@pytest.mark.parametrize("raw, change", [
    # from the log, while Spotify played
    ("Lower the volume.", "down"),
    ("I want you to lower the volume.", "down"),
    ("turn it down", "down"), ("Turn the music down a bit, please.", "down"),
    ("can you turn down the music", "down"), ("volume down", "down"), ("quieter please", "down"),
    ("make it a bit quieter", "down"), ("That's too loud!", "down"), ("the music is too loud", "down"),
    ("christmas tree lower the volume", "down"), ("Hi tree, turn it down.", "down"),
    ("turn it up", "up"), ("louder", "up"), ("Could you make the music louder?", "up"),
    ("increase the volume", "up"), ("play it louder", "up"),
    ("set the volume to 40%", "40"), ("volume fifty", "50"), ("turn it down to twenty percent", "20"),
    ("volume to 300", "100"),
])
def test_volume(raw, change):
    assert heard(raw) == (intents.VOLUME, change)


@pytest.mark.parametrize("raw, expected", [
    ("play Pump Up the Volume by MARRS", SPOTIFY),
    ("can you play Turn It Up", SPOTIFY),
    ("how do I turn the volume up", ASK),
    ("the neighbours were louder last night", None),
    ("I had to turn down the job", None),
    ("he read the second volume", None),
    ("turn the lights off", "black"),
    ("can you stop the rain from falling", ASK),
])
def test_not_volume_or_stop(raw, expected):
    assert command(raw) == expected


# --------------------------------------------------------------------------- #
# Other commands, questions, wake word
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("raw, expected", [
    ("tell me a joke", "joke"),
    ("can you tell me a joke", "joke"),
    ("tree tell me a joke", "joke"),
    ("say something nice about me", "flatter"),
    ("sing me a song", "sing"),
    ("christmas tree sing", "sing"),
    ("forget me", "forget"),
])
def test_activities(raw, expected):
    assert command(raw) == expected


@pytest.mark.parametrize("raw, name", [("my name is Mal", "mal"), ("call me Sarah", "sarah")])
def test_name_command(raw, name):
    assert heard(raw) == ("name", name)


@pytest.mark.parametrize("raw", ["why is the sky blue?", "what time is it", "Can you give me the news?"])
def test_questions(raw):
    assert command(raw) == ASK


@pytest.mark.parametrize("text, expected", [
    ("christmas tree red", (True, "red")),
    ("christmas three disco", (True, "disco")),
    ("christmas trees stop", (True, "stop")),
    ("christmastree blue", (True, "blue")),
    ("make it red", (False, "make it red")),
])
def test_wake_split(text, expected):
    assert intents.wake_split(text) == expected


# --------------------------------------------------------------------------- #
# Names, echo, local answers
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("text, expected", [
    ("sarah", "Sarah"),
    ("i'm sarah", "Sarah"),
    ("my name is mary jane and i like trees", "Mary Jane"),
    ("it's mal", "Mal"),
    ("what", None),
    ("yes", None),
    ("red", None),
])
def test_extract_name(text, expected):
    assert intents.extract_name(text) == expected


def test_echo_of_the_tree_itself():
    said = "Playing Fairytale of New York by The Pogues."
    assert intents.is_echo(intents.normalise("playing fairytale of new york"), said)


def test_quick_reply_is_not_an_echo():
    assert not intents.is_echo("mal", "Hello! May I ask what your name is?")


NOW = datetime(2026, 12, 5, 14, 30)


@pytest.mark.parametrize("q", ["what's the latest news", "what's the weather like"])
def test_no_internet_questions(q):
    assert "internet" in intents.local_answer(q, NOW).lower()


def test_sleeps_until_christmas():
    assert "20" in intents.local_answer("how many sleeps until christmas", NOW)


def test_ordinary_questions_go_to_the_llm():
    assert intents.local_answer("why is the sky blue", NOW) is None


# --------------------------------------------------------------------------- #
# spotify_player.py: matching and choosing, against a fake Spotify
# --------------------------------------------------------------------------- #

sp = pytest.importorskip("spotify_player")
T = "track,album,artist"


def _track(name, *artists):
    return {"name": name, "artists": [{"name": a} for a in artists], "uri": f"spotify:track:{name}"}


def _album(name, artist):
    return {"name": name, "artists": [{"name": artist}], "uri": f"spotify:album:{name}"}


def _artist(name):
    return {"name": name, "uri": f"spotify:artist:{name}"}


class FakeSpotify:
    """Answers search() from a canned table keyed by (query, type)."""

    def __init__(self, results):
        self.results = results

    def search(self, q, type, limit):
        return {k: {"items": v} for k, v in self.results.get((q, type), {}).items()}


def player(results):
    p = sp.SpotifyPlayer.__new__(sp.SpotifyPlayer)          # no login, no network
    p._sp = FakeSpotify(results)
    return p


def test_clean_and_similar():
    assert sp._clean("Ommadawn (Deluxe Edition)") == "Ommadawn"
    assert sp._clean("Tubular Bells - Pt. I") == "Tubular Bells"
    assert sp._clean("Fairytale of New York (feat. Kirsty MacColl)") == "Fairytale of New York"
    assert sp._similar("fairytale of new york", "Fairytale of New York (Live)") > 0.95
    assert sp._similar("omadon", "Ray of Light") < 0.5


def test_top_track_wins_over_an_exact_title_cover():
    p = player({("jingle bell rock", T): {
        "tracks": [_track("Jingle Bell Rock", "Bobby Helms"), _track("Jingle Bell Rock", "Nursery Rhymes ABC")],
        "albums": [_album("Jingle Bell Rock", "Nursery Rhymes ABC")],
    }})
    kwargs, said = p._search("jingle bell rock")
    assert said == "Jingle Bell Rock by Bobby Helms"
    assert kwargs == {"uris": ["spotify:track:Jingle Bell Rock"]}


def test_album_rescues_a_misheard_title():
    p = player({("omadon michael field", T): {
        "tracks": [_track("Michael Talbot Affair", "Keith Hudson")],
        "albums": [_album("Ommadawn (Deluxe Edition)", "Mike Oldfield")],
    }})
    kwargs, said = p._search("omadon by michael field")
    assert said == "Ommadawn by Mike Oldfield"
    assert kwargs == {"context_uri": "spotify:album:Ommadawn (Deluxe Edition)"}


def test_artist_name_plays_the_artist():
    p = player({("mariah carey", T): {
        "tracks": [_track("All I Want for Christmas Is You", "Mariah Carey")],
        "albums": [_album("Mariah Carey", "Mariah Carey")],
        "artists": [_artist("Mariah Carey")],
    }})
    assert p._search("mariah carey") == ({"context_uri": "spotify:artist:Mariah Carey"}, "Mariah Carey")


def test_announcement_is_short():
    p = player({("fairy tale of new york the pugs", T): {
        "tracks": [_track("Fairytale of New York (feat. Kirsty MacColl)", "The Pogues", "Kirsty MacColl")],
    }})
    assert p._search("fairy tale of new york by the pugs")[1] == "Fairytale of New York by The Pogues"


@pytest.mark.parametrize("request_text", ["", "some christmas music", "music"])
def test_generic_request_plays_christmas_playlist(request_text):
    p = player({("christmas hits", "playlist"): {
        "playlists": [None, {"name": "Christmas Hits", "uri": "spotify:playlist:x"}],  # Spotify sends nulls
    }})
    assert p._search(request_text) == ({"context_uri": "spotify:playlist:x"}, "the playlist Christmas Hits")


def test_nothing_found():
    with pytest.raises(sp.SpotifyError):
        player({})._search("zzzqqq")
