# CharmTV

Control your own Apple TV from a small Python service on your home
network — power, playback, volume, app launching, search typing, and
remote navigation — over a tiny localhost JSON API. Built on
[pyatv](https://github.com/postlund/pyatv).

It also optionally captures a still of what your LG webOS TV is showing
(including the Apple TV's HDMI input), so whatever drives the bridge can
*see* the screen and navigate by what is actually on it, instead of
guessing.

Direct LAN only: the bridge talks straight to the Apple TV on your WiFi.
There is no proxy, no tunnel, and no cloud service in the path. Nothing
here contains anyone else's credentials, addresses, or pairing secrets —
every place that needs *your* device goes in as a clearly marked
placeholder.

![CharmTV on the TV](screenshots/charmtv-on-tv.jpg)
<!-- Hero image: a composite, labelled in screenshots/README.md — a real
     living-room TV photo with the Infuse home screen from this repo's
     own playbook rendered into the screen area. A real on-TV photo can
     replace it under the same filename. -->

## What it does

- **Power** — wake the Apple TV, put it to standby. (An LG TV connected
  over HDMI-CEC follows it off, and comes back on the Apple TV input
  when woken.)
- **Playback** — play, pause, toggle. Volume up/down, set an absolute
  level, mute toggle.
- **Remote** — up/down/left/right, select, menu, home, next/previous,
  guide, skip forward/backward (~10 s each in most apps), plus tap, hold,
  and double-tap actions.
- **Apps** — list installed apps, launch one by bundle id
  (for example `com.firecore.infuse` for Infuse,
  `com.apple.TVSearch` for the tvOS Search app).
- **Typing** — type into the focused search/keyboard field
  (`set` / `append` / `clear`).
- **Screenshots (optional)** — one still from your LG webOS TV, saved as
  `last-screenshot.jpg`. Read-only: it never sends TV control commands.

## Requirements

- An Apple TV (4K, tvOS) on the same WiFi network as the machine
  running the bridge.
- Python 3.11+ and pyatv 0.18.0 (see `requirements.txt`).
- A machine on your home network to run it on — a Raspberry Pi, a
  home server, any always-on computer. It binds to localhost only
  (`127.0.0.1:8100`), so only things on that same machine can call it.
- Optional, for screenshots: an LG webOS TV, and its pairing key
  (see "Screenshots" below).

## Point Muse at it

You need a Charm and a Muse account. Send your Muse the link to this
repo and tell it: "Set up CharmTV from this repo." Muse reads the
repo, installs the bridge on a machine on your home network, pairs
your Apple TV, and can then drive it for you by voice — "play CatDog
season 3 episode 7," "pause," "turn the TV off." The bridge itself
holds no account and no credentials of anyone else's; pairing is done
with your own TV, in front of your own TV.

## Quick start

```bash
git clone <this repo>
cd charmtv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config.example.json config.json
# Edit config.json: set "port" if you like; leave "target" and
# "credentials" empty — pairing fills them in.
.venv/bin/python bridge.py
```

### 1. Find your Apple TV

```bash
./charmtv.sh scan
```

That lists the Apple TVs pyatv can see. Pick yours — if you have more
than one in the house, match it by name and address, and never pair
with a TV that is not yours.

### 2. Pair it (once)

```bash
./charmtv.sh pair-start <identifier-or-host>
```

A PIN appears on your TV. Read it off the screen and finish pairing
within 5 minutes:

```bash
./charmtv.sh pair-finish <pin>
```

Pairing credentials are stored in `config.json` (mode `0600`). The PIN
and the credentials are never logged or printed. If pairing fails,
check the TV is awake and on the same network, then try again — and if
your TV's Companion service answers on a different port, re-scan and
use the identifier from the fresh scan.

### 3. Drive it

```bash
./charmtv.sh health
./charmtv.sh status
./charmtv.sh cmd /power/on
./charmtv.sh cmd /apps/launch '{"bundle_id":"com.apple.TVSearch"}'
./charmtv.sh cmd /text '{"text":"Dune","mode":"set"}'
./charmtv.sh cmd /remote '{"key":"select"}'
./charmtv.sh cmd /play_pause
./charmtv.sh screenshot
```

`./charmtv.sh cmd <path> [json]` calls any endpoint below.

### Running it as a service

Edit `charmtv.service` so `WorkingDirectory` and `ExecStart`
point at where you cloned the repo, then:

```bash
sudo cp charmtv.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now charmtv.service
curl http://127.0.0.1:8100/health
```

Keep a copy of the service file in the repo — if the machine is ever
rebuilt, reinstalling the unit from the repo copy is the recovery path.

## Endpoints

Base URL: `http://127.0.0.1:8100` (or the `port` in your `config.json`).

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/health` | — | `{"ok": true, "paired": bool, "target": name\|null}` |
| GET | `/status` | — | Power state + volume of the paired TV |
| GET | `/screenshot` | — | Still from the LG TV → `last-screenshot.jpg` (optional; see below) |
| POST | `/scan` | `{}` or `{"hosts": ["..."]}` | Discover Apple TVs |
| POST | `/pair/start` | `{"identifier": "..."}` or `{"host": "..."}` | Begin pairing; PIN shows on the TV |
| POST | `/pair/finish` | `{"pin": "1234"}` | Complete pairing, store credentials |
| POST | `/pair/cancel` | — | Abandon an in-progress pairing |
| POST | `/power/on` | — | Wake / power on |
| POST | `/power/off` | — | Power off (standby) |
| POST | `/play` | — | Play |
| POST | `/pause` | — | Pause |
| POST | `/play_pause` | — | Toggle play/pause |
| POST | `/volume/up` | — | Volume up one step |
| POST | `/volume/down` | — | Volume down one step |
| POST | `/volume/set` | `{"level": 0-100}` | Absolute volume (percent) |
| POST | `/mute` | — | Toggle mute (stores volume, restores it) |
| POST | `/remote` | `{"key": "...", "action": "tap\|hold\|double"}` | Remote key press |
| POST | `/touch` | `{"start_x","start_y","end_x","end_y","duration_ms"}` | Swipe, coordinates 0–1000 |
| GET | `/apps` | — | Installed apps (name + bundle id) |
| POST | `/apps/launch` | `{"bundle_id": "..."}` | Launch an app |
| POST | `/text` | `{"text": "...", "mode": "set\|append\|clear"}` | Type into the focused field |

Remote keys: `up`, `down`, `left`, `right`, `select`, `menu`, `home`,
`play`, `pause`, `play_pause`, `next`, `previous`, `stop`, `top_menu`,
`control_center`, `guide`, `screensaver`, `channel_up`, `channel_down`,
`skip_forward`, `skip_backward`, `volume_up`, `volume_down`, `wakeup`.

Until a pairing exists, every control endpoint answers
`{"ok": false, "error": "not_paired"}` and the bridge sends nothing to
any device.

## Screenshots (optional, LG webOS TV)

The bridge can ask your LG TV for a still of what it is displaying,
over the TV's webOS API (`ssap://tv/executeOneShot`). Captures are
silent — nothing appears on the TV — and are stills, not a stream.
Some HDCP-protected content may come back black; ordinary UI and most
playback do not.

To enable it, pair the TV once with any webOS client (for example
Home Assistant's webostv integration, or the webostv Python library's
pairing flow), then put the TV's IP address and the resulting client
key in your `config.json`:

```json
"tv": {
  "host": "YOUR_TV_IP",
  "client_key": "YOUR_TV_CLIENT_KEY"
}
```

The key is handed only to the capture session and is never logged or
stored anywhere else. If the TV is ever re-paired, update the key here.
If no TV is configured, `GET /screenshot` answers `tv_not_configured`.
The capture path sends only hello/register/executeOneShot — no TV
control commands ever go through it.

## The Infuse playbook

The bridge was built around Infuse (the `com.firecore.infuse` app) as
the main movie/TV app, and the navigation rules that actually work
there are written up in full in [`docs/infuse-playbook.md`](docs/infuse-playbook.md)
— including the tvOS Search-app path (type the title, right 6 times
from letter A lands on the first result, select opens it, select again
plays it), the title-only search rules, and the play-verify and
speed-2 scrub rules.

The short version of the most important rule: **after pressing Play,
take TWO screenshots a few seconds apart and make sure they are not
identical. If they are identical, the press paused it — press Play
again and check twice more before saying it is playing.** Play toggles,
so a single frame or a bare `{"ok": true}` never proves playback.

## Known limits

- **No absolute seek, no position readback.** Over the Companion link
  the TV refuses `set_position` and `metadata.playing()`, so the bridge
  does not offer them. What works: `skip_forward` / `skip_backward`
  (~10 s each) and the hold-scrub in the Infuse playbook.
- **One device only.** The bridge pairs with a single Apple TV. To
  control another one, run a second copy with its own folder and port.
- **Live-TV channel changes** inside apps like YouTube TV are guide
  navigation via remote keys, not a direct tune command — slower and
  layout-sensitive.
- **The bridge binds to localhost.** Anything that calls it must run on
  the same machine. Do not expose port 8100 to your network.

## Bring your own — and only your own

- **No credentials anywhere in this repo.** No API keys, tokens, IP
  addresses, MAC addresses, pairing secrets, or personal data. Anything
  that needs your own device goes in as a clearly marked placeholder
  (`YOUR_APPLE_TV_IP`, `YOUR_TV_IP`, `YOUR_TV_CLIENT_KEY`) with
  instructions in this README.
- `config.json` is git-ignored. Never commit a real one.
- **No tracking, no analytics, no network calls** except to your own
  Apple TV and (for screenshots) your own LG TV.

## Screenshots

See [`screenshots/`](screenshots). The hero image is a composite in the
style of the muse-charm-apps-demo banner: a real photo of a TV in a
living room with the Infuse home screen — rendered from this repo's own
playbook, with generic placeholder titles — placed in the TV's screen
area. It is labelled as a composite in `screenshots/README.md`, and a
real on-TV photo can replace it under the same filename.

## Repo layout

```
README.md                  ← you are here
AGENTS.md                  ← short spec for AI agents building from this repo
LICENSE                    ← MIT
bridge.py                  ← the bridge (pyatv + localhost JSON API)
charmtv.sh                 ← thin curl wrapper over the API
charmtv.service     ← systemd unit (edit the paths, then install)
config.example.json        ← copy to config.json and fill in your own values
requirements.txt           ← pyatv + aiohttp
docs/
  infuse-playbook.md       ← the Infuse navigation guide
screenshots/                ← hero composite (labelled in its README)
```

## License

MIT — see [LICENSE](LICENSE).
