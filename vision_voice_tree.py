#!/usr/bin/env python3
"""
vision_voice_tree.py
====================

The offline voice-controlled Christmas tree, rebuilt on the Raspberry Pi 5's
on-device AI stack:

* **Speech-to-text and text-to-speech: Moonshine** (moonshine_chat.py), on the
  CPU. Replaces Vosk and pyttsx3/Piper.
* **AI engine: the AI HAT+ 2 (Hailo-10H)**. It runs the LLM for "joke" and
  "flatter" (qwen2 via hailo-ollama, see hailo_chat.py).
* **Camera trigger:** NanoDet-Plus person detection on the CPU. When a person
  comes into view, the tree switches to disco mode.
* **Faces:** OpenCV YuNet + SFace on the CPU recognise faces. The tree
  says hello whenever someone turns up, remembers new faces in faces.json
  (fingerprints, not photos), and learns names from "christmas tree my
  name is <name>". "christmas tree forget me" removes a face.

Voice commands work as in offline_voice_tree.py: "christmas tree <command>",
where <command> is a colour (red, green, blue, yellow, orange, purple, white,
pink, brown, black), disco, phase, gb, speak, sing, generate, joke or flatter.
Moonshine transcribes free speech, so "christmas tree generate <any words>"
now speaks those words (falling back to the default message).

Why the camera doesn't use the Hailo
------------------------------------
The Hailo-10H serves one process at a time, and hailo-ollama needs it for the
LLM. Person detection used to share it by handing the Hailo back and forth,
but every joke then reloaded the LLM (11-15 s), and closing HailoRT while the
tree was stopping sometimes crashed or wedged the chip until a reboot. Now
only hailo-ollama opens the Hailo, the LLM stays loaded, and after the first
joke replies take about a second.

Everything is logged to the terminal: what the mic heard, mode changes and why,
people and faces arriving and leaving, LLM replies and audio playback.

Run (with the xmastree virtualenv active):
    hailo-ollama &                      # optional: started automatically if needed
    python vision_voice_tree.py
    python vision_voice_tree.py --no-camera
    python vision_voice_tree.py --confidence 0.6 --absent-seconds 10 -v

Stop with CTRL-C.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.request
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

DEFAULT_LLM = "qwen2:1.5b"

HARDCODED_JOKE = os.environ.get("JOKE_TEXT")  # same override as offline_voice_tree.py

# Spoken if the LLM can't be reached, so the command still does something.
# Seed bank of proven Christmas jokes: (topic, joke). Each joke request shows
# the LLM a random handful as examples, and a bank joke is told whenever the
# LLM's reply isn't a usable joke.
JOKE_BANK = [
    ("snowmen", "What do snowmen eat for breakfast? Frosted Flakes!"),
    ("snowmen", "What do snowmen call their children? Chill-dren!"),
    ("snowmen", "Where do snowmen keep their money? In a snowbank!"),
    ("snowmen", "What do snowmen wear on their heads? Ice caps!"),
    ("snowmen", "What do you get if you cross a snowman with a vampire? Frostbite!"),
    ("reindeer", "How does Rudolph know when Christmas is coming? He checks his calen-deer!"),
    ("reindeer", "Why did Rudolph get a bad school report? He went down in history!"),
    ("reindeer", "What is a reindeer's favourite party game? Hide and sleigh!"),
    ("reindeer", "What do you call a reindeer with no eyes? No idea!"),
    ("elves", "What do elves learn at school? The elf-abet!"),
    ("elves", "What do elves do after school? Their gnome-work!"),
    ("elves", "What do you call an elf who sings? A wrapper!"),
    ("elves", "Why was the elf so sad? He had low elf-esteem!"),
    ("Santa", "What do you call Santa when he stops moving? Santa Pause!"),
    ("Santa", "Why does Santa have three gardens? So he can ho, ho, ho!"),
    ("Santa", "What does Santa get if he's stuck in a chimney? Claus-trophobia!"),
    ("Santa", "What do you call Santa's little helpers? Subordinate clauses!"),
    ("Santa", "What do you call Santa when he's run out of money? Saint Nickel-less!"),
    ("Santa", "What is Santa's favourite kind of music? Wrap music!"),
    ("Christmas trees", "Why are Christmas trees so bad at knitting? They keep dropping their needles!"),
    ("Christmas trees", "Why did the Christmas tree go to the barber? It needed a little trim!"),
    ("Christmas trees", "What did the Christmas tree say to the bauble? Quit hanging around!"),
    ("Christmas trees", "How do Christmas trees read their emails? They log on!"),
    ("the turkey", "Why was the turkey in the pop group? It was the only one with drumsticks!"),
    ("the turkey", "Why did the turkey say no to pudding? It was already stuffed!"),
    ("presents", "What do you call people bragging about their chess sets at Christmas? Chess nuts boasting by an open fire!"),
    ("angels", "What do angels say when they answer the phone? Halo!"),
    ("mince pies", "Why did the mince pie go to the dentist? It needed a filling!"),
    ("Christmas crackers", "What did one Christmas cracker say to the other? My pop is bigger than yours!"),
    ("penguins", "What do penguins sing on Santa's birthday? Freeze a jolly good fellow!"),
    ("gingerbread men", "What did the gingerbread man put on his bed? A cookie sheet!"),
    ("sheep", "How do sheep say Merry Christmas? Fleece Navidad!"),
    ("cats", "What do you call a cat on the beach at Christmas? Sandy Claws!"),
    ("sharks", "Who delivers presents to baby sharks? Santa Jaws!"),
    ("monkeys", "What do monkeys sing at Christmas? Jungle bells, jungle bells!"),
    ("Christmas carols", "What is every parent's favourite Christmas carol? Silent Night!"),
    ("tinsel", "Why did the tinsel go to school? To get a little brighter!"),
    ("Christmas", "Why is Christmas like a day at the office? You do all the work and the man in the suit gets the credit!"),
]
FALLBACK_FLATTERY = [
    "You are so dazzling that my fairy lights have asked for your autograph.",
    "Frankly, you outshine my star, and I don't say that to just anyone.",
    "If Santa had any sense, he'd put you at the top of the nice list and retire.",
    "You're so brilliant, the reindeer navigate by you instead of Rudolph.",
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

    def begin_audio(self, display_mode: Optional[str], reason: str) -> None:
        """display_mode None keeps the current lights."""
        with self._lock:
            self.last_mode = self._mode
            self.audio_active = True
            if display_mode is not None:
                self._mode = display_mode
                log("mode", f"{self.last_mode} -> {display_mode} ({reason})")

    def end_audio(self) -> None:
        with self._lock:
            self.audio_active = False
            if self._mode != self.last_mode:
                log("mode", f"{self._mode} -> {self.last_mode} (audio finished)")
            self._mode = self.last_mode


# -----------------------------------------------------------------------------
# LED output
# -----------------------------------------------------------------------------

class BufferedTree:
    """
    Stands in for RGBXmasTree inside XmasTreeController.

    tree.py sends the whole 25-LED frame every time a single LED changes, and
    GPIO12/25 aren't hardware SPI pins, so gpiozero sends every bit from
    Python. XmasTreeController sets each LED separately, 20 times a second:
    about 520 full transfers a second, which used most of a CPU core even for
    a solid colour. Here LED changes go into a buffer, and a thread sends the
    buffer at most `fps` times a second, and only when it changed.
    """

    def __init__(self, tree: RGBXmasTree, fps: float = 20.0):
        self.tree = tree
        self._buffer = list(tree.value)
        self._sent = None                # last frame sent to the LEDs
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._pixels = [_BufferedPixel(self, i) for i in range(len(tree))]
        self._period = 1.0 / fps
        self._thread = threading.Thread(target=self._send_loop, daemon=True, name="leds")
        self._thread.start()

    def __len__(self) -> int:
        return len(self._pixels)

    def __getitem__(self, index: int) -> "_BufferedPixel":
        return self._pixels[index]

    def _get(self, index: int):
        return self._buffer[index]

    def _set(self, index: int, rgb) -> None:
        with self._lock:
            self._buffer[index] = rgb

    def _send_loop(self) -> None:
        # Compare whole frames: the controller sets the star to the solid colour
        # and straight back to white every frame, which isn't a real change.
        while not self._closed.wait(self._period):
            with self._lock:
                frame = tuple(self._buffer)
            if frame != self._sent:
                self._sent = frame
                try:
                    self.tree.value = frame
                except Exception:
                    return             # GPIO closed during shutdown

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        self._thread.join(timeout=1.0)
        try:
            self.tree.off()
            self.tree.close()
        except Exception:
            pass


class _BufferedPixel:
    def __init__(self, parent: BufferedTree, index: int):
        self._parent, self._index = parent, index

    @property
    def color(self):
        from colorzero import Color
        return Color(*self._parent._get(self._index))

    @color.setter
    def color(self, c) -> None:
        r, g, b = c
        self._parent._set(self._index, (r, g, b))


# -----------------------------------------------------------------------------
# Face recognition and memory (OpenCV YuNet + SFace, on the CPU)
# -----------------------------------------------------------------------------

VISION_MODELS_DIR = Path(__file__).parent / "vision_models"
PERSON_MODEL = "object_detection_nanodet_2022nov.onnx"
VISION_MODEL_URLS = {
    PERSON_MODEL:
        "https://github.com/opencv/opencv_zoo/raw/main/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx",
    "face_detection_yunet_2023mar.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
# SFace cosine similarity cut-offs. OpenCV recommends 0.363 for "same person",
# but at that level one person was saved twice and the duplicate collected
# fingerprints from wrong matches, so the tree is stricter:
FACE_MATCH = 0.45      # at or above: recognised as that face
FACE_LEARN = 0.50      # at or above: confident enough to add a new view of the face
FACE_STRANGER = 0.30   # below: nobody it knows, may be saved as a new face
FACE_MARGIN = 0.08     # best match must beat the next-best face by this much


def ensure_vision_models(directory: Path = VISION_MODELS_DIR) -> bool:
    """Download the OpenCV person and face models (~43 MB) on first use."""
    directory.mkdir(exist_ok=True)
    for name, url in VISION_MODEL_URLS.items():
        path = directory / name
        if path.exists() and path.stat().st_size > 0:
            continue
        log("camera", f"downloading {name}...")
        try:
            tmp = path.with_suffix(".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.rename(path)
        except Exception as e:
            log("camera", f"could not download {name}: {e}")
            return False
    return True


def _cosine(a, b) -> float:
    import numpy as np
    a, b = np.asarray(a, dtype=np.float32).ravel(), np.asarray(b, dtype=np.float32).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


class FaceMemory:
    """
    The faces the tree has met, saved to a JSON file.

    Each face keeps up to `max_embeddings` SFace fingerprints (128 numbers
    each; no photos are stored), an optional name, and visit counts. Several
    fingerprints per face help it recognise people from different angles.
    """

    def __init__(self, path: Path, threshold: float = FACE_MATCH,
                 max_embeddings: int = 10):
        self.path = Path(path)
        self.threshold = threshold
        self.max_embeddings = max_embeddings
        self._lock = threading.Lock()
        self.faces: list[dict] = []
        self.recent_id: Optional[int] = None    # face seen most recently...
        self.recent_at = 0.0                    # ...and when (monotonic)
        if self.path.exists():
            try:
                self.faces = json.loads(self.path.read_text()).get("faces", [])
            except (OSError, ValueError) as e:
                log("face", f"could not read {self.path.name} ({e}); starting with no faces")

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"faces": self.faces}))
        tmp.replace(self.path)

    @staticmethod
    def label(face: dict) -> str:
        return face.get("name") or f"visitor {face['id']}"

    def match(self, feature) -> tuple[Optional[dict], float, float]:
        """(best face, its similarity, next-best face's similarity). The face is
        None below the match threshold."""
        with self._lock:
            sims = sorted(((max(_cosine(feature, e) for e in face["embeddings"]), face["id"], face)
                           for face in self.faces), key=lambda x: x[0], reverse=True)
            best_sim, _, best = sims[0] if sims else (-1.0, 0, None)
            second = sims[1][0] if len(sims) > 1 else -1.0
            return (best if best_sim >= self.threshold else None), best_sim, second

    def enroll(self, feature) -> dict:
        with self._lock:
            face = {"id": max((f["id"] for f in self.faces), default=0) + 1, "name": None,
                    "embeddings": [list(map(float, feature.ravel()))],
                    "first_seen": time.strftime("%Y-%m-%d %H:%M:%S"), "visits": 0}
            self.faces.append(face)
            self._save()
            return face

    def seen(self, face: dict, feature, similarity: float, new_visit: bool) -> None:
        """Record a sighting; keep the fingerprint if it adds a new angle."""
        with self._lock:
            self.recent_id, self.recent_at = face["id"], time.monotonic()
            changed = False
            if new_visit:
                face["visits"] = face.get("visits", 0) + 1
                face["last_visit"] = time.strftime("%Y-%m-%d %H:%M:%S")
                changed = True
            # Only learn new views from confident matches (but not near-copies
            # of a view it already has), so a wrong match can't build up.
            if FACE_LEARN <= similarity < 0.8 and len(face["embeddings"]) < self.max_embeddings:
                face["embeddings"].append(list(map(float, feature.ravel())))
                changed = True
            if changed:
                self._save()

    def recent_face(self, within: float = 30.0) -> Optional[dict]:
        with self._lock:
            if self.recent_id is None or time.monotonic() - self.recent_at > within:
                return None
            return next((f for f in self.faces if f["id"] == self.recent_id), None)

    def set_name(self, face: dict, name: str) -> None:
        with self._lock:
            face["name"] = name
            self._save()

    def forget(self, face: dict) -> None:
        with self._lock:
            self.faces = [f for f in self.faces if f["id"] != face["id"]]
            if self.recent_id == face["id"]:
                self.recent_id = None
            self._save()


class FaceGreeter:
    """
    Finds faces in camera frames, recognises them, and says hello.

    A face is greeted when it turns up after `greet_after` seconds out of
    view (and the first time it is seen in a session). Guards against
    mistakes:
      * faces narrower than `min_face_px` (far away, or in photos) are ignored;
      * a close call between two known faces gets a plain "Hello!", not a name;
      * a face below the match threshold but not clearly a stranger is
        probably someone known at a bad angle, so it isn't saved as new;
      * a new face is only saved after two sightings in a row.
    """

    NEW_GREETING = ("Hello! I don't think we've met. Merry Christmas! "
                    "If you'd like me to remember you, say: Christmas tree, my name is, "
                    "and then your name.")
    KNOWN_GREETINGS = ["Hello again, {name}!", "Welcome back, {name}! Merry Christmas!",
                       "Hi {name}, lovely to see you again."]
    UNNAMED_GREETING = "Hello again! I remember you, but I don't know your name yet."
    UNSURE_GREETING = "Hello there! Merry Christmas!"

    def __init__(self, memory: FaceMemory, audio: "AudioController", greet_after: float,
                 min_face_px: int = 70, verbose: bool = False):
        import cv2
        self.cv2 = cv2
        self.memory = memory
        self.audio = audio
        self.greet_after = greet_after
        self.min_face_px = min_face_px
        self.verbose = verbose
        self.size = (640, 360)
        self.detector = cv2.FaceDetectorYN.create(
            str(VISION_MODELS_DIR / "face_detection_yunet_2023mar.onnx"), "", self.size, 0.8)
        self.recognizer = cv2.FaceRecognizerSF.create(
            str(VISION_MODELS_DIR / "face_recognition_sface_2021dec.onnx"), "")
        self._last_seen: dict[int, float] = {}   # face id -> monotonic time, this session
        self._candidate = None                   # unknown face waiting for a 2nd sighting
        self._candidate_at = 0.0
        self._unsure_greeted = -1e9              # last plain "Hello!" for a close call

    def process(self, frame_bgrx, now: float) -> None:
        """frame_bgrx: picamera2 XRGB8888 array (BGRA byte order)."""
        import numpy as np
        cv2 = self.cv2
        img = cv2.resize(np.ascontiguousarray(frame_bgrx[:, :, :3]), self.size)
        _, faces = self.detector.detect(img)
        if faces is None:
            return
        for f in faces:
            if f[2] < self.min_face_px:          # too small (far away) to recognise
                continue
            feature = self.recognizer.feature(self.recognizer.alignCrop(img, f))
            face, sim, second = self.memory.match(feature)
            if self.verbose:
                who = self.memory.label(face) if face else "unknown"
                log("face", f"{who} (similarity {sim:.2f}, next best {second:.2f}, "
                            f"width {f[2]:.0f}px, detection {f[-1]:.2f})")
            if face is not None and sim - second < FACE_MARGIN:
                self._unsure(face, sim, second, now)
                continue
            if face is None:
                if sim < FACE_STRANGER:
                    self._unknown(feature, now)
                elif self.verbose:
                    log("face", f"not sure who this is (best {sim:.2f}); waiting for a clearer view")
                continue
            last = self._last_seen.get(face["id"])
            new_visit = last is None or now - last > self.greet_after
            self._last_seen[face["id"]] = now
            self.memory.seen(face, feature, sim, new_visit)
            if new_visit:
                name = face.get("name")
                log("face", f"recognised {self.memory.label(face)} (similarity {sim:.2f}, "
                            f"visit {face.get('visits', 1)})")
                text = (random.choice(self.KNOWN_GREETINGS).format(name=name) if name
                        else self.UNNAMED_GREETING)
                self._greet(face, text)

    def _unsure(self, face: dict, sim: float, second: float, now: float) -> None:
        """Two known faces are almost equally likely: say hello without a name."""
        if now - self._unsure_greeted < self.greet_after:
            return
        self._unsure_greeted = now
        log("face", f"not sure who this is ({self.memory.label(face)} {sim:.2f}, "
                    f"next best {second:.2f}); greeting without a name")
        if self.audio.busy not in MUSIC:
            self.audio.request("greet", self.UNSURE_GREETING)

    def _unknown(self, feature, now: float) -> None:
        if (self._candidate is not None and now - self._candidate_at < 3.0
                and _cosine(self._candidate, feature) >= FACE_MATCH):
            self._candidate = None
            face = self.memory.enroll(feature)
            self._last_seen[face["id"]] = now
            self.memory.seen(face, feature, 1.0, new_visit=True)
            log("face", f"new face, remembered as {self.memory.label(face)} "
                        f"({len(self.memory.faces)} faces in {self.memory.path.name})")
            self._greet(face, self.NEW_GREETING)
        else:
            self._candidate, self._candidate_at = feature, now

    def _greet(self, face: dict, text: str) -> None:
        if self.audio.busy in MUSIC:
            log("face", f"not greeting {self.memory.label(face)}: {self.audio.busy} is playing")
            return
        log("face", f"greeting {self.memory.label(face)}")
        self.audio.request("greet", text)


# -----------------------------------------------------------------------------
# Person detection (NanoDet-Plus, on the CPU)
# -----------------------------------------------------------------------------

class NanoDetPersons:
    """
    NanoDet-Plus-m (COCO, 416x416 input) from opencv_zoo, run with OpenCV DNN.

    About 150 ms of CPU per frame, single-threaded, on a Pi 5 (YOLOX-s took several
    times longer). It finds
    people from any side, including from behind, which face detection can't.
    """

    SIZE = 416
    STRIDES = (8, 16, 32)
    REG_MAX = 7          # each box side is a distribution over 8 distance bins
    MEAN = (103.53, 116.28, 123.675)   # BGR, as in opencv_zoo's NanoDet demo
    STD = (57.375, 57.12, 58.395)

    def __init__(self, path: Path):
        import cv2
        import numpy as np
        self.cv2, self.np = cv2, np
        self.net = cv2.dnn.readNet(str(path))
        self.out_names = self.net.getUnconnectedOutLayersNames()
        self.project = np.arange(self.REG_MAX + 1, dtype=np.float32)
        self.centres = []
        for s in self.STRIDES:
            n = int(np.ceil(self.SIZE / s))
            xv, yv = np.meshgrid(np.arange(n) * s, np.arange(n) * s)
            self.centres.append(np.column_stack((xv.ravel() + 0.5 * (s - 1),
                                                 yv.ravel() + 0.5 * (s - 1))))

    def people(self, bgr, threshold: float = 0.5) -> list[float]:
        """Confidence of each person in a BGR frame, after removing duplicate boxes."""
        cv2, np = self.cv2, self.np
        h, w = bgr.shape[:2]
        scale = self.SIZE / max(h, w)
        nh, nw = int(round(h * scale)), int(round(w * scale))
        canvas = np.zeros((self.SIZE, self.SIZE, 3), np.float32)
        canvas[:nh, :nw] = cv2.resize(bgr, (nw, nh))
        canvas = (canvas - np.float32(self.MEAN)) / np.float32(self.STD)
        self.net.setInput(cv2.dnn.blobFromImage(canvas))
        outs = self.net.forward(self.out_names)            # (scores, boxes) per stride
        boxes, scores = [], []
        for stride, cls, reg, centres in zip(self.STRIDES, outs[0::2], outs[1::2], self.centres):
            person = cls.reshape(-1, 80)[:, 0]             # COCO class 0 = person
            keep = person >= threshold
            if not keep.any():
                continue
            d = reg.reshape(-1, 4 * (self.REG_MAX + 1))[keep].reshape(-1, self.REG_MAX + 1)
            d = np.exp(d - d.max(axis=1, keepdims=True))
            d = ((d / d.sum(axis=1, keepdims=True)) @ self.project).reshape(-1, 4) * stride
            c = centres[keep]                              # d = left, top, right, bottom
            for (cx, cy), (l, t, r, b) in zip(c.tolist(), d.tolist()):
                boxes.append([cx - l, cy - t, l + r, t + b])
            scores.extend(person[keep].tolist())
        if not boxes:
            return []
        keep_idx = cv2.dnn.NMSBoxes(boxes, scores, threshold, 0.5)
        return [scores[i] for i in np.array(keep_idx).ravel()]


class PersonDetector(threading.Thread):
    """
    Watches the camera and switches the tree to disco when a person appears.

    Hysteresis keeps it from flickering. A person counts as arrived after
    `min_frames` consecutive frames with a detection, and as gone after
    `absent_seconds` with none. Only an arrival changes the mode, so a voice
    command given while someone is in view still holds.
    """

    def __init__(self, state: State, confidence: float, absent_seconds: float, fps: float,
                 min_frames: int = 2, verbose: bool = False,
                 faces: Optional[FaceGreeter] = None,
                 face_period_present: float = 0.5, face_period_idle: float = 2.0):
        super().__init__(daemon=True, name="camera")
        self.faces = faces
        # Faces are checked often while someone is in view (a new face needs
        # two sightings in a row before it's greeted), and occasionally
        # otherwise, in case the person detector misses someone.
        self.face_period_present = face_period_present
        self.face_period_idle = face_period_idle
        self._face_due = 0.0
        self.state = state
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
            import cv2
            # One thread per model run. OpenCV's default thread pool made each
            # check ~40% more expensive in CPU time (threads waiting on each
            # other), and Moonshine needs the cores while someone is talking.
            cv2.setNumThreads(1)
            from picamera2 import Picamera2
            model = NanoDetPersons(VISION_MODELS_DIR / PERSON_MODEL)
            self.cam = Picamera2()
            self.cam.configure(self.cam.create_preview_configuration(
                main={"size": (1280, 720), "format": "XRGB8888"}, buffer_count=4))
            self.cam.start()
        except Exception as e:
            log("camera", f"disabled: {e}")
            return
        log("camera", f"watching for people with NanoDet-Plus on the CPU "
                      f"(confidence >= {self.confidence}, {1 / self.period:.0f} checks/s)")
        if self.faces:
            log("face", f"watching for faces on the CPU ({1 / self.face_period_present:.0f} "
                        f"checks/s with someone in view, every {self.face_period_idle:.0f}s otherwise), "
                        f"{len(self.faces.memory.faces)} faces remembered")
        person_due = 0.0
        try:
            while not self.state.stop_event.is_set():
                t0 = time.monotonic()
                check_person = t0 >= person_due
                check_face = self.faces is not None and t0 >= self._face_due
                if not (check_person or check_face):
                    time.sleep(min(person_due, self._face_due) - t0)
                    continue
                frame = self.cam.capture_array("main")             # BGRA byte order
                if check_person:
                    person_due = t0 + self.period
                    # On an arrival, _update() makes the face check due at once.
                    self._update(model.people(self.np_bgr(frame), self.confidence),
                                 time.monotonic())
                    check_face = self.faces is not None and time.monotonic() >= self._face_due
                if check_face:
                    self._face_due = t0 + (self.face_period_present if self.present
                                           else self.face_period_idle)
                    try:
                        self.faces.process(frame, time.monotonic())
                    except Exception as e:
                        log("face", f"error: {e}")
        except Exception as e:
            log("camera", f"stopped after an error: {e}")
        finally:
            try:
                self.cam.stop()
                self.cam.close()
            except Exception:
                pass
            log("camera", "stopped")

    @staticmethod
    def np_bgr(frame):
        import numpy as np
        return np.ascontiguousarray(frame[:, :, :3])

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
                    self._face_due = 0.0          # look for a face straight away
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

# A model as small as qwen2:1.5b copies patterns rather than following
# abstract instructions, so jokes and flattery are asked for "few-shot": a
# handful of good examples are sent as earlier turns of the conversation, then
# the real request on a new topic.
JOKE_SYSTEM = ("You are a cheerful talking Christmas tree who tells short, family-friendly "
               "Christmas jokes. Every joke is a pun in two parts: a question, then a short "
               "punchline that plays on a word. Reply with the joke only, on one line.")
JOKE_SHOTS = 6        # bank jokes shown as examples per request
JOKE_TOPICS = sorted({t for t, _ in JOKE_BANK} | {
    "carol singers", "Christmas pudding", "stockings", "Santa's sleigh", "snowflakes",
    "baubles", "chimneys", "mistletoe", "the North Pole", "sprouts"})

FLATTERY_SYSTEM = ("You are a cheerful talking Christmas tree who pays people absurdly "
                   "over-the-top, funny compliments with a Christmas twist. Reply with one or "
                   "two short sentences only.")
FLATTERY_EXAMPLES = [
    ("my smile", "Your smile is so bright, I've had to ask the fairy lights to take the night off!"),
    ("my style", "You're so stylish, the tinsel has started copying your outfit!"),
    ("my kindness", "You're so kind, Santa has moved you to a special nice list he keeps just for you!"),
]
FLATTERY_TOPICS = ["my laugh", "my intelligence", "my taste in music", "my dancing",
                   "my hair", "my energy", "my cooking", "my sense of humour",
                   "my singing", "my wisdom"]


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

    # Like Ollama, hailo-ollama unloads an idle model after a few minutes, and
    # reloading it takes ~11 s. -1 asks it to keep the model loaded indefinitely
    # (the tree is the only user of the Hailo).
    KEEP_ALIVE = -1

    def __init__(self, model: str, host: str, autostart: bool, joke_source: str = "bank"):
        # joke_source: "bank" (always a bank joke), "mix" (LLM a quarter of the
        # time) or "llm" (LLM, with a bank joke if its reply isn't usable).
        self.joke_source = joke_source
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

    def warm_up(self) -> None:
        """Load the model onto the Hailo now (~10 s), so the first joke is quick."""
        log("llm", f"loading {self.model} onto the Hailo...")
        t0 = time.perf_counter()
        try:
            self.client.chat([{"role": "user", "content": "Hi"}], options={"num_predict": 1},
                             keep_alive=self.KEEP_ALIVE)
            log("llm", f"{self.model} ready on the Hailo ({time.perf_counter() - t0:.1f}s)")
        except HailoError as e:
            log("llm", f"warm-up failed: {e}")

    def ask(self, messages: list[dict], max_tokens: int = 60) -> Optional[str]:
        """Run a chat on the Hailo; the cleaned reply, or None on failure."""
        log("llm", f"asking {self.model} on the Hailo...")
        t0 = time.perf_counter()
        try:
            reply = "".join(self.client.chat_stream(
                messages, options={"temperature": 0.8, "num_predict": max_tokens},
                keep_alive=self.KEEP_ALIVE))
        except HailoError as e:
            log("llm", f"failed: {e}")
            return None
        reply = _clean_reply(reply.split("\n")[0].strip())   # first line only
        log("llm", f"reply in {time.perf_counter() - t0:.1f}s: {reply}")
        return reply or None

    @staticmethod
    def _few_shot(system: str, examples: list[tuple[str, str]], ask: str, topic: str) -> list[dict]:
        messages = [{"role": "system", "content": system}]
        for t, answer in examples:
            messages += [{"role": "user", "content": ask.format(topic=t)},
                         {"role": "assistant", "content": answer}]
        messages.append({"role": "user", "content": ask.format(topic=topic)})
        return messages

    @staticmethod
    def _remember(previous: list[str], item: str) -> None:
        previous.append(item)
        del previous[:-60]            # longer than the bank: every joke before any repeat

    def _good_joke(self, text: str) -> bool:
        """A question, then a punchline, that hasn't been told recently.
        Retelling a bank joke is fine: those are known to be funny."""
        q, sep, punchline = text.partition("?")
        if not sep or len(q.split()) < 4 or not punchline.strip() or len(text.split()) > 30:
            return False
        return text.lower() not in (k.lower() for k in self.previous_jokes)

    def joke(self) -> str:
        if HARDCODED_JOKE:
            return HARDCODED_JOKE
        if self.joke_source == "llm" or (self.joke_source == "mix" and random.random() < 0.25):
            reply = self._llm_joke()
            if reply:
                return reply
            log("llm", "falling back to a bank joke")
        return self._bank_joke()

    def _bank_joke(self) -> str:
        """A bank joke not told yet (or, once all have been told, the least recent)."""
        bank = [j for _, j in JOKE_BANK]
        unused = [j for j in bank if j not in self.previous_jokes]
        if not unused:                                     # all told: start a new round
            self.previous_jokes.clear()
            unused = bank
        joke = random.choice(unused)
        self._remember(self.previous_jokes, joke)
        log("joke", f"from the joke bank ({len(bank)} jokes)")
        return joke

    def _llm_joke(self) -> Optional[str]:
        for topic in random.sample(JOKE_TOPICS, 2):         # one retry on a bad reply
            shots = random.sample([e for e in JOKE_BANK if e[0] != topic], JOKE_SHOTS)
            reply = self.ask(self._few_shot(JOKE_SYSTEM, shots,
                                            "Tell me a Christmas joke about {topic}.", topic))
            if reply and self._good_joke(reply):
                self._remember(self.previous_jokes, reply)
                return reply
            if reply:
                log("llm", "not a usable joke")
        return None

    def flattery(self) -> str:
        reply = self.ask(self._few_shot(FLATTERY_SYSTEM, random.sample(FLATTERY_EXAMPLES, len(FLATTERY_EXAMPLES)),
                                        "Pay me a compliment about {topic}.",
                                        random.choice(FLATTERY_TOPICS)), max_tokens=70)
        if not reply or len(reply.split()) < 6 or reply in self.previous_flattery:
            return random.choice(FALLBACK_FLATTERY)
        self._remember(self.previous_flattery, reply)
        return reply


# -----------------------------------------------------------------------------
# Audio: Moonshine TTS and VLC for MP3 files
# -----------------------------------------------------------------------------

PIPEWIRE = "pipewire"   # audio output through PipeWire, so the desktop volume applies


def pipewire_ready() -> tuple[bool, str]:
    """(ok, why): can we play through PipeWire and reach the ReSpeaker?

    Needs a running PipeWire (pulse) server whose default output is the
    ReSpeaker; otherwise the sound would go to HDMI. There's no PipeWire when
    the tree runs as root from rc.local.
    """
    if not any(name == "pulse" for _, name in list_output_devices()):
        return False, "no PipeWire/pulse audio device"
    try:
        out = subprocess.run(["pactl", "get-default-sink"], capture_output=True,
                             text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"pactl failed ({e})"
    sink = out.stdout.strip()
    if out.returncode != 0 or not sink:
        return False, "PipeWire is not running"
    if "respeaker" not in sink.lower():
        return False, f"default output is {sink}, not the ReSpeaker"
    return True, sink


def respeaker_alsa_device() -> str:
    """ALSA `plughw:N,0` for the ReSpeaker's output, or ALSA's default device."""
    for _, name in list_output_devices():
        if "respeaker" in name.lower():
            m = re.search(r"hw:(\d+),0", name)
            if m:
                # plughw converts sample rate and format; raw hw fails for many MP3s.
                return f"plughw:{m.group(1)},0"
    return "default"


def play_file(path: str, output: str, duration: Optional[float] = None,
              stop_events: tuple[threading.Event, ...] = (), volume: int = 75) -> None:
    """Play an MP3/WAV through VLC, for `duration` seconds, to the end, or until
    any of `stop_events` is set. `output` is PIPEWIRE or an ALSA device."""
    import vlc
    if not os.path.isfile(path):
        log("audio", f"file not found, skipping: {path}")
        return
    if output == PIPEWIRE:
        instance = vlc.Instance("--aout=pulse", "--intf=dummy")
    else:
        instance = vlc.Instance("--aout=alsa", f"--alsa-audio-device={output}", "--intf=dummy")
    player = instance.media_player_new()
    player.set_media(instance.media_new(os.path.abspath(path)))
    player.audio_set_volume(volume)
    try:
        player.play()
        deadline = time.monotonic() + duration if duration else None
        time.sleep(0.2)
        while player.get_state() not in (vlc.State.Ended, vlc.State.Error):
            if deadline and time.monotonic() >= deadline:
                break
            if any(e.is_set() for e in stop_events):
                break
            time.sleep(0.1)
        if player.get_state() == vlc.State.Error:
            log("audio", f"VLC could not play {path} on {output}")
    finally:
        player.stop()
        player.release()
        instance.release()


class AudioController(threading.Thread):
    """
    Runs audio requests one at a time: TTS, MP3 playback and LLM replies.

    The microphone stays on so that "christmas tree stop" (or another
    command, see VoiceRecognizer) can interrupt. The ReSpeaker's echo
    cancellation keeps most of the tree's own audio out of the mic. The LEDs
    sparkle during the song and while a joke or flattery is being thought up
    and spoken. They switch off for speak and generate, as in
    offline_voice_tree.py.
    """

    def __init__(self, state: State, speaker: MoonshineSpeaker, brain: TreeBrain,
                 output: str, music_volume: int = 75):
        super().__init__(daemon=True, name="audio")
        self.state = state
        self.speaker = speaker
        self.brain = brain
        self.output = output
        self.music_volume = music_volume
        self.requests: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self.busy: Optional[str] = None       # kind of audio running now, if any
        self.quiet_since = 0.0                # monotonic time the last audio ended
        self.interrupt = threading.Event()

    def request(self, kind: str, text: str = "") -> None:
        self.requests.put((kind, text))

    def stop_current(self, reason: str) -> bool:
        """Cut off the song or speech now. Returns False if nothing was playing."""
        if self.busy is None:
            return False
        log("audio", f"stopping {self.busy} ({reason})")
        self.interrupt.set()
        self.speaker.stop_talking()
        return True

    def _say(self, text: str) -> None:
        if self.interrupt.is_set():           # stopped while the LLM was thinking
            log("audio", f"not saying (stopped): {text}")
            return
        log("audio", f"saying: {text}")
        self.speaker.say(text)

    def run(self) -> None:
        while not self.state.stop_event.is_set():
            try:
                kind, text = self.requests.get(timeout=0.5)
            except queue.Empty:
                continue
            self.interrupt.clear()
            self.busy = kind
            display = ("sparkle" if kind in ("sing", "joke", "flatter")
                       else None if kind == "greet" else "idle")
            self.state.begin_audio(display, kind)
            stops = (self.state.stop_event, self.interrupt)
            try:
                if kind == "speak":
                    log("audio", f"playing {Path(SPEECH_MP3_PATH).name} ({DEFAULT_SPEECH_DURATION}s)")
                    play_file(SPEECH_MP3_PATH, self.output, DEFAULT_SPEECH_DURATION, stops,
                              self.music_volume)
                elif kind == "sing":
                    log("audio", f"playing {Path(SING_MP3_PATH).name}")
                    play_file(SING_MP3_PATH, self.output, None, stops, self.music_volume)
                elif kind == "generate":
                    self._say(text or DEFAULT_GENERATE_TEXT)
                elif kind == "greet":
                    self._say(text)
                elif kind == "joke":
                    self._say(self.brain.joke())
                elif kind == "flatter":
                    self._say(self.brain.flattery())
            except Exception as e:
                log("audio", f"{kind} failed: {e}")
            finally:
                self.busy = None
                self.quiet_since = time.monotonic()
                if not self.state.stop_event.is_set():
                    self.state.end_audio()


# -----------------------------------------------------------------------------
# Voice commands (Moonshine STT)
# -----------------------------------------------------------------------------

AUDIO_COMMANDS = ["speak", "sing", "generate", "joke", "flatter"]
LIGHT_COMMANDS = ["disco", "phase", "gb"]
CONTROL_COMMANDS = ["stop"]
FACE_COMMANDS = ["name", "forget"]   # "my name is <name>", "forget me"
MUSIC = ("speak", "sing")              # audio files: any command interrupts them

# Words Moonshine tends to hear in place of the command words.
ALIASES = {
    "jokes": "joke", "tell me a joke": "joke", "tell us a joke": "joke", "tell a joke": "joke",
    "flattery": "flatter", "flatter me": "flatter",
    "faze": "phase", "phases": "phase", "say": "generate",
    "g b": "gb", "gee bee": "gb", "great britain": "gb", "union jack": "gb",
    "sing a song": "sing", "grey": "white", "gray": "white", "read": "red",
    "be quiet": "stop", "quiet": "stop", "shush": "stop", "shh": "stop",
    "enough": "stop", "stop it": "stop", "stop singing": "stop", "shut up": "stop",
    "my name is": "name", "my name's": "name", "call me": "name",
    "forget me": "forget", "forget my face": "forget",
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
    if words and words[0] in SUPPORTED_COLOURS + LIGHT_COMMANDS + AUDIO_COMMANDS + CONTROL_COMMANDS:
        return words[0], " ".join(words[1:])
    return None, after_wake


class VoiceRecognizer(threading.Thread):
    """
    Reads finished lines from Moonshine and acts on "christmas tree <command>".

    While audio is playing:
      * "christmas tree stop" (be quiet, shush, enough...) cuts it off.
      * During the song or speak, any other command also cuts it off, then runs.
      * While the tree is talking (generate, joke, flatter) only "stop" works,
        since its own words may contain "Christmas tree".
    """

    WAKE_MEMORY_S = 4.0   # "Christmas tree." ... "Red." may arrive as two lines

    ECHO_GUARD_S = 1.5    # lines finishing this soon after the tree spoke are probably its own voice

    def __init__(self, state: State, listener: MoonshineListener, audio: AudioController,
                 memory: Optional[FaceMemory] = None):
        super().__init__(daemon=True, name="voice")
        self.state = state
        self.listener = listener
        self.audio = audio
        self.memory = memory
        self._woken_at = 0.0

    def run(self) -> None:
        while not self.state.stop_event.is_set():
            text = self.listener.listen(timeout=0.2)
            if text:
                self.handle(text)

    def handle(self, raw: str) -> None:
        if self.audio.busy is None and time.monotonic() - self.audio.quiet_since < self.ECHO_GUARD_S:
            log("voice", f'heard "{raw}" just after the tree spoke (probably its own voice, ignored)')
            return
        text = normalise(raw)
        m = WAKE.search(text)
        if m:
            rest = m.group(1)
        elif time.monotonic() - self._woken_at < self.WAKE_MEMORY_S:
            rest = text
        else:
            busy = f", while {self.audio.busy} plays" if self.audio.busy else ""
            log("voice", f'heard "{raw}" (no "christmas tree"{busy}, ignored)')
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
        log("voice", f'heard "{raw}", command: {command}'
                     + (f' "{extra}"' if extra and command in ("generate", "name") else ""))
        busy = self.audio.busy
        if command == "stop":
            if not self.audio.stop_current("voice: stop"):
                log("voice", "nothing playing to stop")
            return
        if busy and busy not in MUSIC:
            log("voice", f'ignored while the tree is talking ({busy}); say "christmas tree stop" first')
            return
        if busy:
            self.audio.stop_current(f"voice: {command}")
        if command in SUPPORTED_COLOURS or command in ("disco", "phase"):
            self.state.set_mode(command, f"voice: {command}")
        elif command == "gb":
            self.state.set_mode("geebee", "voice: gb")
        elif command in AUDIO_COMMANDS:
            self.audio.request(command, extra if command == "generate" else "")
        elif command in FACE_COMMANDS:
            self._face_command(command, extra)

    def _face_command(self, command: str, extra: str) -> None:
        if self.memory is None:
            self.audio.request("greet", "Sorry, my face memory is switched off.")
            return
        face = self.memory.recent_face()
        if face is None:
            log("face", f"{command}: no face seen in the last 30s")
            self.audio.request("greet", "I can't see you. Stand in front of my camera "
                                        "and tell me again.")
            return
        if command == "forget":
            log("face", f"forgetting {self.memory.label(face)}")
            self.memory.forget(face)
            self.audio.request("greet", "Okay, I've forgotten your face.")
            return
        # "my name is mal and ..." -> "Mal": up to two words, stop at filler words.
        words = []
        for w in extra.split():
            if w in ("and", "please", "thanks", "thank", "okay", "ok") or len(words) == 2:
                break
            words.append(w.strip("'"))
        if not words:
            self.audio.request("greet", "Sorry, I didn't catch your name.")
            return
        name = " ".join(w.capitalize() for w in words)
        old = self.memory.label(face)
        self.memory.set_name(face, name)
        log("face", f'{old} is now called {name} (heard: "{extra}")')
        self.audio.request("greet", f"Nice to meet you, {name}! I'll remember you.")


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
    p.add_argument("--volume", type=int, default=int(os.environ.get("VLC_VOLUME", 75)),
                   help="Music volume for sing/speak, 0-100 (default: $VLC_VOLUME, else 75)")
    p.add_argument("--audio-out", choices=["auto", "pipewire", "direct"], default="auto",
                   help="auto: through PipeWire (desktop volume applies) when it is running "
                        "and its default output is the ReSpeaker, else straight to the "
                        "ReSpeaker (default: auto)")
    p.add_argument("--voice-volume", type=int, default=100,
                   help="Speaking voice volume, 0-100 (default: 100)")
    p.add_argument("--llm-model", default=DEFAULT_LLM, help=f"hailo-ollama model (default: {DEFAULT_LLM})")
    p.add_argument("--llm-host", default=DEFAULT_HOST, help=f"hailo-ollama URL (default: {DEFAULT_HOST})")
    p.add_argument("--no-llm-autostart", action="store_true", help="Don't start hailo-ollama if it isn't running")
    p.add_argument("--jokes", choices=["bank", "mix", "llm"], default="bank",
                   help="Where jokes come from: bank = the built-in joke bank (instant, reliably funny); "
                        "mix = mostly the bank, sometimes the LLM; llm = the LLM, with the bank as "
                        "examples and as a fallback (default: bank)")
    p.add_argument("--no-camera", action="store_true", help="Disable the camera (person detection and faces)")
    p.add_argument("--confidence", type=float, default=0.5, help="Minimum person confidence (default: 0.5)")
    p.add_argument("--absent-seconds", type=float, default=5.0,
                   help="Seconds with nobody in view before a person counts as gone (default: 5)")
    p.add_argument("--fps", type=float, default=2.0, help="Person checks per second (default: 2)")
    p.add_argument("--brightness", type=float, default=0.1, help="LED brightness 0-1 (default: 0.1)")
    p.add_argument("--no-faces", action="store_true", help="Disable face recognition and greetings")
    p.add_argument("--face-memory", default=str(Path(__file__).parent / "faces.json"),
                   help="File where remembered faces are kept (default: faces.json)")
    p.add_argument("--greet-after", type=float, default=60.0,
                   help="Greet a face again after it has been out of view this long, in seconds (default: 60)")
    p.add_argument("-v", "--verbose", action="store_true", help="Log detections and faces as they are seen")
    args = p.parse_args()

    state = State("disco")
    if args.audio_out == "direct":
        output = respeaker_alsa_device()
    else:
        ok, why = pipewire_ready()
        if ok:
            output = PIPEWIRE
            log("audio", f"output through PipeWire ({why}): the desktop volume control applies")
        else:
            output = respeaker_alsa_device()
            log("audio", f"PipeWire output unavailable ({why}); playing straight to {output}, "
                         "so the desktop volume control won't apply")
            if args.audio_out == "pipewire":
                return 1

    log("main", "starting the AI Christmas tree...")
    speaker = MoonshineSpeaker(voice=args.voice, speed=args.speed,
                               output_device="pulse" if output == PIPEWIRE else None,
                               volume=args.voice_volume / 100).start()
    log("audio", f"TTS voice {args.voice} loaded in {speaker.load_seconds:.1f}s "
                 f"-> {device_name_out(speaker.output_device)}")
    brain = TreeBrain(args.llm_model, args.llm_host, autostart=not args.no_llm_autostart,
                      joke_source=args.jokes)
    if brain.ensure_server():
        threading.Thread(target=brain.warm_up, daemon=True, name="llm-warm-up").start()

    listener = MoonshineListener(model=args.stt_model,
                                 on_error=lambda e: log("voice", f"error: {e}"))
    audio = AudioController(state, speaker, brain, output, music_volume=args.volume)
    memory = greeter = None
    models_ok = not args.no_camera and ensure_vision_models()
    if not args.no_camera and not models_ok:
        log("camera", "camera disabled: models unavailable")
    if models_ok and not args.no_faces:
        try:
            memory = FaceMemory(Path(args.face_memory))
            greeter = FaceGreeter(memory, audio, args.greet_after, verbose=args.verbose)
        except Exception as e:
            memory = greeter = None
            log("face", f"face recognition disabled: {e}")
    voice = VoiceRecognizer(state, listener, audio, memory)

    tree = BufferedTree(RGBXmasTree(brightness=args.brightness))
    led = XmasTreeController(tree, state)
    detector = None
    if models_ok:
        detector = PersonDetector(state, args.confidence, args.absent_seconds, args.fps,
                                  verbose=args.verbose, faces=greeter)

    print("=" * 64)
    print(f"Speech-to-text : Moonshine {args.stt_model} (CPU)")
    print(f"Text-to-speech : Moonshine {args.voice} (CPU)")
    print(f"LLM            : {args.llm_model} on Hailo-10H via {args.llm_host} (flattery"
          + ("" if args.jokes == "bank" else ", jokes") + ")")
    print(f"Jokes          : {args.jokes}" + (f" ({len(JOKE_BANK)} jokes in the bank)"
                                              if args.jokes != "llm" else " (bank as examples and fallback)"))
    print(f"Camera trigger : " + ("NanoDet-Plus (CPU) -> disco when a person appears"
                                  if detector else "off"))
    print(f"Faces          : " + (f"YuNet + SFace (CPU), {len(memory.faces)} remembered in "
                                  f"{Path(args.face_memory).name}, greet after {args.greet_after:.0f}s away"
                                  if memory else "off"))
    print(f"Audio output   : " + ("PipeWire -> ReSpeaker (desktop volume applies)"
                                  if output == PIPEWIRE else f"{output} (direct)"))
    print(f"Volume         : music {args.volume}%, voice {args.voice_volume}%")
    print(f"Commands       : christmas tree <{'|'.join(SUPPORTED_COLOURS + LIGHT_COMMANDS + AUDIO_COMMANDS + CONTROL_COMMANDS)}>,\n"
          "                 christmas tree my name is <name>, christmas tree forget me")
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
                                          "joke", "flatter", "stop", "my name is", "forget me"])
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
        audio.stop_current("shutting down")   # cut off speech or music now
        for t in (voice, audio, detector, led):
            if t is not None and t.is_alive():
                t.join(timeout=5.0)
                if t.is_alive():
                    log("main", f"{t.name} thread did not stop in time")
        log("main", "threads stopped")
        listener.stop()
        speaker.close()
        brain.close()
        try:
            tree.close()
        except Exception:
            pass
        log("main", "stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
