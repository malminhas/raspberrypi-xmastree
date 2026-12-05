#!/usr/bin/env python3
"""
spotify_player.py
=================

Plays Spotify on the Christmas tree. The Pi is a Spotify Connect speaker
(Spotify Soloist, see INSTALL_SPOTIFY.md); this module finds that speaker
through the Spotify Web API and tells it what to play. Needs Spotify
Premium and internet.

Setup (see README):
  1. Create an app at https://developer.spotify.com/dashboard with the
     redirect URI http://127.0.0.1:8888/callback and the Web API ticked.
  2. Put its keys in local.env (not in git):
         export SPOTIPY_CLIENT_ID=...
         export SPOTIPY_CLIENT_SECRET=...
         export SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
  3. Log in once:  python spotify_player.py auth
     The token is saved in .spotify_cache (not in git) and renewed
     automatically after that.

Command line:
    python spotify_player.py auth                       # one-time login
    python spotify_player.py status                     # login, speaker and what's playing
    python spotify_player.py devices                    # Spotify Connect devices on the account
    python spotify_player.py play "fairytale of new york"
    python spotify_player.py play "christmas hits playlist"
    python spotify_player.py play                       # some Christmas music
    python spotify_player.py pause

Use from Python (vision_voice_tree.py):
    player = SpotifyPlayer()
    ok, why = player.available()        # never prompts for a login
    what = player.play("fairytale of new york")   # "Fairytale of New York by The Pogues"
    player.is_playing(); player.pause()
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
LOCAL_ENV = HERE / "local.env"
CACHE_PATH = HERE / ".spotify_cache"
DEFAULT_DEVICE = os.environ.get("SPOTIFY_DEVICE_NAME", "Christmas Tree")
DEFAULT_REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-playback-state user-modify-playback-state"

# What "play some music" plays.
GENERIC_REQUESTS = {"", "music", "some music", "a song", "some songs", "something",
                    "christmas music", "some christmas music", "christmas songs",
                    "some christmas songs", "a christmas song", "christmas", "carols",
                    "some carols", "christmas carols"}
DEFAULT_PLAYLIST_QUERY = "christmas hits"


class SpotifyError(RuntimeError):
    """Something the person should be told about, in plain words."""


def load_local_env(path: Path = LOCAL_ENV) -> None:
    """Read SPOTIPY_* / SPOTIFY_* settings from local.env into the environment,
    so the tree doesn't have to be started with `source local.env`.
    Values already in the environment win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        m = re.match(r"\s*(?:export\s+)?(SPOTIPY_\w+|SPOTIFY_\w+)\s*=\s*(.*)", line)
        if m and m.group(1) not in os.environ:
            os.environ[m.group(1)] = m.group(2).strip().strip("'\"")


class SpotifyPlayer:
    """Search Spotify and play on the tree's Spotify Connect speaker."""

    def __init__(self, device_name: str = DEFAULT_DEVICE, cache_path: Path = CACHE_PATH):
        load_local_env()
        self.device_name = device_name
        self.cache_path = Path(cache_path)
        self._sp = None
        self._auth = None
        self._device_id: Optional[str] = None

    # -- login --------------------------------------------------------------- #

    def _auth_manager(self):
        if self._auth is None:
            from spotipy.cache_handler import CacheFileHandler
            from spotipy.oauth2 import SpotifyOAuth
            self._auth = SpotifyOAuth(
                scope=SCOPES,
                redirect_uri=os.environ.get("SPOTIPY_REDIRECT_URI", DEFAULT_REDIRECT),
                cache_handler=CacheFileHandler(cache_path=str(self.cache_path)),
                open_browser=False, requests_timeout=10)
        return self._auth

    def _client(self):
        if self._sp is None:
            import spotipy
            self._sp = spotipy.Spotify(auth_manager=self._auth_manager(),
                                       requests_timeout=8, retries=1, status_retries=1)
        return self._sp

    def available(self) -> tuple[bool, str]:
        """(ok, why). Checks the library, the keys and a saved login, and never
        starts an interactive login, so it's safe to call from the tree."""
        try:
            import spotipy  # noqa: F401
        except ImportError:
            return False, "spotipy isn't installed (pip install spotipy)"
        missing = [v for v in ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET") if not os.environ.get(v)]
        if missing:
            return False, f"{' and '.join(missing)} not set in local.env"
        auth = self._auth_manager()
        try:
            token = auth.validate_token(auth.cache_handler.get_cached_token())
        except Exception as e:                       # refresh failed (offline, revoked...)
            return False, f"couldn't renew the Spotify login ({e})"
        if not token:
            return False, "not logged in: run  python spotify_player.py auth"
        return True, f"logged in, speaker '{self.device_name}'"

    def login(self) -> None:
        """Interactive one-time login on the command line."""
        auth = self._auth_manager()
        url = auth.get_authorize_url()
        print("\n1. Open this link in a browser and approve the app:\n")
        print(f"   {url}\n")
        print("2. Your browser then goes to a 127.0.0.1:8888/callback address. On another")
        print("   device that page won't load: that's expected. Copy the whole address")
        print("   from the address bar and paste it here.\n")
        response = input("Address: ").strip()
        if "code=" not in response:
            raise SpotifyError("that doesn't look like the callback address (it should contain code=...)")
        code = auth.parse_response_code(response)
        auth.get_access_token(code, as_dict=False, check_cache=False)
        print(f"\nLogged in. Token saved to {self.cache_path.name}.")

    # -- devices --------------------------------------------------------------- #

    def devices(self) -> list[dict]:
        return self._client().devices().get("devices", [])

    def find_device(self) -> Optional[str]:
        """The tree speaker's device id, or None if Spotify can't see it."""
        for d in self.devices():
            if d.get("name", "").lower() == self.device_name.lower():
                self._device_id = d["id"]
                return d["id"]
        return None

    # -- playback ---------------------------------------------------------------- #

    @staticmethod
    def _describe_track(t: dict) -> str:
        artists = ", ".join(a["name"] for a in t.get("artists", [])[:2])
        return f"{t['name']} by {artists}" if artists else t["name"]

    def _search(self, request: str) -> tuple[dict, str]:
        """(start_playback kwargs, spoken description) for a request."""
        sp = self._client()
        text = " ".join(request.lower().split())
        text = re.sub(r"\s+on spotify$", "", text)
        if text in GENERIC_REQUESTS:
            text = f"{DEFAULT_PLAYLIST_QUERY} playlist"
        if re.search(r"\bplaylist\b", text):
            query = re.sub(r"\b(?:the|a|my|some)?\s*playlist\b", " ", text).strip() or DEFAULT_PLAYLIST_QUERY
            items = (sp.search(q=query, type="playlist", limit=5).get("playlists") or {}).get("items") or []
            items = [p for p in items if p]          # Spotify can return null entries
            if not items:
                raise SpotifyError(f"I couldn't find a playlist called {query}")
            p = items[0]
            return {"context_uri": p["uri"]}, f"the playlist {p['name']}"
        query = text.replace(" by ", " ")
        items = (sp.search(q=query, type="track", limit=5).get("tracks") or {}).get("items") or []
        items = [t for t in items if t]
        if not items:
            raise SpotifyError(f"I couldn't find {request} on Spotify")
        t = items[0]
        return {"uris": [t["uri"]]}, self._describe_track(t)

    def play(self, request: str) -> str:
        """Search for `request` and play it on the tree. Returns what is playing,
        e.g. "Fairytale of New York by The Pogues"; raises SpotifyError."""
        ok, why = self.available()
        if not ok:
            raise SpotifyError(f"Spotify isn't ready: {why}")
        device = self.find_device()
        if device is None:
            raise SpotifyError(f"Spotify can't see the speaker called {self.device_name}. "
                               "Is Soloist running? Check: systemctl --user status soloist")
        kwargs, description = self._search(request)
        try:
            self._client().start_playback(device_id=device, **kwargs)
        except Exception as e:
            raise SpotifyError(f"Spotify wouldn't start playing ({e})") from e
        return description

    def is_playing(self) -> bool:
        """Is the tree's speaker playing right now?"""
        try:
            cp = self._client().current_playback()
        except Exception:
            return False
        return bool(cp and cp.get("is_playing")
                    and (cp.get("device") or {}).get("name", "").lower() == self.device_name.lower())

    def pause(self) -> None:
        """Pause the tree's speaker. Does nothing if Spotify can't see it: with no
        device id, the Web API would pause whatever is playing, e.g. your phone."""
        try:
            device = self._device_id or self.find_device()
            if device:
                self._client().pause_playback(device_id=device)
        except Exception:
            pass                                     # already paused, or the device went away

    def now_playing(self) -> Optional[str]:
        try:
            cp = self._client().current_playback()
        except Exception:
            return None
        if not cp or not cp.get("item"):
            return None
        where = (cp.get("device") or {}).get("name", "?")
        state = "playing" if cp.get("is_playing") else "paused"
        return f"{self._describe_track(cp['item'])} ({state} on {where})"


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Spotify for the Christmas tree.",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="Command line:" + __doc__.split("Command line:", 1)[1].split("Use from Python")[0])
    p.add_argument("command", choices=["auth", "status", "devices", "play", "pause"])
    p.add_argument("request", nargs="*", help="what to play")
    p.add_argument("--device", default=DEFAULT_DEVICE, help=f"speaker name (default: {DEFAULT_DEVICE})")
    args = p.parse_args(argv)
    player = SpotifyPlayer(device_name=args.device)
    try:
        if args.command == "auth":
            player.login()
            return 0
        ok, why = player.available()
        print(f"Spotify: {why}")
        if not ok:
            return 1
        if args.command == "status":
            print("Speaker:", "found" if player.find_device() else
                  f"not visible (is Soloist running? systemctl --user status soloist)")
            print("Now:", player.now_playing() or "nothing")
        elif args.command == "devices":
            devices = player.devices()
            for d in devices:
                print(f"  {d['name']:<30} {d['type']:<12} {'active' if d.get('is_active') else ''}")
            if not devices:
                print("  (none: start Soloist with  systemctl --user start soloist)")
        elif args.command == "play":
            print("Playing:", player.play(" ".join(args.request)))
        elif args.command == "pause":
            player.pause()
            print("Paused.")
    except SpotifyError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
