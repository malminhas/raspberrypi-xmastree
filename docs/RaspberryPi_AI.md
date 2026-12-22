# On-Device AI on the Raspberry Pi 5: AI HAT+ 2 and Moonshine

Notes on setting up a Raspberry Pi 5 for fully local AI: a large language model (LLM) on the **Raspberry Pi AI HAT+ 2 (Hailo-10H)**, plus speech-to-text (STT) and text-to-speech (TTS) with **Moonshine**. It covers what was installed, the problems we hit, and the Python code written for the voice-controlled Christmas tree:

- [`hailo_chat.py`](../hailo_chat.py): LLM client for the Hailo-10H
- [`moonshine_chat.py`](../moonshine_chat.py): Moonshine speech-to-text and text-to-speech
- [`vision_voice_tree.py`](../vision_voice_tree.py): the tree that combines both with camera person detection and face recognition on the CPU. People it recognises can talk to it naturally and ask it questions (see [Part 5](#part-5-vision_voice_treepy-voice-llm-and-camera-together))

Everything below was set up and measured on the system in [Reference system](#reference-system).

---

## What runs where

The Pi 5 has two places to run AI models:

- **The Hailo-10H on the AI HAT+ 2.** This is a dedicated AI accelerator (an *NPU*, or neural processing unit), not a graphics card (GPU). It only runs models compiled for it in Hailo's `.hef` format. Here it runs only the LLM. The camera's person detector used to share it, which caused problems (see [Part 5](#sharing-the-hailo-10h-and-why-the-camera-moved-off-it)).
- **The Pi's Arm CPU (4 cores).** Moonshine and the camera's vision models run here.

| Component | Runs on | Software | Evidence |
|---|---|---|---|
| LLM (`qwen2:1.5b`) | **Hailo-10H** | `hailo-ollama` server → [`hailo_chat.py`](../hailo_chat.py) | A 93-chunk, 11.8 s reply used **0.05 s** of server CPU and 0.16 s of client CPU |
| Person detection (NanoDet-Plus) | **CPU** | OpenCV DNN + `vision_models/object_detection_nanodet_2022nov.onnx` | About **150 ms** of CPU per check (single-threaded), twice a second |
| Face recognition (YuNet + SFace) | **CPU** | OpenCV `FaceDetectorYN` + `FaceRecognizerSF` | About **150 ms** of CPU per check, twice a second while someone is in view |
| Speech-to-text | **CPU** | Moonshine (`moonshine-voice`) → [`moonshine_chat.py`](../moonshine_chat.py) | Transcribing 10 s of audio took 3.1 s and kept **about 3 of the 4 cores** busy |
| Text-to-speech | **CPU** | Moonshine (Piper/Kokoro voices) → [`moonshine_chat.py`](../moonshine_chat.py) | Synthesizing about 10 s of speech took 2.75 s and kept **about 2.2 cores** busy |
| Microphone and speaker | ReSpeaker 4 Mic Array (USB) | Mic: `sounddevice` / PortAudio, straight from the device. Speaker: PipeWire, so the desktop volume applies (see [Audio routing](#audio-routing-and-the-desktop-volume)). | |
| Tree LEDs | **CPU** | gpiozero software SPI on GPIO12/25 (`tree.py`), buffered by `BufferedTree` | At most one frame per animation step (20 a second), only when it changed |
| Camera | Camera Module 3 (`imx708`, CSI) | `picamera2`, 1280×720 frames | |

```mermaid
flowchart LR
    MIC[ReSpeaker mic] --> STT
    subgraph CPU["Raspberry Pi 5 CPU (Arm, 4 cores)"]
        STT["Moonshine STT<br/>MoonshineListener"]
        TTS["Moonshine TTS<br/>MoonshineSpeaker"]
        CLIENT["hailo_chat.py<br/>HailoClient"]
        DET["NanoDet-Plus<br/>person detection"]
        FACE["YuNet + SFace<br/>face recognition"]
    end
    subgraph NPU["AI HAT+ 2: Hailo-10H NPU"]
        LLM["qwen2:1.5b<br/>(via hailo-ollama)"]
    end
    CAM[Camera] --> DET
    CAM --> FACE
    DET -- person appeared --> LEDS[Tree LEDs: disco]
    FACE -- "hello, Mal!" --> TTS
    STT -- text --> CLIENT
    CLIENT -- HTTP :8000 --> LLM
    LLM -- reply --> CLIENT
    CLIENT -- text --> TTS
    TTS --> SPK[ReSpeaker speaker]
```

**Why Moonshine doesn't run on the Hailo:**
- **Moonshine's build only targets the CPU.** The onnxruntime inside `libmoonshine.so` can run models on the CPU, or on Apple (CoreML) and Android (NNAPI) chips. It has no Hailo support.
- **The Hailo can't run Moonshine's models.** It only runs models compiled to `.hef` with Hailo's Dataflow Compiler, and Moonshine doesn't publish a Hailo build.
- **The startup warning is about a different chip.** onnxruntime prints `GPU device discovery failed … /sys/class/drm/card1/device/vendor` at startup. It's looking at the Pi's VideoCore graphics chip, not the Hailo, and can be ignored.

The Hailo runtime *does* include a Whisper-based speech-to-text API (`hailo_platform.genai.Speech2Text`; see `/usr/lib/python3/dist-packages/hailo_tutorials/notebooks/HRT_5_Speech2Text_Tutorial.ipynb`). It hasn't been tried yet. Keeping speech on the CPU means it never has to wait for the accelerator, which the LLM keeps loaded.

---

## Part 1: Installing the AI HAT+ 2

### Hardware

Follow Raspberry Pi's official AI HAT+ documentation (<https://www.raspberrypi.com/documentation/accessories/ai-hat-plus.html>) for fitting the board. In outline:

1. Shut down the Pi and disconnect the power.
2. Connect the HAT's ribbon cable to the Pi 5's PCIe connector.
3. Fit the stacking header and standoffs, and seat the HAT.
4. Power up.

On this Pi the HAT negotiated **PCIe Gen 3 (8 GT/s, x1)** without any `dtparam=pciex1_gen=3` line in `/boot/firmware/config.txt`. Check yours as shown in [Verify the HAT is detected](#verify-the-hat-is-detected).

### Software

Start from an up-to-date Raspberry Pi OS (this system runs Debian 13 "trixie", kernel 6.18):

```bash
sudo apt update && sudo apt full-upgrade
sudo rpi-eeprom-update            # bootloader should report "up to date"
```

Install the Hailo-10H runtime from the Raspberry Pi apt archive. The `hailo-h10-all` package brings in the PCIe driver, HailoRT and its Python bindings, and TAPPAS:

```bash
sudo apt install hailo-h10-all
sudo reboot
```

On this system that installed:

| Package | Version | Purpose |
|---|---|---|
| `h10-hailort-pcie-driver` | 5.1.1 | Kernel driver (`hailo1x_pci`) → `/dev/hailo0` |
| `h10-hailort` | 5.1.1 | HailoRT runtime and the `hailortcli` tool |
| `python3-h10-hailort` | 5.1.1-1 | Python bindings (`hailo_platform`) |
| `hailo-tappas-core`, `python3-hailo-tappas` | 5.1.0 | Vision pipelines |
| `hailo-models` | 1.0.0-2 | Sample vision models (`/usr/share/hailo-models/*.hef`) |
| `rpicam-apps-hailo-postprocess` | 1.15.0-1 | Camera post-processing |

### Verify the HAT is detected

```bash
lspci | grep -i hailo
# 0001:01:00.0 Co-processor: Hailo Technologies Ltd. Hailo-10H AI Processor (rev 01)

hailortcli fw-control identify
# Firmware Version: 5.1.1 (release,app)
# Device Architecture: HAILO10H

cat /sys/bus/pci/devices/0001:01:00.0/current_link_speed   # 8.0 GT/s PCIe = Gen 3
lsmod | grep hailo                                          # hailo1x_pci
dmesg | grep -i hailo                                       # "Firmware loaded", "/dev/hailo0"
```

### Install the GenAI model zoo (`hailo-ollama`)

LLM support comes from the **Hailo GenAI model zoo** package, downloaded separately from Hailo. The copy used here is `hailo_gen_ai_model_zoo_5.1.1_arm64.deb`, which is excluded from git by `.gitignore`.

```bash
sudo apt install ./hailo_gen_ai_model_zoo_5.1.1_arm64.deb
```

It provides `hailo-ollama`, a server with an Ollama-style HTTP API that runs Hailo-compiled LLMs:

| Item | Location |
|---|---|
| Server binary | `/usr/bin/hailo-ollama` |
| Config (port 8000, model library at `dev-public.hailo.ai`) | `/etc/xdg/hailo-ollama/hailo-ollama.json` |
| Downloaded models (manifests and `.hef` blobs) | `/usr/share/hailo-ollama/models/` |

Start the server and leave it running. It takes no `--help` flag: running `hailo-ollama --help` just tries to start a second server.

```bash
hailo-ollama        # listens on http://localhost:8000
```

### Download a model

```bash
python hailo_chat.py --list          # models available for the Hailo-10H
python hailo_chat.py --pull qwen2:1.5b
```

Available models: `qwen2:1.5b`, `qwen2.5-instruct:1.5b`, `qwen2.5-coder:1.5b`, `deepseek_r1_distill_qwen:1.5b` and `llama3.2:3b`. `qwen2:1.5b` is about **1.7 GB**.

> **Use Ethernet for model downloads.** On this Pi's Wi-Fi (−76 dBm signal, 13 Mb/s link, 60% packet loss to the router), the download ran at about 16 KB/s, which would have taken more than a day. Over Ethernet the speed test showed about 65 MB/s and the 1.7 GB model downloaded in about 4 minutes. A download that was interrupted starts again from zero.

### LLM performance on the Hailo-10H

| Measurement | `qwen2:1.5b` |
|---|---|
| First request after the server starts | First token after about **10 s** while the model loads onto the Hailo |
| Later requests | First token after about **0.34 s**; about 8 chunks/s while generating |
| CPU used during generation | Almost none (0.05 s of server CPU for an 11.8 s reply) |

---

## Part 2: `hailo_chat.py`, the LLM client

A command-line chat client and reusable Python module for `hailo-ollama`. It uses **only the Python standard library**, so there's nothing to `pip install`, and other scripts can import it cheaply. It runs on the CPU but does almost no work itself: generation happens on the Hailo-10H.

### Module API

| Name | What it does |
|---|---|
| `HailoClient(host="http://localhost:8000", model="qwen2:1.5b", timeout=300)` | Client for one `hailo-ollama` server |
| `client.chat_stream(messages, model=None, options=None, keep_alive=None)` | **Generator** that yields reply text as it arrives. Timings are in `client.last_stats` afterwards. `keep_alive` sets how long `hailo-ollama` keeps the model on the Hailo afterwards: `-1` keeps it loaded, `0` unloads it straight away. |
| `client.chat(messages, **kw) -> str` | Full reply as one string |
| `client.ask(prompt, system=None, **kw) -> str` | One-shot question → answer |
| `client.list_models() -> list[str]` | Models available for the Hailo-10H |
| `client.pull_model(model=None, timeout=None)` | Downloads a model and yields progress updates. No read timeout by default, because the server can stay silent for minutes while downloading. |
| `build_messages(prompt, system=None, history=None)` | Builds an Ollama-style `messages` list |
| `format_stats(stats) -> str` | Readable timings: first token, total, tokens per second |
| `HailoError` | Raised when the server can't be reached, returns an error, or a stream ends early |

```python
from hailo_chat import HailoClient

client = HailoClient()
print(client.ask("Tell me a Christmas joke", system="You are a festive Christmas tree."))

for chunk in client.chat_stream([{"role": "user", "content": "Hi"}]):
    print(chunk, end="", flush=True)
print(client.last_stats)   # wall_s, ttft_s, chunks, plus the server's counters
```

### CLI

```bash
python hailo_chat.py --list
python hailo_chat.py --pull qwen2:1.5b
python hailo_chat.py "Tell me a Christmas joke"
python hailo_chat.py                                   # interactive: /reset, /model <name>, /quit
python hailo_chat.py -m qwen2:1.5b -s "You are a festive tree." --stats
```

### Problems fixed along the way

- **Download timed out after 5 minutes.** `urllib`'s `timeout` limits each socket read, not the whole request, and `hailo-ollama` sends nothing for long stretches while downloading. `pull_model()` now waits with no read timeout.
- **`IncompleteRead` at the end of a download.** `hailo-ollama` sometimes closes a stream without ending it properly. The client accepts this, but only after the final `done`/`success` message has arrived. A stream that drops before then raises `HailoError("Stream ended early…")`, so a failed download is never reported as `Done.`
- **A chat timeout in interactive mode** now prints an error instead of ending the session.

---

## Part 3: Moonshine speech-to-text and text-to-speech

[Moonshine](https://github.com/moonshine-ai/moonshine) is an on-device speech library. Unlike Vosk, which the original `offline_voice_tree.py` uses with a fixed grammar, it transcribes **free speech** and shows text while you're still speaking. That means what someone says can be passed straight to the LLM. Its text-to-speech wraps **Piper, Kokoro and ZipVoice** voices, so it can replace a separate Piper install. **All of Moonshine runs on the CPU.**

### Installation

Inside the project's virtualenv:

```bash
source ~/.virtualenvs/xmastree/bin/activate
pip install moonshine-voice           # 0.1.6, also listed in requirements.txt
```

`moonshine-voice` brings its own onnxruntime inside `libmoonshine.so`, so no separate `onnxruntime` package is needed. Models and voices download on first use to `~/.cache/moonshine_voice`, about 1.2 GB after trying every model and several voice families. Later loads take under a second.

> Run the scripts with the virtualenv active. When running a command with `!` in Claude Code, activate it in the same command: `! source ~/.virtualenvs/xmastree/bin/activate && python moonshine_chat.py`. Otherwise you'll get `ModuleNotFoundError: No module named 'moonshine_voice'`.

### Speech-to-text models (English)

There is **no English `base-streaming` model**. The English models are `tiny`, `base`, `tiny-streaming`, `small-streaming` and `medium-streaming`.

| Model | Transcription time ÷ audio length (10 s sample) | Delay after speech ends (live) |
|---|---|---|
| `tiny-streaming` | 0.11 | ~110–180 ms |
| `small-streaming` (default) | 0.25 | ~230–440 ms |
| `medium-streaming` | 0.34 | ~340–640 ms |

All three transcribed the bundled sample correctly. In a live test with "Christmas tree red", "Christmas tree disco" and "Tell me a joke about reindeer", `small-streaming` once heard "reindeer" as "train deer". Capitalisation and punctuation vary between models ("Christmas Tree Red" vs "christmas tree red."), so **lowercase transcripts and strip punctuation before matching commands**.

### Text-to-speech voices (English)

| Voice family | Synthesis time ÷ speech length | Notes |
|---|---|---|
| `piper_*` (default `piper_en_US-lessac-medium`) | ~0.14 | Fast and clear |
| `kokoro_*` (e.g. `kokoro_af_heart`, `kokoro_am_santa`) | ~0.9 | More natural, but only just keeps up with playback |
| `zipvoice_*` | ~2.9 | Too slow for live replies |

Voices produce 24 kHz audio. The ReSpeaker only plays 16 kHz, so Moonshine converts automatically and prints `resampling to 16000 Hz`.

### ReSpeaker notes

- `moonshine_chat.py` finds the ReSpeaker by name and uses it for both input and output (`hw:2,0` here), falling back to the system default.
- **The ReSpeaker cancels echoes of its own playback.** Audio played through its speaker barely reaches its microphone, which helps the tree avoid transcribing itself. It also means you can't test speech-to-text by playing audio through the ReSpeaker's own speaker. Speak to it yourself, or use `--file`.

### Audio routing and the desktop volume

- **The ReSpeaker has no hardware volume control.** Its ALSA mixer only has channel maps, so `alsamixer` can't change the level.
- **PipeWire's Pro Audio profile has no volume either.** The ReSpeaker was set to it, which is why the desktop slider snapped back to 100%. The **Analog Stereo Output + Analog Surround 5.1 Input** profile adds software volume, and its 6-channel input matches the ReSpeaker's. Commands are in the README's [troubleshooting](../README.md#the-desktop-volume-slider-is-stuck-at-100). WirePlumber remembers the profile and default output across reboots.
- **Programs that open the ReSpeaker directly bypass PipeWire**, and the slider doesn't affect them. So `vision_voice_tree.py` plays through PipeWire: the `pulse` device for Moonshine TTS, and VLC's `--aout=pulse` for MP3s.
- **The microphone is still read directly.** Channel 0 of the ReSpeaker's capture is its processed, echo-cancelled mic. Recording through PipeWire would mix all 6 channels, including the raw mics and the playback reference, so the tree would hear itself. Through PipeWire the mic does sometimes catch the tree's own voice. The tree ignores lines heard within 1.5 s of it finishing speaking.
- **When the tree is holding the mic open,** PipeWire can't create the ReSpeaker's input, and the ReSpeaker drops out of PortAudio's device list for other programs. Stop the tree before changing profiles.

---

## Part 4: `moonshine_chat.py`, the speech module

A reusable module plus a CLI for checking speech-to-text and text-to-speech on the Pi. Everything in it runs on the **CPU**.

### Module API: speech-to-text

| Name | What it does |
|---|---|
| `MoonshineListener(model="small-streaming", device=None, on_partial=None, on_line=None, on_error=None)` | Live microphone transcription. Uses the ReSpeaker if found, else the default input. A bad device raises `ValueError` straight away. |
| `listener.start()` / `listener.stop()`, or `with MoonshineListener() as ear:` | Loads the model (downloading it the first time) and starts listening, then stops and releases the microphone |
| `ear.listen(timeout=None) -> str \| None` | Blocks until the next **finished line**; `None` on timeout |
| `ear.lines()` | Generator yielding finished lines forever |
| `ear.mute(True/False)` | Ignores audio, e.g. while the tree is speaking |
| `ear.clear()` | Drops lines heard but not yet read |
| `ear.load_seconds` | How long the model took to load |
| `on_partial(text)` / `on_line(TranscriptLine)` callbacks | In-progress text, and finished lines with timing (`duration`, `last_transcription_latency_ms`). They run on Moonshine's worker thread, so keep them quick. |
| `transcribe_file(path, model=...) -> FileResult` | Transcribes a whole WAV file. `FileResult` has `.lines`, `.text`, `.audio_seconds`, `.load_seconds`, `.transcribe_seconds` and `.real_time_factor` (transcription time ÷ audio length). |
| `read_wav(path)`, `sample_wav()` | WAV file → mono float32 audio; the path of a sample bundled with Moonshine |

### Module API: text-to-speech

| Name | What it does |
|---|---|
| `MoonshineSpeaker(voice="piper_en_US-lessac-medium", output_device=None, speed=None, volume=None)` | Speaks with a Moonshine voice through the ReSpeaker's 3.5 mm jack if found, else the default output. `output_device="pulse"` plays through PipeWire. `volume` is a gain (1.0 is normal, 0.5 half as loud). A bad device raises `ValueError` straight away. |
| `speaker.start()` / `speaker.close()`, or `with MoonshineSpeaker() as mouth:` | Loads the voice (downloading it the first time) |
| `mouth.say(text, wait=True)` | Speaks the text. Long text is split into sentences, and the first plays while the rest are synthesized. With `wait=False` it returns immediately. |
| `mouth.wait()` / `mouth.is_talking()` / `mouth.stop_talking()` | Waits for speech to finish, checks whether it's still speaking, or cuts it off (about 0.08 s) |
| `mouth.synthesize(text) -> (samples, sample_rate)` | Renders speech to float32 audio without playing it |
| `mouth.save_wav(text, path) -> seconds` | Renders speech to a 16-bit mono WAV file |
| `list_voices()` | `{"present": [...], "downloadable": [...]}` for English |

### Module API: helpers and constants

| Name | What it does |
|---|---|
| `list_input_devices()`, `list_output_devices()` | `(index, name)` for each audio device |
| `find_respeaker()`, `find_respeaker_output()` | The ReSpeaker's input or output device index, or `None` |
| `MODELS`, `DEFAULT_MODEL`, `DEFAULT_VOICE` | The English speech-to-text models, plus the default model and voice |

```python
from moonshine_chat import MoonshineListener, MoonshineSpeaker

with MoonshineSpeaker() as mouth, MoonshineListener() as ear:
    for text in ear.lines():
        ear.mute(True)                 # don't transcribe our own voice
        mouth.say(f"You said: {text}")
        ear.clear()
        ear.mute(False)
```

### CLI and testing steps

```bash
source ~/.virtualenvs/xmastree/bin/activate

python moonshine_chat.py --list-devices                 # ReSpeaker under Input and Output
python moonshine_chat.py --file sample                  # "Ever tried. Ever failed. …"
python moonshine_chat.py --say "Merry Christmas!"       # through the ReSpeaker
python moonshine_chat.py --say "Ho ho ho!" -v kokoro_am_santa
python moonshine_chat.py                                # live: text appears as you speak
python moonshine_chat.py --echo -t 60                   # repeats back each sentence
```

Other options:
- `-m <model>` chooses the speech-to-text model
- `--once` prints one finished line and exits
- `-t <seconds>` stops after that many seconds
- `--speed 1.2` changes how fast it speaks, and `--volume 0.5` how loud
- `--say "…" --wav out.wav` saves the speech instead of playing it
- `--list-voices` lists the voices
- `-d` / `-o` choose the input and output devices

### How it was checked

- **Speech-to-text from a file:** the bundled sample was transcribed correctly by `tiny-streaming`, `small-streaming` and `medium-streaming`.
- **Live speech-to-text:** text appeared while people were speaking, and each finished sentence came 248–415 ms after the speaker stopped.
- **The live code path with known speech:** speech generated by `MoonshineSpeaker` was fed in real time through `MoonshineListener`, replacing only the microphone stream. All three models heard the three test phrases. `mute()` blocked a phrase, and `clear()` dropped unread lines.
- **Text-to-speech:** Piper and Kokoro voices played through the ReSpeaker, and saving to WAV and the speed setting both worked.
- **`--echo`:** it heard each phrase and replied through the ReSpeaker. A phrase spoken while it was replying was ignored, as intended, because the mic is muted.
- **Error cases:** a bad device, an unknown voice, a missing file, a timeout with no speech, and CTRL-C all exit cleanly with a clear message.

---

## Part 5: `vision_voice_tree.py`, voice, LLM and camera together

[`vision_voice_tree.py`](../vision_voice_tree.py) is the tree suggested in the earlier next steps. It builds on `offline_voice_tree.py`, reusing its LED animations and command words:

- `MoonshineListener` transcribes free speech. [`tree_intents.py`](../tree_intents.py) turns it into commands ("change colour to red"), names ("I'm Sarah") or questions. Transcripts are lowercased and stripped of punctuation before matching, and common mishearings such as "Christmas three" are accepted.
- The tree only takes requests from people the camera recognises by name, and they don't need to say "christmas tree". New people are asked their name. `--no-gate` restores the old behaviour: anyone, after "christmas tree".
- "play Fairytale of New York" plays it on Spotify through [`spotify_player.py`](../spotify_player.py) and the Pi's Spotify Connect speaker, Spotify Soloist (optional, see [INSTALL_SPOTIFY.md](INSTALL_SPOTIFY.md)). Colours can be changed while music plays.
- `MoonshineSpeaker` speaks `generate`, jokes, flattery and greetings. VLC plays the `speak` and `sing` MP3s. Both go through PipeWire when it's running (falling back to the ReSpeaker directly, `plughw:N,0` for VLC).
- `HailoClient` sends questions to `qwen2.5-instruct:1.5b` (the tree's default since December 2026: it understood more than twice as many vague requests as `qwen2:1.5b` in the LLM evals), with the last few exchanges as context, and classifies requests the rules can't place ("make it look like a fire engine" → red). News, weather, time and date are answered without the LLM, because an offline model would make them up. Jokes come from a bank of 38 proven Christmas puns. Flattery comes from `qwen2:1.5b`, prompted with a few example compliments. With `--jokes llm` it writes jokes too, but `qwen2:1.5b` couldn't manage the wordplay, even with bank jokes as examples.
- The LLM is loaded at startup and kept loaded (`keep_alive: -1`). Without that, `hailo-ollama` appears to unload a model left idle for a few minutes, like Ollama, and the next request took about 12 s.
- A `PersonDetector` thread runs NanoDet-Plus on camera frames (CPU) and switches the tree to disco when someone arrives. It also hands frames to `FaceGreeter`, which recognises faces with YuNet + SFace and says hello.
- LED frames go to [`led_server.py`](../led_server.py), a separate process, so the bit-banged LED output can't hold Python's global lock while the microphone needs it (that caused "input overflow").
- The tree watches its own source files: `tree_intents.py` is reloaded in place, and any other change makes it restart itself, keeping `hailo-ollama` loaded.
- Every change is logged with a timestamp and a tag: `[voice]`, `[session]`, `[mode]`, `[camera]`, `[face]`, `[llm]`, `[audio]`, `[update]` or `[leds]`.

The design is described in [ARCHITECTURE_VISION.md](ARCHITECTURE_VISION.md).

Usage and options are in the [README](../README.md#vision_voice_treepy---ai-hat-2-moonshine-and-camera).

### Which commands use the AI HAT+ 2

Only the LLM runs on the Hailo-10H, so only commands that need generated text use it. Everything else, including speech recognition and all the camera work, runs on the CPU:

| Request (from a recognised person, or after "christmas tree") | What does the work | Runs on |
|---|---|---|
| Questions ("why is the sky blue?") and follow-ups | `qwen2.5-instruct:1.5b` via `hailo-ollama`, with the last 3 exchanges as context | **AI HAT+ 2 (Hailo-10H)** |
| News, weather, time, date, "sleeps until Christmas" | `tree_intents.local_answer`: honest "no internet" answers, or the clock | CPU |
| Vague requests ("make it look like a fire engine") | `qwen2.5-instruct:1.5b` picks one command word | **AI HAT+ 2** |
| Plain requests ("change colour to red", "tell me a joke") | `tree_intents.interpret` word rules | CPU |
| `flatter` | `qwen2.5-instruct:1.5b` via `hailo-ollama`, prompted with a few example compliments | **AI HAT+ 2 (Hailo-10H)** |
| `joke` | The joke bank by default. With `--jokes llm`, the LLM writes the joke, with 6 bank jokes as examples and a bank joke if its reply isn't usable. With `--jokes mix`, the LLM about a quarter of the time. | CPU by default; **AI HAT+ 2** with `--jokes llm` or `mix` |
| colours (`red`, `green`, …), `disco`, `phase`, `gb` | LED animation code | CPU |
| `speak`, `sing` | VLC plays an MP3 | CPU |
| `generate <words>` | Moonshine text-to-speech | CPU |
| `stop` (`be quiet`, `shush`, `enough`) | Stops the audio | CPU |
| `my name is <name>`, `forget me` | Updates the face memory | CPU |
| *(hearing every command)* | Moonshine speech-to-text | CPU |
| *(walking into view: disco, greetings)* | NanoDet-Plus, YuNet + SFace, Moonshine text-to-speech | CPU |

At startup the tree also sends one short request to load `qwen2.5-instruct:1.5b` onto the Hailo (about 15–20 s), so the first LLM reply is quick. If `hailo-ollama` isn't running, questions get an apology, `flatter` and LLM jokes fall back to built-in lines, vague requests aren't understood, and everything else works as normal.

### Person detection on the Hailo (earlier version)

The first version ran person detection on the Hailo. For reference, `picamera2` ships a small Hailo wrapper (`picamera2.devices.Hailo`) that works with the Hailo-10H and HailoRT 5.1.1:

```python
from picamera2 import Picamera2
from picamera2.devices import Hailo

with Hailo("/usr/share/hailo-models/yolov8m_h10.hef") as hailo:
    h, w, _ = hailo.get_input_shape()                     # 640, 640
    cam = Picamera2()
    cam.configure(cam.create_preview_configuration(
        main={"size": (1280, 720), "format": "XRGB8888"},
        lores={"size": (w, h), "format": "RGB888"}))      # ISP scales to the model input
    cam.start()
    people = hailo.run(cam.capture_array("lores"))[0]     # class 0 = person
    # each row: [y0, x0, y1, x1, score], coordinates normalised to 0-1
```

The model has built-in NMS (non-maximum suppression), so the output is already a list of boxes for each of the 80 COCO classes. Only `*_h10.hef` files run on the Hailo-10H: `yolov8m_h10`, `yolov11m_h10`, `yolov8s_pose_h10`, `yolov8m_pose_h10`, `yolov5n_seg_h10` and `resnet_v1_50_h10`. The `_h8`/`_h8l` files are for the original AI HAT+.

The current version uses NanoDet-Plus on the CPU instead (about 150 ms of CPU per check). To stop the tree flickering between modes, the detector uses hysteresis. A person counts as arrived after 2 consecutive frames with a detection at or above the confidence threshold, and as gone after 5 s with none. Only an arrival changes the mode.

### Sharing the Hailo-10H, and why the camera moved off it

- **Only one process can use the Hailo at a time.** With `hailo-ollama` holding a model, `VDevice()` in another process fails with `HAILO_OUT_OF_PHYSICAL_DEVICES` (error 74). HailoRT's multi-process service (`hailort_service`) would let processes share the device, but `hailo-h10-all` doesn't install it.
- **`hailo-ollama` keeps the model loaded after a reply.** Once it has answered one request, the Hailo stays busy until the server stops.
- **`keep_alive: 0` frees the Hailo.** Sending this in the chat request, as with Ollama, makes `hailo-ollama` unload the model when the reply is done, and other processes can open the Hailo again. `HailoClient.chat_stream()` now takes a `keep_alive` argument for this. The request needs a `Content-Type: application/json` header, or `hailo-ollama` fails with "No suitable mapper found to deserialize the request body".

The first version used this to take turns. The detector held the Hailo and checked after every frame whether the LLM had asked for it. When it had, the detector closed its model, waited for the LLM call (made with `keep_alive=0`) to finish, then reopened its model.

| Measurement | Time |
|---|---|
| Open the YOLOv8m model on the Hailo | 0.41 s |
| YOLOv8m inference, one frame | ~26 ms |
| LLM request when the model is already loaded | ~0.7 s |
| LLM request with `keep_alive=0` (model reloads each time) | **11–14 s** |

That design had two problems, so person detection moved to the CPU:

- **Slow jokes.** The model reload made every joke take 11–14 s, and the camera was paused for that time.
- **Fragile HailoRT teardown.** Releasing the device while the tree was stopping sometimes aborted the process ("Lost communication with the server", "Resource deadlock avoided") or hung it (`HAILO_TIMEOUT`). Two things made it worse:
  - **Signals.** A CTRL-C delivered to one of HailoRT's threads triggered these failures. Blocking SIGINT in every thread helped.
  - **Leaving cleanup to the kernel.** Exiting without releasing the device left the Hailo-10H wedged ("Device disconnected" in `dmesg`) until a reboot. So did a run of failed teardowns.

Now the tree never opens the Hailo itself. `hailo-ollama` keeps the tree's model loaded, the tree warms it up at startup, and LLM replies take 2–3 s.

### CPU budget

With the camera on and nobody talking, the tree uses about 20% of the Pi (all 4 cores together), down from about 46%. Per-thread CPU times from `/proc/<pid>/task/*/stat`, matched against the order `main()` starts its threads, showed where the time went:

| Finding | Fix |
|---|---|
| OpenCV's default thread pool spread each vision check over all 4 cores, costing about 210 ms of CPU per check against about 150 ms single-threaded. The camera was using about 1.5 cores. | `cv2.setNumThreads(1)`, people checked twice a second, faces twice a second only while someone is in view |
| `tree.py` sends the whole 25-LED frame on every single-LED change, bit-banged from Python because GPIO12/25 aren't hardware SPI pins. The animation sets each LED separately 20 times a second: about 520 full transfers a second, even for a solid colour. | `BufferedTree` collects changes and sends at most one frame per animation step, only when the frame changed |
| The animation sets the star to the solid colour and straight back to white every frame. | `BufferedTree` compares whole frames with the last one sent, not individual changes |

Moonshine speech-to-text still uses up to about 3 cores while someone is speaking.

---

## Reference system

| Item | Value |
|---|---|
| Board | Raspberry Pi 5 Model B Rev 1.0, 8 GB RAM |
| OS | Raspberry Pi OS (Debian 13 "trixie"), kernel `6.18.60+rpt-rpi-2712` |
| AI accelerator | AI HAT+ 2, Hailo-10H, firmware 5.1.1, PCIe Gen 3 x1 |
| Audio | ReSpeaker 4 Mic Array (UAC1.0), USB (`hw:2,0`), speaker on its 3.5 mm jack |
| Camera | Camera Module 3 (`imx708`), CSI |
| Python | 3.13.5 in `~/.virtualenvs/xmastree` (created with `--system-site-packages`) |
| Key packages | `hailo-h10-all` 5.1.1, `hailo-gen-ai-model-zoo` 5.1.1, `moonshine-voice` 0.1.6 |
| Disk use for models | Hailo LLM 1.6 GB, Moonshine cache 1.2 GB |

## Next steps

- ~~Combine `MoonshineListener` → `HailoClient` → `MoonshineSpeaker` into a new voice-controlled tree.~~ Done in [`vision_voice_tree.py`](../vision_voice_tree.py), with camera-triggered disco added.
- ~~Make jokes near-instant.~~ Done by moving person detection to the CPU, so the LLM stays loaded on the Hailo.
- ~~Pass free speech to the LLM ("christmas tree, what's your favourite carol?") now that Moonshine captures it.~~ Done: recognised people can ask questions and give requests in plain English.
- Optionally benchmark Hailo's Whisper Speech2Text against Moonshine.
