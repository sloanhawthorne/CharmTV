# CharmTV — instructions for AI agents building from this repo

A small pyatv bridge that controls ONE Apple TV over direct LAN WiFi,
through a localhost JSON API on 127.0.0.1:8100. No proxy, no tunnel, no
cloud service. Keep it that way.

## Rules

- **One device only.** Pair with a single Apple TV. Never scan-target,
  pair with, or send a command to any other Apple TV.
- **Never add credentials, tokens, IP addresses, MAC addresses,
  pairing secrets, or personal data** to this repo. Anything that needs
  a user's own device goes in as a clearly marked placeholder
  (`YOUR_APPLE_TV_IP`, `YOUR_TV_IP`, `YOUR_TV_CLIENT_KEY`) with
  instructions in the README. `config.json` is git-ignored; never commit
  a real one. The PIN and credentials are never logged or printed.
- **Until a pairing exists, send nothing.** Every control endpoint
  answers `not_paired` until pairing is stored in `config.json`.
- **Pairing is Companion, PIN on the TV.** `POST /pair/start` shows a
  PIN on the user's own TV; they read it; `POST /pair/finish` with the
  PIN completes pairing. Sessions expire after 5 minutes.
- **Bind to localhost only** (127.0.0.1). Never expose the API port to
  the network.
- **Screenshots are read-only.** The LG webOS capture path sends only
  hello/register/executeOneShot — never any TV control command. The TV
  client key comes from the user's own `config.json`, never from
  another system's storage.
- **No absolute seek, no position readback.** The TV refuses
  `set_position` and `metadata.playing()` over Companion — do not add
  endpoints for them. Seeking is skips (~10 s) and the hold-scrub in
  `docs/infuse-playbook.md`.
- **Play-verify rule:** after pressing Play, take TWO screenshots a
  few seconds apart and make sure they are not identical. Identical
  frames mean the press paused it — press Play again and re-verify.
  Never claim playback from a single frame or a bare `{"ok": true}`.
- **Infuse rules** (`docs/infuse-playbook.md`): search matches titles
  only — season/episode codes find nothing; look up the actual episode
  name online first when given season + episode; if title search finds
  nothing, say plainly the episode is not in the library, never play a
  different one; trust titles over Infuse episode numbers; double-
  episode files list by their first episode only; if unsure which
  episode to play, stop at the seasons screen and ask; tvOS Search
  app: type the title, right 6 times from letter A lands on the first
  result, select opens it, select again plays it; scrubbing is speed 2
  only — never speed 1, never the little skips.
- **Never fake a TV screenshot.** Screenshots in `screenshots/` are
  real photos of a TV running through the bridge, or composites
  labelled as such in `screenshots/README.md` — a real TV photo with
  a screen rendered from this repo's own playbook. If you don't have
  one yet, leave the placeholder note — don't render or generate one
  and present it as a photo.
- Keep the bridge self-contained: `bridge.py`, `charmtv.sh`,
  `requirements.txt`, the systemd unit, and docs. Don't add a server,
  a database, a build step, or external code fetched at build time.
