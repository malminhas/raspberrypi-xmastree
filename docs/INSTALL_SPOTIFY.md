# Spotify on the Raspberry Pi Christmas Tree

This guide makes the Pi a Spotify Connect speaker called **Christmas Tree**, playing through the ReSpeaker, and lets the tree (or you, from the command line) search Spotify and start playback on it with [`spotify_player.py`](../spotify_player.py). Once it's set up, you can say "play Fairytale of New York" to the tree: see [10. Ask the tree](#10-ask-the-tree).

The speaker is **[Spotify Soloist](https://developer.spotify.com/documentation/soloist)**, Spotify's official headless Spotify Connect client.

Tested in December 2026 on a Raspberry Pi 5 running Raspberry Pi OS based on Debian 13 (Trixie), 64-bit, with PipeWire and the ReSpeaker 4 Mic Array.

---

## How it fits together

```
Spotify app (phone) ─┐                          ┌─▶ Soloist "Christmas Tree" ─▶ PipeWire ─▶ ReSpeaker speaker
                     ├─▶ Spotify servers ◀──────┤     (user service)
spotify_player.py ───┘    (Web API: search,     └─ audio streamed from Spotify
  (the tree)               start/pause playback)
```

- **Soloist** is the speaker. It plays through PipeWire, the same audio system the tree uses, so Spotify and the tree's voice mix on the ReSpeaker and the desktop volume slider controls both. It runs as your own systemd service and starts at boot.
- **`spotify_player.py`** uses the Spotify Web API (through the `spotipy` library) to find the speaker, search for music and start or pause it. It needs a Spotify developer app and a one-time login.

The two use different credentials: Soloist has a **Soloist API key**, `spotify_player.py` has a **developer app** (client ID and secret) plus your login.

## Requirements

- **Spotify Premium.** Both the Soloist API key and Web API playback control need it.
- **Internet access** on the Pi. This part of the tree isn't offline.
- **A 64-bit Raspberry Pi OS** (`uname -m` prints `aarch64`). Spotify tests Soloist's ARM64 build on Raspberry Pi OS based on Trixie (glibc 2.41); check with `ldd --version`. There are also builds for 32-bit ARM and x86_64.
- **PipeWire** (the default on current Raspberry Pi OS). Soloist uses PipeWire, falling back to PulseAudio.
- Optionally, Spotify on a phone or computer, for testing. Soloist signs in with its API key, so it doesn't need connecting from a phone first.
- The `xmastree` virtualenv, as for the rest of the project.

---

## 1. Create a Spotify developer app (for spotify_player.py)

On any computer:

1. Go to the [Spotify developer dashboard](https://developer.spotify.com/dashboard) and log in with your **Premium** account. Accept the developer terms if asked.
2. Click **Create app** and fill in:
   - **App name:** `Christmas Tree`
   - **App description:** anything, e.g. "Voice-controlled Christmas tree on a Raspberry Pi"
   - **Redirect URI:** `http://127.0.0.1:8888/callback`. Type it exactly, click **Add** next to the box, and make sure it appears in the list before saving. Spotify doesn't accept `localhost` and only allows plain `http` for loopback addresses ([Spotify: Redirect URIs](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)).
   - **Which API/SDKs are you planning to use:** tick **Web API**.
3. Agree to the terms and click **Save**.
4. Open the app's **Settings**. Copy the **Client ID**, then click **View client secret** and copy it too.
5. **Other people:** a new app is in development mode, so only accounts listed under **User Management** can use it. The owner is allowed already. Add anyone else whose Spotify account should control the tree (the limit is small, reportedly about five).

## 2. Store the app credentials on the Pi

Add three lines to `local.env` in the project folder. `local.env` is in `.gitignore`, so it is never committed:

```bash
nano ~/Desktop/CODE/raspberrypi-xmastree/local.env
```

```bash
export SPOTIPY_CLIENT_ID=your_client_id_here
export SPOTIPY_CLIENT_SECRET=your_client_secret_here
export SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

Make it readable only by you, and remove any backup copy your editor made (backups such as `local.env~` are readable by everyone and also contain the keys; `*~` is in `.gitignore`):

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

Run `auth` in a normal terminal: it waits for you to paste the address. Check it worked:

```bash
python spotify_player.py status      # "Spotify: logged in, speaker 'Christmas Tree'"
```

## 4. Create a Soloist API key

On the developer dashboard, still logged in with your Premium account, open the **Soloist API Key** page: <https://developer.spotify.com/dashboard/soloist>. Generate a key and copy it. It's tied to your account: don't share it or put it in the repo.

## 5. Download Soloist

Soloist is a single program. Keep it outside the project folder: Spotify doesn't allow redistributing it, so it must never be committed.

```bash
mkdir -p ~/.local/opt/soloist && cd ~/.local/opt/soloist
curl -fsSL -o soloist_release_arm64.tar.gz https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz
tar -xzf soloist_release_arm64.tar.gz      # soloist, CHANGELOG.md, THIRD_PARTY_LICENSES.txt
./soloist --version
```

The download links for other platforms are on Spotify's [Downloads and updates](https://developer.spotify.com/documentation/soloist/reference/downloads-and-updates) page.

## 6. Store the API key

```bash
./soloist setup-api-key
```

Paste the key and press Enter. Soloist doesn't display it, and saves it under `~/.local/share/soloist`, so it doesn't need to appear on the command line or in the service file. (Without a stored key, pass it with `--api-key`.)

## 7. Let your services start at boot

```bash
sudo loginctl enable-linger $USER
```

Your user services, including PipeWire and the speaker service below, then start at boot even when nobody logs in. (This also lets the tree play through PipeWire when it starts at boot.) Check with `loginctl show-user $USER -p Linger`, which should print `Linger=yes`.

## 8. Run Soloist as your own service

Create `~/.config/systemd/user/soloist.service`:

```ini
[Unit]
Description=Spotify Connect speaker "Christmas Tree" (Spotify Soloist through PipeWire)
Documentation=https://developer.spotify.com/documentation/soloist
After=pipewire.service pipewire-pulse.service wireplumber.service
Wants=pipewire.service

[Service]
# Spotify's official headless client. It plays to PipeWire's default output
# (the ReSpeaker), so it mixes with the tree's voice and follows the desktop
# volume. The API key is stored once with `soloist setup-api-key`, so it isn't
# in this file. Builds expire 90 days after their build date and then exit
# with code 10: re-download (see "Keeping Soloist up to date") instead of restarting.
# At boot this service can start before the Wi-Fi is up and the clock is set.
# Soloist then fails to log in and keeps running without retrying, so wait
# until a secure connection to Spotify works, however long that takes.
ExecStartPre=/bin/sh -c 'until curl -s -o /dev/null --max-time 5 https://api.spotify.com/; do sleep 2; done'
TimeoutStartSec=infinity
ExecStart=%h/.local/opt/soloist/soloist --device-name "Christmas Tree" -i 60
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=10

[Install]
WantedBy=default.target
```

`-i 60` sets the starting volume to 60%. Soloist uses PipeWire's default output; to choose another, add `--audio-device <node name or id>`. Start it, and have it start at every boot:

```bash
systemctl --user daemon-reload
systemctl --user enable --now soloist.service
systemctl --user status soloist --no-pager -n 20     # active (running)
```

The `ExecStartPre` line holds Soloist back until the Pi can reach Spotify. While it waits (for example, with no Wi-Fi), `status` shows `activating (start-pre)`. A `start` or `restart` command waits too. Pressing Ctrl-C is safe: the service keeps waiting in the background.

Soloist runs a small crash reporter alongside it (`soloist --type=crashpad-handler`), which can send crash reports to Spotify.

Why a user service, not a system one: the tree plays through your PipeWire session. A system service would play straight to the sound card through ALSA, and whichever started first would hold the ReSpeaker while the other failed.

## 9. Test it

1. In Spotify on your phone, start a song, tap the **devices** icon and pick **Christmas Tree**. You should hear it from the tree. The service log shows each track:
   ```
   playing spotify:track:3VTNVsTTu05dmTsVFrmGpK "Fairytale of New York (feat. Kirsty MacColl)" by "The Pogues" [0:10 / 4:32]
   ```
2. From the Pi:
   ```bash
   cd ~/Desktop/CODE/raspberrypi-xmastree && source ~/.virtualenvs/xmastree/bin/activate
   python spotify_player.py devices                       # lists "Christmas Tree"
   python spotify_player.py play "fairytale of new york"  # "Playing: Fairytale of New York ..."
   python spotify_player.py play "christmas hits playlist"
   python spotify_player.py play                          # some Christmas music
   python spotify_player.py status                        # what's playing, and where
   python spotify_player.py pause
   ```
   Anything containing "playlist" searches playlists; "some music", "Christmas songs" or nothing plays a Christmas hits playlist. Anything else plays Spotify's top track for it, or an album or artist if that matches what you asked for clearly better (useful when speech recognition mangles a title). To use a different speaker name, change `--device-name` in the service and set `SPOTIFY_DEVICE_NAME` to the same name in `local.env` (or start the tree with `--spotify-device`).

## 10. Ask the tree

Start `vision_voice_tree.py` as usual. It finds Spotify by itself, and the startup summary shows:

```
Spotify        : logged in, speaker 'Christmas Tree'
```

If it shows `off (...)` instead, the reason says which step to look at. `--no-spotify` turns Spotify off.

Stand where the camera can see you, so the tree is listening to you, and start the sentence with "play":

| Say | The tree |
|---|---|
| "play Fairytale of New York" | Says "Playing Fairytale of New York by The Pogues." and plays it, with the lights sparkling |
| "can you play Last Christmas by Wham, please" / "please play Jingle Bell Rock" | The same; greetings in front ("Hi tree, ...") are fine |
| "I'd like you to play." ... "Ommadawn by Mike Oldfield" | Waits 6 s after "play" and takes the next sentence as the title |
| "play some Christmas music", or just "play" | A Christmas hits playlist |
| "turn blue" while it plays | Changes the lights; the music keeps going |
| "stop" | Pauses Spotify |

Speech recognition often gets titles and names wrong, so the tree picks the closest match it can find and always plays something. Say titles clearly; adding the artist helps. The log shows what was heard (`command: spotify "..."`) and what played (`[spotify] playing ...`).

The tree only knows about music it started. Music started from your phone plays fine, but the tree treats lyrics as ordinary speech. A hot restart of the tree pauses a track it started.

---

## Keeping Soloist up to date

**Soloist builds stop working 90 days after their build date.** An expired build exits with code 10, and the service stops (it doesn't keep restarting). The speaker then disappears from Spotify, and `systemctl --user status soloist` shows it exited with status 10. Download the current build and restart:

```bash
cd ~/.local/opt/soloist
curl -fsSL -o soloist_release_arm64.tar.gz https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz
tar -xzf soloist_release_arm64.tar.gz
./soloist --version
systemctl --user restart soloist.service
```

The stored API key and settings in `~/.local/share/soloist` are kept. `CHANGELOG.md` in the download lists what changed.

---

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `redirect_uri: Not matching configuration` on the login page | The app's Redirect URIs list doesn't contain exactly `http://127.0.0.1:8888/callback`. Usually it was typed but **Add** and **Save** weren't clicked, or it differs slightly (`localhost`, `https`, missing `:8888`, trailing `/`, a space). Fix it in the app's **Settings → Edit**, save, and run `auth` again with the new link. The dashboard may display a saved `127.0.0.1` as `localhost`; that's a display quirk. |
| `not logged in: run python spotify_player.py auth` | No saved login. Run step 3. |
| `couldn't renew the Spotify login` | No internet, or access was revoked at [spotify.com/account/apps](https://www.spotify.com/account/apps/). Delete `.spotify_cache` and run `auth` again. |
| The Web API says the user isn't registered (403) | That Spotify account isn't in the app's **User Management** list (step 1.5). |
| **Christmas Tree** disappeared from Spotify | Check `systemctl --user status soloist`. Exit status 10 means the build expired: see [Keeping Soloist up to date](#keeping-soloist-up-to-date). Otherwise restart it with `systemctl --user restart soloist`. |
| **Christmas Tree** isn't in the phone's device list | Check the service is running. Soloist is signed in to the account that created the API key, so it appears for that account; make sure the phone uses the same account. |
| `Spotify can't see the speaker called Christmas Tree` (from `spotify_player.py`) | Soloist isn't running, isn't logged in (see the next row), or the names differ: `--device-name` in the service must match `SPOTIFY_DEVICE_NAME` (default "Christmas Tree"). |
| `login failed: make sure the API key is valid` in the Soloist log, though the service is `active (running)` | Often not the key: Soloist started before the network was up, and it doesn't retry. Run `systemctl --user restart soloist` and look for `logged in as ...`. If this happens after reboots, check that your service file has the `ExecStartPre` wait from [step 8](#8-run-soloist-as-your-own-service). If a restart doesn't help, run `./soloist setup-api-key` again with the key from the [Soloist API Key page](https://developer.spotify.com/dashboard/soloist). The account that created the key must have Premium. |
| Playing, but no sound | Check `pactl list short sink-inputs` for Soloist's stream, the desktop volume, and the volume for the device in the Spotify app. `pactl get-default-sink` should be the ReSpeaker. |
| No sound after the tree or another program grabbed the ReSpeaker | Something is playing straight to the sound card through ALSA instead of PipeWire. Run audio through PipeWire, and keep speakers as user services. |

## Undo

```bash
systemctl --user disable --now soloist.service
rm ~/.config/systemd/user/soloist.service && systemctl --user daemon-reload
rm -rf ~/.local/opt/soloist ~/.local/share/soloist
rm ~/Desktop/CODE/raspberrypi-xmastree/.spotify_cache
```

Then delete the `SPOTIPY_*` lines from `local.env`, delete the Soloist API key and the app on the [developer dashboard](https://developer.spotify.com/dashboard), and remove the app's access at [spotify.com/account/apps](https://www.spotify.com/account/apps/).
