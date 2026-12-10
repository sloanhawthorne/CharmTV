# The Infuse Playbook

How to drive Infuse (`com.firecore.infuse`) on Apple TV through the
bridge — learned live, by watching the screen after every press. The
method underneath everything here is the **see → press → see loop**:
take a screenshot, read what is on screen, send one remote press,
take another screenshot to confirm what changed. Use it whenever the
layout is not already known. The fixed paths below are the fallback for
layouts that are known.

## Before you start

- **Wait for sync.** After opening Infuse it updates for about a
  minute; a spinning indicator shows in the top-right icon cluster.
  Wait for it to stop before navigating — rows can re-sort mid-sync.
- **Home screen rows**, in order: **Watching** (continue watching),
  **Recently Added**, **TV Shows**, then more below. The Search pill is
  top-left; top-right icons are sort/filter, sync, and settings. Focus
  starts on the first Watching tile. Right/left move tile to tile;
  down moves row to row; up from the Watching row reaches the top bar
  (Search takes focus).
- **If your library lives on a cloud drive** (for example Google Drive),
  Infuse needs that drive connected in its own settings first — the
  bridge does not touch your library storage.

## Searching

- **Search matches titles only.** Season/episode codes find nothing:
  searching "CatDog S03E02", "CatDog S03 E02", "CatDog S3", or
  "CatDog S1" returns Nothing Found, even for seasons that exist.
  Search the plain title instead.
- **To play a show or movie by title**, use the tvOS Search app
  (`com.apple.TVSearch`). It opens with the on-screen keyboard focused
  on the letter A. Type the title with `POST /text`, then press **right
  6 times** from A — that lands on the first search result. That rule
  holds for any title: the first option always sits 6 rights from A.
  Press **select** to open it, then **select** again to play it.
- **Inside Infuse**, select the Search pill, type the title the same
  way, and 6 rights crosses from the keyboard into the results (5
  across the letters + 1) and lands on the series tile. Results group
  into **TV Shows** (series tile, "N Seasons") and **Episodes** rows.
  A first search during sync may instead show a flat "Other" list of
  episode files — re-running the same title search shows the grouped
  view.

## Episodes: look up the name first

When someone gives you a season and episode number, **look up the
actual episode name online first**, then type that title into Infuse
search. For example, Hey Arnold S1E7 is "Operation Ruthless" /
"The Vacant Lot" — that title is what plays.

- Searching an episode title works when that title is the **first
  segment on its file** (for example "Big Gino" finds its episode).
- It does **not** find second-half episodes of double-episode files:
  Infuse only indexes the first title, so a second-half episode
  returns Nothing Found.
- **If a title search returns nothing, say plainly the episode is not
  in the library — never play a different episode instead.**
- **Trust titles over Infuse episode numbers.** Episode numbers in
  Infuse can be mislabeled (one S1E7 showed as S1 E13). The title is
  what identifies the episode.
- **If you are unsure which episode to play, stop at the seasons
  screen and ask** — do not guess, and do not play a different episode
  to fill the gap.

## Double-episode files

Many libraries hold double-segment files (for example
"CatDog - S01 E03-E04 - ….mp4"), so episode rows list tiles by the
**first** episode of each file only — a season row might read 1, 3, 5,
7, 8… There is no tile for the second segment; it plays as the second
half of its file.

## Show pages

- The header shows the focused episode (S# • E# — Title, runtime,
  date, rating, format) plus a synopsis; below it an action row
  (watched, bookmark, favorite, playlist, more), **Play** and
  **Trailer** buttons, season tabs, the episode row, and Cast and Crew.
- Navigation: from the Play/Trailer row, down → season tabs (focus
  lands on the current season tab); right along tabs to the target
  season + select switches the episode list and the header episode.
  Down from tabs → episode row; moving right across tiles updates the
  header to the focused episode. Up from the episode row → tabs →
  Play row.
- Select on Play plays the header (focused) episode.
- **Back out:** from playback, menu → show page; menu again → search
  results; menu from results focus → keyboard focus; menu again →
  home screen.
- **Resume dialog:** pressing Play on a partially watched title shows
  "Would you like to resume or watch from the beginning?" — "Resume
  Playing" is focused by default; select resumes (brief buffering
  first).

## Playback: the play-verify rule

**Play toggles, so after pressing Play take TWO screenshots a few
seconds apart and make sure they are not identical. If they are
identical, the press paused it — press Play again and check twice more
before saying it is playing.** Never claim playback from a single
frame or a bare `{"ok": true}`.

## Seeking

**Absolute seek is not possible on this connection** — the TV refuses
`set_position` and position readback over the Companion link, so the
bridge does not offer them. What works:

- **Small skips:** `skip_forward` / `skip_backward` jump about 10
  seconds each.
- **Hold-scrub:** `POST /remote {"key": "right", "action": "hold"}`
  starts fast-forward scrubbing at speed 1, and it **keeps scrubbing
  after release until Play is pressed**. A second hold in the same
  direction bumps it to speed 2 (roughly 25–30×).
- **Use speed 2 only for jumps — never speed 1, never the little
  skips.** Recipe: hold to start, hold again at once for speed 2, wait
  target ÷ ~27, press Play to stop (Play is what ends scrubbing —
  releasing the hold does not). The scrub bar (elapsed / remaining /
  preview thumbnail) is visible in screenshots while scrubbing, so
  landings can be verified. Landing precision is limited by command
  latency at speed (each second of delay ≈ rate × 1 s of video);
  finish the last stretch with skips.

## Power, wake, and force-close

- **Power off:** `POST /power/off` sleeps the Apple TV; an LG TV
  connected over HDMI-CEC follows it off. `/status` confirms the off
  state.
- **Wake:** `POST /power/on`, then a `home` remote press wakes it.
  `/status` can lag a few seconds (it may still read Off right after)
  — re-check before concluding the wake failed. On wake the TV comes
  back on the Apple TV input over CEC.
- **Force-close an app:** `POST /remote {"key": "home", "action":
  "double"}` opens the app switcher; dismiss the focused card with a
  touch swipe up via `POST /touch {"start_x": 500, "start_y": 700,
  "end_x": 500, "end_y": 100, "duration_ms": 300}`. Back/menu exits the
  switcher to the home screen.

## YouTube TV (live TV apps are different)

Channel selection inside live-TV apps is guide navigation via remote
keys, not a direct tune command. **Guide and channel navigation in
YouTube TV is unmapped — do not invent it.** What is known: reaching
the search field takes manual steering (up, then down, right, right),
and its results grid does **not** follow the 6-rights rule — selecting
a result from that grid was never mastered. Expect live-TV navigation
to be slower and layout-sensitive — use the see → press → see loop,
and say plainly when a step is not mapped instead of guessing.
