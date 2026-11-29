#!/usr/bin/env python3
"""
vision_voice_tree.py
====================

The offline voice-controlled Christmas tree, rebuilt on the Raspberry Pi 5's
on-device AI stack:

* **Speech-to-text and text-to-speech: Moonshine** (moonshine_chat.py), on the
  CPU. Replaces Vosk and pyttsx3/Piper.
* **AI engine: the AI HAT+ 2 (Hailo-10H)**. It runs the LLM for "joke" and
  "flatter" (qwen2 via hailo-ollama, see hailo_chat.py) and YOLOv8 person
  detection on the camera.
* **Camera trigger:** when a person comes into view, the tree switches to
  disco mode.

Voice commands work as in offline_voice_tree.py: "christmas tree <command>",
where <command> is a colour (red, green, blue, yellow, orange, purple, white,
pink, brown, black), disco, phase, gb, speak, sing, generate, joke or flatter.
Moonshine transcribes free speech, so "christmas tree generate <any words>"
now speaks those words (falling back to the default message).

Sharing the Hailo
-----------------
The Hailo-10H serves one process at a time. Without HailoRT's multi-process
service, hailo-ollama and this script can't both have it open. So the camera
detector holds the Hailo until the LLM is needed. It then hands the Hailo over,
and the LLM runs with keep_alive=0 so that hailo-ollama unloads the model
afterwards. Then detection resumes. A joke takes about 11-15 s, mostly spent
loading the model, and the camera pauses for that time. The terminal log shows
each handover.

Everything is logged to the terminal: what the mic heard, mode changes and why,
people arriving and leaving, Hailo handovers and audio playback.

Run (with the xmastree virtualenv active):
    hailo-ollama &                      # optional: started automatically if needed
    python vision_voice_tree.py
    python vision_voice_tree.py --no-camera
    python vision_voice_tree.py --confidence 0.6 --absent-seconds 10 -v

Stop with CTRL-C.
"""

from __future__ import annotations

import argparse
import os
import queue
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

# Reuse the LED animation thread and command vocabulary from the Vosk version
# so both trees behave identically.
from offline_voice_tree import (
    DEFAULT_GENERATE_TEXT,
    DEFAULT_SPEECH_DURATION,
    SING_MP3_PATH,
    SPEECH_MP3_PATH,
    SUPPORTED_COLOURS,
    XmasTreeController,
)
from tree import RGBXmasTree
from hailo_chat import DEFAULT_HOST, HailoClient, HailoError, build_messages
from moonshine_chat import (
    DEFAULT_MODEL as DEFAULT_STT_MODEL,
    DEFAULT_VOICE,
    MODELS as STT_MODELS,
    MoonshineListener,
    MoonshineSpeaker,
    device_name,
    device_name_out,
    list_output_devices,
)

DEFAULT_HEF = "/usr/share/hailo-models/yolov8m_h10.hef"  # COCO YOLOv8m for the Hailo-10H
DEFAULT_LLM = "qwen2:1.5b"
COCO_PERSON = 0  # class index of "person" in the YOLO NMS output

HARDCODED_JOKE = os.environ.get("JOKE_TEXT")  # same override as offline_voice_tree.py

# Spoken if the LLM can't be reached, so the command still does something.
FALLBACK_JOKES = [
    "Why did the Christmas tree go to the barber? It needed a little trim.",
    "What do you call an elf who sings? A wrapper.",
    "Why are Christmas trees bad at knitting? They always drop their needles.",
]
FALLBACK_FLATTERY = [
    "You are so dazzling that my fairy lights are jealous.",
    "Frankly, you outshine my star, and I don't say that to just anyone.",
]


# -----------------------------------------------------------------------------
# Logging
# -----------------------------------------------------------------------------

_log_lock = threading.Lock()


def log(tag: str, message: str) -> None:
    """Timestamped, thread-safe terminal log line."""
    with _log_lock:
        print(f"{time.strftime('%H:%M:%S')} [{tag:<6}] {message}", flush=True)


# -----------------------------------------------------------------------------
# Shared state
# -----------------------------------------------------------------------------

class State:
    """
    LED mode shared between threads, with every change logged.

    XmasTreeController only reads `mode` and `stop_event`. Voice commands and
    the camera call set_mode(). The audio thread uses begin_audio() and
    end_audio(), which switch to a playback lighting mode and then back. A mode
    requested during playback is applied when playback ends.
    """

    def __init__(self, mode: str = "disco"):
        self._mode = mode
        self.last_mode = mode
        self.audio_active = False
        self.stop_event = threading.Event()
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str, reason: str) -> None:
        with self._lock:
            if self.audio_active:
                if mode != self.last_mode:
                    log("mode", f"{self.last_mode} -> {mode} after audio finishes ({reason})")
                self.last_mode = mode
            elif mode == self._mode:
                log("mode", f"already {mode} ({reason})")
            else:
                log("mode", f"{self._mode} -> {mode} ({reason})")
                self._mode = mode

    def begin_audio(self, display_mode: str, reason: str) -> None:
        with self._lock:
            self.last_mode = self._mode
            self.audio_active = True
            self._mode = display_mode
            log("mode", f"{self.last_mode} -> {display_mode} ({reason})")

    def end_audio(self) -> None:
        with self._lock:
            self.audio_active = False
            if self._mode != self.last_mode:
                log("mode", f"{self._mode} -> {self.last_mode} (audio finished)")
            self._mode = self.last_mode


# -----------------------------------------------------------------------------
# Hailo-10H sharing between the camera detector and the LLM
# -----------------------------------------------------------------------------

class HailoArbiter:
    """
    Lets the person detector and the LLM take turns on the Hailo-10H.

    The detector holds `lock` while its model is open and checks `llm_waiting`
    after every frame. An LLM call sets `llm_waiting`, takes the lock once the
    detector has closed its model, and clears `llm_waiting` when the reply has
    arrived. The detector then reopens its model, which takes about 0.4 s.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.llm_waiting = threading.Event()

    @contextmanager
    def for_llm(self):
        self.llm_waiting.set()
        try:
            with self.lock:
                yield
        finally:
            self.llm_waiting.clear()


# -----------------------------------------------------------------------------
# Camera person detection (YOLOv8 on the Hailo)
# -----------------------------------------------------------------------------

class PersonDetector(threading.Thread):
    """
    Watches the camera and switches the tree to disco when a person appears.

    Hysteresis keeps it from flickering. A person counts as arrived after
    `min_frames` consecutive frames with a detection, and as gone after
    `absent_seconds` with none. Only an arrival changes the mode, so a voice
    command given while someone is in view still holds.
    """

    def __init__(self, state: State, arbiter: HailoArbiter, hef: str,
                 confidence: float, absent_seconds: float, fps: float,
                 min_frames: int = 2, verbose: bool = False):
        super().__init__(daemon=True, name="camera")
        self.state = state
        self.arbiter = arbiter
        self.hef = hef
        self.confidence = confidence
        self.absent_seconds = absent_seconds
        self.period = 1.0 / fps
        self.min_frames = min_frames
        self.verbose = verbose
        self.present = False
        self.count = 0            # people in view, as last logged
        self._seen_streak = 0
        self._last_seen = 0.0
        self._pending_count = 0   # count changes must hold for min_frames too
        self._pending_streak = 0
        self._last_verbose = 0.0
        self.cam = None

    # -- main loop --------------------------------------------------------- #

    def run(self) -> None:
        try:
            from picamera2 import Picamera2
            from picamera2.devices import Hailo
            from hailo_platform import HEF
        except ImportError as e:
            log("camera", f"disabled: {e}")
            return
        try:
            model_h, model_w, _ = HEF(self.hef).get_input_vstream_infos()[0].shape
            self.cam = Picamera2()
            # The "lores" stream is scaled to the model's input size by the ISP.
            cfg = self.cam.create_preview_configuration(
                main={"size": (1280, 720), "format": "XRGB8888"},
                lores={"size": (model_w, model_h), "format": "RGB888"},
                buffer_count=4)
            self.cam.configure(cfg)
            self.cam.start()
        except Exception as e:
            log("camera", f"disabled: could not start camera: {e}")
            return
        log("camera", f"watching for people with {Path(self.hef).stem} on the Hailo "
                      f"(confidence >= {self.confidence}, {1 / self.period:.0f} fps)")

        failures = 0
        try:
            while not self.state.stop_event.is_set():
                hailo = None
                with self.arbiter.lock:
                    try:
                        hailo = Hailo(self.hef)
                    except Exception as e:
                        failures += 1
                        if failures == 1 or failures % 15 == 0:
                            log("hailo", f"camera can't open the Hailo ({e}). Is a model "
                                         f"still loaded in hailo-ollama? Retrying...")
                    if hailo is not None:
                        if failures:
                            log("hailo", "camera has the Hailo again")
                        failures = 0
                        try:
                            self._detect_until_interrupted(hailo)
                        finally:
                            hailo.close()
                if hailo is None:
                    self.state.stop_event.wait(2.0)
                    continue
                if self.arbiter.llm_waiting.is_set():
                    log("hailo", "camera paused, Hailo handed to the LLM")
                    while self.arbiter.llm_waiting.is_set() and not self.state.stop_event.is_set():
                        time.sleep(0.1)
                    if not self.state.stop_event.is_set():
                        log("hailo", "LLM done, camera resuming")
        except Exception as e:
            log("camera", f"stopped after an error: {e}")
        finally:
            try:
                self.cam.stop()
                self.cam.close()
            except Exception:
                pass

    def _detect_until_interrupted(self, hailo) -> None:
        while not self.state.stop_event.is_set() and not self.arbiter.llm_waiting.is_set():
            t0 = time.monotonic()
            frame = self.cam.capture_array("lores")
            detections = hailo.run(frame)[COCO_PERSON]   # rows of [y0, x0, y1, x1, score]
            scores = [float(d[4]) for d in detections if d[4] >= self.confidence]
            self._update(scores, time.monotonic())
            delay = self.period - (time.monotonic() - t0)
            if delay > 0:
                time.sleep(delay)

    # -- presence tracking -------------------------------------------------- #

    def _update(self, scores: list[float], now: float) -> None:
        n = len(scores)
        if self.verbose and now - self._last_verbose >= 1.0:
            self._last_verbose = now
            log("camera", f"{n} person(s) " + " ".join(f"{s:.2f}" for s in scores))

        if n:
            self._last_seen = now
            self._seen_streak += 1
            if not self.present:
                if self._seen_streak >= self.min_frames:
                    self.present = True
                    self.count = n
                    who = "a person" if n == 1 else f"{n} people"
                    log("camera", f"{who} appeared (confidence {max(scores):.2f})")
                    self.state.set_mode("disco", "camera: person appeared")
                return
        else:
            self._seen_streak = 0
            if self.present and now - self._last_seen >= self.absent_seconds:
                self.present = False
                self.count = 0
                log("camera", f"nobody in view for {self.absent_seconds:.0f}s, person left")
                return

        # While someone is present, log changes in how many are in view,
        # once the new count has held for a few frames.
        if self.present and n and n != self.count:
            if n == self._pending_count:
                self._pending_streak += 1
            else:
                self._pending_count, self._pending_streak = n, 1
            if self._pending_streak >= self.min_frames + 1:
                log("camera", f"{n} {'person' if n == 1 else 'people'} in view (was {self.count})")
                self.count = n


# -----------------------------------------------------------------------------
# LLM on the Hailo
# -----------------------------------------------------------------------------

SYSTEM_PROMPT = ("You are a cheerful talking Christmas tree. Reply with plain spoken "
                 "text only: one to three short sentences, no lists, no emoji, no "
                 "stage directions, no quotation marks.")

JOKE_STYLES = ["pun", "one-liner", "knock-knock joke", "riddle", "silly joke"]
JOKE_TOPICS = ["Christmas trees", "Santa", "reindeer", "elves", "snowmen",
               "Christmas presents", "mince pies", "Christmas crackers", "tinsel"]


def _clean_reply(text: str, max_words: int = 70) -> str:
    """Make LLM output safe to speak: drop reasoning, markdown and runaway length."""
    text = re.sub(r"<think>.*?</think>", " ", text, flags=re.S)
    text = re.sub(r"[*_#`\"“”]", "", text)
    text = " ".join(text.split())
    words = text.split()
    if len(words) > max_words:
        text = " ".join(words[:max_words])
        # End on a sentence boundary when one is available.
        cut = max(text.rfind(". "), text.rfind("! "), text.rfind("? "))
        text = text[:cut + 1] if cut > 0 else text + "."
    return text


class TreeBrain:
    """Jokes and flattery from the LLM on the Hailo-10H, via hailo-ollama."""

    def __init__(self, arbiter: HailoArbiter, model: str, host: str, autostart: bool):
        self.arbiter = arbiter
        self.client = HailoClient(host=host, model=model, timeout=120)
        self.model = model
        self.autostart = autostart
        self._server: Optional[subprocess.Popen] = None
        self.previous_jokes: list[str] = []
        self.previous_flattery: list[str] = []

    def _server_up(self) -> bool:
        try:
            with urllib.request.urlopen(self.client.host.rstrip("/") + "/api/version", timeout=2):
                return True
        except Exception:
            return False

    def ensure_server(self) -> bool:
        """Check that hailo-ollama is running, starting it if allowed."""
        if self._server_up():
            log("llm", f"hailo-ollama is running at {self.client.host} (model {self.model})")
            return True
        exe = shutil.which("hailo-ollama")
        if not (self.autostart and exe):
            log("llm", f"hailo-ollama not reachable at {self.client.host}; "
                       "joke/flatter will use built-in lines")
            return False
        log("llm", "starting hailo-ollama...")
        self._server = subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(0.5)
            if self._server_up():
                log("llm", f"hailo-ollama started (model {self.model})")
                return True
        log("llm", "hailo-ollama did not start; joke/flatter will use built-in lines")
        return False

    def close(self) -> None:
        if self._server is not None:
            self._server.terminate()
            try:
                self._server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server.kill()
            self._server = None

    def ask(self, prompt: str) -> Optional[str]:
        """Run one prompt on the Hailo, borrowing it from the camera; None on failure."""
        with self.arbiter.for_llm():
            log("llm", f"asking {self.model} on the Hailo (model loads first, ~10 s)...")
            t0 = time.perf_counter()
            try:
                reply = "".join(self.client.chat_stream(
                    build_messages(prompt, SYSTEM_PROMPT),
                    options={"temperature": 0.9},
                    keep_alive=0,   # unload afterwards so the camera can have the Hailo back
                ))
            except HailoError as e:
                log("llm", f"failed: {e}")
                return None
        reply = _clean_reply(reply)
        log("llm", f"reply in {time.perf_counter() - t0:.1f}s: {reply}")
        return reply or None

    @staticmethod
    def _avoid(previous: list[str]) -> str:
        if not previous:
            return ""
        return " Do not repeat any of these: " + " | ".join(previous[-5:])

    @staticmethod
    def _remember(previous: list[str], item: str) -> None:
        previous.append(item)
        del previous[:-10]

    def joke(self) -> str:
        if HARDCODED_JOKE:
            return HARDCODED_JOKE
        prompt = (f"Tell me one new, family-friendly {random.choice(JOKE_STYLES)} about "
                  f"{random.choice(JOKE_TOPICS)}. Maximum 40 words."
                  + self._avoid(self.previous_jokes))
        reply = self.ask(prompt)
        if not reply:
            return random.choice(FALLBACK_JOKES)
        self._remember(self.previous_jokes, reply)
        return reply

    def flattery(self) -> str:
        prompt = ("Give me some humorous, absurdly over-the-top, effusive praise, as a "
                  "Christmas tree would. Maximum 40 words." + self._avoid(self.previous_flattery))
        reply = self.ask(prompt)
        if not reply:
            return random.choice(FALLBACK_FLATTERY)
        self._remember(self.previous_flattery, reply)
        return reply


# -----------------------------------------------------------------------------
# Audio: Moonshine TTS and VLC for MP3 files
# -----------------------------------------------------------------------------

def respeaker_alsa_device() -> str:
    """ALSA `plughw:N,0` for the ReSpeaker's output, or ALSA's default device."""
    for _, name in list_output_devices():
        if "respeaker" in name.lower():
            m = re.search(r"hw:(\d+),0", name)
            if m:
                # plughw converts sample rate and format; raw hw fails for many MP3s.
                return f"plughw:{m.group(1)},0"
    return "default"


def play_file(path: str, alsa_device: str, duration: Optional[float] = None,
              stop_event: Optional[threading.Event] = None) -> None:
    """Play an MP3/WAV through VLC, for `duration` seconds or to the end."""
    import vlc
    if not os.path.isfile(path):
        log("audio", f"file not found, skipping: {path}")
        return
    instance = vlc.Instance("--aout=alsa", f"--alsa-audio-device={alsa_device}", "--intf=dummy")
    player = instance.media_player_new()
    player.set_media(instance.media_new(os.path.abspath(path)))
    player.audio_set_volume(int(os.environ.get("VLC_VOLUME", 75)))
    try:
        player.play()
        deadline = time.monotonic() + duration if duration else None
        time.sleep(0.2)
        while player.get_state() not in (vlc.State.Ended, vlc.State.Error):
            if deadline and time.monotonic() >= deadline:
                break
            if stop_event is not None and stop_event.is_set():
                break
            time.sleep(0.1)
        if player.get_state() == vlc.State.Error:
            log("audio", f"VLC could not play {path} on {alsa_device}")
    finally:
        player.stop()
        player.release()
        instance.release()


class AudioController(threading.Thread):
    """
    Runs audio requests one at a time: TTS, MP3 playback and LLM replies.

    The microphone is muted while the tree is busy, so it doesn't hear itself
    or the music. The LEDs sparkle while a joke or flattery is being thought
    up and spoken, and switch off for the other audio, as in
    offline_voice_tree.py.
    """

    def __init__(self, state: State, speaker: MoonshineSpeaker, brain: TreeBrain,
                 alsa_device: str):
        super().__init__(daemon=True, name="audio")
        self.state = state
        self.speaker = speaker
        self.brain = brain
        self.alsa_device = alsa_device
        self.listener: Optional[MoonshineListener] = None
        self.requests: "queue.Queue[tuple[str, str]]" = queue.Queue()

    def request(self, kind: str, text: str = "") -> None:
        self.requests.put((kind, text))

    def _say(self, text: str) -> None:
        log("audio", f"saying: {text}")
        self.speaker.say(text)

    def run(self) -> None:
        while not self.state.stop_event.is_set():
            try:
                kind, text = self.requests.get(timeout=0.5)
            except queue.Empty:
                continue
            if self.listener:
                self.listener.mute(True)
            display = "sparkle" if kind in ("joke", "flatter") else "idle"
            self.state.begin_audio(display, f"{kind}; mic muted")
            try:
                if kind == "speak":
                    log("audio", f"playing {Path(SPEECH_MP3_PATH).name} ({DEFAULT_SPEECH_DURATION}s)")
                    play_file(SPEECH_MP3_PATH, self.alsa_device, DEFAULT_SPEECH_DURATION,
                              self.state.stop_event)
                elif kind == "sing":
                    log("audio", f"playing {Path(SING_MP3_PATH).name}")
                    play_file(SING_MP3_PATH, self.alsa_device, None, self.state.stop_event)
                elif kind == "generate":
                    self._say(text or DEFAULT_GENERATE_TEXT)
                elif kind == "joke":
                    self._say(self.brain.joke())
                elif kind == "flatter":
                    self._say(self.brain.flattery())
            except Exception as e:
                log("audio", f"{kind} failed: {e}")
            finally:
                if not self.state.stop_event.is_set():
                    self.state.end_audio()
                if self.listener:
                    self.listener.clear()
                    self.listener.mute(False)
                log("voice", "listening")


# -----------------------------------------------------------------------------
# Voice commands (Moonshine STT)
# -----------------------------------------------------------------------------

AUDIO_COMMANDS = ["speak", "sing", "generate", "joke", "flatter"]
LIGHT_COMMANDS = ["disco", "phase", "gb"]

# Words Moonshine tends to hear in place of the command words.
ALIASES = {
    "jokes": "joke", "tell me a joke": "joke", "tell us a joke": "joke", "tell a joke": "joke",
    "flattery": "flatter", "flatter me": "flatter",
    "faze": "phase", "phases": "phase", "say": "generate",
    "g b": "gb", "gee bee": "gb", "great britain": "gb", "union jack": "gb",
    "sing a song": "sing", "grey": "white", "gray": "white", "read": "red",
}

WAKE = re.compile(r"\bchristmas\s*(?:tree|trees|three)\b\s*(.*)")


def normalise(text: str) -> str:
    """Lowercase and drop punctuation: Moonshine's casing and punctuation vary."""
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


def parse_command(after_wake: str) -> tuple[Optional[str], str]:
    """'red' -> ('red', ''), 'generate hello there' -> ('generate', 'hello there')."""
    words = after_wake.split()
    for n in (4, 3, 2, 1):                       # longest alias first
        phrase = " ".join(words[:n])
        if len(words) >= n and phrase in ALIASES:
            return ALIASES[phrase], " ".join(words[n:])
    if words and words[0] in SUPPORTED_COLOURS + LIGHT_COMMANDS + AUDIO_COMMANDS:
        return words[0], " ".join(words[1:])
    return None, after_wake


class VoiceRecognizer(threading.Thread):
    """Reads finished lines from Moonshine and acts on "christmas tree <command>"."""

    WAKE_MEMORY_S = 4.0   # "Christmas tree." ... "Red." may arrive as two lines

    def __init__(self, state: State, listener: MoonshineListener, audio: AudioController):
        super().__init__(daemon=True, name="voice")
        self.state = state
        self.listener = listener
        self.audio = audio
        self._woken_at = 0.0

    def run(self) -> None:
        while not self.state.stop_event.is_set():
            text = self.listener.listen(timeout=0.2)
            if text:
                self.handle(text)

    def handle(self, raw: str) -> None:
        text = normalise(raw)
        m = WAKE.search(text)
        if m:
            rest = m.group(1)
        elif time.monotonic() - self._woken_at < self.WAKE_MEMORY_S:
            rest = text
        else:
            log("voice", f'heard "{raw}" (no "christmas tree", ignored)')
            return
        if not rest:
            self._woken_at = time.monotonic()
            log("voice", f'heard "{raw}", waiting for a command...')
            return
        self._woken_at = 0.0
        command, extra = parse_command(rest)
        if command is None:
            log("voice", f'heard "{raw}", unknown command "{rest}"')
            return
        log("voice", f'heard "{raw}", command: {command}' + (f' "{extra}"' if extra and command == "generate" else ""))
        if command in SUPPORTED_COLOURS or command in ("disco", "phase"):
            self.state.set_mode(command, f"voice: {command}")
        elif command == "gb":
            self.state.set_mode("geebee", "voice: gb")
        elif command in AUDIO_COMMANDS:
            self.audio.request(command, extra if command == "generate" else "")


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

def main() -> int:
    p = argparse.ArgumentParser(
        description="Christmas tree with Moonshine voice control, a Hailo-10H LLM and camera-triggered disco.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Run (" + __doc__.split("Run (", 1)[1])
    p.add_argument("-m", "--stt-model", default=DEFAULT_STT_MODEL, choices=STT_MODELS,
                   help=f"Moonshine speech-to-text model (default: {DEFAULT_STT_MODEL})")
    p.add_argument("--voice", default=DEFAULT_VOICE, help=f"Moonshine TTS voice (default: {DEFAULT_VOICE})")
    p.add_argument("--speed", type=float, help="TTS speed multiplier, e.g. 0.9")
    p.add_argument("--llm-model", default=DEFAULT_LLM, help=f"hailo-ollama model (default: {DEFAULT_LLM})")
    p.add_argument("--llm-host", default=DEFAULT_HOST, help=f"hailo-ollama URL (default: {DEFAULT_HOST})")
    p.add_argument("--no-llm-autostart", action="store_true", help="Don't start hailo-ollama if it isn't running")
    p.add_argument("--no-camera", action="store_true", help="Disable camera person detection")
    p.add_argument("--hef", default=DEFAULT_HEF, help=f"Hailo detection model (default: {DEFAULT_HEF})")
    p.add_argument("--confidence", type=float, default=0.5, help="Minimum person confidence (default: 0.5)")
    p.add_argument("--absent-seconds", type=float, default=5.0,
                   help="Seconds with nobody in view before a person counts as gone (default: 5)")
    p.add_argument("--fps", type=float, default=5.0, help="Camera detection rate (default: 5)")
    p.add_argument("--brightness", type=float, default=0.1, help="LED brightness 0-1 (default: 0.1)")
    p.add_argument("-v", "--verbose", action="store_true", help="Log detections every second")
    args = p.parse_args()

    state = State("disco")
    arbiter = HailoArbiter()
    alsa_device = respeaker_alsa_device()

    log("main", "starting the AI Christmas tree...")
    speaker = MoonshineSpeaker(voice=args.voice, speed=args.speed).start()
    log("audio", f"TTS voice {args.voice} loaded in {speaker.load_seconds:.1f}s "
                 f"-> {device_name_out(speaker.output_device)}")
    brain = TreeBrain(arbiter, args.llm_model, args.llm_host, autostart=not args.no_llm_autostart)
    brain.ensure_server()

    listener = MoonshineListener(model=args.stt_model,
                                 on_error=lambda e: log("voice", f"error: {e}"))
    audio = AudioController(state, speaker, brain, alsa_device)
    audio.listener = listener
    voice = VoiceRecognizer(state, listener, audio)

    tree = RGBXmasTree(brightness=args.brightness)
    led = XmasTreeController(tree, state)
    detector = None
    if not args.no_camera:
        detector = PersonDetector(state, arbiter, args.hef, args.confidence,
                                  args.absent_seconds, args.fps, verbose=args.verbose)

    print("=" * 64)
    print(f"Speech-to-text : Moonshine {args.stt_model} (CPU)")
    print(f"Text-to-speech : Moonshine {args.voice} (CPU)")
    print(f"LLM            : {args.llm_model} on Hailo-10H via {args.llm_host}")
    print(f"Camera trigger : " + ("off" if args.no_camera else
                                  f"{Path(args.hef).stem} on Hailo-10H -> disco when a person appears"))
    print(f"MP3 output     : VLC on {alsa_device}")
    print(f"Commands       : christmas tree <{'|'.join(SUPPORTED_COLOURS + LIGHT_COMMANDS + AUDIO_COMMANDS)}>")
    print("=" * 64)

    try:
        led.start()
        audio.start()
        if detector:
            detector.start()
        listener.start()
        try:
            # Nudge the decoder towards the command vocabulary.
            listener._mic.set_keyterms(["Christmas tree"] + SUPPORTED_COLOURS
                                       + ["disco", "phase", "speak", "sing", "generate",
                                          "joke", "flatter"])
        except Exception as e:
            log("voice", f"keyterm biasing unavailable ({e})")
        log("voice", f"Moonshine {args.stt_model} loaded in {listener.load_seconds:.1f}s, "
                     f"listening on {device_name(listener.device)}")
        voice.start()
        log("main", f"ready, mode {state.mode}. Say 'christmas tree <command>'. CTRL-C to stop.")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
        log("main", "stopping...")
    finally:
        state.stop_event.set()
        for t in (voice, audio, detector, led):
            if t is not None and t.is_alive():
                t.join(timeout=2.0)
        listener.stop()
        speaker.close()
        brain.close()
        try:
            tree.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
