# Spotify on the Raspberry Pi Christmas Tree

This guide makes the Pi a Spotify Connect speaker called **Christmas Tree**, playing through the ReSpeaker, and lets Python (and later the tree) search Spotify and start playback on it with [`spotify_player.py`](spotify_player.py).

> **Known issue (December 2026): no audio.** Everything below works up to the point of playing: login, the speaker appearing in Spotify, and starting tracks from the Web API. But Spotify currently refuses to give **librespot** (the open-source Spotify Connect client inside raspotify) the keys it needs to decrypt tracks. The speaker's log shows `error audio key 0 1` / `Unable to load key ... Service unavailable { audio key error }` for every track, and it skips them all, so nothing is heard. This affects every librespot version, including 0.8.0, and every project built on it (raspotify, spotifyd, and others). Upstream reports: [librespot #1649](https://github.com/librespot-org/librespot/issues/1649), [#1664](https://github.com/librespot-org/librespot/issues/1664). A proposed fix that retries key requests is in [PR #1763](https://github.com/librespot-org/librespot/pull/1763). Until librespot is fixed, follow the steps to have everything ready, and check the log (step 7) after raspotify updates.

---

## How it fits together

```
Spotify app (phone) ─┐                          ┌─▶ librespot "Christmas Tree"  ─▶ PipeWire ─▶ ReSpeaker speaker
                     ├─▶ Spotify servers ◀──────┤     (user service, pulseaudio backend)
spotify_player.py ───┘    (Web API: search,     └─ audio streamed from Spotify
  (the tree)               start/pause playback)
```

- **librespot** (installed with raspotify) is the speaker. It plays through PipeWire, the same audio system the tree uses, so Spotify and the tree's voice mix on the ReSpeaker and the desktop volume slider controls both.
- **`spotify_player.py`** uses the Spotify Web API (through the `spotipy` library) to find the speaker, search for music and start or pause it. It needs a Spotify developer app and a one-time login.

## Requirements

- **Spotify Premium.** Spotify Connect playback control and development-mode apps need it.
- **Internet access** on the Pi. This part of the tree isn't offline.
- **A phone with Spotify on the same Wi-Fi**, once, to connect the speaker the first time.
- The `xmastree` virtualenv, as for the rest of the project.

---

## 1. Create a Spotify developer app

On any computer:

1. Go to the [Spotify developer dashboard](https://developer.spotify.com/dashboard) and log in with your **Premium** account. Accept the developer terms if asked.
2. Click **Create app** and fill in:
   - **App name:** `Christmas Tree`
   - **App description:** anything, e.g. "Voice-controlled Christmas tree on a Raspberry Pi"
   - **Redirect URI:** `http://127.0.0.1:8888/callback`. Type it exactly, click **Add** next to the box, and make sure it appears in the list. Spotify doesn't accept `localhost` and only allows plain `http` for loopback addresses ([Spotify: Redirect URIs](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)).
   - **Which API/SDKs are you planning to use:** tick **Web API**.
3. Agree to the terms and click **Save**.
4. Open the app's **Settings**. Copy the **Client ID**, then click **View client secret** and copy it too.
5. **Other people:** a new app is in development mode, so only accounts listed under **User Management** can use it. The owner is allowed already. Add anyone else whose Spotify account should control the tree (the limit is small, reportedly about five).

## 2. Store the credentials on the Pi

Add three lines to `local.env` in the project folder. `local.env` is in `.gitignore`, so it is never committed:

```bash
nano ~/Desktop/CODE/raspberrypi-xmastree/local.env
```

```bash
export SPOTIPY_CLIENT_ID=your_client_id_here
export SPOTIPY_CLIENT_SECRET=your_client_secret_here
export SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

Make it readable only by you, and remove any backup copy your editor made (backups such as `local.env~` are readable by everyone and also contain the keys):

```bash
chmod 600 ~/Desktop/CODE/raspberrypi-xmastree/local.env
rm -f ~/Desktop/CODE/raspberrypi-xmastree/local.env~
```

`spotify_player.py` reads these settings from `local.env` itself, so you don't need to `source` it first.

## 3. Install spotipy and log in once

```bash
cd ~/Desktop/CODE/raspberrypi-xmastree
source ~/.virtualenvs/xmastree/bin/activate
pip install spotipy
python spotify_player.py auth
```

1. Open the link it prints, log in, and approve **Christmas Tree**. The app asks for two permissions: see what's playing (`user-read-playback-state`) and control playback (`user-modify-playback-state`).
2. Spotify then sends your browser to `http://127.0.0.1:8888/callback?code=...`. On a phone or laptop that page won't load: that's expected. Copy the **whole address** from the address bar and paste it at the `Address:` prompt.
3. The login is saved in `.spotify_cache` (in `.gitignore`, readable only by you). It renews itself; you won't need to log in again unless you revoke access.

Check it:

```bash
python spotify_player.py status      # "Spotify: logged in, speaker 'Christmas Tree'"
```

Run `auth` in a normal terminal. It waits for you to paste the address, so it doesn't work from tools that can't take keyboard input.

## 4. Install raspotify, but not its system service

raspotify installs librespot and a **system** service that plays straight to the sound card through ALSA. That would fight the tree, which plays through **PipeWire**: whichever starts first holds the ReSpeaker and the other fails. So install raspotify for its `librespot` program, and switch its own service off:

```bash
sudo apt-get -y install curl
curl -sL https://dtcooper.github.io/raspotify/install.sh | sh
sudo systemctl disable --now raspotify
```

Check that this librespot can play through PipeWire (the `pulseaudio` backend):

```bash
librespot --version           # e.g. librespot 0.8.0
librespot --backend '?'       # the list should include: pulseaudio
```

## 5. Let your services start at boot

```bash
sudo loginctl enable-linger $USER
```

Your user services, including PipeWire and the speaker service below, then start at boot even when nobody logs in. (This also lets the tree play through PipeWire when it starts at boot.) Check with `loginctl show-user $USER -p Linger`, which should print `Linger=yes`.

## 6. Run librespot as your own service, through PipeWire

Create `~/.config/systemd/user/librespot.service`:

```ini
[Unit]
Description=Spotify Connect speaker "Christmas Tree" (librespot through PipeWire)
After=pipewire-pulse.service wireplumber.service
Wants=pipewire-pulse.service

[Service]
# Plays through PipeWire (pulseaudio backend), so it mixes with the tree's voice
# on the ReSpeaker and follows the desktop volume. Credentials are cached in
# ~/.cache/librespot after the first connection from the Spotify app; the
# audio cache is off to spare the SD card.
ExecStart=/usr/bin/librespot \
    --name "Christmas Tree" \
    --device-type speaker \
    --backend pulseaudio \
    --bitrate 160 \
    --initial-volume 60 \
    --enable-volume-normalisation \
    --cache %h/.cache/librespot \
    --disable-audio-cache
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

Start it, and have it start at every boot:

```bash
mkdir -p ~/.cache/librespot
systemctl --user daemon-reload
systemctl --user enable --now librespot.service
systemctl --user status librespot     # should say: active (running)
```

The options are in [librespot's documentation](https://github.com/librespot-org/librespot/wiki/Options). To rename the speaker, change `--name` here and set `SPOTIFY_DEVICE_NAME` to the same name in `local.env`.

## 7. Connect once from your phone

1. With your phone on the same Wi-Fi as the Pi, open Spotify and start any song.
2. Tap the **devices** icon at the bottom of the player and pick **Christmas Tree**.

librespot finds your phone's request through zeroconf (mDNS) and saves the login in `~/.cache/librespot`. After that it signs in by itself at startup, so the speaker is available without the phone, even after a reboot.

Watch the speaker's log while a song starts:

```bash
systemctl --user status librespot -n 30 --no-pager
```

- **Working:** `Loading <song> from <artist>` followed by playback, and a `librespot` stream in `pactl list short sink-inputs`.
- **The known issue:** `error audio key 0 1` and `Skipping to next track` for every song. See the note at the top.

## 8. Test from Python

```bash
python spotify_player.py devices                       # lists "Christmas Tree"
python spotify_player.py play "fairytale of new york"  # "Playing: Fairytale of New York by The Pogues"
python spotify_player.py play "christmas hits playlist"
python spotify_player.py play                          # some Christmas music
python spotify_player.py status                        # what's playing, and where
python spotify_player.py pause
```

Anything containing "playlist" searches playlists; "some music", "Christmas songs" or nothing plays a Christmas hits playlist; anything else plays the best-matching track.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `redirect_uri: Not matching configuration` on the login page | The dashboard's Redirect URIs list doesn't contain exactly `http://127.0.0.1:8888/callback`. Usually it was typed but **Add** and **Save** weren't clicked, or it differs slightly (`localhost`, `https`, missing `:8888`, trailing `/`, a space). Fix it in the app's **Settings → Edit**, save, and run `auth` again with the new link. The dashboard may display a saved `127.0.0.1` as `localhost`; that's a display quirk. |
| `not logged in: run python spotify_player.py auth` | No saved login. Run step 3. |
| `couldn't renew the Spotify login` | No internet, or access was revoked at [spotify.com/account/apps](https://www.spotify.com/account/apps/). Delete `.spotify_cache` and run `auth` again. |
| Login works but the Web API says the user isn't registered (403) | That Spotify account isn't in the app's **User Management** list. Add it (step 1.5). |
| **Christmas Tree** isn't in the phone's device list | The phone isn't on the same network (guest Wi-Fi, mobile data), or mDNS is blocked by the router or a firewall. Check `systemctl --user status librespot`. |
| `Spotify can't see the speaker called Christmas Tree` | librespot isn't running, or hasn't been connected once from the phone yet (step 7), so it has no saved login. |
| Tracks are skipped, `error audio key 0 1` | The known librespot issue described at the top. Not fixable on the Pi; check for raspotify updates (`sudo apt update && sudo apt upgrade raspotify`). |
| Playback starts but there's no sound | Check `pactl list short sink-inputs` for a librespot stream, the desktop volume, and the Spotify volume for the device in the app. |
| No sound after switching to raspotify's own service | Its ALSA output and the tree's PipeWire output are fighting over the ReSpeaker. Use the user service in step 6 and keep `raspotify` disabled. |

## Undo

```bash
systemctl --user disable --now librespot.service
rm ~/.config/systemd/user/librespot.service
rm -rf ~/.cache/librespot
sudo apt remove raspotify
rm ~/Desktop/CODE/raspberrypi-xmastree/.spotify_cache
```

Then delete the `SPOTIPY_*` lines from `local.env`, and remove the app from the [developer dashboard](https://developer.spotify.com/dashboard) and its access at [spotify.com/account/apps](https://www.spotify.com/account/apps/).
