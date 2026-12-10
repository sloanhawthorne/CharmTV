#!/usr/bin/env python3
"""CharmTV — control your own Apple TV over your home WiFi.

A small Python service built on pyatv. It exposes a tiny localhost JSON
API (127.0.0.1:8100 by default) so anything on the same machine — a voice
assistant, a script, a home-automation setup — can power the TV on and
off, launch apps, type into search fields, and drive the remote.

Direct LAN only: the bridge talks straight to the Apple TV on your WiFi.
There is no proxy, no tunnel, and no cloud service in the path.

Scope is deliberately narrow: ONE Apple TV. Pairing happens once, with
you in front of the TV supplying the PIN the TV shows. Until pairing is
stored in config.json, every control endpoint answers "not_paired" and
the bridge sends nothing to any device. Discovery (scan) is read-only.

Optional: if you also have an LG webOS TV, GET /screenshot captures a
still of whatever the TV is displaying (including the Apple TV's HDMI
input) over the TV's webOS API. That needs the TV's own pairing key,
which you enter yourself in config.json — it is never sent anywhere
except to your own TV.

Endpoints (127.0.0.1:8100):
  GET  /health          -> {"ok": true, "paired": bool, "target": name|null}
  GET  /status          -> power state + volume of the paired TV
  GET  /screenshot      -> capture a still of what the LG TV is showing
                           and save it to last-screenshot.jpg next to
                           this file (needs the TV configured; see below)
  POST /scan            -> discover Apple TVs on your network; body {}
                           scans by discovery, {"hosts": ["..."]} scans
                           those addresses only
  POST /pair/start      -> {"identifier": "..."} or {"host": "..."}
                           begins Companion pairing (PIN appears on the TV)
  POST /pair/finish     -> {"pin": "1234"} completes pairing, stores creds
  POST /pair/cancel     -> abandons an in-progress pairing session
  POST /power/on        -> wake / power on
  POST /power/off       -> power off (standby)
  POST /play            -> play
  POST /pause           -> pause
  POST /play_pause      -> toggle play/pause
  POST /volume/up       -> volume up one step
  POST /volume/down     -> volume down one step
  POST /volume/set      -> {"level": 0-100} absolute volume (percent)
  POST /mute            -> toggle mute (stores volume, sets 0; restores)
  POST /remote          -> {"key": "up|down|left|right|select|menu|home|
                           play|pause|play_pause|next|previous|stop|
                           top_menu|control_center|guide|screensaver|
                           channel_up|channel_down|skip_forward|
                           skip_backward|volume_up|volume_down|wakeup",
                           "action": "tap|hold|double"}
  POST /touch           -> {"start_x","start_y","end_x","end_y",
                           "duration_ms"} swipe (0-1000 coordinates)
  GET  /apps            -> list installed apps (name + bundle id)
  POST /apps/launch     -> {"bundle_id": "com.firecore.infuse"}
  POST /text            -> {"text": "...", "mode": "set|append|clear"}
                           types into the focused search/keyboard field

Credentials and the paired target live in config.json next to this file,
mode 0600. The PIN and credentials are never logged. Copy
config.example.json to config.json and fill in your own values — never
commit a real config.json (it is in .gitignore).

Known limits (learned live, kept honest here):
- Absolute seek and position readback are NOT supported over the
  Companion link: the TV refuses set_position and metadata.playing().
  Use skip_forward/skip_backward (~10 s each) or the hold-scrub
  described in docs/infuse-playbook.md.
- Channel changes inside live-TV apps are guide navigation via remote
  keys, not a direct tune command; expect them to be slower and
  layout-sensitive.
"""

import asyncio
import copy
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import pyatv
from aiohttp import web
from pyatv.const import InputAction, Protocol

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"
CONFIG_EXAMPLE = BASE / "config.example.json"
SCAN_CACHE_FILE = BASE / "scan_cache.json"
DEFAULT_PORT = 8100
PAIR_SESSION_TTL = 300  # seconds; a PIN prompt left longer is abandoned

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("charmtv")


def load_config() -> dict:
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    if CONFIG_EXAMPLE.exists():
        cfg = json.loads(CONFIG_EXAMPLE.read_text())
        cfg.pop("tv", None)  # example TV block is documentation, not config
        return cfg
    return {"port": DEFAULT_PORT, "target": None, "credentials": {}}


def save_config(cfg: dict) -> None:
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    tmp.chmod(0o600)
    tmp.replace(CONFIG_FILE)
    CONFIG_FILE.chmod(0o600)


# -- LG webOS screen capture (optional) ----------------------------------
#
# The LG TV serves a still of whatever it is displaying — including the
# Apple TV's HDMI input — over its webOS SSAP API
# (ssap://tv/executeOneShot). The capture session registers with the TV
# using the client key you entered in config.json under "tv" (see
# config.example.json). Registration uses the unsigned manifest variant —
# the same payload the aiowebostv library registers with; some LG
# firmware rejects the signed manifest. The imageUri a capture returns
# is bound to the session that requested it, so the same session
# downloads it. Captures send only hello/register/executeOneShot — no TV
# control commands ever go through this path; control stays with pyatv.
#
# To get a client key: pair the TV once with any webOS client (for
# example Home Assistant's webostv integration, or the webostv Python
# library's pairing flow) and paste the resulting client key and the
# TV's IP address into your config.json. The key is handed only to the
# capture session; it is never logged or stored anywhere else.

TV_WSS_PORT = 3001
SCREENSHOT_FILE = BASE / "last-screenshot.jpg"
SCREENSHOT_TIMEOUT = 15  # seconds; hard cap for one whole capture

WEBOS_REGISTRATION = {
    "type": "register",
    "id": "register_0",
    "payload": {
        "forcePairing": False,
        "pairingType": "PROMPT",
        "manifest": {
            "appVersion": "1.1",
            "manifestVersion": 1,
            "permissions": [
                "APP_TO_APP",
                "CLOSE",
                "CONTROL_AUDIO",
                "CONTROL_DISPLAY",
                "CONTROL_INPUT_JOYSTICK",
                "CONTROL_INPUT_MEDIA_PLAYBACK",
                "CONTROL_INPUT_MEDIA_RECORDING",
                "CONTROL_INPUT_TEXT",
                "CONTROL_INPUT_TV",
                "CONTROL_MOUSE_AND_KEYBOARD",
                "CONTROL_POWER",
                "CONTROL_TV_SCREEN",
                "LAUNCH",
                "LAUNCH_WEBAPP",
                "READ_APP_STATUS",
                "READ_COUNTRY_INFO",
                "READ_CURRENT_CHANNEL",
                "READ_INPUT_DEVICE_LIST",
                "READ_INSTALLED_APPS",
                "READ_LGE_SDX",
                "READ_LGE_TV_INPUT_EVENTS",
                "READ_NETWORK_STATE",
                "READ_NOTIFICATIONS",
                "READ_POWER_STATE",
                "READ_RUNNING_APPS",
                "READ_SETTINGS",
                "READ_TV_CHANNEL_LIST",
                "READ_TV_CURRENT_TIME",
                "READ_UPDATE_INFO",
                "SEARCH",
                "TEST_OPEN",
                "TEST_PROTECTED",
                "TEST_SECURE",
                "UPDATE_FROM_REMOTE_APP",
                "WRITE_NOTIFICATION_ALERT",
                "WRITE_NOTIFICATION_TOAST",
                "WRITE_SETTINGS",
            ],
        },
    },
}


def tv_settings() -> tuple[str, str]:
    """(host, client_key) for the LG TV, from your own config.json."""
    cfg = load_config()
    tv = cfg.get("tv") or {}
    host, key = tv.get("host"), tv.get("client_key")
    if not host or not key or str(key).startswith("YOUR_"):
        raise RuntimeError("tv_not_configured")
    return str(host), str(key)


def device_to_json(conf) -> dict:
    dev = conf.device_info
    return {
        "name": conf.name,
        "address": str(conf.address),
        "identifiers": sorted(conf.all_identifiers),
        "model": str(dev.model) if dev and dev.model else None,
        "os_version": str(dev.version) if dev and dev.version else None,
        "services": [
            {"protocol": svc.protocol.name, "port": svc.port}
            for svc in conf.services
        ],
    }


class Bridge:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.screenshot_lock = asyncio.Lock()
        self.pairing = None          # active PairingHandler or None
        self.pairing_conf = None     # config being paired
        self.pairing_started = 0.0
        self.pre_mute_volume = None  # float percent or None

    # -- discovery ------------------------------------------------------

    async def scan(self, hosts: list[str] | None) -> list[dict]:
        loop = asyncio.get_running_loop()
        confs = await pyatv.scan(loop, hosts=hosts, timeout=5)
        found = [device_to_json(c) for c in confs]
        SCAN_CACHE_FILE.write_text(json.dumps(found, indent=2))
        return found

    async def find_config(self, identifier=None, host=None):
        """Unicast-scan for one device and return its pyatv config."""
        loop = asyncio.get_running_loop()
        confs = await pyatv.scan(
            loop,
            hosts=[host] if host else None,
            identifier=identifier,
            timeout=5,
        )
        if not confs:
            return None
        if identifier:
            for c in confs:
                if identifier in c.all_identifiers:
                    return c
            return None
        return confs[0]

    # -- pairing ----------------------------------------------------------

    async def pair_start(self, identifier=None, host=None) -> dict:
        async with self.lock:
            if self.pairing is not None:
                if time.time() - self.pairing_started < PAIR_SESSION_TTL:
                    raise RuntimeError("pairing_already_in_progress")
                await self._close_pairing()
            conf = await self.find_config(identifier=identifier, host=host)
            if conf is None:
                raise RuntimeError("device_not_found")
            if conf.get_service(Protocol.Companion) is None:
                raise RuntimeError("companion_not_available")
            loop = asyncio.get_running_loop()
            handler = await pyatv.pair(conf, Protocol.Companion, loop)
            await handler.begin()
            self.pairing = handler
            self.pairing_conf = conf
            self.pairing_started = time.time()
            log.info("pairing started for %s", conf.name)
            return {
                "ok": True,
                "name": conf.name,
                "address": str(conf.address),
                "identifiers": sorted(conf.all_identifiers),
                "device_provides_pin": handler.device_provides_pin,
            }

    async def _close_pairing(self) -> None:
        if self.pairing is not None:
            try:
                await self.pairing.close()
            except Exception:  # noqa: BLE001
                pass
        self.pairing = None
        self.pairing_conf = None
        self.pairing_started = 0.0

    async def pair_finish(self, pin: str) -> dict:
        async with self.lock:
            if self.pairing is None:
                raise RuntimeError("no_pairing_in_progress")
            if time.time() - self.pairing_started >= PAIR_SESSION_TTL:
                await self._close_pairing()
                raise RuntimeError("pairing_expired")
            handler, conf = self.pairing, self.pairing_conf
            handler.pin(pin)
            await handler.finish()
            if not handler.has_paired:
                await self._close_pairing()
                raise RuntimeError("pairing_failed")
            credentials = handler.service.credentials
            cfg = load_config()
            cfg["target"] = {
                "name": conf.name,
                "address": str(conf.address),
                "identifiers": sorted(conf.all_identifiers),
            }
            creds = dict(cfg.get("credentials") or {})
            creds[Protocol.Companion.name] = credentials
            cfg["credentials"] = creds
            save_config(cfg)
            await self._close_pairing()
            log.info("paired with %s; credentials stored", conf.name)
            return {"ok": True, "paired": True, "name": conf.name}

    async def pair_cancel(self) -> dict:
        async with self.lock:
            await self._close_pairing()
            return {"ok": True}

    # -- control ----------------------------------------------------------

    def paired_target(self) -> dict:
        cfg = load_config()
        if not cfg.get("target") or not (cfg.get("credentials") or {}):
            raise RuntimeError("not_paired")
        return cfg

    async def connect(self):
        """Connect to the paired Apple TV, rediscovering it by identifier
        if its DHCP address has moved."""
        cfg = self.paired_target()
        target = cfg["target"]
        identifiers = target.get("identifiers") or []
        identifier = identifiers[0] if identifiers else None
        conf = await self.find_config(
            identifier=identifier, host=target.get("address")
        )
        if conf is None and target.get("address"):
            conf = await self.find_config(identifier=identifier)
        if conf is None:
            raise RuntimeError("device_not_found")
        for proto_name, creds in (cfg.get("credentials") or {}).items():
            try:
                conf.set_credentials(Protocol[proto_name], creds)
            except Exception:  # noqa: BLE001 - protocol absent on device
                pass
        loop = asyncio.get_running_loop()
        return await pyatv.connect(conf, loop)

    async def run_command(self, fn) -> dict:
        async with self.lock:
            atv = await self.connect()
            try:
                result = await asyncio.wait_for(fn(atv), timeout=30)
                return result if isinstance(result, dict) else {"ok": True}
            finally:
                atv.close()

    async def status(self) -> dict:
        async def _read(atv):
            return {
                "ok": True,
                "paired": True,
                "power_state": str(atv.power.power_state),
                "volume": atv.audio.volume,
            }
        return await self.run_command(_read)

    # -- TV screen capture (optional) -------------------------------------

    async def screenshot(self) -> dict:
        """Capture one still of what the LG TV is currently showing and
        save it to SCREENSHOT_FILE. Serialized so two captures never open
        competing SSAP sessions, and hard-capped at SCREENSHOT_TIMEOUT."""
        async with self.screenshot_lock:
            try:
                return await asyncio.wait_for(
                    self._capture_tv_frame(), timeout=SCREENSHOT_TIMEOUT
                )
            except (asyncio.TimeoutError, TimeoutError):
                raise RuntimeError("tv_capture_timeout") from None

    async def _capture_tv_frame(self) -> dict:
        host, client_key = tv_settings()
        registration = copy.deepcopy(WEBOS_REGISTRATION)
        registration["payload"]["client-key"] = client_key
        timeout = aiohttp.ClientTimeout(total=SCREENSHOT_TIMEOUT)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                # WSS to the TV; the TV's certificate is self-signed,
                # so verification is off.
                async with session.ws_connect(
                    f"wss://{host}:{TV_WSS_PORT}", ssl=False
                ) as ws:
                    await ws.send_json(
                        {"id": "hello", "type": "hello", "payload": {}}
                    )
                    hello = await ws.receive_json()
                    if hello.get("type") != "hello":
                        raise RuntimeError("tv_registration_failed")
                    await ws.send_json(registration)
                    resp = await ws.receive_json()
                    if resp.get("type") == "error":
                        raise RuntimeError("tv_registration_failed")
                    if resp.get("type") == "response":
                        # Stored key: the TV follows its PROMPT notice
                        # with a separate "registered" message.
                        resp = await ws.receive_json()
                    if resp.get("type") != "registered":
                        raise RuntimeError("tv_registration_failed")
                    await ws.send_json(
                        {
                            "id": "screenshot_0",
                            "type": "request",
                            "uri": "ssap://tv/executeOneShot",
                            "payload": {},
                        }
                    )
                    image_uri = None
                    for _ in range(5):
                        resp = await ws.receive_json()
                        if resp.get("id") != "screenshot_0":
                            continue
                        payload = resp.get("payload") or {}
                        if (
                            resp.get("type") == "error"
                            or payload.get("returnValue") is False
                        ):
                            raise RuntimeError("tv_capture_failed")
                        image_uri = payload.get("imageUri")
                        break
                    if not image_uri:
                        raise RuntimeError("tv_capture_failed")
                # The imageUri is bound to the session above; fetch it
                # over the same session (self-signed cert, verify off).
                async with session.get(
                    image_uri, ssl=False
                ) as resp:
                    if resp.status != 200:
                        raise RuntimeError("tv_capture_failed")
                    data = await resp.read()
        except RuntimeError:
            raise
        except (asyncio.TimeoutError, TimeoutError):
            raise RuntimeError("tv_capture_timeout") from None
        except Exception:  # noqa: BLE001 - connect/TLS failures
            raise RuntimeError("tv_unreachable") from None
        if len(data) < 1000 or not data.startswith(b"\xff\xd8"):
            raise RuntimeError("tv_capture_failed")
        tmp = SCREENSHOT_FILE.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(SCREENSHOT_FILE)
        log.info("screenshot captured: %s bytes", len(data))
        return {
            "ok": True,
            "path": str(SCREENSHOT_FILE),
            "bytes": len(data),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }


bridge = Bridge()


# -- HTTP handlers --------------------------------------------------------


async def health(_req: web.Request) -> web.Response:
    cfg = load_config()
    target = cfg.get("target") or {}
    return web.json_response(
        {
            "ok": True,
            "paired": bool(cfg.get("target") and cfg.get("credentials")),
            "target": target.get("name"),
        }
    )


def err(message: str, status: int = 502) -> web.Response:
    return web.json_response({"ok": False, "error": message}, status=status)


async def guard(coro, not_paired_status=409):
    """Run a bridge coroutine and map errors to JSON without leaking
    internals (and never credentials or PINs) into the response or log."""
    try:
        return web.json_response(await coro)
    except RuntimeError as exc:
        msg = str(exc)
        if msg == "not_paired":
            return err(msg, status=not_paired_status)
        if msg in (
            "device_not_found",
            "no_pairing_in_progress",
            "pairing_expired",
            "pairing_failed",
            "companion_not_available",
            "pairing_already_in_progress",
        ):
            return err(msg, status=409)
        log.exception("bridge operation failed")
        return err("request_failed")
    except Exception:  # noqa: BLE001
        log.exception("bridge operation failed")
        return err("request_failed")


async def scan_h(req: web.Request) -> web.Response:
    hosts = None
    if req.can_read_body:
        try:
            payload = await req.json()
            if isinstance(payload, dict) and payload.get("hosts"):
                hosts = [str(h) for h in payload["hosts"]]
        except Exception:  # noqa: BLE001 - empty body means full scan
            hosts = None
    try:
        found = await bridge.scan(hosts)
        return web.json_response({"ok": True, "devices": found})
    except Exception:  # noqa: BLE001
        log.exception("scan failed")
        return err("scan_failed")


async def pair_start_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
    except Exception:  # noqa: BLE001
        return err("expected JSON {identifier} or {host}", status=400)
    return await guard(
        bridge.pair_start(
            identifier=payload.get("identifier"), host=payload.get("host")
        )
    )


async def pair_finish_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        pin = str(payload["pin"])
    except Exception:  # noqa: BLE001
        return err("expected JSON {pin}", status=400)
    # The PIN is never logged.
    return await guard(bridge.pair_finish(pin))


async def pair_cancel_h(_req: web.Request) -> web.Response:
    return web.json_response(await bridge.pair_cancel())


async def status_h(_req: web.Request) -> web.Response:
    cfg = load_config()
    if not cfg.get("target"):
        return web.json_response({"ok": True, "paired": False})
    return await guard(bridge.status())


async def screenshot_h(_req: web.Request) -> web.Response:
    try:
        return web.json_response(await bridge.screenshot())
    except RuntimeError as exc:
        msg = str(exc)
        if msg in (
            "tv_unreachable",
            "tv_capture_timeout",
            "tv_registration_failed",
            "tv_capture_failed",
            "tv_not_configured",
        ):
            return err(msg)
        log.exception("screenshot failed")
        return err("request_failed")
    except Exception:  # noqa: BLE001
        log.exception("screenshot failed")
        return err("request_failed")


COMMANDS = {
    "power_on": lambda atv: _sync(atv.power.turn_on()),
    "power_off": lambda atv: _sync(atv.power.turn_off()),
    "play": lambda atv: _sync(atv.remote_control.play()),
    "pause": lambda atv: _sync(atv.remote_control.pause()),
    "play_pause": lambda atv: _sync(atv.remote_control.play_pause()),
    "volume_up": lambda atv: _sync(atv.audio.volume_up()),
    "volume_down": lambda atv: _sync(atv.audio.volume_down()),
}


async def _sync(coro):
    await coro
    return {"ok": True}


REMOTE_KEYS = {
    "up", "down", "left", "right", "select", "menu", "home",
    "play", "pause", "play_pause", "next", "previous", "stop", "top_menu",
    "control_center", "guide", "screensaver", "channel_up", "channel_down",
    "skip_forward", "skip_backward", "volume_up", "volume_down", "wakeup",
}


async def remote_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        key = str(payload["key"])
        action_name = str(payload.get("action", "tap"))
    except Exception:  # noqa: BLE001
        return err("expected JSON {key}", status=400)
    if key not in REMOTE_KEYS:
        return err("unknown_key", status=400)
    actions = {
        "tap": InputAction.SingleTap,
        "hold": InputAction.Hold,
        "double": InputAction.DoubleTap,
    }
    if action_name not in actions:
        return err("unknown_action", status=400)
    action = actions[action_name]

    async def _press(atv):
        method = getattr(atv.remote_control, key)
        try:
            await method(action=action)
        except TypeError:
            if action_name != "tap":
                raise
            await method()
        return {"ok": True, "key": key, "action": action_name}

    return await guard(bridge.run_command(_press))


async def touch_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        start_x = int(payload["start_x"])
        start_y = int(payload["start_y"])
        end_x = int(payload["end_x"])
        end_y = int(payload["end_y"])
        duration_ms = int(payload.get("duration_ms", 300))
    except Exception:  # noqa: BLE001
        return err("expected JSON {start_x, start_y, end_x, end_y, duration_ms}", status=400)

    async def _swipe(atv):
        await atv.touch.swipe(start_x, start_y, end_x, end_y, duration_ms)
        return {"ok": True}

    return await guard(bridge.run_command(_swipe))


async def volume_set_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        level = float(payload["level"])
    except Exception:  # noqa: BLE001
        return err("expected JSON {level: 0-100}", status=400)
    if not 0.0 <= level <= 100.0:
        return err("level_out_of_range", status=400)

    async def _set(atv):
        await atv.audio.set_volume(level)
        return {"ok": True, "volume": atv.audio.volume}

    return await guard(bridge.run_command(_set))


async def mute_h(_req: web.Request) -> web.Response:
    async def _mute(atv):
        if bridge.pre_mute_volume is None:
            bridge.pre_mute_volume = atv.audio.volume
            await atv.audio.set_volume(0)
            return {"ok": True, "muted": True}
        level = bridge.pre_mute_volume
        bridge.pre_mute_volume = None
        await atv.audio.set_volume(level)
        return {"ok": True, "muted": False, "volume": level}

    return await guard(bridge.run_command(_mute))


async def apps_list_h(_req: web.Request) -> web.Response:
    async def _list(atv):
        apps = await atv.apps.app_list()
        return {
            "ok": True,
            "apps": [
                {"name": a.name, "bundle_id": a.identifier} for a in apps
            ],
        }

    return await guard(bridge.run_command(_list))


async def apps_launch_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        bundle_id = str(payload["bundle_id"])
    except Exception:  # noqa: BLE001
        return err("expected JSON {bundle_id}", status=400)

    async def _launch(atv):
        await atv.apps.launch_app(bundle_id)
        return {"ok": True}

    return await guard(bridge.run_command(_launch))


async def text_h(req: web.Request) -> web.Response:
    try:
        payload = await req.json()
        text = str(payload.get("text", ""))
        mode = str(payload.get("mode", "set"))
    except Exception:  # noqa: BLE001
        return err("expected JSON {text, mode}", status=400)
    if mode not in ("set", "append", "clear"):
        return err("unknown_mode", status=400)

    async def _type(atv):
        if mode == "set":
            await atv.keyboard.text_set(text)
        elif mode == "append":
            await atv.keyboard.text_append(text)
        else:
            await atv.keyboard.text_clear()
        return {"ok": True}

    return await guard(bridge.run_command(_type))


def main() -> None:
    cfg = load_config()
    port = int(cfg.get("port", DEFAULT_PORT))
    if not CONFIG_FILE.exists():
        save_config(cfg)
    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/status", status_h)
    app.router.add_get("/screenshot", screenshot_h)
    app.router.add_post("/scan", scan_h)
    app.router.add_post("/pair/start", pair_start_h)
    app.router.add_post("/pair/finish", pair_finish_h)
    app.router.add_post("/pair/cancel", pair_cancel_h)
    app.router.add_post("/power/on", awaitable("power_on"))
    app.router.add_post("/power/off", awaitable("power_off"))
    app.router.add_post("/play", awaitable("play"))
    app.router.add_post("/pause", awaitable("pause"))
    app.router.add_post("/play_pause", awaitable("play_pause"))
    app.router.add_post("/volume/up", awaitable("volume_up"))
    app.router.add_post("/volume/down", awaitable("volume_down"))
    app.router.add_post("/volume/set", volume_set_h)
    app.router.add_post("/mute", mute_h)
    app.router.add_post("/remote", remote_h)
    app.router.add_get("/apps", apps_list_h)
    app.router.add_post("/apps/launch", apps_launch_h)
    app.router.add_post("/text", text_h)
    app.router.add_post("/touch", touch_h)
    log.info("charmtv listening on 127.0.0.1:%s", port)
    web.run_app(app, host="127.0.0.1", port=port, print=None)


def awaitable(name: str):
    async def handler(req: web.Request) -> web.Response:
        return await guard(bridge.run_command(COMMANDS[name]))
    return handler


if __name__ == "__main__":
    main()
