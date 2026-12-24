# A Voice-Controlled Raspberry Pi Christmas Tree

## Introduction

This repository contains experiments with PiHut's [3D Xmas Tree](https://thepihut.com/products/3d-xmas-tree-for-raspberry-pi). For detailed C4 style architecture documentation of the offline voice-controlled system, see [ARCHITECTURE_OFFLINE.md](docs/ARCHITECTURE_OFFLINE.md). The Pi 5 vision tree (`vision_voice_tree.py`) is documented in [ARCHITECTURE_VISION.md](docs/ARCHITECTURE_VISION.md). For development guidance, see [CLAUDE.md](CLAUDE.md).  See my Substack post [here](https://malm.substack.com/p/an-ai-christmas-carol) for more details on how the offline version was built.

The project includes four main scripts:

* **[`my-tree.py`](my-tree.py)**: A simple disco tree that gently pulses through different hues in a slow, colorful pattern. The LEDs [cycle through colors](https://media.giphy.com/media/1Q0XQeQE6fUTOgdEQn/giphy-downsized-large.gif) in a variable pattern that can't be changed.

* **[`my-voice-tree.py`](my-voice-tree.py)**: A cloud-based voice-controlled tree that uses AWS Transcribe for speech recognition. You can change the lights by speaking commands like "christmas tree blue|red|green|white", "christmas tree phase" to cycle through LED hues, or "christmas tree disco" to revert to the disco pattern. The tree can also speak using "christmas tree speak" (plays the `speech.mp3` file) or "christmas tree generate" (plays the `speech.mp3` file). See it in action [here](https://youtu.be/YopBvuAIyBU).  Note that running this script over an extended period can be expensive.

* **[`offline_voice_tree.py`](offline_voice_tree.py)**: A modern, **offline alternative** that runs entirely on the Raspberry Pi without any internet connectivity or AWS services. Uses [Vosk](https://alphacephei.com/vosk/models) for offline speech recognition and either [piper](https://github.com/OHF-Voice/piper1-gpl) or `pyttsx3` for local text-to-speech, so your festive light show works without requiring a network connection or incurring cloud charges unless you want to use the new `joke` or `flatter` commands. Perfect for standalone installations or when you want to avoid cloud dependencies.

* **[`vision_voice_tree.py`](vision_voice_tree.py)**: The offline tree rebuilt for a **Raspberry Pi 5 with the AI HAT+ 2 (Hailo-10H) and a camera**. It uses [Moonshine](https://github.com/moonshine-ai/moonshine) for speech-to-text and text-to-speech. The camera's person detection and face recognition run on the CPU: **when someone walks up, the tree switches to disco mode and says hello**, and it asks new people their name. **People it recognises can talk to it naturally**, without "christmas tree": "change colour to red", "tell me a joke", "why is the sky blue?". The Hailo runs the LLM that answers questions and sorts out vaguer requests. The tree updates itself when its code changes, and every event is logged to the terminal. See [vision_voice_tree.py](#vision_voice_treepy---ai-hat-2-moonshine-and-camera).

`my-tree.py`               |  `my-voice-tree.py`
:-------------------------:|:-------------------------:
[![disco tree](https://media.giphy.com/media/1Q0XQeQE6fUTOgdEQn/giphy-downsized.gif)](https://media.giphy.com/media/1Q0XQeQE6fUTOgdEQn/giphy-downsized-large.gif)  | <a href="https://youtu.be/YopBvuAIyBU"><img src="voice-tree.jpg" alt="voice tree" width="240"/></a>

### How the tree evolved

The four scripts are four generations of the same tree, built over five years, from hand-written code to code built with AI. All four are still in the repo:

| When | Script | What it does | How it was built | Lines |
|---|---|---|---|---|
| Nov 2021 | [`my-tree.py`](my-tree.py), on The Pi Hut's [`tree.py`](tree.py) driver | A simple disco animation on the 25 LEDs | By hand, before AI coding tools | 63 (+ 173 driver) |
| Nov–Dec 2021 | [`my-voice-tree.py`](my-voice-tree.py) | Cloud voice control: AWS Transcribe for speech-to-text, Polly for the voice, VLC for songs | By hand | 503 |
| Nov–Dec 2025 | [`offline_voice_tree.py`](offline_voice_tree.py) | Fully offline voice (Vosk, pyttsx3/Piper), with jokes from a cloud LLM (GreenPT) | With AI: Cursor over VNC. See [An AI Christmas Carol](https://malm.substack.com/p/an-ai-christmas-carol) | 1,195 |
| Nov–Dec 2026 | [`vision_voice_tree.py`](vision_voice_tree.py) | Moonshine speech, a local LLM on the AI HAT+ 2, camera, faces, conversation, Spotify | With AI: Claude Code running on the Pi itself. See the [blog post outline](docs/blog_post.md) | 2,117 |

The arc runs from hand-written code, to cloud services, to AI-assisted and offline, to AI-built with the LLM on the Pi itself. The code grew about 8× from the disco demo to the cloud voice tree, then roughly doubled at each AI-assisted step. The older scripts still get small fixes: `my-voice-tree.py` was touched up in Dec 2023, Nov 2025 and Nov 2026.

## Equipment List

Here's the full set of kit you need to recreate both the disco and voice-controlled trees:

* **Raspberry Pi 4 or 5**: Raspberry Pi 4 available from PiHut [here](https://thepihut.com/products/raspberry-pi-4-model-b) for £33.60.
* **RPi case**: The one used with the Raspberry Pi  is the multilayer acrylic case available [on Amazon](https://www.amazon.co.uk/GeeekPi-Acrylic-Raspberry-Model-Heatsinks/dp/B07TVLTMX3) for £11. To fit the tree you have to remove the fan and some of the top layers.
* **RPi XmasTree3D**: Available pre-soldered from PiHut [here](https://thepihut.com/products/3d-xmas-tree-for-raspberry-pi) for £15.
* **ReSpeaker USB Mic Array**: Available from Pimoroni [here](https://shop.pimoroni.com/products/respeaker-usb-mic-array) for £63.
* **3.5mm jack connected speaker**: A cheap non-powered one is fine as we will plug it into the ReSpeaker unit for amplification. You can pick [one of these](https://www.amazon.co.uk/TRIXES-Portable-Travel-Speaker-iPhone/dp/B003TKTUUY) up on Amazon for under £10.

For [`vision_voice_tree.py`](vision_voice_tree.py) you also need:

* **Raspberry Pi 5** (the AI HAT+ 2 needs the Pi 5's PCIe connector).
* **Raspberry Pi AI HAT+ 2** (Hailo-10H accelerator). See [RaspberryPi_AI.md](docs/RaspberryPi_AI.md) for setup.
* **Raspberry Pi camera**, connected to one of the Pi 5's CAM/DISP ports. Tested with Camera Module 3 (`imx708`). This is an ordinary camera: the Pi's CPU does the detection work (see [Where the vision models run](#where-the-vision-models-run-ai-camera-vs-hailo-10h)). The Pi 5's camera connectors are smaller than the Pi 4's, so you also need the **Pi 5 camera cable** (22-pin to 15-pin). The cable that comes with the camera doesn't fit.

Total price for the original kit is £153. You will also need a monitor, keyboard, mouse and associated cables for the Raspberry Pi.

## Hardware Configuration

For all scripts, you need to first follow the PiHut instructions for how to construct the 3D Xmas tree. It's relatively straightforward for the pre-soldered tree which is comprised of three separate sections that clip together.

Once you have plugged your tree into GPIO on a Raspberry Pi 4 or 5, clone the repository:

```bash
$ git clone git@github.com:malminhas/raspberrypi-xmastree.git
$ cd raspberrypi-xmastree
```

For voice-controlled trees (`my-voice-tree.py` or `offline_voice_tree.py`), you'll need to:

* Plug in the ReSpeaker unit via a USB port on the Raspberry Pi. Check it's detected with `lsusb` or `usb-devices`. The LEDs on the ReSpeaker unit should light up.
* Connect the 3.5mm jack passive speaker to the 3.5mm socket on the ReSpeaker unit.
* Set up sound support to point to the ReSpeaker unit following the instructions outlined [here](https://projects.raspberrypi.org/en/projects/raspberry-pi-using/4)
* For `my-voice-tree.py`, ensure you have network connectivity for AWS services.

## Software Configuration

### Basic Setup

#### GPIO Support (Raspberry Pi 4/5)

On Raspberry Pi 5, GPIO system support is already in place. Install the required system packages if needed on Raspberry Pi 4:

```bash
$ sudo apt install python3-gpiozero python3-lgpio
```

Create a virtual environment with system site packages to use the system GPIO libraries:

```bash
$ python3 -m venv --system-site-packages ~/.virtualenvs/xmastree
$ source ~/.virtualenvs/xmastree/bin/activate
# Or if using virtualenvwrapper:
$ workon xmastree
```

Install base dependencies:

```bash
(xmastree) $ pip install -r requirements.txt
```

You should now be able to test the basic tree:

```bash
(xmastree) $ python my-tree.py
```

#### Virtual Environment Setup

If you prefer using `virtualenvwrapper`, install and configure it:

```bash
$ pip install virtualenv virtualenvwrapper
```

Add the following to your `~/.bashrc`:

```bash
export WORKON_HOME=$HOME/.virtualenvs
export PROJECT_HOME=~/Desktop/CODE
export VIRTUALENVWRAPPER_PYTHON=/usr/bin/python3
export VIRTUALENVWRAPPER_VIRTUALENV=/usr/local/bin/virtualenv
source /usr/local/bin/virtualenvwrapper.sh
export VIRTUALENVWRAPPER_ENV_BIN_DIR=bin
```

Then source your `.bashrc`:

```bash
$ source ~/.bashrc
$ mkvirtualenv xmastree --system-site-packages
```

---

## my-tree.py - Simple Disco Tree

### Key Features

* Simple, standalone disco mode that cycles LEDs through different hues
* No external dependencies beyond GPIO support
* Perfect for testing your hardware setup
* Runs continuously until interrupted

### Installation

The basic tree requires minimal setup:

```bash
# Ensure GPIO support is installed (see Basic Setup above)
(xmastree) $ python my-tree.py
```

### System Architecture

```mermaid
graph LR
    A[my-tree.py] --> B[RGBXmasTree]
    B --> C[GPIO Pins]
    C --> D[LEDs]
    
    A --> E[Colorzero]
    E --> F[Hue Cycling]
    F --> B
    
    style A fill:#e1f5ff
    style B fill:#fff4e1
    style D fill:#e8f5e9
```

---

## my-voice-tree.py - Cloud-Based Voice Control

### Key Features

* **Voice commands**: Control the tree with natural speech ("christmas tree red", "christmas tree disco", etc.)
* **AWS Transcribe**: Real-time speech-to-text conversion
* **Multiple modes**: Solid colors, disco, phase cycling
* **Audio playback**: Play MP3 files via voice commands
* **Requires internet connectivity** for AWS services

### Installation

#### Prerequisites

1. **VLC** (usually pre-installed on Raspberry Pi):
   ```bash
   (xmastree) $ pip install python-vlc
   ```

2. **Audio Support**:
   ```bash
   $ sudo apt install portaudio19-dev
   (xmastree) $ pip install sounddevice
   ```

   Test audio device detection:
   ```bash
   $ python3 -c "import sounddevice as sd; print(sd.query_devices())"
   ```

3. **AWS Configuration**:

   Create a `local.env` file in the project root with your AWS credentials:
   ```bash
   export WORKING_DIR=/home/pi/Desktop/CODE/raspberrypi-xmastree
   export AWS_ACCESS_KEY_ID=your_access_key_here
   export AWS_SECRET_ACCESS_KEY=your_secret_key_here
   export AWS_DEFAULT_REGION=us-west-2
   ```

   **Note**: The `my-voice-tree.py` script automatically loads `local.env` using python-dotenv, so you don't need to manually source it. However, if you're running commands from the terminal, you may still need to source it for those commands.

   Verify AWS configuration:
   ```bash
   $ aws sts get-caller-identity
   ```

4. **Install AWS Dependencies**:
   ```bash
   (xmastree) $ pip install awscli boto3 awscrt
   (xmastree) $ pip install amazon-transcribe aiofile
   ```

#### Running the Script

The script automatically loads environment variables from `local.env` if present:
```bash
(xmastree) $ python my-voice-tree.py
```

**Note**: If you need to use AWS CLI commands separately, you may still need to source `local.env`:
```bash
$ source local.env
```

### System Architecture

```mermaid
graph TB
    A[my-voice-tree.py] --> B[Microphone]
    B --> C[Audio Stream]
    C --> D[AWS Transcribe]
    D --> E[Speech to Text]
    E --> F[Command Parser]
    F --> G[State Manager]
    
    G --> H[LED Controller]
    H --> I[RGBXmasTree]
    I --> J[GPIO/LEDs]
    
    G --> K[Audio Controller]
    K --> L{Audio Type}
    L -->|speak| M[VLC MP3 Player]
    L -->|generate| M
    
    style A fill:#e1f5ff
    style D fill:#fff4e1
    style N fill:#fff4e1
    style I fill:#e8f5e9
    style M fill:#f3e5f5
```

### Supported Commands

* **Colors**: `christmas tree red|green|blue|yellow|orange|purple|white|pink|brown|black`
* **Modes**: `christmas tree disco|phase`
* **Audio**: `christmas tree speak` (plays `speech.mp3` file)
* **Audio**: `christmas tree generate` (generates speech using default text)
* **Music**: `christmas tree sing` (plays configured song)

---

## offline_voice_tree.py - Offline Voice Control

### Key Features

* **Fully offline**: No internet connection required for core functionality
* **Vosk speech recognition**: On-device speech-to-text using local models
* **Flexible TTS**: Text-to-speech using pyttsx3 (espeak-ng) or Piper TTS (high-quality neural TTS)
* **Dual LLM provider support** (optional): Dynamic joke and flattery generation via GreenPT API (cloud) or Ollama (local) with session-based repetition avoidance
* **Privacy-focused AI**: Choose between cloud LLM (GreenPT) or fully local LLM (Ollama) via `--llm-provider` argument
* **Same command set**: Compatible with `my-voice-tree.py` commands
* **Thread-based architecture**: Separate threads for voice recognition, LED control, and audio
* **Command-line options**: Choose TTS engine via `--tts-engine` and LLM provider via `--llm-provider` arguments
* **Graceful shutdown**: Handles CTRL-C cleanly without crashes

### Installation

#### Prerequisites

1. **VLC** (usually pre-installed):
   ```bash
   (xmastree) $ pip install python-vlc
   ```

2. **Audio Support**:
   ```bash
   $ sudo apt install portaudio19-dev
   (xmastree) $ pip install sounddevice
   ```

3. **Vosk Speech Recognition**:
   ```bash
   (xmastree) $ pip install vosk
   ```

   Download a Vosk language model (small English model recommended for Raspberry Pi):
   ```bash
   $ cd raspberrypi-xmastree
   $ wget https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
   $ unzip vosk-model-small-en-us-0.15.zip
   $ mv vosk-model-small-en-us-0.15 model
   ```

   Or set a custom path via environment variable:
   ```bash
   export VOSK_MODEL_PATH=/path/to/your/model
   ```

4. **Text-to-Speech Support**:
   ```bash
   (xmastree) $ pip install pyttsx3
   $ sudo apt install espeak-ng
   ```
   
   **Optional - Piper TTS** (for higher quality speech):
   See [INSTALL_PIPER.md](docs/INSTALL_PIPER.md) for detailed installation instructions.
   Piper TTS provides neural TTS with much better quality than espeak-ng.

5. **HTTP Client** (for joke and flatter commands):
   ```bash
   (xmastree) $ pip install requests python-dotenv
   ```

#### Running the Script

**Basic usage** (auto-detects TTS engine):
```bash
(xmastree) $ python offline_voice_tree.py
```

**With TTS engine selection**:
```bash
# Force Piper TTS (requires PIPER_MODEL_PATH environment variable)
(xmastree) $ python offline_voice_tree.py --tts-engine piper

# Force pyttsx3 (espeak-ng backend)
(xmastree) $ python offline_voice_tree.py --tts-engine pyttsx3

# Auto-detect (default - prefers Piper if available)
(xmastree) $ python offline_voice_tree.py --tts-engine auto
```

**With LLM provider selection**:
```bash
# Use GreenPT cloud API (default)
(xmastree) $ python offline_voice_tree.py --llm-provider greenpt

# Use local Ollama (requires Ollama running)
(xmastree) $ python offline_voice_tree.py --llm-provider ollama

# Combine TTS and LLM selections
(xmastree) $ python offline_voice_tree.py --tts-engine piper --llm-provider ollama
```

**Show help**:
```bash
(xmastree) $ python offline_voice_tree.py --help
```

The script will automatically detect and use the ReSpeaker microphone if available, or fall back to the default input device. It also automatically extracts the ALSA card number from the device name and uses it for audio playback, ensuring MP3 files play through the ReSpeaker's audio output.

### System Architecture

```mermaid
graph TB
    A[offline_voice_tree.py] --> B[Main Thread]
    B --> C[VoiceRecognizer Thread]
    B --> D[XmasTreeController Thread]
    B --> E[AudioController Thread]
    
    C --> F[Microphone]
    F --> G[Audio Stream]
    G --> H[Vosk Model]
    H --> I[Speech Recognition]
    I --> J[Command Parser]
    J --> K[Shared State]
    
    D --> K
    K --> L[Mode Changes]
    L --> M[RGBXmasTree]
    M --> N[GPIO/LEDs]
    
    E --> K
    K --> O{Audio Event}
    O -->|speak| P[VLC MP3 Player]
    O -->|generate| P
    O -->|sing| P
    
    style A fill:#e1f5ff
    style H fill:#fff4e1
    style M fill:#e8f5e9
    style Q fill:#f3e5f5
    style K fill:#ffe0b2
```

### Thread Architecture

The script uses three cooperative threads:

1. **VoiceRecognizer**: Continuously listens to the microphone, processes audio through Vosk, and updates shared state when commands are recognized.
2. **XmasTreeController**: Monitors shared state and updates LED colors/modes accordingly. Handles disco, phase, and solid color modes.
3. **AudioController**: Responds to audio events (speak, generate, sing) and manages TTS and MP3 playback. During audio playback, LEDs are turned off (idle mode) and restored to the previous mode when playback completes.

All threads share a `State` object for coordination and use `threading.Event` for signaling.

### Supported Commands

* **Colors**: `christmas tree red|green|blue|yellow|orange|purple|white|pink|brown|black`
* **Modes**:
  * `christmas tree disco` - Random color cycling
  * `christmas tree phase` - Synchronized hue cycling
  * `christmas tree gb` - Display Union Jack flag pattern
* **Audio**: `christmas tree speak` (plays `speech.mp3` file)
* **Audio**: `christmas tree generate` (generates speech using selected TTS engine)
* **Music**: `christmas tree sing` (plays configured song from `08-I-Wish-it-Could-be-Christmas-Everyday.mp3`)
* **AI Commands** (requires GreenPT API or Ollama):
  * `christmas tree joke` (fetches and speaks a family-friendly joke with sparkle LED effect, avoids repetition during session)
  * `christmas tree flatter` (generates and speaks over-the-top praise, avoids repetition during session)

### Audio Playback

The script uses VLC for MP3 playback with ALSA output. It automatically:

* Detects the ReSpeaker device and extracts the ALSA card number from the device name
* Configures VLC to use `plughw:X,0` (where X is the detected card number) for audio output
* Uses the `plughw` plugin which automatically handles sample rate conversion and channel mapping
* Sets playback volume to 50% (adjustable in the `play_mp3` method)

During audio playback (speak, generate, or sing commands), the LEDs are temporarily turned off and restored to the previous mode when playback completes.

### Configuration

You can customize the following paths and settings in the script:

* `SPEECH_MP3_PATH`: Path to MP3 file for "speak" command (default: `speech.mp3`)
* `SING_MP3_PATH`: Path to song file for "sing" command (default: `08-I-Wish-it-Could-be-Christmas-Everyday.mp3`)
* `MODEL_PATH`: Path to Vosk model directory (default: `./model` or `VOSK_MODEL_PATH` env var)

**TTS Engine Configuration**:

The script supports two TTS engines:

1. **pyttsx3** (default, always available):
   - Uses espeak-ng backend
   - Lower quality but no additional setup required
   - Automatically selects best English voice available

2. **Piper TTS** (optional, higher quality):
   - Neural TTS with much better quality
   - Requires installation and model download
   - Set `PIPER_EXECUTABLE_PATH` in `local.env` if piper is in a non-standard location
   - Set `PIPER_MODEL_PATH` in `local.env` or as an environment variable
   - The script automatically loads `local.env` if present
   - The script searches common locations: `/usr/local/bin/piper/piper`, `/usr/local/bin/piper`, `/usr/bin/piper`, `~/.local/bin/piper`
   
   **Voice Models Available:**
   - **US English**: `en_US-lessac-medium` (default), `en_US-lessac-high`, `en_US-joe-medium`
   - **British English**: 
     - `en_GB-aru-medium` - Standard British English (female, recommended)
     - `en_GB-alba-medium` - Scottish accent (female)
     - `en_GB-cori-medium` - British English (female)
     - `northern_english_male` - Northern English (male)
   - Browse all available voices at: https://huggingface.co/rhasspy/piper-voices/tree/v1.0.0
   
   **To use a British English voice (standard English accent):**
   ```bash
   # Download British English voice - Aru (standard English, not Scottish)
   mkdir -p ~/.local/share/piper/models
   cd ~/.local/share/piper/models
   wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/aru/medium/en_GB-aru-medium.onnx
   wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/aru/medium/en_GB-aru-medium.onnx.json
   
   # Add to local.env:
   export PIPER_MODEL_PATH="$HOME/.local/share/piper/models/en_GB-aru-medium.onnx"
   ```

**Environment Variable Loading**:

All Python scripts (`offline_voice_tree.py`, `greenpt.py`, `ollama.py`) automatically load environment variables from a `local.env` file in the project root using python-dotenv. This means you can create a single `local.env` file with all your configuration:

```bash
# Example local.env file

# Vosk speech recognition
export VOSK_MODEL_PATH="./model"
export VOSK_MODEL_NAME="vosk-model-small-en-us-0.15"  # Optional: override displayed model name

# Piper TTS (optional, for high-quality neural TTS)
export PIPER_EXECUTABLE_PATH="/usr/local/bin/piper/piper"  # Optional: if piper is in non-standard location
export PIPER_MODEL_PATH="$HOME/.local/share/piper/models/en_US-lessac-medium.onnx"

# GreenPT API (cloud LLM for jokes/flattery)
export GREENPT_API_KEY="your_api_key_here"
export GREENPT_MODEL_ID="gemma-3-27b-it"

# Ollama (local LLM for jokes/flattery)
export OLLAMA_API_BASE_URL="http://localhost:11434"
export OLLAMA_MODEL_ID="gemma2:2b"

# Audio playback
export VLC_VOLUME="75"  # VLC volume percentage (0-100, default: 75)

# Development/testing
export JOKE_TEXT="Why did the Christmas tree go to the barber? It needed a trim!"  # Optional: hardcode joke for testing
```

**Note**: Existing environment variables take precedence over values in `local.env` (override=False), so you can still override values via system environment variables if needed.

**LLM Provider Configuration** (optional, for joke and flatter commands):

The script supports two LLM providers for AI-powered jokes and flattery:

#### Option 1: GreenPT (Cloud LLM)

The `greenpt.py` module provides cloud-based AI content generation via the GreenPT API:

1. Create a `local.env` file in the project root (or set environment variables):
   ```bash
   export GREENPT_API_BASE_URL="https://api.greenpt.ai/v1"
   export GREENPT_API_KEY="your_api_key_here"
   export GREENPT_MODEL_ID="gemma-3-27b-it"  # optional, defaults to gemma-3-27b-it
   ```

2. The `greenpt.py` module automatically loads `local.env` if present (no need to source it).

3. Run the script with GreenPT (default):
   ```bash
   (xmastree) $ python offline_voice_tree.py --llm-provider greenpt
   ```

**Features of GreenPT**:
- Access to large, capable cloud LLM models
- No local compute required
- Requires internet connectivity and API key
- May incur API costs

#### Option 2: Ollama (Local LLM)

The `ollama.py` module provides fully local AI content generation using Ollama:

1. Install Ollama on your Raspberry Pi:
   ```bash
   # Download and install Ollama
   curl -fsSL https://ollama.com/install.sh | sh
   ```

2. Pull a model (smaller models recommended for Raspberry Pi):
   ```bash
   # Recommended: LLaMA 3.2 3B model (suitable for Raspberry Pi)
   ollama pull llama3.2:3b

   # Alternative: Smaller Gemma 2B model
   ollama pull gemma:2b
   ```

3. Start the Ollama server:
   ```bash
   ollama serve
   ```

4. (Optional) Configure in `local.env` file (automatically loaded):
   ```bash
   export OLLAMA_API_BASE_URL="http://localhost:11434"  # default
   export OLLAMA_MODEL_ID="gemma2:2b"  # default, set to your preferred model
   ```

   **Note**: The `ollama.py` module automatically loads `local.env` if present. You can also set these as system environment variables if preferred.

5. Run the script with Ollama:
   ```bash
   (xmastree) $ python offline_voice_tree.py --llm-provider ollama
   ```

**Features of Ollama**:
- Fully local, offline AI inference
- Complete privacy - no data leaves your device
- No API costs
- Requires local compute (2-8GB model + RAM)
- Slower inference on Raspberry Pi

#### Common Features

Both providers support:
- **Session-based repetition avoidance**: Jokes and flattery are tracked during the session to ensure variety
- **Automatic model management**: Selected model is persisted across sessions
- **Graceful degradation**: If unavailable, commands print a warning and continue operation
- **Configurable prompts**: Randomized prompts ensure diverse content generation

If no LLM provider is configured, the joke and flatter commands will print a warning and skip execution. All other commands continue to work normally.

---

## AI Acceleration with the Hailo-10H (hailo_chat.py)

[`hailo_chat.py`](hailo_chat.py) is a small command-line chat client and reusable Python client for running LLMs on a Raspberry Pi 5 with the **AI HAT+ 2 (Hailo-10H)** accelerator. It talks to the `hailo-ollama` server, which serves Hailo-compiled (`.hef`) models through an Ollama-style HTTP API. It uses only the Python standard library, so there is nothing to `pip install`.

### Key Features
- Streams responses token by token, in one-shot or interactive mode
- Lists and downloads models from the Hailo model zoo (`--list`, `--pull`)
- Optional timing stats: time to first token and total time (`--stats`)
- `HailoClient` class that other scripts can import, such as the voice tree

### Installation

1. Install the Hailo-10H runtime (from the Raspberry Pi apt archive) and the GenAI model zoo package, downloaded separately from Hailo, which provides the `hailo-ollama` server:
   ```bash
   sudo apt install hailo-h10-all
   sudo apt install ./hailo_gen_ai_model_zoo_5.1.1_arm64.deb
   ```

2. Start the server (it listens on port 8000):
   ```bash
   hailo-ollama
   ```

3. List the available models and download one:
   ```bash
   python hailo_chat.py --list
   python hailo_chat.py --pull qwen2:1.5b
   ```
   Models are large (`qwen2:1.5b` is about 1.7GB, and `llama3.2:3b` is bigger) and are saved under `/usr/share/hailo-ollama/models/`. A wired Ethernet connection is strongly recommended. A weak Wi-Fi link can make the download take hours.

### Usage

```bash
# One-shot prompt
python hailo_chat.py "Tell me a Christmas joke"

# Interactive chat (commands: /reset, /model <name>, /quit)
python hailo_chat.py

# Choose a model and system prompt, and show timing stats
python hailo_chat.py -m qwen2:1.5b -s "You are a festive Christmas tree." --stats
```

Available models: `qwen2:1.5b` (default and fastest), `qwen2.5-instruct:1.5b`, `qwen2.5-coder:1.5b`, `deepseek_r1_distill_qwen:1.5b` and `llama3.2:3b`.

The first request after the server starts takes around 10 seconds while the model loads onto the accelerator. After that, `qwen2:1.5b` returns its first token in about 0.3 seconds.

### Reuse from Python

```python
from hailo_chat import HailoClient

client = HailoClient()  # defaults: http://localhost:8000, qwen2:1.5b
for chunk in client.chat_stream([{"role": "user", "content": "Hi"}]):
    print(chunk, end="", flush=True)

# keep_alive controls how long hailo-ollama keeps the model on the Hailo after
# the reply: -1 keeps it loaded (fast replies), 0 unloads it straight away
# (frees the accelerator for another program).
reply = client.chat([{"role": "user", "content": "Hi"}], keep_alive=-1)
```

---

## On-Device Speech with Moonshine (moonshine_chat.py)

[`moonshine_chat.py`](moonshine_chat.py) provides offline **speech-to-text** and **text-to-speech** using [Moonshine](https://github.com/moonshine-ai/moonshine). It's a reusable module plus a CLI for testing it. Everything runs on the Raspberry Pi with no internet connection, once the models have been downloaded.

Compared with the current offline stack (Vosk and Piper/pyttsx3):
- **Speech-to-text captures free speech.** Vosk is restricted to a fixed grammar. Moonshine shows text while you are still speaking and returns each finished line, so what was said can be passed to an LLM such as [`hailo_chat.py`](hailo_chat.py).
- **Text-to-speech includes the Piper voices**, plus Kokoro and ZipVoice voices, one of which is `kokoro_am_santa`.
- **Both use the ReSpeaker automatically** for microphone and speaker when it's connected, and fall back to the system default otherwise.

### Key Features
- `MoonshineListener`: streams speech from the microphone as finished lines of text, with `mute()` so the tree doesn't transcribe its own voice
- `MoonshineSpeaker`: speaks text through the ReSpeaker, or saves it to a WAV file
- CLI for checking both, including an `--echo` mode that repeats back whatever you say

### Installation

```bash
(xmastree) $ pip install moonshine-voice
```

The first use of each speech model or voice downloads it to `~/.cache/moonshine_voice`, which takes a few seconds. Later runs load it from the cache in under a second.

### Testing it

```bash
# 1. Check the ReSpeaker is detected for both input and output
python moonshine_chat.py --list-devices

# 2. Speech-to-text from a bundled sample file (no microphone needed)
python moonshine_chat.py --file sample

# 3. Text-to-speech through the speaker
python moonshine_chat.py --say "Merry Christmas! I am your talking Christmas tree."
python moonshine_chat.py --say "Ho ho ho! Have you been good this year?" -v kokoro_am_santa

# 4. Live speech-to-text: speak and watch the text appear (CTRL-C to stop)
python moonshine_chat.py

# 5. Full round trip: it repeats back each sentence you say (stops after 60s)
python moonshine_chat.py --echo -t 60
```

Other options:
- `-m tiny-streaming` / `small-streaming` / `medium-streaming` chooses the speech-to-text model
- `--once` prints one finished line and exits
- `-v <voice>`, `--speed 1.2` and `--volume 0.5` choose the voice, how fast it speaks and how loud (1.0 is normal)
- `--say "..." --wav out.wav` saves the speech instead of playing it
- `--list-voices` lists the voices
- `-d` / `-o` choose the input and output devices

### Performance on a Raspberry Pi 5

Speech-to-text, measured on a 10-second sample:

| Model | Transcription time ÷ audio length | Delay after speech ends (live) |
|---|---|---|
| `tiny-streaming` | 0.11 | ~110–180 ms |
| `small-streaming` (default) | 0.25 | ~230–440 ms |
| `medium-streaming` | 0.34 | ~340–640 ms |

Text-to-speech:

| Voice family | Synthesis time ÷ speech length | Notes |
|---|---|---|
| `piper_*` (default `piper_en_US-lessac-medium`) | ~0.14 | Fast and clear |
| `kokoro_*` (e.g. `kokoro_am_santa`) | ~0.9 | More natural, but expect a pause before long replies |
| `zipvoice_*` | ~2.9 | Too slow for live replies |

Transcripts differ in capitalisation and punctuation ("Christmas Tree Red", "christmas tree red."). Lowercase them and strip punctuation before matching commands.

The ReSpeaker cancels echoes of its own playback, so its microphone barely picks up the tree's voice. That's helpful for a voice assistant, but it means you can't test speech-to-text by playing audio through the ReSpeaker's own speaker. Speak to it yourself, or use `--file`.

### Reuse from Python

```python
from moonshine_chat import MoonshineListener, MoonshineSpeaker

with MoonshineSpeaker() as mouth, MoonshineListener() as ear:
    for text in ear.lines():          # blocks; yields each finished line
        ear.mute(True)                # don't transcribe our own voice
        mouth.say(f"You said: {text}")
        ear.clear()
        ear.mute(False)
```

---

## vision_voice_tree.py - AI HAT+ 2, Moonshine and Camera

[`vision_voice_tree.py`](vision_voice_tree.py) combines [`moonshine_chat.py`](moonshine_chat.py), [`hailo_chat.py`](hailo_chat.py) and the camera into one tree. It builds on `offline_voice_tree.py` and reuses its LED animations, so the light modes look the same.

### Key Features
- **It only takes requests from people it knows.** When the camera recognises a face that has a name, the tree starts *listening to* that person, and stops when they leave (5 s with nobody in view). Anyone else is ignored. If a stranger says "christmas tree ...", the tree politely asks them to come and say hello to the camera. "stop" works for everyone. `--no-gate` switches this off: then anyone can give commands, but only after "christmas tree", as in `offline_voice_tree.py`. Without the camera the tree works that way automatically.
- **Talk to it naturally.** A recognised person doesn't need to say "christmas tree". "change colour to red", "make it go disco", "lights off", "show me the Union Jack" and "tell me a joke" all work. [`tree_intents.py`](tree_intents.py) finds the command in what was said. Everyday chat is ignored: a colour word only counts with a sign that it's a request ("make it red", "red please"), so "I like your red jumper" does nothing. Requests the rules can't place ("make it look like a fire engine", "can you make it the colour of the sea") go to the LLM, which picks a command or says it isn't one. The small LLM gets many of these wrong; the [LLM evals](#0-automated-tests-and-llm-evals) measure how often. The original "christmas tree <command>" phrases still work, and `generate` speaks whatever follows it: "christmas tree generate merry christmas everyone".
- **It asks new people their name.** A new face is greeted with "Hello! I don't think we've met. Merry Christmas! May I ask what your name is?". For 8 s after asking, the tree takes the next thing it hears as the answer, without the wake word: "Sarah", "I'm Sarah" or "my name is Mary Jane and ...". If it doesn't catch a name it asks once more. The name is saved against that face, the tree replies "Lovely to meet you, Sarah!", and Sarah can give commands straight away and on every later visit. Faces it remembers but has no name for are asked again on their next visit.
- **Ask it questions.** "why is the sky blue?" and "christmas tree, you look lovely today" go to `qwen2.5-instruct:1.5b` on the Hailo, which answers in a sentence or three and addresses you by name. For 12 s after an answer, anything you say counts as a follow-up, even when it isn't phrased as a question ("tell me more", "the headlines"), and the LLM sees your last three exchanges. If a reply takes longer than 1.2 s, the tree says "Hmm, let me think." while it works. Quick replies get no filler.
- **Plays Spotify (optional).** "play Fairytale of New York" plays it on the tree's speaker. The Pi is a Spotify Connect speaker running Spotify Soloist, and [`spotify_player.py`](spotify_player.py) controls it (setup in [INSTALL_SPOTIFY.md](docs/INSTALL_SPOTIFY.md); needs Premium and internet). The tree says only "Playing Fairytale of New York by The Pogues." and the lights sparkle. "can you play ...", "please play ...", "put on ...", "I'd like to hear ..." and "... on Spotify" work too, even after a misheard greeting ("Hightree, please play ..."). If you pause after "I'd like you to play", the next thing you say is taken as the title. Speech recognition often mangles titles and names, so the search looks at both tracks and albums and picks the closest ("omadon by michael field" finds Ommadawn by Mike Oldfield). Gibberish still plays Spotify's nearest match. "play some Christmas music" or just "play" plays a Christmas hits playlist. "stop" pauses it. Without Spotify set up, "play ..." sings the built-in song instead.
- **Honest about what it can't know.** The LLM runs offline, so it can't know the news or the weather, and a small model will happily make them up. Those questions get a friendly "I don't have an internet connection" instead. The time, the date and "how many sleeps until Christmas?" are answered from the Pi's clock, instantly.
- **Jokes from a joke bank.** `joke` tells one of 38 proven Christmas puns, instantly, and tells every one before any repeats. `qwen2:1.5b` turned out to be poor at jokes: it gets the question-and-punchline shape right, but the wordplay is missing ("What do you call a mistletoe that has been kissed? A kissy!"). Better prompting fixed the shape but not the humour. `--jokes llm` still asks the LLM, showing it 6 bank jokes as examples each time and telling a bank joke if the reply isn't a usable joke. `--jokes mix` asks the LLM about a quarter of the time.
- **LLM on the Hailo-10H.** Questions, `flatter` and vague requests use `qwen2.5-instruct:1.5b` through `hailo-ollama` (it replaced `qwen2:1.5b`, which understood fewer than half as many vague requests in the [LLM evals](#0-automated-tests-and-llm-evals); `--llm-model qwen2:1.5b` goes back), which the script starts if it isn't already running. The tree loads the model at startup and keeps it loaded, so replies take 1–5 s depending on length. If the LLM can't be reached, the tree says a built-in line instead.
- **Speech on the CPU with Moonshine.** Speech-to-text uses `small-streaming`, and text-to-speech uses the Piper voice `piper_en_US-lessac-medium`. Vosk, pyttsx3 and a separate Piper install aren't needed.
- **Voice can interrupt the tree.** "stop" (or "be quiet", "shush", "enough") stops the song, a Spotify track, speech or a slow answer. **During music** (the song, Spotify or `speak`), colours, disco, phase and the Union Jack change the lights without stopping the music and without "christmas tree": "turn blue" just turns the tree blue. Any other command needs "christmas tree" first, and stops the music before it runs ("christmas tree tell me a joke"), so lyrics can't run anything else. "Lower the volume", "turn it up", "quieter" or "set the volume to 40" change the volume without stopping the music, 15 points at a time and never below 10%. This is the desktop volume, so it applies to the tree's voice too and stays where you leave it. "Pause", "please pause" and "can you stop the music" work like "stop". While the tree is speaking, only "stop" and volume requests work. The mic stays on throughout, and the ReSpeaker's echo cancellation keeps most of the tree's own audio out of it.
- **Camera-triggered disco.** NanoDet-Plus, a small person detector from OpenCV's model collection, runs on the CPU twice a second, about 150 ms of CPU per check. When a person comes into view the tree switches to disco. It spots people from any side, including from behind, which face detection can't. A voice command given while someone is still in view isn't overridden, and a new arrival triggers disco again.
- **Face recognition and greetings.** Twice a second while someone is in view (every 2 s otherwise, and at once when someone arrives), the CPU looks for faces with OpenCV's YuNet and identifies them with SFace. The Hailo face models that are installed only run on the older Hailo-8L. When someone turns up after more than 60 s away, the tree says hello: "Hello again, Mal!", or asks their name if it doesn't know it. Whenever it starts listening to someone, it flashes white for half a second, and someone back within the 60 s gets a short "Hi again, Mal." (at most every 15 s, and not over music), so you can tell it's ready.
  - **"my name is Mal"** renames the person the tree is listening to, for example to fix a misheard name. Outside a session it can only name a face seen in the last 30 s that has no name yet, so nobody can rename someone else.
  - **"forget me"** deletes the face of the person the tree is listening to.

  Recognition keeps learning: confident sightings add new views of a face (up to 10), and once it has 10 it replaces the oldest learned view every 10 minutes at most, so it adapts to evening light. It is still careful, so one person isn't saved twice and nobody is greeted by the wrong name. A close call between two known faces gets a plain "Hello there!". A face that's neither clearly known nor clearly new waits for a clearer view. Faces too small to recognise reliably (far away, or in photos) are ignored. Each name is logged with exactly what was heard, so a misheard name is easy to spot. The thresholds are in [3b. Faces and names](#3b-faces-and-names). Face recognition decides who the tree listens to; it isn't security. A photo or a lookalike could get in.

  Faces are kept in `faces.json` as SFace fingerprints (128 numbers each), not photos. The file is in `.gitignore`. Delete it to forget everyone. The person and face models (about 43 MB) download to `vision_models/` the first time the tree runs.
- **The desktop volume control works.** The tree plays speech and music through PipeWire, the Pi's audio system, so the desktop volume slider sets the overall level. `--volume` (music) and `--voice-volume` (speech) set levels relative to it. The microphone is still read straight from the ReSpeaker, which keeps its echo cancellation. Without PipeWire (for example when started as root at boot), the tree plays straight to the ReSpeaker instead. See [the volume slider stuck at 100%](#the-desktop-volume-slider-is-stuck-at-100) if the slider doesn't move.
- **It ignores its own voice.** A line heard within 1.5 s of the tree finishing speaking is ignored if most of its words match what the tree just said. That stops the tree's "What's your name?" being taken as someone's answer, while a quick reply from you still gets through.
- **It updates itself.** A watcher checks the source files every 2 s. A change to `tree_intents.py` (the rules for commands, names and local answers) is reloaded in place, with no interruption. A change to any other script makes the tree shut down cleanly and restart itself with the same arguments, which takes about a minute while Moonshine and the camera reload. `hailo-ollama` keeps running, so the LLM stays loaded. A file that doesn't compile is ignored until it's fixed. `--no-hot-update` turns this off.
- **Clean audio capture.** The LEDs are driven by [`led_server.py`](led_server.py), a separate process. Sending LED frames from inside the tree held Python's global lock most of the time, so the microphone's audio arrived late and was dropped ("input overflow"), which garbled speech recognition. See [CPU use](#cpu-use).
- **Everything is logged.** Each line has a timestamp and a tag:
  ```
  22:04:03 [camera] a person appeared (confidence 0.80)
  22:04:03 [mode  ] red -> disco (camera: person appeared)
  22:04:04 [face  ] recognised Mal (similarity 0.82, visit 3)
  22:04:04 [session] listening to Mal (no need to say 'christmas tree')
  22:04:04 [audio ] saying: Hello again, Mal!
  22:04:12 [voice ] heard "Change colour to red, please.", command: red (from Mal)
  22:04:12 [mode  ] disco -> red (voice: red)
  22:04:20 [voice ] heard "Why is the sky blue?", command: ask "why is the sky blue" (from Mal)
  22:04:21 [audio ] saying: Hmm, let me think.
  22:04:24 [llm   ] reply in 3.1s: Sunlight is scattered by the air, and blue light scatters the most!
  22:05:02 [voice ] heard "Tell me a joke.", command: joke (from Mal)
  22:05:02 [joke  ] from the joke bank (38 jokes)
  22:05:20 [voice ] heard "Please play fairy tale of New York.", command: spotify "fairy tale of new york" (from Mal)
  22:05:20 [audio ] saying: Playing Fairytale of New York by The Pogues.
  22:05:22 [spotify] playing Fairytale of New York by The Pogues
  22:05:31 [voice ] heard "Turn blue.", command: blue (from Mal)
  22:05:31 [mode  ] sparkle -> blue (voice: blue)
  22:05:35 [voice ] heard "Stop.", command: stop
  22:05:35 [spotify] paused
  22:05:40 [camera] nobody in view for 5s, person left
  22:05:40 [session] stopped listening to Mal (they left)
  ```

### System Architecture

How the main pieces fit together. The detailed version, with processes, threads and fallback paths, is in [ARCHITECTURE_VISION.md](docs/ARCHITECTURE_VISION.md).

```mermaid
flowchart TB
    mic(["Microphone<br/>(ReSpeaker)"])
    cam(["Camera"])

    subgraph cpu["Raspberry Pi 5 CPU"]
        stt["Speech to text<br/>Moonshine"]
        vision["People and faces<br/>NanoDet-Plus,<br/>YuNet, SFace"]
        rules["Tree logic<br/>simple rules first"]
        tts["Text to speech<br/>Moonshine"]
        pw["Audio output<br/>PipeWire"]
        led["LED process"]
    end

    subgraph hat["AI HAT+ 2 (Hailo-10H)"]
        llm["Local LLM<br/>Qwen2.5 1.5b<br/>via hailo-ollama"]
    end

    subgraph net["Internet"]
        spotify["Spotify"]
    end

    spk(["Speaker"])
    lights(["Tree LEDs"])

    mic --> stt
    cam --> vision
    stt -- "what was said" --> rules
    vision -- "who is there" --> rules
    vision -- "disco on arrival" --> led
    rules <-- "questions,<br/>vague requests" --> llm
    rules -- "play a song" ---> spotify
    rules -- "answers, jokes,<br/>greetings" --> tts
    rules -- "colours, modes" --> led
    tts ---> pw
    spotify -- "music" --> pw
    pw --> spk
    led --> lights

    classDef io fill:#ffffff,stroke:#334155,stroke-width:2px,color:#0f172a
    classDef cpuN fill:#dcefe3,stroke:#2f7d4f,stroke-width:2px,color:#0f172a
    classDef hatN fill:#fde2dd,stroke:#c0392b,stroke-width:2px,color:#0f172a
    classDef netN fill:#e3e8f4,stroke:#4a5f94,stroke-width:2px,color:#0f172a
    class mic,cam,spk,lights io
    class stt,vision,rules,tts,pw,led cpuN
    class llm hatN
    class spotify netN
    style cpu fill:#f4faf6,stroke:#2f7d4f,color:#0f172a
    style hat fill:#fff6f4,stroke:#c0392b,color:#0f172a
    style net fill:#f5f7fc,stroke:#4a5f94,color:#0f172a
```

### Installation

1. Set up the AI HAT+ 2 and `hailo-ollama` as described in [AI Acceleration with the Hailo-10H](#ai-acceleration-with-the-hailo-10h-hailo_chatpy), and download the tree's model (2.4 GB): `python hailo_chat.py --pull qwen2.5-instruct:1.5b`.
2. Install Moonshine as described in [On-Device Speech with Moonshine](#on-device-speech-with-moonshine-moonshine_chatpy).
3. Connect and test the camera as described in [Setting up the Camera Module 3](#setting-up-the-camera-module-3). `picamera2` comes with Raspberry Pi OS. The virtualenv picks it up because it was created with `--system-site-packages`.
4. Optional: make the Pi a Spotify Connect speaker with Spotify's official Soloist client, and control it with [`spotify_player.py`](spotify_player.py), as described in [INSTALL_SPOTIFY.md](docs/INSTALL_SPOTIFY.md). It needs Spotify Premium and internet. The tree picks it up automatically: the startup summary shows `Spotify : logged in, speaker 'Christmas Tree'`, or `off (...)` with the reason.

### Setting up the Camera Module 3

**Connecting it**

1. Shut the Pi down fully (`sudo poweroff`, then unplug it). Plugging the cable in while the Pi is powered can damage the camera. The Pi also only looks for cameras when it starts up.
2. Use the Pi 5 camera cable. The narrow 22-pin end goes in the Pi and the wide 15-pin end goes in the camera.
3. At the Pi end, either CAM/DISP port works. Lift the latch and push the cable in square, with its **gold contacts facing the HDMI ports**. Then press the latch down.
4. At the camera end, the contacts face the camera's circuit board. This latch often works loose, so check it too.
5. Power on. No changes to `/boot/firmware/config.txt` are needed: the default `camera_auto_detect=1` finds the camera at boot.

**Testing it**

```bash
rpicam-hello --list-cameras                                 # should list: 0 : imx708 [4608x2592 10-bit RGGB]
rpicam-still -n -t 2000 -o test.jpg                         # take a photo
rpicam-hello -t 0                                           # live preview on the desktop
python3 -c "from picamera2 import Picamera2; p = Picamera2(); p.start(); p.capture_file('picam2.jpg'); p.stop()"
```

The Camera Module 3 has autofocus. In `picamera2`, `p.set_controls({"AfMode": 2})` turns on continuous autofocus. The metadata then reports `AfState 2` once it has focused.

**If it says "No cameras available!"**

This almost always means the Pi can't reach the camera through the cable. When that happens at boot, the `imx708` driver isn't loaded at all (`lsmod | grep imx708` prints nothing). In our setup, reseating the cable fixed it. If reseating doesn't help, force the driver so that its error messages show what's wrong:

1. Back up `/boot/firmware/config.txt`. Then set `camera_auto_detect=0` and add these two lines at the end, to try both ports:
   ```
   dtoverlay=imx708,cam0
   dtoverlay=imx708
   ```
2. Reboot, then run `sudo dmesg | grep -E "imx708|dw9807"`.
   - **`failed to read chip id 708, with error -5`** (with `dw9807 ... -121` from the autofocus motor) on one port means no camera answered on that port. If both ports show it, check the cable, which way round it is, and the camera itself. If only the empty port shows it, ignore it.
   - **`found subdevice ... imx708`** without that error, and `imx708` listed by `rpicam-hello --list-cameras`, means the camera is working.
3. Once the camera works, restore the backup so auto-detect is back on.

### Where the vision models run: AI Camera vs Hailo-10H

There are three places a camera's AI model can run on a Raspberry Pi. This project now runs all its vision models on the CPU:

| | **Raspberry Pi AI Camera** (Sony IMX500) | **Camera Module 3 + Hailo-10H** (AI HAT+ 2) | **Camera Module 3 + CPU** |
|---|---|---|---|
| Where the model runs | On a small accelerator built into the camera's sensor | On the Hailo-10H accelerator, over PCIe | On the Pi's four Arm cores |
| What reaches the Pi | Frames plus finished results (boxes, labels) | Raw frames. The Pi sends them to the Hailo and reads back the results. | Raw frames |
| Size of models it can run | Small (about 8 MB of memory): MobileNet SSD, small YOLO, pose | Large: YOLOv8m at 640×640, pose, segmentation, and LLMs such as `qwen2:1.5b` | Anything, but slowly |
| Model format | IMX500 `.rpk` (converted with Sony's tools) | Hailo `.hef` (Hailo's Dataflow Compiler) | ONNX, TFLite, OpenCV and others |
| Load on the Pi's CPU | Almost none | Light: grabbing frames and moving the results around | Heavy |
| Works with | Any Pi, including a Pi Zero | Pi 5 only | Any Pi |
| **In this project** | Not used. We have a Camera Module 3, which is an ordinary camera. | Not used for vision. The Hailo runs only the LLM. (An earlier version ran YOLOv8m person detection here, about 26 ms per frame.) | **Person detection:** NanoDet-Plus, twice a second. It triggers disco. **Face recognition:** OpenCV YuNet + SFace, twice a second while someone is in view. It powers the greetings. Together they use roughly 0.4–0.6 of one core. |

**Why the work is split like this:**

- **The Hailo is kept for the LLM.** The Hailo-10H serves one process at a time, and `hailo-ollama` needs it. Person detection used to share it by handing it back and forth (see [Why the camera moved off the Hailo](#why-the-camera-moved-off-the-hailo)). Now only `hailo-ollama` uses it, so the LLM stays loaded and replies take 2–3 s.
- **The vision models are small enough for the CPU.** NanoDet-Plus and a face check each cost about 150 ms of CPU, single-threaded. (YOLOX-s, a larger detector, took several times longer.) Moonshine speech-to-text needs about 3 of the 4 cores while you speak, so the camera checks at modest rates, and OpenCV runs single-threaded: its default thread pool cost about 40% more CPU per check.
- **Face models for the Hailo-10H exist but aren't used.** The face models installed with Raspberry Pi OS (`scrfd_2.5g_h8l`, `yolov5s_personface_h8l`) only run on the older Hailo-8L. Hailo's model zoo does publish Hailo-10H builds (`scrfd_2.5g`, `arcface_mobilefacenet`, including v5.1.0 builds for HailoRT 5.1), but running them would mean sharing the Hailo again.
- **An AI Camera would take vision work off the Pi entirely.** Person detection would run on the sensor. Switching would mean swapping the camera and porting the detector to the IMX500's `.rpk` models.

### Usage

```bash
source ~/.virtualenvs/xmastree/bin/activate
python vision_voice_tree.py                          # voice + camera + LLM
python vision_voice_tree.py -v                       # also log people and face checks as they happen
python vision_voice_tree.py --no-camera              # voice and LLM only
python vision_voice_tree.py --confidence 0.6 --absent-seconds 10
python vision_voice_tree.py --voice kokoro_am_santa  # a different Moonshine voice
```

| Option | Default | Meaning |
|---|---|---|
| `-m`, `--stt-model` | `small-streaming` | Moonshine speech-to-text model |
| `--voice`, `--speed` | `piper_en_US-lessac-medium` | Moonshine voice and speed |
| `--volume` | `$VLC_VOLUME`, else `75` | Music volume for `sing` and `speak`, 0–100, relative to the desktop volume. `local.env` may set `VLC_VOLUME`. |
| `--voice-volume` | `100` | Speaking voice volume (`generate`, `joke`, `flatter`, greetings), 0–100 |
| `--audio-out` | `auto` | `auto` plays through PipeWire when it's running and its default output is the ReSpeaker, so the desktop volume applies. Otherwise it plays straight to the ReSpeaker. `pipewire` insists on PipeWire; `direct` always plays straight to the ReSpeaker. |
| `--llm-model`, `--llm-host` | `qwen2.5-instruct:1.5b`, `http://localhost:8000` | `hailo-ollama` model and server |
| `--no-llm-autostart` | off | Don't start `hailo-ollama` automatically |
| `--jokes` | `bank` | Where jokes come from: `bank` (instant, reliably funny), `mix` (mostly the bank, sometimes the LLM) or `llm` (the LLM, with the bank as examples and fallback) |
| `--no-camera` | off | Turn off the camera (person detection and faces) |
| `--confidence` | `0.5` | Minimum confidence to count a detection as a person |
| `--absent-seconds` | `5` | Time with nobody in view before a person counts as gone |
| `--fps` | `2` | Person checks per second |
| `--brightness` | `0.1` | LED brightness |
| `--no-faces` | off | Turn off face recognition and greetings |
| `--face-memory` | `faces.json` | Where remembered faces are kept |
| `--greet-after` | `60` | Seconds out of view before a face is greeted again |
| `--no-spotify` | off | Don't use Spotify: "play ..." sings the built-in song |
| `--spotify-device` | `$SPOTIFY_DEVICE_NAME`, else `Christmas Tree` | Name of the Spotify Connect speaker to play on |
| `--no-gate` | off | Take commands from anyone after "christmas tree", not only from recognised people |
| `--no-hot-update` | off | Don't reload or restart when the source files change |
| `-v`, `--verbose` | off | Log the person count every second, and every face check: the face matched, its similarity, the next-best match and the face's width |

### Why the camera moved off the Hailo

The first version ran YOLOv8m person detection on the Hailo-10H. The Hailo serves only one process at a time: while `hailo-ollama` has a model loaded, opening another model fails with `HAILO_OUT_OF_PHYSICAL_DEVICES`, because HailoRT's multi-process service isn't installed. So the detector and the LLM took turns. The detector closed its model for each joke, and the LLM ran with `keep_alive=0` so `hailo-ollama` unloaded it afterwards. That had two problems:

- **Slow jokes.** The LLM reloaded for every request, so a joke took 11–15 s.
- **Fragile shutdown.** Closing HailoRT while the tree was stopping sometimes aborted the program ("Lost communication with the server") or hung it (`HAILO_TIMEOUT`). Twice it left the Hailo unusable ("Device disconnected" in `dmesg`) until the Pi was rebooted.

Now the tree never opens the Hailo itself. It loads the LLM at startup (`[llm] loading qwen2.5-instruct:1.5b onto the Hailo...`, about 15–20 s). It also asks `hailo-ollama` to keep the model loaded (`keep_alive: -1`): like Ollama, it otherwise appears to unload a model left idle for a few minutes, and the next request then takes about 12 s. After that, LLM replies take 2–3 s.

### CPU use

With the camera on and nobody talking, the tree uses about 20% of the Pi (all 4 cores together). Three fixes brought it down from about 46% and keep the microphone working:

- **The vision models run single-threaded.** OpenCV's default thread pool spread each check over all 4 cores, and the threads spent much of that time waiting on each other: about 210 ms of CPU per check, against about 150 ms single-threaded. Checks also run less often: people twice a second, and faces twice a second only while someone is in view.
- **LED updates are buffered.** `tree.py` sends the whole 25-LED frame every time one LED changes, and the LED pins (GPIO12/25) aren't the Pi's hardware SPI pins, so every bit is sent from Python. The animation sets each LED separately, 20 times a second, which came to about 520 full transfers a second, even for a solid colour. The tree now collects changes and sends at most one frame per animation step, and only when it changed: about 20 a second for disco, and none for a solid colour.
- **The LEDs have their own process.** Even buffered, sending frames from Python kept the tree's global interpreter lock (GIL) busy: `py-spy` showed the LED thread holding it 93% of the time. Only one thread can run Python at once, so the microphone's audio callback waited, PortAudio's buffer filled, and audio was dropped with "input overflow". [`led_server.py`](led_server.py) now owns the GPIO pins and receives each frame as 75 bytes over a pipe. It costs about the same CPU (around 20% of one core in disco) but has its own GIL, and it uses gpiozero's native `lgpio` pin backend, which is cheaper per write than the RPi.GPIO layer `tree.py` selects. If the tree dies, the pipe closes and the LEDs turn off. Afterwards, the tree held the GIL in 14 samples over 20 s instead of 259, and the overflows stopped.

Moonshine speech-to-text still uses up to about 3 cores while someone is speaking.

Each part of the tree has a named thread, so `top -H -p <pid>` shows where the CPU goes: `camera` (about 27% of a core), `voice`, `audio`, `leds` and `hot-update`. `led_server.py` shows up as its own process. To see what the camera costs on your Pi, compare `top` with `python vision_voice_tree.py` and with `--no-camera`.

### Testing

Test from the bottom up: the automated tests first, then each part on its own, then the whole tree, then what happens when something fails. Run everything with the virtualenv active, from the project directory:

```bash
source ~/.virtualenvs/xmastree/bin/activate
cd ~/Desktop/CODE/raspberrypi-xmastree
```

#### 0. Automated tests and LLM evals

Two pytest files check how the tree turns what it hears into commands. Install pytest once with `pip install pytest`.

```bash
pytest test_tree_intents.py          # unit tests: under a second, no hardware or network
pytest test_llm_intents.py -v        # LLM evals: about 40 s, needs hailo-ollama running
pytest                               # both
```

- **`test_tree_intents.py`** (about 120 tests) covers [`tree_intents.py`](tree_intents.py) and the search logic in [`spotify_player.py`](spotify_player.py). It needs no Pi hardware, camera, microphone, LLM or internet, so it runs anywhere:
  - colours, modes, stop, jokes, questions, names, the wake word, the echo check and local answers;
  - play requests, including misheard ones from real logs ("Hightree, please play ...", "Three stop.", "Tree yellows.");
  - choosing a track, album, artist or playlist, against a fake Spotify.

  Every case should pass. When a phrase doesn't work on the tree, add the line from the log (`heard "..."`) as a new case, fix the rules, then run the whole file to make sure nothing else broke.
- **`test_llm_intents.py`** sends phrases to the tree's model (`qwen2.5-instruct:1.5b`) on the Hailo through the same `TreeBrain.classify()` call the tree uses. The tree normally has `hailo-ollama` running already. If it isn't reachable, the evals are skipped; they never start it themselves. There are two groups:
  - **classify:** the LLM on its own, with phrases the rules can't place ("go like a banana", "I need a laugh", "put some Mariah Carey on").
  - **pipeline:** the tree's whole decision for a line, rules first and then the LLM, as the voice thread does it.

  A summary at the end lists every phrase with the LLM's answer, the expected answer and the time taken:
  ```
  ======================= LLM evals (qwen2.5-instruct:1.5b on the Hailo) =======================
  classify: 19/27 correct (70%), LLM 1.9s on average
    ok    1.9s  play      (want play          ) hightree please play fairy tale of new york
    FAIL  1.6s  green     (want yellow        ) go like a banana
  pipeline: 12/13 correct (92%), LLM 1.9s on average
    ok   rules  spotify   (want spotify       ) High tree, can you play Omadon by Michael Field, please?
  ```
  These are evals, not pass/fail tests: a small model gets many of them wrong, so use the score to compare prompt or model changes rather than expecting 100%. Run them after changing the classify prompt (`INTENT_SYSTEM` and `INTENT_EXAMPLES` in `vision_voice_tree.py`) or the model, and compare the scores. `XMASTREE_LLM_MODEL` and `XMASTREE_LLM_HOST` choose a different model or server; another model is loaded onto the Hailo in place of the tree's, and the tree reloads its own on its next request.

  Scores so far, with the same prompt (the held-out set is 20 phrases the prompt was never tuned on):

  | Model | Classify | Held-out | Classify time |
  |---|---|---|---|
  | `qwen2:1.5b` | 13/27 | 5/20 | 1.4 s |
  | `qwen2.5-instruct:1.5b` (the tree's default) | 19/27 | 12/20 | 1.9 s |

  Rewording the prompt didn't help `qwen2:1.5b` (11–13/27, 5–6/20); the model was the limit.

#### 1. Check each part on its own

| What | Command | Expected |
|---|---|---|
| Camera | `rpicam-hello --list-cameras` | `imx708` is listed |
| Hailo | `hailortcli fw-control identify` | `HAILO10H` |
| Microphone | `python moonshine_chat.py --once`, then say something | Your words are printed |
| Speaker | `python moonshine_chat.py --say "Merry Christmas"` | You hear it through the ReSpeaker speaker |
| LLM | `hailo-ollama &`, then `python hailo_chat.py "Tell me a joke"` | A joke, after about 10 s the first time |

You can leave `hailo-ollama` running for step 2. The tree uses it if it's already running and starts it otherwise.

#### 2. Start the tree

```bash
python vision_voice_tree.py -v --absent-seconds 3
```

`-v` logs the number of people in view every second, so you can see the camera working. `--absent-seconds 3` makes "person left" happen sooner, which speeds up testing. You should see a summary of the settings, then `[camera] watching for people...`, `[voice] ... listening on ReSpeaker` and `[main] ready, mode disco`.

#### 3. The camera trigger

The camera may see you at the keyboard straight away. Because the tree already starts in disco, that just logs `already disco`.

1. Say **"christmas tree red"**. The log shows `disco -> red (voice: red)` and the tree turns red. It stays red even though you're in view, because only a new arrival triggers disco.
2. Leave the camera's view, or cover the lens, for more than 3 s. The log shows `nobody in view for 3s, person left`.
3. Come back. The log shows `a person appeared (confidence 0.8x)`, then `red -> disco (camera: person appeared)`, and the lights change.
4. Bring a second person into view. The log shows `2 people in view (was 1)`.

If it misses people or triggers on nothing, adjust the threshold with `--confidence 0.4` or `--confidence 0.7`.

#### 3b. Faces and names

1. Face the camera from about 1–2 m away. Within a second or two the log shows `new face, remembered as visitor 1` and `asking visitor 1's name`, and the tree says "Hello! I don't think we've met... May I ask what your name is?".
2. Answer with just your name, or "I'm <name>". The log shows `visitor 1 is now called <name>` and `[session] listening to <name>`, and the tree says "Lovely to meet you".
3. Mumble something that isn't a name ("what?"). The tree asks once more ("Sorry, I didn't catch that. What's your name?"), then gives up until your next visit.
4. Stay out of view for more than 60 s (or start with `--greet-after 10`), then come back. The tree says "Hello again, <name>!" and starts listening to you. Come back sooner and it flashes white and says a short "Hi again, <name>." instead.
5. With `-v`, every check logs the face it matched, its similarity, the next-best match and the face's width. The same person usually scores 0.4–0.95, lower in dim light. The rules:
   - **0.38 or more:** recognised (SFace's own threshold is 0.363). A new view is added to the face at 0.45 or more; once it has 10, the oldest learned view is replaced, at most every 10 minutes. The first view, from when you were met, is always kept.
   - **Within 0.08 of the next-best face:** a close call, so the tree says a plain "Hello there!" with no name, and doesn't start listening.
   - **Between 0.30 and 0.38:** probably someone known at a bad angle. The tree waits for a clearer view instead of saving a duplicate.
   - **Below 0.30:** a stranger. Saved as new after two sightings in a row.
   - **Faces narrower than 70 pixels:** ignored. That covers people far away and faces in photos.

   Each naming is logged with what was heard (`visitor 1 is now called Mal (heard: "mal")`), so a misheard name is easy to spot. Fix it by saying "my name is <right name>" while the tree is listening to you.
6. Say **"forget me"** while the tree is listening to you. Your entry is removed from `faces.json` and it stops listening to you.

#### 4. Talking to the tree

Stand where the camera can see you, so the log shows `[session] listening to <name>`. Each request logs `[voice] heard "..." command: ... (from <name>)`:

| Say | Expected |
|---|---|
| "change colour to red", "make it blue", "can you go green?", "red please" | Solid colour |
| "lights off" | LEDs off (black) |
| "make it go disco", "rainbow please", "show me the Union Jack" | Disco, hue cycling, Union Jack |
| "make it look like a fire engine" | `[llm] understood "..." as red`, then red |
| "I like your green jumper", "I'm going to put the kettle on" | `(not a request, ignored)` |
| "tell me a joke" | The LEDs sparkle, the log shows `[joke] from the joke bank`, and the tree tells a joke straight away |
| "say something nice about me" | Flattery from the LLM. If it takes over 1.2 s, "Hmm, let me think." first. |
| "why is the sky blue?" | `command: ask`, a "let me think" if it's slow, then a short answer that may use your name |
| "tell me more", within 12 s of an answer | `(follow-up)` in the log, and an answer that builds on the last one |
| "what's the latest news?" or "what's the weather like?" | `answered without the LLM`: the tree says it has no internet connection |
| "what time is it?", "what day is it?", "how many sleeps until Christmas?" | Answered instantly from the clock |
| "christmas tree sing" (or "sing a song") | Plays the song (3 min 51 s) through VLC while the LEDs sparkle |
| "christmas tree speak" | Plays `speech.mp3` (about 3 s) with the LEDs off |
| "christmas tree generate happy holidays everyone" | Speaks those words. With nothing after "generate", it says the default message. |
| "play Fairytale of New York", "can you play Last Christmas by Wham, please" | `command: spotify "..."`, "Playing ... by ...", then `[spotify] playing ...` and the track from the tree's speaker, LEDs sparkling. Needs [INSTALL_SPOTIFY.md](docs/INSTALL_SPOTIFY.md). |
| "I'd like you to play." then, after a pause, "Ommadawn by Mike Oldfield" | `waiting for what to play...`, then it plays the second line |
| "play some Christmas music" (or just "play" and nothing more) | A Christmas hits playlist |
| "stop" (or "be quiet", "shush", "enough") during the song, Spotify, speech or a slow answer | Logs `stopping ... (voice: stop)` (and `[spotify] paused`) and the tree returns to its previous mode |
| "lower the volume", "louder", "volume 40" during the song or Spotify | Logs `volume now 45%` and the music keeps playing |
| "turn blue" during the song or Spotify | The tree turns blue and the music keeps playing |
| "christmas tree tell me a joke" during the song or Spotify | The music stops and the joke runs |
| "make it blue" while the tree is speaking | Ignored: the log says to say "stop" first |

Then step out of view. After 5 s the log shows `[session] stopped listening to <name> (they left)`, and "make it blue" is logged as `(nobody I know is in view, ignored)`. "christmas tree red" from out of view gets the polite "Sorry, I only take requests from friends I can see" (at most every 30 s).

**Two things to check while audio is playing:**

- **The song doesn't trigger commands.** Lyrics are logged as `while sing plays (say "christmas tree ..." to give a command, or "stop", "louder", "quieter")` (or `while spotify plays`). A lyric that is just a colour ("blue") may change the lights; nothing else gets through. With loud music the mic may struggle to hear you. If "stop" isn't recognised, speak closer to the ReSpeaker or lower the music with `--volume 50`.
- **A camera trigger during audio waits.** Walk into view during the song. The log shows `-> disco after audio finishes`, and the tree switches to disco when the song ends.

#### 5. When something fails

| Test | Command | Expected |
|---|---|---|
| LLM unavailable | `pkill hailo-ollama`, then `python vision_voice_tree.py --no-llm-autostart` and ask for a joke | `hailo-ollama not reachable`, then a built-in joke |
| No camera | `python vision_voice_tree.py --no-camera` | Voice and jokes work, with no camera, disco trigger or greetings |
| Volume | `python vision_voice_tree.py --volume 40 --voice-volume 50` | The startup summary shows `Volume : music 40%, voice 50%`, and the song and voice are quieter. |
| Desktop volume | Move the desktop volume slider while the tree speaks or sings | The level follows the slider. The startup summary shows `Audio output : PipeWire -> ReSpeaker (desktop volume applies)`. The ReSpeaker has no hardware volume control, so `alsamixer` doesn't change anything. |
| Anyone can command | `python vision_voice_tree.py --no-gate` | The summary shows `Listening to : anyone, after 'christmas tree'`. "christmas tree red" works from anyone, plain "make it red" is ignored. |
| Clean exit | CTRL-C | `[main] stopping...`, the LEDs turn off, `led_server.py` exits and the prompt comes back |

#### 6. Hot update

With the tree running:

1. Save `tree_intents.py`, even without changes. The log shows `[update] reloaded tree_intents.py` and the tree carries on.
2. Add a syntax error to `tree_intents.py` and save. The log shows `tree_intents.py changed but doesn't compile, ignoring it: ...`, and the tree keeps the old rules. Undo the change and save again.
3. Save `vision_voice_tree.py`. The log shows `vision_voice_tree.py changed: restarting the tree`, the shutdown messages, then the startup summary again. The process ID stays the same, because the script replaces itself in place. `hailo-ollama` is not restarted.

If something misbehaves, the log tag shows where to look: `[voice]` (Moonshine), `[session]` (who the tree is listening to), `[camera]` (person detection), `[face]` (faces, names and greetings), `[llm]` (`hailo-ollama`), `[audio]` (TTS and VLC), `[update]` (hot update), `[leds]` (the LED process) or `[mode]` (LED mode changes).

---

## Run on Boot

### my-tree.py

Running this script on boot means you can connect your Raspberry Pi to a power source and remove all other peripherals. Add the following to `/etc/rc.local`:

```bash
. /home/pi/.virtualenvs/xmastree/bin/activate
python /home/pi/Desktop/CODE/raspberrypi-xmastree/my-tree.py
```

Make sure `/etc/rc.local` is owned by root and executable. Test it:

```bash
$ sudo /etc/rc.local
```

### my-voice-tree.py

Running `my-voice-tree.py` at boot requires network connectivity and audio support. Steps:

1. Create a `local.env` file with environment variables:
   ```bash
   export WORKING_DIR=/home/pi/Desktop/CODE/raspberrypi-xmastree
   export AWS_ACCESS_KEY_ID=your_key_here
   export AWS_SECRET_ACCESS_KEY=your_secret_here
   export AWS_DEFAULT_REGION=us-west-2
   ```

2. Update `/etc/rc.local`:
   ```bash
   source /home/pi/Desktop/CODE/local.env
   . /home/pi/.virtualenvs/xmastree/bin/activate
   python /home/pi/Desktop/CODE/raspberrypi-xmastree/my-voice-tree.py
   ```

3. Test and reboot:
   ```bash
   $ sudo /etc/rc.local
   ```

Note: You may need to configure `pulseaudio` to start on headless boot. See [this resource](https://askubuntu.com/questions/28176/how-do-i-run-pulseaudio-in-a-headless-server-installation) for guidance.

### offline_voice_tree.py

Running the offline version at boot is simpler as it doesn't require network connectivity:

1. Update `/etc/rc.local`:
   ```bash
   . /home/pi/.virtualenvs/xmastree/bin/activate
   python /home/pi/Desktop/CODE/raspberrypi-xmastree/offline_voice_tree.py
   ```

2. Test and reboot:
   ```bash
   $ sudo /etc/rc.local
   ```

The offline version is ideal for standalone installations where network connectivity cannot be guaranteed.

### vision_voice_tree.py

This also runs without a network once the Moonshine and Hailo models are downloaded. It starts `hailo-ollama` itself. Update `/etc/rc.local`:

```bash
. /home/pi/.virtualenvs/xmastree/bin/activate
python /home/pi/Desktop/CODE/raspberrypi-xmastree/vision_voice_tree.py
```

Moonshine caches its models under the home directory of the user who first ran it (`~/.cache/moonshine_voice`). If `rc.local` runs as root, either run the script as that user (`sudo -u pi ...`) or let it download the models again for root.

At boot, before anyone logs in, PipeWire usually isn't running, so the tree plays straight to the ReSpeaker (`Audio output : ... (direct)` in the startup summary) and the desktop volume doesn't apply. Set the levels with `--volume` and `--voice-volume` instead.

### Troubleshooting vision_voice_tree.py

#### The desktop volume slider is stuck at 100%

The ReSpeaker was set to PipeWire's **Pro Audio** profile, which has no volume control. The ReSpeaker has no hardware volume either. Switch it to an analog profile and make it the default output. WirePlumber remembers both settings across reboots:

```bash
pactl set-card-profile alsa_card.usb-SEEED_ReSpeaker_4_Mic_Array__UAC1.0_-00 output:analog-stereo+input:analog-surround-51
pactl set-default-sink alsa_output.usb-SEEED_ReSpeaker_4_Mic_Array__UAC1.0_-00.analog-stereo
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.6 && wpctl get-volume @DEFAULT_AUDIO_SINK@   # should stay at 0.60
```

Run this while the tree is stopped. If the tree has the microphone open, the ReSpeaker's input doesn't appear in PipeWire.

#### Jokes or flattery say "hailo-ollama not reachable", or the Hailo errors

Check `hailortcli fw-control identify` and `dmesg | grep -i hailo`. If `dmesg` shows `Device disconnected while opening device`, the Hailo-10H is stuck and only a reboot clears it. The camera code that caused this is gone (see [Why the camera moved off the Hailo](#why-the-camera-moved-off-the-hailo)).

#### The tree greets someone by the wrong name

Each naming is logged as `visitor N is now called <name> (heard: "...")`, so search the log for the name to see where it came from. To fix it, stand in view until the log shows `listening to <name>`, then say "my name is <right name>", or "forget me". To start again, stop the tree and delete `faces.json`.

#### "MicTranscriber: input overflow" and garbled recognition

PortAudio prints this when the microphone's buffer fills before Python reads it, so audio is lost. The usual cause is another thread holding Python's global lock. LED output used to do this (see [CPU use](#cpu-use)) and now runs in `led_server.py`. If the overflows come back after a change, find the busy thread with `top -H -p <pid>` (the threads are named), or with `py-spy record -p <pid> --threads --gil -d 20 -f raw -o gil.txt` (`pip install py-spy`), which shows which thread holds the lock.

#### The tree doesn't respond to me

Check the log for `[session] listening to <name>`. Without it, the tree doesn't know who you are: face the camera from 1–2 m in good light. `(nobody I know is in view, ignored)` means your face wasn't recognised recently, and `(not a request, ignored)` means the words didn't look like a request. Rephrase it ("make it red") or put "christmas tree" first.

---

## Comparison: Cloud vs Offline

| Feature | my-voice-tree.py | offline_voice_tree.py | vision_voice_tree.py |
|---------|-----------------|----------------------|----------------------|
| Hardware | Pi 4 or 5 | Pi 4 or 5 | Pi 5 + AI HAT+ 2 + camera |
| Internet Required | ✅ Yes | ❌ No (optional for GreenPT only) | ❌ No (after model downloads) |
| Speech Recognition | AWS Transcribe | Vosk (local, fixed grammar) | Moonshine (local, free speech) |
| Audio Playback | MP3 files | MP3 + pyttsx3/Piper TTS | MP3 + Moonshine TTS (Piper/Kokoro voices) |
| TTS Quality | N/A | pyttsx3 (basic) or Piper (high-quality neural) | Piper or Kokoro (neural) |
| AI-Generated Content | ❌ No | ✅ Yes (joke/flatter via GreenPT [cloud] or Ollama [local]) | ✅ Yes (questions, flattery and request understanding on the Hailo-10H) |
| Who can give commands | Anyone | Anyone (after "christmas tree") | People it recognises (plain speech); anyone with `--no-gate` |
| LLM Options | N/A | GreenPT (cloud) or Ollama (fully local) | `hailo-ollama` models (e.g. `qwen2:1.5b`) |
| Camera | ❌ No | ❌ No | ✅ Person detection triggers disco; faces are greeted, named and remembered |
| Spotify | ❌ No | ❌ No | ✅ Optional: "play ..." on the Pi's Spotify Connect speaker (Premium, internet) |
| Setup Complexity | Higher (AWS config) | Lower (model download) | Highest (HAT, camera, Hailo and Moonshine models) |
| Cost | Pay-per-use AWS | Free (optional GreenPT API) or Free (Ollama local) | Free |
| Latency | Network dependent | Local (faster) | Local; commands and jokes are instant, LLM answers take 1–5 s |
| Privacy | Audio sent to AWS | Fully local (Vosk + Ollama) or Hybrid (GreenPT) | Fully local |
| Best For | Cloud-enabled setups | Standalone/offline use with privacy options | An interactive tree that reacts to people |

---

## Troubleshooting

### Audio Device Not Found

If the ReSpeaker isn't detected:

```bash
$ lsusb | grep -i respeaker
$ python3 -c "import sounddevice as sd; print(sd.query_devices())"
```

The script will automatically fall back to the default input device if ReSpeaker isn't found.

### Vosk Model Not Found

Ensure the model is downloaded and extracted:

```bash
$ ls -la model/
$ export VOSK_MODEL_PATH=/path/to/model  # if using custom path
```

### GPIO Errors

On Raspberry Pi 5, ensure you're using system site packages:

```bash
$ python3 -m venv --system-site-packages ~/.virtualenvs/xmastree
```

### TTS Not Working

For `offline_voice_tree.py`, ensure espeak-ng is installed:

```bash
$ sudo apt install espeak-ng
$ espeak-ng --version
```

---

## License

This project is provided as-is for educational and entertainment purposes.
