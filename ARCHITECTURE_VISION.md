# Architecture Documentation: vision_voice_tree.py

This document describes the architecture of `vision_voice_tree.py`, the Raspberry Pi 5 version of the voice-controlled Christmas tree. It adds Moonshine speech, an LLM on the AI HAT+ 2 (Hailo-10H) and CPU camera vision to the LED animations of the offline Vosk tree. The Vosk tree, `offline_voice_tree.py`, is documented in [ARCHITECTURE_OFFLINE.md](ARCHITECTURE_OFFLINE.md). Installation and hardware setup are in [RaspberryPi_AI.md](RaspberryPi_AI.md), Part 5.

---

## Table of Contents

1. [Overview](#overview)
2. [System Architecture Diagram](#system-architecture-diagram)
3. [Threads](#threads)
4. [State and Mode Arbitration](#state-and-mode-arbitration)
5. [Audio Requests and Interruption](#audio-requests-and-interruption)
6. [Vision Pipeline](#vision-pipeline)
7. [LLM on the Hailo-10H](#llm-on-the-hailo-10h)
8. [Key Design Decisions](#key-design-decisions)
9. [Configuration (Command Line)](#configuration-command-line)
10. [Shutdown](#shutdown)
11. [References](#references)

---

## Overview

`vision_voice_tree.py` is the Raspberry Pi 5 version of the tree. It keeps the LED animations and command vocabulary of `offline_voice_tree.py` (it imports `XmasTreeController`, `SUPPORTED_COLOURS` and the MP3 paths from it) but replaces the rest of the stack:

| Concern | offline_voice_tree.py ([ARCHITECTURE_OFFLINE.md](ARCHITECTURE_OFFLINE.md)) | vision_voice_tree.py |
|---------|-----------------------|----------------------|
| Speech-to-text | Vosk, constrained grammar | Moonshine `small-streaming` (CPU), free speech plus a regex wake word |
| Text-to-speech | pyttsx3 / Piper | Moonshine TTS, voice `piper_en_US-lessac-medium` (CPU) |
| LLM (joke, flatter) | GreenPT (cloud) or Ollama | `qwen2:1.5b` on the AI HAT+ 2 (Hailo-10H) via `hailo-ollama` |
| Camera | none | NanoDet-Plus person detection and YuNet + SFace face recognition, both on the CPU with OpenCV |
| LED output | `RGBXmasTree` directly | `BufferedTree`, which sends frames at most 20 times a second |
| Audio output | VLC to ALSA `plughw:X,0` | PipeWire when its default sink is the ReSpeaker, otherwise ALSA `plughw:X,0` |
| Interrupting audio | not supported | "christmas tree stop" (and aliases) |

New behaviour:

- **Person trigger:** when someone comes into view, the tree switches to disco.
- **Face greetings:** recognised faces get a greeting by name. New faces are remembered in `faces.json` (128-number SFace embeddings, no photos). "christmas tree my name is &lt;name&gt;" names the face seen most recently, and "christmas tree forget me" deletes it.
- **Free-text generate:** "christmas tree generate &lt;any words&gt;" speaks those words, since Moonshine is not limited to a grammar.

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
        main["main()<br/>argument parsing, startup,<br/>shutdown"]
        state[("State<br/>mode, last_mode,<br/>audio_active, stop_event<br/>(lock-protected)")]

        subgraph voiceT["voice thread"]
            listener["MoonshineListener<br/>STT small-streaming (CPU)"]
            vr["VoiceRecognizer<br/>wake word regex, aliases,<br/>parse_command()"]
        end

        subgraph camT["camera thread"]
            pd["PersonDetector<br/>hysteresis: 2 frames in,<br/>5 s absent out"]
            nano["NanoDetPersons<br/>NanoDet-Plus 416x416<br/>OpenCV DNN, 1 thread"]
            fg["FaceGreeter<br/>YuNet detect + SFace embed"]
            fm["FaceMemory<br/>cosine match, enrol,<br/>name, forget"]
        end

        subgraph audioT["audio thread"]
            ac["AudioController<br/>request queue, one at a time,<br/>interrupt event"]
            brain["TreeBrain<br/>joke bank + few-shot LLM,<br/>flattery"]
            tts["MoonshineSpeaker<br/>TTS (CPU)"]
            vlc["play_file()<br/>VLC: speech.mp3, song"]
        end

        subgraph ledT["led threads"]
            xtc["XmasTreeController<br/>(from offline_voice_tree.py)<br/>polls mode every 50 ms"]
            bt["BufferedTree<br/>frame buffer, sends only<br/>changed frames, max 20 fps"]
        end
    end

    subgraph ext["Other local processes and files"]
        ollama["hailo-ollama server<br/>localhost:8000<br/>qwen2:1.5b, keep_alive -1"]
        pw["PipeWire / pulse<br/>(desktop volume)"]
        facesjson[("faces.json")]
        models[("vision_models/<br/>NanoDet, YuNet, SFace ONNX")]
        mp3s[("speech.mp3<br/>song MP3")]
    end

    user -- "christmas tree ..." --> mic
    user -- "walks into view" --> cam
    leds -- "lights" --> user
    spk -- "speech, music" --> user

    mic --> listener --> vr
    vr -- "set_mode(colour, disco, phase, geebee)" --> state
    vr -- "request(speak, sing, generate, joke, flatter)" --> ac
    vr -- "stop_current()" --> ac
    vr -- "my name is / forget me" --> fm

    cam --> pd
    pd --> nano
    pd -- "person appeared: set_mode(disco)" --> state
    pd -- "frames, 0.5 s with a person, 2 s without" --> fg
    fg <--> fm
    fg -- "request(greet, text)" --> ac
    fm <--> facesjson
    models -. "loaded at start<br/>(downloaded on first run)" .-> nano
    models -.-> fg

    ac -- "begin_audio / end_audio" --> state
    ac --> brain
    brain -- "HTTP /api/chat (streamed)" --> ollama
    ollama --> hailo
    ac --> tts
    ac --> vlc
    mp3s --> vlc
    tts --> pw
    vlc --> pw
    pw --> spk
    tts -. "straight to the ReSpeaker when no PipeWire" .-> spk
    vlc -. "plughw:X,0 when no PipeWire" .-> spk

    state -- "mode" --> xtc
    xtc -- "pixel colours" --> bt
    bt -- "SPI bit-bang" --> leds

    main -. "starts / stops" .-> voiceT
    main -. "starts / stops" .-> camT
    main -. "starts / stops" .-> audioT
    main -. "starts / stops" .-> ledT
    main -. "starts if not running" .-> ollama
```

Solid arrows are runtime data and control flow; dotted arrows are startup, model loading and fallback paths.

## Threads

| Thread | Class (vision_voice_tree.py) | Job | Waits on |
|--------|------------------------------|-----|----------|
| main | `main()` (1232-1377) | Parses arguments, chooses the audio output, builds every component, starts the threads, shuts down on CTRL-C | `time.sleep(1)` loop |
| voice | `VoiceRecognizer` (1123-1225) | Reads finished lines from Moonshine, finds "christmas tree", maps aliases to commands, acts on them | `listener.listen(timeout=0.2)` |
| camera | `PersonDetector` (597-733), with `FaceGreeter` (424-531) | Captures frames, runs person detection 2 times a second and face recognition on its own schedule, sets disco on arrival, asks for greetings | Picamera2 frames and its own timers |
| audio | `AudioController` (999-1077) | Runs speak, sing, generate, greet, joke and flatter requests one at a time, setting the playback lighting mode | `requests.get(timeout=0.5)` |
| led | `XmasTreeController` (offline_voice_tree.py) | Draws the current mode into the pixel buffer every 50 ms | `state.mode` |
| leds | `BufferedTree` (213-286) | Sends the buffered frame to the LEDs at most 20 times a second, only when it changed | `_closed.wait(period)` |
| llm-warm-up | `TreeBrain.warm_up` (834-843) | Loads the model onto the Hailo at startup (about 10 s) so the first joke is quick | one-off |

Moonshine also runs its own capture and decode threads inside `MoonshineListener` (moonshine_chat.py).

## State and Mode Arbitration

`State` (159-206) is shared by every thread. Unlike the Vosk version, every change goes through a lock and is logged with its reason:

- `set_mode(mode, reason)`: called by voice commands and the camera. During audio playback the request is saved in `last_mode` and applied when playback ends.
- `begin_audio(display_mode, reason)`: saves the current mode and switches to a playback mode. `sparkle` for sing, joke and flatter; `idle` (LEDs off) for speak and generate; `None` (no change) for greetings.
- `end_audio()`: restores `last_mode`.

The camera only changes the mode when a person *arrives*, so a voice command given while someone is in view stays in effect.

## Audio Requests and Interruption

`AudioController` takes `(kind, text)` requests from the voice and camera threads:

| Kind | Source | Action | Lights during playback |
|------|--------|--------|------------------------|
| `speak` | voice | VLC plays `speech.mp3` for `DEFAULT_SPEECH_DURATION` | idle |
| `sing` | voice | VLC plays the song | sparkle |
| `generate` | voice | Moonshine TTS says the words after "generate", or the default message | idle |
| `joke` | voice | `TreeBrain.joke()`, then TTS | sparkle |
| `flatter` | voice | `TreeBrain.flattery()`, then TTS | sparkle |
| `greet` | camera, face commands | TTS of the greeting | unchanged |

The microphone stays open during playback, and the ReSpeaker's echo cancellation keeps most of the tree's own audio out:

- "christmas tree stop" (or "be quiet", "shush", "enough"...) calls `stop_current()`, which sets the `interrupt` event (checked by `play_file`) and calls `speaker.stop_talking()`.
- During `speak` or `sing`, any other command also stops the music and then runs.
- While the tree is talking (generate, joke, flatter, greet), only "stop" works, because the tree's own words may contain "Christmas tree".
- Lines heard within 1.5 s after the tree stops talking are ignored as probable echo (`ECHO_GUARD_S`).
- "Christmas tree." followed within 4 s by "Red." counts as one command (`WAKE_MEMORY_S`).

## Vision Pipeline

```
Picamera2 frame (1280x720, BGRA)
 ├─ every 0.5 s (--fps 2) ─▶ NanoDetPersons.people()  ─▶ PersonDetector._update()
 │                            416x416 letterbox, COCO        2 frames in a row → "appeared" → disco
 │                            class 0, NMS                   5 s with none → "left"
 └─ every 0.5 s with a person, 2 s without ─▶ FaceGreeter.process()
                              resize 640x360 → YuNet → faces ≥ 70 px wide
                              → SFace alignCrop + feature → FaceMemory.match()
```

Face decisions use SFace cosine similarity, with stricter thresholds than OpenCV's 0.363 default:

| Constant | Value | Meaning |
|----------|-------|---------|
| `FACE_MATCH` | 0.45 | At or above: recognised as that face |
| `FACE_LEARN` | 0.50 | At or above (and below 0.8): store this view as an extra embedding, up to 10 per face |
| `FACE_STRANGER` | 0.30 | Below: a stranger; enrolled after two matching sightings within 3 s |
| `FACE_MARGIN` | 0.08 | The best match must beat the next best by this much, or the tree says a nameless "Hello there!" |

Between `FACE_STRANGER` and `FACE_MATCH` the face is probably someone known at a bad angle, so nothing is saved. A known face is greeted again after `--greet-after` seconds (default 60) out of view. Greetings are skipped while `speak` or `sing` is playing.

`faces.json` is written atomically (temporary file, then `replace`).

## LLM on the Hailo-10H

`TreeBrain` (779-923) talks to `hailo-ollama` over HTTP through `HailoClient` (hailo_chat.py):

- `ensure_server()` checks `/api/version` and starts `hailo-ollama` itself unless `--no-llm-autostart` is given. If it isn't reachable, joke and flatter fall back to built-in lines.
- `keep_alive = -1` keeps the model loaded, so after warm-up replies take about a second instead of an 11-15 s reload.
- A model as small as qwen2:1.5b copies examples better than it follows instructions, so requests are **few-shot**: several bank jokes or example compliments go in as earlier conversation turns.
- `--jokes bank` (default) always tells a joke from the 38-joke `JOKE_BANK`, without repeats until all have been told. `mix` uses the LLM a quarter of the time, and `llm` always tries the LLM first. An LLM joke must be a question plus a punchline of at most 30 words and must not repeat a recent joke, or the bank is used.
- `_clean_reply()` strips `<think>` blocks, markdown and quotes, and limits the reply to 70 words before it is spoken.

## Key Design Decisions

1. **Only hailo-ollama opens the Hailo.** The Hailo-10H serves one process at a time. Sharing it between person detection and the LLM meant reloading the LLM for every joke (11-15 s), and closing HailoRT during shutdown sometimes wedged the chip until a reboot. Vision moved to the CPU.
2. **NanoDet-Plus for people, faces as a second stage.** NanoDet-Plus takes about 150 ms of CPU per frame (YOLOX-s took several times longer) and finds people from any side, including from behind, which face detection cannot. Face recognition runs more often while a person is present.
3. **`cv2.setNumThreads(1)`.** OpenCV's thread pool cost about 40% more CPU time per check, and Moonshine needs the cores while someone is talking.
4. **BufferedTree.** `tree.py` sends the whole frame on every pixel change, and GPIO12/25 are bit-banged from Python. Per-pixel updates from `XmasTreeController` came to about 520 transfers a second and most of a CPU core. Buffering and sending only changed frames removes almost all of that.
5. **PipeWire output when available.** Playing through PipeWire lets the desktop volume control apply. Under `rc.local` (root, no PipeWire), or when the default sink isn't the ReSpeaker, output goes straight to ALSA `plughw:X,0`. `--audio-out` forces either choice.
6. **Embeddings, not photos.** `faces.json` holds only SFace feature vectors, names and visit counts.

## Configuration (Command Line)

| Option | Default | Purpose |
|--------|---------|---------|
| `-m`, `--stt-model` | `small-streaming` | Moonshine STT model |
| `--voice`, `--speed` | `piper_en_US-lessac-medium` | Moonshine TTS voice and speed |
| `--volume` | `$VLC_VOLUME` or 75 | Music volume for sing/speak |
| `--voice-volume` | 100 | Speaking voice volume |
| `--audio-out` | `auto` | `auto`, `pipewire` or `direct` (ALSA) |
| `--llm-model`, `--llm-host` | `qwen2:1.5b`, `http://localhost:8000` | hailo-ollama model and URL |
| `--no-llm-autostart` | off | Don't start hailo-ollama |
| `--jokes` | `bank` | `bank`, `mix` or `llm` |
| `--no-camera`, `--no-faces` | off | Disable all vision, or just faces |
| `--confidence` | 0.5 | Minimum person confidence |
| `--absent-seconds` | 5 | Seconds with nobody in view before a person counts as gone |
| `--fps` | 2 | Person checks per second |
| `--face-memory` | `faces.json` | Face memory file |
| `--greet-after` | 60 | Seconds out of view before a face is greeted again |
| `--brightness` | 0.1 | LED brightness |
| `-v`, `--verbose` | off | Log every detection and face match |

`JOKE_TEXT` in the environment overrides every joke, as in `offline_voice_tree.py`.

## Shutdown

On CTRL-C, `main()` sets `stop_event`, calls `audio.stop_current()` to cut off speech or music, joins the voice, audio, camera and LED threads (5 s each), then stops the Moonshine listener and speaker, terminates `hailo-ollama` if the tree started it, and closes the LEDs. The camera thread stops and closes Picamera2 in its own `finally` block.

---

## References

- **Moonshine Voice**: https://github.com/moonshine-ai/moonshine
- **OpenCV Zoo (NanoDet-Plus, YuNet, SFace)**: https://github.com/opencv/opencv_zoo
- **Picamera2**: https://github.com/raspberrypi/picamera2

### Source Files

- `vision_voice_tree.py` (lines 1-1381): Main application
- `offline_voice_tree.py`: `XmasTreeController`, colours and MP3 paths reused from the Vosk tree
- `moonshine_chat.py`: Moonshine STT (`MoonshineListener`) and TTS (`MoonshineSpeaker`) wrappers
- `hailo_chat.py`: `HailoClient` for the hailo-ollama HTTP API
- `tree.py`: Hardware driver (`RGBXmasTree`)
- `RaspberryPi_AI.md`: Pi 5 AI setup; Part 5 covers this tree
