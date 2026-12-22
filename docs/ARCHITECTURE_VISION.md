# Architecture Documentation: vision_voice_tree.py

This document describes the architecture of `vision_voice_tree.py`, the Raspberry Pi 5 version of the voice-controlled Christmas tree. It adds Moonshine speech, an LLM on the AI HAT+ 2 (Hailo-10H) and CPU camera vision to the LED animations of the offline Vosk tree. The tree only takes requests from people it recognises, who can talk to it in plain English. The Vosk tree, `offline_voice_tree.py`, is documented in [ARCHITECTURE_OFFLINE.md](ARCHITECTURE_OFFLINE.md). Installation, testing and troubleshooting are in [README.md](../README.md#vision_voice_treepy---ai-hat-2-moonshine-and-camera) and [RaspberryPi_AI.md](RaspberryPi_AI.md), Part 5.

---

## Table of Contents

1. [Overview](#overview)
2. [System Architecture Diagram](#system-architecture-diagram)
3. [Processes and Threads](#processes-and-threads)
4. [Who the Tree Listens To](#who-the-tree-listens-to)
5. [Understanding Speech](#understanding-speech)
6. [The Name Exchange](#the-name-exchange)
7. [Questions and Answers](#questions-and-answers)
8. [State and Mode Arbitration](#state-and-mode-arbitration)
9. [Audio Requests and Interruption](#audio-requests-and-interruption)
10. [Vision Pipeline](#vision-pipeline)
11. [LED Output Process](#led-output-process)
12. [Hot Update](#hot-update)
13. [Key Design Decisions](#key-design-decisions)
14. [Configuration (Command Line)](#configuration-command-line)
15. [Shutdown](#shutdown)
16. [References](#references)

---

## Overview

`vision_voice_tree.py` keeps the LED animations of `offline_voice_tree.py` (it imports `XmasTreeController`, `SUPPORTED_COLOURS` and the MP3 paths from it) and replaces the rest:

| Concern | offline_voice_tree.py ([ARCHITECTURE_OFFLINE.md](ARCHITECTURE_OFFLINE.md)) | vision_voice_tree.py |
|---------|-----------------------|----------------------|
| Speech-to-text | Vosk, constrained grammar | Moonshine `small-streaming` (CPU), free speech |
| Text-to-speech | pyttsx3 / Piper | Moonshine TTS, voice `piper_en_US-lessac-medium` (CPU) |
| Who can give commands | Anyone, after "christmas tree" | People the camera recognises, in plain speech (`--no-gate`: anyone, after "christmas tree") |
| Understanding commands | Exact phrase "christmas tree &lt;command&gt;" | `tree_intents.py` rules, then the LLM for vague requests |
| LLM | GreenPT (cloud) or Ollama, for joke and flatter | `qwen2.5-instruct:1.5b` on the Hailo-10H via `hailo-ollama`: questions, flattery, request classification |
| Camera | none | NanoDet-Plus person detection and YuNet + SFace face recognition, both on the CPU with OpenCV |
| LED output | `RGBXmasTree` in the main process | `BufferedTree` in the main process, frames sent to `led_server.py`, a separate process |
| Audio output | VLC to ALSA `plughw:X,0` | PipeWire when its default sink is the ReSpeaker, otherwise ALSA `plughw:X,0` |
| Interrupting audio | not supported | "stop" (and aliases); colours change during music without stopping it |
| Music | MP3 files | MP3 files, and optionally Spotify on the Pi's Spotify Connect speaker (Spotify Soloist) |
| Code changes | restart by hand | hot update: reload or automatic restart |

Source files:

| File | Role |
|------|------|
| `vision_voice_tree.py` | The application: threads, sessions, faces, audio, LLM, hot update |
| `tree_intents.py` | Pure text processing: wake word, commands, names, questions, local answers, echo check. Reloaded in place by hot update |
| `led_server.py` | LED output process: owns the GPIO pins and bit-bangs frames to the tree |
| `offline_voice_tree.py` | `XmasTreeController` (the LED animations) and shared constants |
| `moonshine_chat.py` | `MoonshineListener` (STT) and `MoonshineSpeaker` (TTS) |
| `hailo_chat.py` | `HailoClient` for the `hailo-ollama` HTTP API |
| `spotify_player.py` | `SpotifyPlayer`: Spotify Web API (spotipy) search and playback control of the "Christmas Tree" speaker. Optional; setup in [INSTALL_SPOTIFY.md](INSTALL_SPOTIFY.md) |
| `tree.py` | `RGBXmasTree` driver, used only inside `led_server.py` |
| `faces.json` | Remembered faces: SFace embeddings, names, visit counts (not in git) |

---

## System Architecture Diagram

```mermaid
flowchart LR
    user(["People near the tree"])

    subgraph hw["Raspberry Pi 5 hardware"]
        mic["ReSpeaker mic array<br/>(input + echo cancellation)"]
        spk["ReSpeaker speaker output"]
        cam["Pi Camera<br/>1280x720 XRGB8888"]
        leds["RGB Xmas Tree<br/>25 APA102 LEDs + star<br/>GPIO12 / GPIO25"]
        hailo["AI HAT+ 2<br/>Hailo-10H NPU"]
    end

    subgraph proc["vision_voice_tree.py process"]
        main["main()<br/>startup, shutdown,<br/>restart (os.execv)"]
        state[("State<br/>LED mode, last_mode,<br/>audio_active (locked),<br/>flash()")]
        session[("Session<br/>named face being<br/>listened to")]
        nameq[("NameQuestion<br/>face asked for its name,<br/>8 s answer window")]

        subgraph voiceT["voice thread"]
            listener["MoonshineListener<br/>STT small-streaming (CPU)"]
            vr["VoiceRecognizer<br/>gate, follow-ups,<br/>dispatch"]
            ti["tree_intents<br/>wake word, interpret(),<br/>extract_name(), is_echo()"]
        end

        subgraph camT["camera thread"]
            pd["PersonDetector<br/>2 frames in, 5 s absent out"]
            nano["NanoDetPersons<br/>NanoDet-Plus 416x416"]
            fg["FaceGreeter<br/>YuNet + SFace"]
            fm["FaceMemory<br/>match, enrol, name, forget"]
        end

        subgraph audioT["audio thread"]
            ac["AudioController<br/>one request at a time,<br/>interrupt, filler"]
            brain["TreeBrain<br/>classify, answer + history,<br/>joke bank, flattery"]
            tts["MoonshineSpeaker<br/>TTS (CPU)"]
            vlc["play_file()<br/>VLC: speech.mp3, song"]
            sptf["SpotifyPlayer<br/>(spotify_player.py)<br/>find, start, is_playing, pause"]
        end

        subgraph ledT["LED threads"]
            xtc["XmasTreeController<br/>(offline_voice_tree.py)<br/>draws mode every 50 ms"]
            bt["BufferedTree<br/>sends changed frames,<br/>max 20 fps"]
        end

        hot["HotUpdater thread<br/>watches source files<br/>every 2 s"]
    end

    subgraph ext["Other processes and files"]
        ledsrv["led_server.py process<br/>lgpio pin factory,<br/>own GIL"]
        ollama["hailo-ollama server<br/>localhost:8000<br/>qwen2.5-instruct:1.5b,<br/>keep_alive -1"]
        pw["PipeWire / pulse<br/>(desktop volume)"]
        facesjson[("faces.json")]
        src[("source files<br/>*.py")]
        soloist["Spotify Soloist<br/>user service, speaker<br/>'Christmas Tree'"]
        spapi["Spotify Web API<br/>(internet)"]
    end

    user -- "speech" --> mic
    user -- "walks into view" --> cam
    leds -- "lights" --> user
    spk -- "speech, music" --> user

    mic --> listener --> vr
    vr <--> ti
    vr -- "current()?" --> session
    vr -- "awaiting()? answer" --> nameq
    vr -- "set_mode(colour, disco, phase, geebee)" --> state
    vr -- "request(answer, joke, sing, spotify...)<br/>stop_current()" --> ac
    vr -- "classify vague request (10 s timeout)" --> brain
    vr -- "set_name / forget" --> fm

    cam --> pd --> nano
    pd -- "person appeared: disco" --> state
    pd -- "everyone left: close()" --> session
    pd -- "frames: every 0.5 s with a person, 2 s without" --> fg
    fg <--> fm
    fg -- "named face: recognised()" --> session
    fg -- "new or unnamed face: asking()" --> nameq
    fg -- "request(greet / ask_name)" --> ac
    fg -- "session opens: flash()" --> state
    fm <--> facesjson

    ac -- "begin_audio / end_audio" --> state
    ac -- "after asking: listen()" --> nameq
    ac --> brain
    brain -- "HTTP /api/chat (streamed)" --> ollama --> hailo
    ac --> tts --> pw
    ac --> vlc --> pw
    ac -- "spotify request" --> sptf
    sptf -- "HTTPS: search, play,<br/>poll, pause" --> spapi
    spapi -- "Spotify Connect" --> soloist
    soloist --> pw
    pw --> spk
    tts -. "straight to the ReSpeaker<br/>when no PipeWire" .-> spk
    vlc -. "plughw:X,0<br/>when no PipeWire" .-> spk

    state -- "mode" --> xtc
    xtc -- "pixel colours" --> bt
    bt -- "75-byte frames over a pipe" --> ledsrv
    ledsrv -- "SPI bit-bang" --> leds

    src -. "mtime changes" .-> hot
    hot -. "tree_intents.py: importlib.reload" .-> ti
    hot -. "other files: restart" .-> main
    main -. "starts / stops" .-> ledsrv
    main -. "starts if not running,<br/>kept across restarts" .-> ollama
```

Solid arrows are runtime data and control flow. Dotted arrows are startup, hot update and fallback paths.

---

## Processes and Threads

**Processes:**

| Process | Started by | Job |
|---------|-----------|-----|
| `vision_voice_tree.py` | You (or `rc.local`) | Everything except LED output and the LLM |
| `led_server.py` | `BufferedTree`, in its own session so CTRL-C doesn't reach it | Owns GPIO12/25 and bit-bangs frames to the LEDs |
| `hailo-ollama` | `TreeBrain.ensure_server()` if it isn't already running | Serves the LLM on the Hailo-10H |

**Threads in the main process** (each has its OS thread name set to its Python name by `name_native_threads()`, so `top -H -p <pid>` shows them):

| Thread | Class | Job | Waits on |
|--------|-------|-----|----------|
| `MainThread` | `main()` | Builds everything, starts the threads, waits for CTRL-C or a restart request | `restart.wait(1)` |
| `voice` | `VoiceRecognizer` | Reads finished lines from Moonshine, decides who is speaking and what they want, dispatches | `listener.listen(timeout=0.2)` |
| `camera` | `PersonDetector` with `FaceGreeter` | Person detection 2 times a second, face recognition on its own schedule, sessions and name questions | Picamera2 frames, its own timers |
| `audio` | `AudioController` | Runs greet, ask_name, answer, joke, flatter, generate, speak, sing and spotify one at a time | `requests.get(timeout=0.5)` |
| `llm-reply` | started by `AudioController._think()` | Runs one LLM reply in the background so the audio thread can say a filler line | one-off per request |
| (unnamed) | `XmasTreeController` | Draws the current mode into the pixel buffer every 50 ms | `state.mode` |
| `leds` | `BufferedTree` | Writes changed frames to `led_server.py`, at most 20 a second | `_closed.wait(period)` |
| `hot-update` | `HotUpdater` | Checks source file modification times every 2 s | `stop_event.wait(2)` |
| `llm-warm-up` | `TreeBrain.warm_up` | Loads the model onto the Hailo at startup (about 10 s) | one-off |

Moonshine runs its own capture callback and `MicTranscriberWorker` thread inside `MoonshineListener`, and Picamera2 runs `CameraManager` threads.

---

## Who the Tree Listens To

A `Session` records the named face the tree is listening to.

- **Opens:** `FaceGreeter` calls `session.recognised(face)` on every sighting of a recognised face that has a name (not on close calls between two faces). It returns `True` when this starts a session. The log shows `[session] listening to Mal`, the tree flashes white for 0.6 s (`State.flash()`), and if the person was away less than `--greet-after` seconds (so there's no full greeting) it says a short "Hi again, Mal." (at most every 15 s, not over music).
- **Stays open:** while the face was seen in the last 15 s, or for up to 120 s since it was last seen while the person detector still sees someone (the person may have turned away).
- **Closes:** when `PersonDetector` decides everyone has left (5 s with no person), when the face is forgotten, or when it hasn't been seen for too long.

`VoiceRecognizer.handle()` applies the gate to every line:

| Situation | Plain speech ("make it red") | After "christmas tree" |
|-----------|------------------------------|------------------------|
| A session is open | Acted on | Acted on |
| No session (gated) | Ignored | Polite refusal ("Sorry, I only take requests from friends I can see..."), at most every 30 s |
| `--no-gate`, or no face recognition | Ignored | Acted on |

Always allowed: "stop"; volume requests while music plays; the answer to "what's your name?"; and "my name is ..." for a face seen in the last 30 s that has no name yet (someone who missed the question). Renaming a named face and "forget me" need a session, so nobody can rename or delete someone else.

---

## Understanding Speech

```
Moonshine line
  → normalise() (lowercase, no punctuation)
  → echo check: within 1.5 s of the tree speaking and ≥60% of its words match what it said → ignore
  → wake_split(): "christmas tree" (or "...trees", "...three") present? explicit : implicit
  → awaiting a name? → _take_name()
  → interpret(rest, explicit)          (tree_intents.py)
  → gate (see above)
  → follow-up window: just answered a question → treat as a question
  → still unknown and (explicit or looks like a request) → TreeBrain.classify() (LLM, 10 s timeout)
  → still unknown and explicit → treat as chat for the LLM
  → dispatch: set_mode / audio.request / face command
```

`interpret()` returns `(command, extra)` or `None`. First it drops greetings and misheard "tree"s from the start ("Three stop.", "Tree red.", "Hi tree, disco"), and reads plural colours as colours ("yellows"). Then, in order:

1. **Stop and face commands anywhere:** "stop", "please pause", "stop the music"... (`STOP_REQUEST` must match the whole line); volume requests ("lower the volume", "a bit louder", "volume 40") return `volume` with `up`, `down` or a percentage, also only when the whole line matches, so "play Pump Up the Volume" is still a song; "forget me"; "my name is / call me ...".
2. **Play requests → `spotify`**, with what to play as `extra` (`play_target()` drops "please", "on Spotify"...):
   - "play X" or "put on X" at the start, after any lead-ins (hi, hey, please, words containing "tree", can you, I'd like to hear...);
   - "can/could/would/will you (please) play X", "I'd like you to / I want you to play X" and "please play X" anywhere;
   - "I'd like to hear X", "let's hear X" (not the news, weather, a joke or a story);
   - "play X on Spotify" anywhere, and "X on Spotify" with the "play" lost;
   - a line that stops at "play" ("I'd like you to play.") returns `spotify` with no `extra`; `VoiceRecognizer` then waits 6 s (`PLAY_MORE_S`) and takes the next line as the title, or plays Christmas music if nothing comes. Questions ("what games can you play") are excluded.
3. **The original form**, when explicit or 3 words or fewer: the first word or alias is a command ("red", "disco please", "sing a song"). "say" and "read" are only aliases after the wake word, because they are common words.
4. **Activities anywhere:** "joke" / "make me laugh", "flatter" / "compliment" / "say something nice", "sing".
5. **Colours and modes**, when explicit, or the sentence has a request cue (make, change, turn, set, can, please, lights...) or is 3 words or fewer, and isn't a plain question ("what colour is a robin?" is a question). Synonyms map to the ten colours (grey → white, gold → yellow, "lights off" → black). Two different colours in one sentence is ambiguous and goes to the LLM.
6. **"can you make it look like a fire engine":** a question form asking for a change the rules can't place returns `None`, so the LLM classifies it rather than answering it.
7. **Questions:** starts with what/why/how/is/can/tell me..., or Moonshine ended it with "?" → `ask`.

Lines go to the LLM only when `worth_asking_llm()` says so: a request cue or the wake word, and not "play" meaning a game. `TreeBrain.classify()` asks the LLM few-shot (15 examples) for one word from the command list, `play`, `question` or `none`, with temperature 0 and at most 4 tokens. `play` becomes `spotify`, with the words after play / put on / hear / listen to as the title (`play_after()`), unless "play" means a game ("play outside", "play with", "play football": `llm_play_ok()`). Anything not in the list is treated as "not a request".

---

## The Name Exchange

```mermaid
sequenceDiagram
    participant C as camera thread (FaceGreeter)
    participant N as NameQuestion
    participant A as audio thread
    participant V as voice thread
    participant M as FaceMemory
    participant S as Session

    C->>M: enrol(feature) after 2 sightings → visitor N
    C->>N: asking(face id) (one face at a time)
    C->>A: request("ask_name", "Hello! ... May I ask what your name is?")
    A->>A: speak the question
    A->>N: listen() → 8 s answer window opens
    V->>N: awaiting() → face id
    V->>V: extract_name("I'm Sarah") → "Sarah"
    V->>M: set_name(face, "Sarah")
    V->>S: recognised(face) → session opens
    V->>A: request("greet", "Lovely to meet you, Sarah! ...")
```

- The name is attached to the face that was asked, not to whoever was seen last, so two people in view can't get mixed up.
- If the line heard isn't a name ("what?"), the tree asks once more, then gives up until the next visit.
- `extract_name()` accepts "Sarah", "I'm Sarah", "it's Sarah", "call me Sarah", "my name is Mary Jane and ...". It keeps at most two words, stops at filler words and rejects non-names (yes, no, hello, colours, commands).
- Recognised faces without a name are asked again on their next visit (more than `--greet-after` seconds away).

---

## Questions and Answers

`AudioController` handles an `answer` request with `self._think(lambda: brain.answer(text, name))`:

1. **Local answers first** (`tree_intents.local_answer`, no LLM): news and weather get an honest "I don't have an internet connection"; time, date and "how many sleeps until Christmas" come from the clock. The small offline model would otherwise make these up.
2. **Otherwise the LLM**, with a system prompt that says it's a cheerful Christmas tree, answers in one to three spoken sentences, and has no internet so mustn't invent recent events. The person's name is added when known.
3. **Conversation memory:** the last 3 question/answer pairs go in as earlier turns. The memory clears when a different person asks or after 5 minutes idle.
4. **Follow-ups:** for 12 s after an answer, `VoiceRecognizer` treats any line from the session person that isn't a command as a follow-up question, so "the headlines" or "tell me more" work.
5. **Filler:** `_think()` runs the reply in an `llm-reply` thread. If it hasn't finished within 1.2 s, the tree says "Hmm, let me think." (or a variant) while waiting. Local answers and bank jokes return at once and get no filler. "stop" drops the reply.
6. `_clean_reply()` strips `<think>` blocks, markdown and quotes, and limits answers to 55 words.

---

## State and Mode Arbitration

`State` is shared by every thread, and every change goes through a lock and is logged with its reason:

- `set_mode(mode, reason, now=False)`: voice commands and the camera. During audio playback the request is saved in `last_mode` and applied when playback ends, except with `now=True` (a colour asked for during music), which shows it at once and keeps it afterwards.
- `begin_audio(display_mode, reason)`: saves the current mode and switches to a playback mode: `sparkle` for sing, spotify, joke, flatter and answer; `idle` (LEDs off) for speak and generate; `None` (no change) for greet and ask_name.
- `end_audio()`: restores `last_mode`.
- `flash(seconds=0.6)`: `mode` reads as `white` until the time is up, then the real mode again. The stored mode is untouched, so it can't upset audio restores.

The camera only changes the mode when a person *arrives*, so a voice command given while someone is in view stays in effect.

---

## Audio Requests and Interruption

`AudioController` takes `(kind, text, name)` requests from the voice and camera threads and runs them one at a time:

| Kind | Source | Action | Lights |
|------|--------|--------|--------|
| `greet` | camera, face commands, refusals | TTS of the text | unchanged |
| `ask_name` | camera, name retry | TTS of the question, then `NameQuestion.listen()` | unchanged |
| `answer` | voice | Local answer or LLM reply (with filler if slow), then TTS | sparkle |
| `joke` | voice | `TreeBrain.joke()` (with filler if slow), then TTS | sparkle |
| `flatter` | voice | `TreeBrain.flattery()` (with filler if slow), then TTS | sparkle |
| `generate` | voice | TTS of the words after "generate", or the default message | idle |
| `speak` | voice | VLC plays `speech.mp3` for `DEFAULT_SPEECH_DURATION` | idle |
| `sing` | voice | VLC plays the song | sparkle |
| `spotify` | voice | `SpotifyPlayer.find()` (with filler if slow), "Playing X by Y.", `start()`, then polls `is_playing()` every 3 s until it's false twice (ended or paused elsewhere). Interrupt or shutdown calls `pause()` | sparkle |

`find()` searches tracks, albums and artists together. It keeps Spotify's top track (it ranks by popularity, so covers don't win) unless an album matches what was heard at least 0.15 better (`difflib` similarity), which rescues misheard titles; a request that is just an artist's name plays the artist. A request containing "playlist" searches playlists, and "some music", "Christmas songs" or nothing plays a Christmas hits playlist. Without Spotify (`--no-spotify`, not logged in, or `spotipy` missing), "play ..." says so and runs `sing`.

It keeps `busy` (the running kind), `last_kind`, `quiet_since` and `last_said` for the voice thread's decisions.

The microphone stays open during playback, and the ReSpeaker's echo cancellation keeps most of the tree's own audio out:

- "stop" (or "be quiet", "shush", "enough"...) calls `stop_current()`, which sets the `interrupt` event (checked by `play_file()` and `_think()`) and calls `speaker.stop_talking()`.
- During music (`MUSIC` = `speak`, `sing`, `spotify`), light commands (colours, disco, phase, gb) need no wake word and don't stop the music: `set_mode(..., now=True)`. Any other command needs "christmas tree" and stops the music before it runs. Other plain speech is ignored before it reaches the LLM, so lyrics can at most change a colour.
- Volume requests call `change_volume()`, which sets the default PipeWire sink with `pactl` (±15 points, 10-100%). They don't interrupt, and during music need neither the wake word nor a session. With nothing playing the tree says the new level. Without PipeWire they can't work, and the log says so.
- While the tree is talking, only "stop" and volume requests work.
- A line finishing within 1.5 s after the tree stops talking is ignored if at least 60% of its words appear in what the tree just said (`is_echo`). Unlike a blanket time guard, a quick reply such as a name still gets through.
- "Christmas tree." followed within 4 s by "Red." counts as one command.

---

## Vision Pipeline

```
Picamera2 frame (1280x720, BGRA)
 ├─ every 0.5 s (--fps 2) ─▶ NanoDetPersons.people()  ─▶ PersonDetector._update()
 │                            416x416 letterbox, COCO        2 frames in a row → "appeared" → disco
 │                            class 0, NMS                   5 s with none → "left" → session closed
 └─ every 0.5 s with a person, 2 s without ─▶ FaceGreeter.process()
                              resize 640x360 → YuNet → faces ≥ 70 px wide
                              → SFace alignCrop + feature → FaceMemory.match()
                              → greet / ask name / session.recognised()
```

Face decisions use SFace cosine similarity, slightly stricter than OpenCV's 0.363 default:

| Constant | Value | Meaning |
|----------|-------|---------|
| `FACE_MATCH` | 0.38 | At or above: recognised as that face |
| `FACE_LEARN` | 0.45 | At or above (and below 0.8): store this view as an extra embedding, up to 10 per face. When full, replace the oldest learned one (never the first, from enrolment), at most every `FACE_REFRESH_S` |
| `FACE_REFRESH_S` | 600 | Seconds between view replacements for a face, so one session can't overwrite all its views |
| `FACE_STRANGER` | 0.30 | Below: a stranger; enrolled after two matching sightings within 3 s |
| `FACE_MARGIN` | 0.08 | The best match must beat the next best by this much, or the tree says a nameless "Hello there!" and doesn't open a session |

Between `FACE_STRANGER` and `FACE_MATCH` the face is probably someone known at a bad angle, so nothing is saved. A known face is greeted again after `--greet-after` seconds (default 60) out of view. Greetings and name questions are skipped while music (`speak`, `sing` or `spotify`) is playing. `faces.json` is written atomically (temporary file, then `replace`).

---

## LED Output Process

`XmasTreeController` sets LEDs one at a time, 20 times a second. `tree.py` sends the whole 25-LED frame for every change, bit by bit from Python, because GPIO12/25 aren't hardware SPI pins.

1. **`BufferedTree`** stands in for `RGBXmasTree` inside the controller. Changes go into a buffer, and the `leds` thread sends the buffer at most 20 times a second, only when the whole frame changed. That cut about 520 transfers a second to at most 20.
2. **`led_server.py`** does the sending. Even 20 frames a second kept the main process's GIL busy: `py-spy --gil` showed the LED thread holding it 93% of the time, so the microphone callback ran late and PortAudio reported "input overflow". Now:
   - `BufferedTree` writes each frame to the server's stdin as 75 bytes (R, G, B per LED, 0–255).
   - The server skips to the newest frame if several are waiting, and sends it with gpiozero's native `lgpio` pin factory (cheaper per write than the RPi.GPIO compatibility layer `tree.py` selects; it falls back to that layer if `lgpio` is unavailable).
   - End of input (the tree closed the pipe or died) turns the LEDs off and exits the server.
   - The server runs in its own session, so CTRL-C in the terminal reaches only the tree, which then shuts the server down in order.

Afterwards the main process held the GIL in 14 samples over 20 s instead of 259, and the overflows stopped. The LED process uses about 20% of one core in disco.

---

## Hot Update

`HotUpdater` watches `vision_voice_tree.py`, `tree_intents.py`, `offline_voice_tree.py`, `moonshine_chat.py`, `hailo_chat.py`, `tree.py`, `led_server.py` and `spotify_player.py`:

1. Every 2 s it compares modification times. On a change it waits 0.5 s for the editor to finish writing.
2. It compiles each changed file with `compile()`. A file that doesn't compile is logged and ignored until it is saved again.
3. **Only `tree_intents.py` changed:** `importlib.reload(tree_intents)`. `vision_voice_tree.py` refers to it only as `intents.<name>`, so the next line heard uses the new rules. Nothing is interrupted.
4. **Anything else changed:** it sets the `restart` event. `main()` leaves its wait loop and runs the normal shutdown, then calls `os.execv()` to re-run the script with the same arguments. The process ID stays the same.
5. **`hailo-ollama` survives restarts.** `TreeBrain.close(keep_server=True)` leaves it running with the model loaded and passes its PID to the new process in `XMASTREE_HAILO_OLLAMA_PID`, so the final exit still stops it.

A restart takes about a minute, mostly reloading Moonshine and the camera, and pauses a Spotify track the tree started. `--no-hot-update` turns the watcher off.

---

## Key Design Decisions

1. **Only hailo-ollama opens the Hailo.** The Hailo-10H serves one process at a time. Sharing it between person detection and the LLM meant reloading the LLM for every request (11–15 s), and closing HailoRT during shutdown sometimes wedged the chip until a reboot. Vision moved to the CPU.
2. **Face recognition gates the voice.** Without a wake word, the tree must decide who it's talking to. Tying commands to a recognised, named face lets regulars talk naturally while strangers and the TV are ignored. It decides who the tree listens to; it isn't security, since a photo or lookalike could pass.
3. **Rules first, LLM second.** Most requests contain a colour or command word, and rules answer them instantly and predictably. The LLM (about 1 s for classification) only sees what the rules can't place, and its answer is checked against the command list.
4. **Text understanding in its own module.** `tree_intents.py` has no hardware dependencies, so it can be tested anywhere (`python tree_intents.py "change colour to red"`, and `pytest test_tree_intents.py`) and reloaded live. `test_llm_intents.py` scores the LLM's part against `hailo-ollama` (see README, Testing, step 0).
5. **Local answers for what the LLM can't know.** An offline 1.5B model confidently invents news and weather. Answering those (and the clock-based questions) locally is honest and instant.
6. **LED bit-banging out of process.** The GIL, not CPU, was the bottleneck: the mic callback needs it briefly and often. A separate process was simpler and more robust than making the bit-banging faster.
7. **NanoDet-Plus for people, faces as a second stage.** NanoDet-Plus takes about 150 ms of CPU per frame and finds people from any side. Face recognition runs more often while a person is present. OpenCV runs single-threaded (`cv2.setNumThreads(1)`): its thread pool cost about 40% more CPU per check, and Moonshine needs the cores while someone is talking.
8. **Restart rather than reload for most code.** Reloading modules that own threads, the camera, the mic and GPIO is fragile. A clean shutdown and `os.execv()` reuses the tested startup path; only the pure `tree_intents.py` is reloaded in place.
9. **PipeWire output when available.** Playing through PipeWire lets the desktop volume control apply. Under `rc.local` (root, no PipeWire), or when the default sink isn't the ReSpeaker, output goes straight to ALSA `plughw:X,0`.
10. **Embeddings, not photos.** `faces.json` holds only SFace feature vectors, names and visit counts.
11. **Spotify through the official client and Web API.** Spotify Soloist is the speaker and plays through PipeWire, so it mixes with the tree's voice; the tree only tells Spotify what to play. The tree only tracks music it started: music started from a phone isn't treated as music, so its lyrics aren't filtered.
12. **Forgiving play rules, short announcements.** Moonshine mangles greetings ("Hightree") and titles ("omadon by michael field"), so the rules accept any lead-in that sounds like a greeting, and the search compares tracks and albums. The tree just says "Playing X by Y."; every request plays something.
13. **qwen2.5-instruct for the LLM.** Same size as `qwen2:1.5b` (2.4 GB against 1.7 GB on the Hailo's 8 GB) and about 0.5 s slower to classify, but it understood 12 of 20 held-out vague requests against 5. Prompt changes didn't close that gap. Replies are cut at any stray chat token (`<|im_start|>`) so it can't be spoken. Lines where "play" means a game never reach the LLM (`worth_asking_llm()`), because a small model guesses something for them.

---

## Configuration (Command Line)

| Option | Default | Purpose |
|--------|---------|---------|
| `-m`, `--stt-model` | `small-streaming` | Moonshine STT model |
| `--voice`, `--speed` | `piper_en_US-lessac-medium` | Moonshine TTS voice and speed |
| `--volume` | `$VLC_VOLUME` or 75 | Music volume for sing/speak (Spotify follows the desktop volume and the Spotify app) |
| `--voice-volume` | 100 | Speaking voice volume |
| `--audio-out` | `auto` | `auto`, `pipewire` or `direct` (ALSA) |
| `--llm-model`, `--llm-host` | `qwen2.5-instruct:1.5b`, `http://localhost:8000` | hailo-ollama model and URL |
| `--no-llm-autostart` | off | Don't start hailo-ollama |
| `--jokes` | `bank` | `bank`, `mix` or `llm` |
| `--no-camera`, `--no-faces` | off | Disable all vision, or just faces (both also turn off the session gate) |
| `--confidence` | 0.5 | Minimum person confidence |
| `--absent-seconds` | 5 | Seconds with nobody in view before a person counts as gone (and the session closes) |
| `--fps` | 2 | Person checks per second |
| `--face-memory` | `faces.json` | Face memory file |
| `--greet-after` | 60 | Seconds out of view before a face is greeted (or asked its name) again |
| `--brightness` | 0.1 | LED brightness, passed to `led_server.py` |
| `--no-spotify` | off | Don't use Spotify: "play ..." sings the built-in song |
| `--spotify-device` | `$SPOTIFY_DEVICE_NAME` or `Christmas Tree` | Spotify Connect speaker to play on |
| `--no-gate` | off | Anyone can give commands, after "christmas tree" |
| `--no-hot-update` | off | Don't watch the source files |
| `-v`, `--verbose` | off | Log every detection and face match |

`JOKE_TEXT` in the environment overrides every joke, as in `offline_voice_tree.py`.

Tuning constants in the code: `Session.linger` (15 s) and `max_age` (120 s); `NameQuestion.WINDOW` (8 s); `VoiceRecognizer.FOLLOW_UP_S` (12 s), `PLAY_MORE_S` (6 s), `ECHO_GUARD_S` (1.5 s), `WAKE_MEMORY_S` (4 s) and `REFUSAL_EVERY_S` (30 s); `AudioController.FILLER_AFTER_S` (1.2 s) and `SPOTIFY_POLL_S` (3 s); `FaceGreeter.RETURN_GREET_GAP_S` (15 s); `TreeBrain.HISTORY_TURNS` (3) and `HISTORY_FORGET_S` (300 s).

---

## Shutdown

On CTRL-C, or a hot-update restart, `main()`:

1. sets `stop_event` and calls `audio.stop_current()` to cut off speech or music;
2. joins the voice, audio, camera, LED and hot-update threads (5 s each). The camera thread stops and closes Picamera2 in its own `finally` block;
3. stops the Moonshine listener and speaker;
4. stops `hailo-ollama` if the tree started it, unless this is a restart;
5. closes `BufferedTree`, which closes the pipe to `led_server.py`, so the LEDs turn off and the server exits;
6. on a restart, calls `os.execv()` to run the script again.

---

## References

- **Moonshine Voice**: https://github.com/moonshine-ai/moonshine
- **OpenCV Zoo (NanoDet-Plus, YuNet, SFace)**: https://github.com/opencv/opencv_zoo
- **Picamera2**: https://github.com/raspberrypi/picamera2
- **Spotify Soloist**: https://developer.spotify.com/documentation/soloist
- **Spotify Web API / spotipy**: https://developer.spotify.com/documentation/web-api, https://spotipy.readthedocs.io
- **gpiozero pin factories**: https://gpiozero.readthedocs.io/en/stable/api_pins.html
- **py-spy** (used to find the GIL contention): https://github.com/benfred/py-spy
