# Blog post outline: the AI HAT sequel

A follow-up to last year's [An AI Christmas Carol](https://malm.substack.com/p/an-ai-christmas-carol) ("From cloud transcription to edge computing in the living room"). Last year's post was structured as Christmas Past, Present and Future. It ended with the tree running on a Pi 5, jokes coming from a cloud LLM (GreenPT), and the argument that AI belongs at the edge. This year the edge got an accelerator.

**[TODO]** marks things only you can fill in. Facts and numbers come from this repo (`RaspberryPi_AI.md`, `README.md`, the git history) and from the build sessions.

---

## Title ideas

- *A Christmas Carol, Revisited: The Ghost of Christmas Accelerated*
- *The Tree That Knows Your Name*
- *Edge AI, Literally: Putting an NPU Under the Christmas Tree*
- Subtitle idea: *An AI HAT, a soldering iron, Claude on a Raspberry Pi, and a tree that says hello*

---

## 1. Intro: where we left off

- A one-paragraph recap of last year. The tree moved from the cloud (AWS Transcribe and Polly, bill shock) to the Pi itself (Vosk, Piper). Last year ended with "the main problem" still unsolved: a local LLM on the Pi's CPU was far too slow (gemma2 2B at about 4 tokens/s), so jokes came from a cloud LLM.
- What's new this year, as a teaser list:
  - a **Raspberry Pi AI HAT+ 2** with a Hailo-10H accelerator, running the LLM locally
  - **Moonshine** for speech in both directions, replacing Vosk and Piper
  - a **camera**: the tree switches to disco when someone walks up, recognises faces, and greets people by name
  - built with **Claude Code running on the Pi itself**, where last year it was Cursor over VNC
- Hook: the tree now says "Hello again, Mal!" when I walk into the room. It also once greeted me as "Anne Boney" (see section 6).
- **[TODO]** Embed the video of the tree greeting someone and switching to disco.

## 2. Christmas Past (briefly): last year's loose ends

- From last year: the 80–90% problem with AI coding, audio routing taking 80% of the effort, and "PipeWire would have been better". That last one pays off this year (section 5).
- The hardware has changed: a Pi 5 (8 GB), the same PiHut 3D RGB tree and ReSpeaker mic array, and now the AI HAT+ 2 and a Camera Module 3.

## 3. Christmas Present, part 1: the hardware

### 3a. Fitting the AI HAT+ 2

- What it is: a Hailo-10H accelerator on a HAT, connected over the Pi 5's PCIe port. It's an *NPU* (neural processing unit), not a GPU. It only runs models compiled into Hailo's `.hef` format.
- Install steps: `sudo apt install hailo-h10-all`, reboot, then confirm it's there with `lspci` and `hailortcli fw-control identify`. It negotiated PCIe Gen 3 by itself, with no config change.
- The LLM side comes from Hailo's separate GenAI model zoo package, which provides `hailo-ollama`: an Ollama-style server on port 8000.
- A Wi-Fi anecdote: the 1.7 GB `qwen2:1.5b` model downloaded at 16 KB/s over the Pi's Wi-Fi (−76 dBm, 60% packet loss), which would have taken more than a day. Over Ethernet it took about 4 minutes.
- Results: on the Hailo, the first token arrives in about 0.3 s once the model is loaded, and generation uses almost no CPU. Last year's local LLM managed about 4 tokens/s on the CPU.
- **[TODO]** Photo of the HAT on the Pi, and of the stack.

### 3b. The tree vs the HAT: the soldering adventure

- The problem: the tree is designed to sit on the Pi's 40-pin GPIO header, and the HAT now covers it.
- **[TODO]** The soldering story: what you soldered (a stacking header? wires onto the tree's pads?), what went wrong, burns, bad joints, and lessons. Photos of the before, the during and the "after".
- The tree needs four connections: data on GPIO12 (pin 32), clock on GPIO25 (pin 22), power (pin 1, 3.3 V) and ground (pin 6). Worth a pinout diagram, because GPIO numbers aren't pin numbers.
- The scary moment: power wired the wrong way round, and nothing lit up. A short "is it dead?" interlude: the tree's APA102 LEDs aren't built for reversed power. After rewiring, it worked. The tree survived.
- Debugging approach worth sharing: check the software side first (were the pins actually being driven?), then wiring, then power.

### 3c. Adding the camera

- Camera Module 3 (`imx708`). The Pi 5 needs a **different cable** (22-pin to 15-pin); the one in the box doesn't fit.
- "No cameras available!" turned out to be a badly seated cable. Reseating it fixed it.
- The IMX708 is an ordinary sensor. (The Raspberry Pi AI Camera, with its IMX500 sensor, has AI on board, but that's a different product.)
- **[TODO]** Photo of the camera mounted near the tree.

## 4. Christmas Present, part 2: Claude on a Raspberry Pi

- Last year: Cursor (an ARM64 AppImage) on the Pi over VNC. This year: **Claude Code**, Anthropic's command-line coding agent, running in a terminal on the Pi, with a Claude Pro subscription.
- **[TODO]** How you installed it, any ARM64 quirks, and how it felt running an agent on a £35-class computer that also drives the hardware it's changing.
- What's different about an agent running *on* the device: it can run the code, read the logs, check `dmesg`, time models, play test audio through the speaker and grab camera frames. It closes the loop itself rather than asking you to paste output back.
- Working habits that emerged, and are worth sharing:
  - "Show me the diff before committing", with code and docs as separate commits.
  - "Don't run so many tests." Hardware stress tests have real costs (see section 6).
  - Claude kept a project memory of these preferences between sessions.

## 5. Christmas Present, part 3: building the new tree with Moonshine

- The new script is `vision_voice_tree.py`. It reuses last year's LED animations so the light modes look the same.
- **Why Moonshine:** Vosk needs a fixed grammar. Moonshine transcribes **free speech**, with text appearing while you speak, so "christmas tree generate *anything*" now says exactly what you asked. Its text-to-speech wraps the Piper and Kokoro voices (including `kokoro_am_santa`).
- Speed on the Pi 5: `small-streaming` transcribes in about a quarter of real time, and a finished line arrives roughly 250–400 ms after you stop speaking. It all runs on the CPU. Moonshine can't run on the Hailo, because there's no `.hef` build.
- Small things that made it feel alive:
  - The LEDs sparkle during the song instead of going dark.
  - **"christmas tree stop"** interrupts the song, and any command during the song stops it and then runs.
  - An echo guard, so the tree doesn't obey its own voice.
- **The PipeWire payoff:** last year's post said PipeWire would have been the better choice. This year the desktop volume slider was stuck at 100%, because the ReSpeaker was on PipeWire's "Pro Audio" profile, which has no volume control. The fix: switch profiles and play through PipeWire, while still reading the mic directly to keep the ReSpeaker's echo cancellation. Audio is still the fiddly bit, just less so.
- **What the AI HAT actually does in the finished tree.** It's a good moment to be honest about this. After all the work in section 6, the Hailo runs exactly one thing: the LLM. So only commands that need generated text use it. Speech recognition, speech output and all the vision run on the CPU. Worth including as a table:

  | Command (after "christmas tree") | What does the work | Runs on |
  |---|---|---|
  | `flatter` | `qwen2:1.5b` via `hailo-ollama`, prompted with a few example compliments | **AI HAT+ 2 (Hailo-10H)** |
  | `joke` | The joke bank by default. With `--jokes llm`, `qwen2:1.5b` writes the joke, with 6 bank jokes as examples and a bank joke if its reply isn't usable. With `--jokes mix`, the LLM about a quarter of the time. | CPU by default; **AI HAT+ 2** with `--jokes llm` or `mix` |
  | colours (`red`, `green`, …), `disco`, `phase`, `gb` | LED animation code | CPU |
  | `speak`, `sing` | VLC plays an MP3 | CPU |
  | `generate <words>` | Moonshine text-to-speech | CPU |
  | `stop` (`be quiet`, `shush`, `enough`) | Stops the audio | CPU |
  | `my name is <name>`, `forget me` | Updates the face memory | CPU |
  | *(hearing every command)* | Moonshine speech-to-text | CPU |
  | *(walking into view: disco, greetings)* | NanoDet-Plus, YuNet + SFace, Moonshine text-to-speech | CPU |

  - With the default joke bank, **"christmas tree flatter" is the only command that touches the AI HAT.** That's a nice punchline in itself: an AI accelerator under the tree whose main job is paying compliments.
  - Possible angle: the Hailo is a specialist. It runs `.hef` models brilliantly and almost without CPU, but Moonshine has no Hailo build, the face models installed for it only run on the older Hailo-8L, and it serves one program at a time. Most of the "AI" in an AI Christmas tree still runs on the CPU.
- **The jokes were terrible.** The local LLM is fast now, but `qwen2:1.5b` can't do puns:
  - "Every Christmas, my reindeer bring me a fat turkey."
  - Even shown proven jokes as examples: "What do you call a mistletoe that has been kissed? A kissy!"
  - Better prompting fixed the *shape* (question, then punchline) but not the *wit*.
  - The fix: a **joke bank** of 38 proven Christmas puns ("Chess nuts boasting by an open fire!"). The LLM still handles flattery, where daftness is charming.
  - Lesson: a small model on the edge is fast and private, but don't ask it to be funny. Contrast with last year's 27B cloud model.

## 6. Christmas Present, part 4: the camera, and making it cheap enough

### 6a. First attempt: vision on the Hailo

- The obvious plan: run YOLOv8m person detection on the Hailo. It took about 26 ms per frame. Walk in, and the tree goes disco.
- The catch: the Hailo-10H serves **one process at a time**. With the LLM loaded, the camera got `HAILO_OUT_OF_PHYSICAL_DEVICES`.
- The workaround: the camera and the LLM took turns. The LLM unloaded after each reply (`keep_alive: 0`), so every joke took **11–14 s** while the model reloaded.
- The real problem: stopping the program while HailoRT was busy sometimes crashed it or hung it, and **twice it left the Hailo unusable until a reboot**.
  - Root causes found along the way: CTRL-C landing on HailoRT's threads, and exiting without releasing the device.
  - An honest note on the AI: some of those wedges came from Claude's own repeated stress tests. That's what prompted "please don't run so many tests".

### 6b. Second attempt: everything vision on the CPU

- The decision: keep the Hailo for the LLM only. The model stays loaded, replies take 2–3 s, and the crashes disappeared.
- Person detection with **NanoDet-Plus** on the CPU. (YOLOX-s was several times slower.)
  - A bug worth telling: the first version fed the model raw pixels and saw **19 people in my bookshelf**. Book spines make convincing tiny people. The fix was a one-line normalisation, checked against OpenCV's own test photo (one footballer, one ball).
  - A body detector spots you from behind; a face detector can't. That's why both are used.
- **Face recognition** with OpenCV's YuNet (finds faces) and SFace (fingerprints them):
  - New faces get "Hello! I don't think we've met…". "christmas tree my name is Mal" teaches it a name, and returning faces get "Hello again, Mal!".
  - Faces are stored as 128-number fingerprints in a local file, not photos. A short note on privacy and where the data lives, echoing last year's data-sovereignty theme.
  - **The Anne Boney incident:** the tree greeted me as someone called "Anne Boney". Investigation showed it had saved me *twice* (a different angle and light). The duplicate got named through a misheard "my name is…", and the duplicate kept learning from wrong matches. The fix was stricter matching, a plain "Hello there!" on close calls, never saving a face that's "probably someone I know", ignoring tiny faces (including photos on the shelf), and logging every naming with what was heard.
  - Greeting speed: check for a face the moment someone arrives, rather than waiting for the next scheduled check.

### 6c. Making it cheap: 46% to 20% CPU

- The symptom: the tree's Python process was using about half the Pi's CPU.
- **First diagnosis, partly wrong:**
  - `tree.py` resends the whole 25-LED frame every time one LED changes. The pins aren't hardware SPI, so every bit goes out from Python.
  - That came to about 520 full transfers a second, even for a solid red tree.
  - Buffering fixed that (about 20 a second for disco, none for a solid colour), but CPU barely moved.
- **The real culprit:** per-thread CPU times showed the camera thread was the hog.
  - OpenCV's default thread pool spread each check over 4 cores, and the threads mostly waited on each other: about 210 ms of CPU per check, against 150 ms single-threaded.
  - Fix: run OpenCV single-threaded, check people twice a second, and check faces twice a second only while someone is in view.
- Result: **about 20% of the Pi** with the camera on and nobody talking. Moonshine still uses up to about 3 cores while someone speaks, which is the real cost of free speech recognition.
- A nice lesson: measure, don't guess. Even the AI guessed wrong first, then measured.

## 7. Christmas Future

- Revisit last year's 80–90% problem with this year's experience:
  - **The agent closed more of the loop itself:** running code, timing models, reading logs, fixing its own bugs.
  - **The hard parts were still hardware and integration:** soldering, reversed power, audio profiles, Hailo drivers, camera cables. AI didn't touch the soldering iron.
  - **Where it went wrong:** confidently wrong diagnoses (the LEDs, not the camera), and overly enthusiastic testing that wedged the Hailo. Where it went right: honest corrections once it measured.
  - **[TODO]** Your verdict: deskilling, or a force multiplier? How much of this would you have finished alone, and in what time?
- Edge AI revisited: last year the LLM had to go to the cloud. This year the whole tree runs offline: speech, LLM, vision and faces. But a 1.5B model still can't tell a joke, and an 8 GB Pi still has a CPU budget.
- What next:
  - Pass free speech to the LLM ("christmas tree, what's your favourite carol?").
  - Try `llama3.2:3b` on the Hailo for jokes (`--jokes llm`).
  - Try the Raspberry Pi AI Camera (IMX500), which would move vision onto the sensor and off the CPU.
  - Hailo's multi-process service, if it ships for the 10H, so the camera and LLM could share the Hailo again.
  - **[TODO]** Anything else on your list.

## 8. Closing

- A callback to last year's line, "the shape of things to come often arrives in the form of a curiosity", and "that's enough magic for this Christmas".
- The tree now sees you, knows your name, and tells (bank) jokes, all from a box under the tree with no cloud bill.
- Links: the GitHub repo, `RaspberryPi_AI.md` for the full technical notes, and last year's post.

---

## Media checklist

- [ ] Video: walking into the room, disco, "Hello again, Mal!"
- [ ] Photo: AI HAT+ 2 fitted on the Pi 5
- [ ] Photos: the soldering, the wiring and the GPIO pinout
- [ ] Photo: camera placement
- [ ] Screenshot: Claude Code running in a terminal on the Pi
- [ ] Screenshot: a terminal log (`[camera] a person appeared`, `[face] recognised Mal`, `[joke] from the joke bank`)
- [ ] Diagram: what runs where (CPU vs Hailo). The Mermaid diagram in `RaspberryPi_AI.md` can be reused.
- [ ] Optional: the bookshelf frame that "contained 19 people"

## Numbers worth quoting

| What | Figure |
|---|---|
| LLM on the Hailo (`qwen2:1.5b`), model loaded | First token in about 0.3 s, almost no CPU |
| LLM reloaded for every request (Hailo shared with the camera) | 11–14 s per joke |
| Model download over Wi-Fi vs Ethernet | 16 KB/s vs about 65 MB/s |
| YOLOv8m on the Hailo | About 26 ms per frame |
| NanoDet-Plus on the CPU | About 150 ms of CPU per check (single-threaded) |
| LED transfers before and after buffering | About 520 a second → about 20 (disco) or 0 (solid) |
| Tree CPU before and after tuning | About 46% → about 20% of the Pi |
| Moonshine `small-streaming` | About 0.25× real time; finished line about 250–400 ms after you stop |
| Joke bank | 38 jokes, every one told before any repeats |
