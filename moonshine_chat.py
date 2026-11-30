#!/usr/bin/env python3
"""
moonshine_chat.py - Offline speech-to-text and text-to-speech with Moonshine,
as a reusable module plus a CLI for testing it on the Raspberry Pi.

Moonshine (https://github.com/moonshine-ai/moonshine) runs fully on-device.
Speech-to-text streams text while you speak and, unlike Vosk's constrained
grammar, captures free speech, so finished lines can be passed to an LLM (see
hailo_chat.py). Text-to-speech wraps Piper, Kokoro and ZipVoice voices.

Setup (inside the xmastree virtualenv):
    pip install moonshine-voice

CLI:
    python moonshine_chat.py --list-devices          # show audio input/output devices
    python moonshine_chat.py                         # live mic until CTRL-C
    python moonshine_chat.py --once                  # print one finished line, then exit
    python moonshine_chat.py -m tiny-streaming       # pick a model
    python moonshine_chat.py --file speech.wav       # transcribe a WAV file
    python moonshine_chat.py --file sample           # use a bundled sample WAV

    python moonshine_chat.py --say "Merry Christmas"         # speak through the ReSpeaker
    python moonshine_chat.py --say "Ho ho ho" -v kokoro_am_santa
    python moonshine_chat.py --say "Hello" --wav hello.wav   # save instead of playing
    python moonshine_chat.py --list-voices
    python moonshine_chat.py --echo                  # repeat back whatever you say

Reuse from other code:
    from moonshine_chat import MoonshineListener

    with MoonshineListener() as ear:        # ReSpeaker if found, else default mic
        for text in ear.lines():            # blocks; yields each finished line
            print("Heard:", text)

    # or one line at a time, with a timeout:
    with MoonshineListener() as ear:
        text = ear.listen(timeout=10)       # None if nothing was said in time

    from moonshine_chat import MoonshineSpeaker
    with MoonshineSpeaker(voice="kokoro_am_santa") as mouth:
        mouth.say("Ho ho ho!")              # blocks until spoken; wait=False to return at once

The first use of each model downloads it; later runs load it from the cache.
"""

from __future__ import annotations

import argparse
import queue
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional, Union

import numpy as np

from moonshine_voice import MoonshineError, get_model_for_language, string_to_model_arch
from moonshine_voice.mic_transcriber import MicTranscriber
from moonshine_voice.transcriber import Transcriber, TranscriptLine

# English models published by Moonshine (there is no English base-streaming).
# Streaming models update text while you speak; tiny/base only produce whole lines.
MODELS = ["tiny", "base", "tiny-streaming", "small-streaming", "medium-streaming"]
DEFAULT_MODEL = "small-streaming"  # good accuracy, ~0.25x real time on a Pi 5

# Text-to-speech on a Pi 5 (time to synthesize / length of speech):
#   piper_*    ~0.14 - fast, good quality (default)
#   kokoro_*   ~0.9  - more natural, but only just keeps up with playback
#   zipvoice_* ~2.9  - too slow for live replies
DEFAULT_VOICE = "piper_en_US-lessac-medium"
TTS_LANGUAGE = "en-us"

Device = Union[int, str, None]


# --------------------------------------------------------------------------- #
# Audio devices
# --------------------------------------------------------------------------- #

def list_input_devices() -> list[tuple[int, str]]:
    """(index, name) for every audio device that can record."""
    import sounddevice as sd
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
            if d["max_input_channels"] > 0]


def list_output_devices() -> list[tuple[int, str]]:
    """(index, name) for every audio device that can play."""
    import sounddevice as sd
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
            if d["max_output_channels"] > 0]


def find_respeaker() -> Optional[int]:
    """Index of the first ReSpeaker input device, or None."""
    for i, name in list_input_devices():
        if "respeaker" in name.lower():
            return i
    return None


def find_respeaker_output() -> Optional[int]:
    """Index of the ReSpeaker's output (its 3.5mm jack), or None."""
    for i, name in list_output_devices():
        if "respeaker" in name.lower():
            return i
    return None


def _check_device(device: Device, devices: list[tuple[int, str]], kind: str) -> None:
    """Raise ValueError for a device that doesn't exist.

    Moonshine reports a bad device on its background thread, so without this
    check speech can silently go nowhere.
    """
    if device is None:
        return
    if isinstance(device, int):
        ok = any(i == device for i, _ in devices)
    else:
        ok = any(device.lower() in name.lower() for _, name in devices)
    if not ok:
        listing = ", ".join(f"{i}: {name}" for i, name in devices) or "none"
        raise ValueError(f"No {kind} device {device!r}. Available: {listing}")


def device_name(device: Device) -> str:
    if device is None:
        return "system default"
    if isinstance(device, int):
        return dict(list_input_devices()).get(device, f"device {device}")
    return device


def device_name_out(device: Device) -> str:
    if device is None:
        return "system default"
    if isinstance(device, int):
        return dict(list_output_devices()).get(device, f"device {device}")
    return device


# --------------------------------------------------------------------------- #
# Live microphone listener
# --------------------------------------------------------------------------- #

class MoonshineListener:
    """
    Listens to a microphone and turns speech into finished lines of text.

    Callbacks run on Moonshine's worker thread, so keep them quick:
        on_partial(text)        - in-progress text of the line being spoken
        on_line(TranscriptLine) - each finished line, with timing metadata

    Finished lines are also queued, so callers can simply use listen() or
    lines() instead of callbacks. Use mute() while the tree is speaking so
    it doesn't transcribe its own voice.
    """

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        device: Device = None,
        on_partial: Optional[Callable[[str], None]] = None,
        on_line: Optional[Callable[[TranscriptLine], None]] = None,
        on_error: Optional[Callable[[BaseException], None]] = None,
    ):
        if model not in MODELS:
            raise ValueError(f"Unknown model {model!r}; choose from {', '.join(MODELS)}")
        self.model = model
        # Prefer the ReSpeaker when no device is given.
        _check_device(device, list_input_devices(), "input")
        self.device = device if device is not None else find_respeaker()
        self._on_partial = on_partial
        self._on_line = on_line
        self._on_error = on_error
        self._lines: "queue.Queue[str]" = queue.Queue()
        self._mic: Optional[MicTranscriber] = None
        self.load_seconds: Optional[float] = None

    # -- lifecycle --------------------------------------------------------- #

    def start(self) -> "MoonshineListener":
        """Load the model (downloading it on first use) and start listening."""
        if self._mic is not None:
            return self
        mic = (MicTranscriber()
               .model_arch(string_to_model_arch(self.model))
               .device(self.device)
               .on_line(self._handle_line))
        if self._on_partial:
            mic.on_text(self._on_partial)
        if self._on_error:
            mic.on_error(self._on_error)
        t0 = time.perf_counter()
        mic.load()
        self.load_seconds = time.perf_counter() - t0
        mic.start()
        self._mic = mic
        return self

    def stop(self) -> None:
        """Stop listening and release the microphone and model."""
        if self._mic is not None:
            try:
                self._mic.stop()
            finally:
                self._mic.close()
                self._mic = None

    def __enter__(self) -> "MoonshineListener":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    def mute(self, muted: bool = True) -> None:
        """Ignore audio while muted, e.g. while the tree is talking."""
        if self._mic is not None:
            self._mic.mute(muted)

    # -- reading lines ----------------------------------------------------- #

    def _handle_line(self, line: TranscriptLine) -> None:
        text = line.text.strip()
        if not text:
            return
        if self._on_line:
            self._on_line(line)
        self._lines.put(text)

    def listen(self, timeout: Optional[float] = None) -> Optional[str]:
        """Block until the next finished line; None if `timeout` seconds pass first."""
        try:
            return self._lines.get(timeout=timeout)
        except queue.Empty:
            return None

    def lines(self) -> Iterator[str]:
        """Yield finished lines forever (stop with CTRL-C or by breaking out)."""
        while True:
            # Short timeouts keep CTRL-C responsive.
            text = self.listen(timeout=0.2)
            if text is not None:
                yield text

    def clear(self) -> None:
        """Drop any lines heard but not yet read."""
        while True:
            try:
                self._lines.get_nowait()
            except queue.Empty:
                return


# --------------------------------------------------------------------------- #
# Text-to-speech
# --------------------------------------------------------------------------- #

def list_voices() -> dict[str, list[str]]:
    """English voices: {"present": [downloaded...], "downloadable": [...]}."""
    from moonshine_voice import list_tts_voices
    return list_tts_voices(TTS_LANGUAGE)


class MoonshineSpeaker:
    """
    Speaks text out loud with a Moonshine voice.

    Plays through the ReSpeaker's 3.5mm jack when it is connected, otherwise
    the system default output. Long text is split into sentences, and the
    first one starts playing while the rest are synthesized.
    """

    def __init__(self, voice: str = DEFAULT_VOICE, output_device: Device = None,
                 speed: Optional[float] = None, volume: Optional[float] = None):
        """volume is a playback gain: 1.0 is normal, 0.5 half as loud."""
        self.voice = voice
        self.volume = volume
        _check_device(output_device, list_output_devices(), "output")
        self.output_device = (output_device if output_device is not None
                              else find_respeaker_output())
        self.speed = speed
        self._tts = None
        self.load_seconds: Optional[float] = None

    def start(self) -> "MoonshineSpeaker":
        """Load the voice (downloading it on first use)."""
        if self._tts is None:
            from moonshine_voice.tts import TextToSpeech
            t0 = time.perf_counter()
            tts = (TextToSpeech().language(TTS_LANGUAGE).voice(self.voice)
                   .output_device(self.output_device))
            if self.volume is not None:
                tts.volume(self.volume)
            tts.load()
            self.load_seconds = time.perf_counter() - t0
            self._tts = tts
        return self

    def close(self) -> None:
        if self._tts is not None:
            try:
                self._tts.stop()
            finally:
                self._tts.close()
                self._tts = None

    def __enter__(self) -> "MoonshineSpeaker":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()

    def say(self, text: str, wait: bool = True) -> None:
        """Speak `text`. With wait=False, return at once and keep talking in the background."""
        self.start()._tts.say(text, speed=self.speed)
        if wait:
            self._tts.wait()

    def wait(self) -> None:
        """Block until everything queued with say() has been spoken."""
        if self._tts is not None:
            self._tts.wait()

    def is_talking(self) -> bool:
        return self._tts is not None and self._tts.is_talking()

    def stop_talking(self) -> None:
        """Cut off speech now and drop anything still queued."""
        if self._tts is not None:
            self._tts.stop()

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        """Render `text` to float32 samples in [-1, 1] without playing it."""
        samples, sr = self.start()._tts.synthesize(text, speed=self.speed)
        return np.asarray(samples, dtype=np.float32), sr

    def save_wav(self, text: str, path: Union[str, Path]) -> float:
        """Render `text` to a 16-bit mono WAV file; returns its length in seconds."""
        audio, sr = self.synthesize(text)
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        return len(pcm) / sr


# --------------------------------------------------------------------------- #
# WAV files
# --------------------------------------------------------------------------- #

@dataclass
class FileResult:
    lines: list[TranscriptLine]
    audio_seconds: float
    load_seconds: float
    transcribe_seconds: float

    @property
    def text(self) -> str:
        return " ".join(line.text.strip() for line in self.lines)

    @property
    def real_time_factor(self) -> float:
        return self.transcribe_seconds / self.audio_seconds if self.audio_seconds else 0.0


def sample_wav() -> Path:
    """A short speech sample bundled with moonshine_voice."""
    import moonshine_voice
    return Path(moonshine_voice.__file__).parent / "assets" / "beckett.wav"


def read_wav(path: Union[str, Path]) -> tuple[np.ndarray, int]:
    """Read a PCM WAV file as mono float32 in [-1, 1], with its sample rate."""
    with wave.open(str(path), "rb") as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif width == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif width == 1:
        audio = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {width} bytes")
    if ch > 1:
        audio = audio.reshape(-1, ch).mean(axis=1)
    return audio, sr


def transcribe_file(path: Union[str, Path], model: str = DEFAULT_MODEL) -> FileResult:
    """Transcribe a whole WAV file and report timings."""
    audio, sr = read_wav(path)
    t0 = time.perf_counter()
    model_path, arch = get_model_for_language("en", string_to_model_arch(model))
    with Transcriber(model_path=model_path, model_arch=arch) as tr:
        t1 = time.perf_counter()
        transcript = tr.transcribe_without_streaming(audio.tolist(), sample_rate=sr)
        t2 = time.perf_counter()
    return FileResult(lines=list(transcript.lines), audio_seconds=len(audio) / sr,
                      load_seconds=t1 - t0, transcribe_seconds=t2 - t1)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _parse_device(value: Optional[str]) -> Device:
    if value is None:
        return None
    return int(value) if value.isdigit() else value


def _run_file(path: str, model: str) -> int:
    wav = sample_wav() if path == "sample" else Path(path)
    if not wav.exists():
        print(f"Error: {wav} not found", file=sys.stderr)
        return 1
    result = transcribe_file(wav, model)
    print(f"File: {wav.name} ({result.audio_seconds:.1f}s) | model: {model}")
    for line in result.lines:
        print(f"[{line.start_time:6.2f}s] {line.text}")
    print(f"\nModel load {result.load_seconds:.2f}s | transcription "
          f"{result.transcribe_seconds:.2f}s (real-time factor {result.real_time_factor:.2f})")
    return 0


def _run_mic(model: str, device: Device, once: bool, timeout: Optional[float]) -> int:
    def show_partial(text: str) -> None:
        print(f"\r  … {text}"[:120].ljust(80), end="", flush=True)

    def show_line(line: TranscriptLine) -> None:
        print(f"\r> {line.text}".ljust(80) +
              f"  [{line.duration:.1f}s speech, {line.last_transcription_latency_ms} ms latency]")

    ear = MoonshineListener(model, device, on_partial=show_partial, on_line=show_line,
                            on_error=lambda e: print(f"\nError: {e}", file=sys.stderr))
    if ear.device is None:
        print("ReSpeaker not found; using the system default input device.")
    print(f"Input device: {device_name(ear.device)} | model: {model}")

    with ear:
        print(f"Model loaded in {ear.load_seconds:.2f}s. Speak now"
              f"{'' if once else ' (CTRL-C to stop)'}.\n")
        if once:
            text = ear.listen(timeout=timeout)
            if text is None:
                print(f"No speech heard within {timeout:.0f}s.", file=sys.stderr)
                return 1
            return 0
        # Lines are printed by show_line; this loop only waits, checking the
        # deadline even when nobody is speaking.
        deadline = time.monotonic() + timeout if timeout else None
        while deadline is None or time.monotonic() < deadline:
            ear.listen(timeout=0.2)
        return 0


def _run_say(text: str, voice: str, device: Device, speed: Optional[float],
             wav: Optional[str], volume: Optional[float] = None) -> int:
    with MoonshineSpeaker(voice, device, speed, volume) as mouth:
        print(f"Voice: {voice} loaded in {mouth.load_seconds:.2f}s")
        if wav:
            t0 = time.perf_counter()
            seconds = mouth.save_wav(text, wav)
            took = time.perf_counter() - t0
            print(f"Saved {wav}: {seconds:.1f}s of speech, synthesized in {took:.2f}s "
                  f"(real-time factor {took / seconds:.2f})")
        else:
            print(f"Output device: {device_name_out(mouth.output_device)}")
            t0 = time.perf_counter()
            mouth.say(text)
            print(f"Spoke in {time.perf_counter() - t0:.2f}s")
    return 0


def _run_echo(model: str, in_device: Device, voice: str, out_device: Device,
              speed: Optional[float], timeout: Optional[float]) -> int:
    """Repeat back each finished line: a full listen -> speak round trip."""
    with MoonshineSpeaker(voice, out_device, speed) as mouth, \
         MoonshineListener(model, in_device) as ear:
        print(f"Listening on {device_name(ear.device)} ({model}), speaking with "
              f"{voice} on {device_name_out(mouth.output_device)}.")
        print(f"Say something{'' if timeout else ' (CTRL-C to stop)'}.\n")
        deadline = time.monotonic() + timeout if timeout else None
        while deadline is None or time.monotonic() < deadline:
            text = ear.listen(timeout=0.2)
            if text is None:
                continue
            print(f"> {text}")
            ear.mute(True)            # don't transcribe our own voice
            try:
                mouth.say(f"You said: {text}")
            finally:
                ear.clear()
                ear.mute(False)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Offline speech-to-text and text-to-speech with Moonshine.")
    p.add_argument("-m", "--model", default=DEFAULT_MODEL, choices=MODELS,
                   help=f"Model (default: {DEFAULT_MODEL})")
    p.add_argument("-d", "--device", help="Input device index or name (default: ReSpeaker, else system default)")
    p.add_argument("-f", "--file", help="Transcribe a WAV file instead ('sample' for a bundled one)")
    p.add_argument("--once", action="store_true", help="Exit after the first finished line")
    p.add_argument("-t", "--timeout", type=float,
                   help="Stop after this many seconds (with --once: wait this long for speech, default 30)")
    p.add_argument("--list-devices", action="store_true", help="List audio devices and exit")
    tts = p.add_argument_group("text-to-speech")
    tts.add_argument("--say", metavar="TEXT", help="Speak TEXT and exit")
    tts.add_argument("--echo", action="store_true", help="Listen, and repeat back each line heard")
    tts.add_argument("-v", "--voice", default=DEFAULT_VOICE, help=f"Voice (default: {DEFAULT_VOICE})")
    tts.add_argument("-o", "--output-device", help="Output device index or name (default: ReSpeaker, else system default)")
    tts.add_argument("--speed", type=float, help="Speech speed multiplier, e.g. 0.9 or 1.2")
    tts.add_argument("--volume", type=float, help="Speech volume gain, e.g. 0.5 (1.0 = normal)")
    tts.add_argument("--wav", metavar="PATH", help="With --say, save the speech to a WAV file instead of playing it")
    tts.add_argument("--list-voices", action="store_true", help="List English voices and exit")
    args = p.parse_args(argv)
    if args.wav and not args.say:
        p.error("--wav needs --say TEXT")

    try:
        if args.list_devices:
            for label, devices in (("Input", list_input_devices()),
                                   ("Output", list_output_devices())):
                print(f"{label} devices:")
                for i, name in devices:
                    print(f"  {i:3d}  {name}")
                if not devices:
                    print("  (none)")
            return 0
        if args.list_voices:
            voices = list_voices()
            for v in sorted(set(voices["present"]) | set(voices["downloadable"])):
                print(f"{v}{'  (downloaded)' if v in voices['present'] else ''}")
            return 0
        if args.say:
            return _run_say(args.say, args.voice, _parse_device(args.output_device),
                            args.speed, args.wav, args.volume)
        if args.echo:
            return _run_echo(args.model, _parse_device(args.device), args.voice,
                             _parse_device(args.output_device), args.speed, args.timeout)
        if args.file:
            return _run_file(args.file, args.model)
        timeout = args.timeout if args.timeout or not args.once else 30.0
        return _run_mic(args.model, _parse_device(args.device), args.once, timeout)
    except (MoonshineError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
