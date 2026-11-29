"""Tailscale on the Steam Deck: its devices, turning it on and off, and waking
a PC from anywhere through a Tailscale device at home.

A PC that's asleep or shut down can only hear its own home network, so waking
it from elsewhere needs an always-on device there, such as a router running
Tailscale. Tailscale has this built in: any device in a tailnet can ask
another to send a Wake-on-LAN packet on that device's network, through the
"PeerAPI" web server each Tailscale device runs on its Tailscale address.
Tailscale allows it between devices signed in to the same account.

Everything goes through the official ``tailscale`` command. Awaken never signs
in or changes Tailscale's settings; it only reads its state, connects and
disconnects (the same as ``tailscale up`` and ``tailscale down``), and sends
wake requests.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

# Tailscale's Steam Deck installer puts the command in /opt/tailscale, which
# isn't on the plugin's PATH. Some people install it with Nix instead.
CLI_LOCATIONS = (
    "/opt/tailscale/tailscale",
    os.path.expanduser("~/.nix-profile/bin/tailscale"),
    "/nix/var/nix/profiles/default/bin/tailscale",
    "/usr/bin/tailscale",
    "/usr/local/bin/tailscale",
)
STATUS_TIMEOUT = 5.0
SWITCH_TIMEOUT = 15.0  # For `tailscale up` / `tailscale down`.
CONNECT_TIMEOUT = 10.0  # How long to wait for Tailscale to connect after turning it on.
WAKE_TIMEOUT = 8.0
MAX_REPLY_BYTES = 65536  # A wake reply is a few dozen bytes.

RUNNING = "Running"
STOPPED = "Stopped"  # Turned off. Other states, like "Starting", mean it's on its way.
# States where connecting needs the user to sign in first. A bare `tailscale up`
# would then start an interactive sign-in and wait forever, so it's never run.
SIGN_IN_STATES = ("NeedsLogin", "NeedsMachineAuth")

PERMISSION_MESSAGE = (
    "Awaken isn't allowed to turn Tailscale on or off. In Desktop Mode, open Konsole and run: "
    "sudo /opt/tailscale/tailscale set --operator=deck"
)
SIGN_IN_MESSAGE = (
    "Tailscale on this Steam Deck needs you to sign in again. In Desktop Mode, open Konsole and "
    "run: tailscale up --qr"
)
CONNECTING_MESSAGE = "Tailscale on this Steam Deck is still connecting. Try again in a moment."
UNKNOWN_MESSAGE = "Couldn't read Tailscale's state on this Steam Deck. Try again."


class TailscaleError(Exception):
    """A problem with Tailscale, with a message for the user."""


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    os: str
    online: bool
    peerapi_url: str | None

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "os": self.os, "online": self.online}


@dataclass(frozen=True)
class State:
    installed: bool
    # Tailscale's own state: "Running", "Stopped", "NeedsLogin" and so on.
    backend_state: str = ""
    devices: tuple[Device, ...] = ()

    @property
    def known(self) -> bool:
        """False when Tailscale's state couldn't be read (the command failed or hung)."""
        return self.backend_state != ""

    @property
    def running(self) -> bool:
        return self.backend_state == RUNNING

    @property
    def stopped(self) -> bool:
        return self.backend_state == STOPPED

    @property
    def needs_sign_in(self) -> bool:
        return self.backend_state in SIGN_IN_STATES

    def device(self, device_id: str | None) -> Device | None:
        return next((d for d in self.devices if d.id == device_id), None)


def find_cli() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    return next((path for path in CLI_LOCATIONS if os.access(path, os.X_OK)), None)


async def _run(cli: str, *args: str, timeout: float) -> tuple[int, str, str]:
    """Run the tailscale command. Returns (exit code, stdout, stderr); raises on timeout."""
    process = await asyncio.create_subprocess_exec(
        cli, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        output, errors = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise
    return process.returncode or 0, output.decode(errors="replace"), errors.decode(errors="replace")


async def state() -> State:
    """Read Tailscale's state on the Steam Deck. Never raises."""
    cli = find_cli()
    if cli is None:
        return State(installed=False)
    try:
        _, output, _ = await _run(cli, "status", "--json", timeout=STATUS_TIMEOUT)
        return parse_state(json.loads(output))
    except (OSError, ValueError, asyncio.TimeoutError):
        return State(installed=True)


def parse_state(status: object) -> State:
    """Turn ``tailscale status --json`` output into a :class:`State`."""
    if not isinstance(status, dict):
        return State(installed=True)
    backend_state = str(status.get("BackendState") or "")
    if backend_state != RUNNING:
        return State(installed=True, backend_state=backend_state)

    found = []
    for peer in (status.get("Peer") or {}).values():
        if not isinstance(peer, dict) or not isinstance(peer.get("ID"), str):
            continue
        found.append(
            Device(
                id=peer["ID"],
                name=_display_name(peer),
                os=str(peer.get("OS") or ""),
                online=peer.get("Online") is True,
                peerapi_url=_ipv4_url(peer.get("PeerAPIURL")),
            )
        )
    found.sort(key=lambda device: (not device.online, device.name.lower()))
    return State(installed=True, backend_state=backend_state, devices=tuple(found))


def _display_name(peer: dict) -> str:
    # The MagicDNS name follows renames in the Tailscale admin console; the
    # host name is what the device calls itself.
    dns_name = peer.get("DNSName")
    if isinstance(dns_name, str) and dns_name.strip("."):
        return dns_name.split(".")[0]
    return str(peer.get("HostName") or "Tailscale device")


def _ipv4_url(urls: object) -> str | None:
    if not isinstance(urls, list):
        return None
    return next((url for url in urls if isinstance(url, str) and "[" not in url), None)


async def set_running(on: bool) -> State:
    """Connect or disconnect Tailscale on the Steam Deck, keeping all its settings.

    Returns the new state. Raises :class:`TailscaleError` with a message for
    the user if it can't be done.
    """
    cli = find_cli()
    if cli is None:
        raise TailscaleError("Tailscale isn't installed on this Steam Deck.")

    current = await state()
    # Already there. "Starting" isn't: it wants to connect, so turning off still runs.
    if current.known and (current.running if on else current.stopped or current.needs_sign_in):
        return current
    if on and current.needs_sign_in:
        raise TailscaleError(SIGN_IN_MESSAGE)

    action = "on" if on else "off"
    try:
        # A bare `tailscale up` only reconnects; it never changes settings.
        code, _, errors = await _run(cli, "up" if on else "down", timeout=SWITCH_TIMEOUT)
    except asyncio.TimeoutError as error:
        # An expired sign-in only shows once Tailscale tries to connect.
        if on and (await state()).needs_sign_in:
            raise TailscaleError(SIGN_IN_MESSAGE) from error
        raise TailscaleError(f"Tailscale took too long to turn {action}.") from error
    except OSError as error:
        raise TailscaleError(f"Couldn't turn Tailscale {action}.") from error
    if code != 0:
        lowered = errors.lower()
        if "access denied" in lowered or "permission" in lowered or "operator" in lowered:
            raise TailscaleError(PERMISSION_MESSAGE)
        detail = errors.strip().splitlines()[0] if errors.strip() else f"error {code}"
        raise TailscaleError(f"Couldn't turn Tailscale {action}: {detail}")

    if not on:
        return await state()
    deadline = time.monotonic() + CONNECT_TIMEOUT
    while True:
        current = await state()
        if current.running:
            return current
        if current.needs_sign_in:
            raise TailscaleError(SIGN_IN_MESSAGE)
        if time.monotonic() >= deadline:
            raise TailscaleError(
                "Tailscale didn't connect. Check that your Steam Deck is online, then try again."
            )
        await asyncio.sleep(0.5)


async def wake_through(device_id: str, mac: str) -> str:
    """Ask the Tailscale device ``device_id`` to wake the PC with ``mac``.

    Returns the device's name. Raises :class:`TailscaleError` with a message
    for the user if it can't be done.
    """
    current = await state()
    if not current.installed:
        raise TailscaleError("Tailscale isn't installed on this Steam Deck.")
    if current.needs_sign_in:
        raise TailscaleError(SIGN_IN_MESSAGE)
    if not current.known:
        raise TailscaleError(UNKNOWN_MESSAGE)
    if current.stopped:
        raise TailscaleError(
            "Tailscale is turned off on this Steam Deck. Turn it on and try again."
        )
    if not current.running:
        raise TailscaleError(CONNECTING_MESSAGE)

    device = current.device(device_id)
    if device is None:
        raise TailscaleError(
            "The Tailscale device chosen for this PC isn't in your Tailscale account anymore. "
            "Choose it again in the PC's settings."
        )
    if not device.online:
        raise TailscaleError(f"{device.name} is offline in Tailscale, so it can't wake your PC.")
    if not device.peerapi_url:
        raise TailscaleError(f"{device.name} doesn't accept wake requests.")

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _send_wake_request, device, mac)
    return device.name


def _send_wake_request(device: Device, mac: str) -> None:
    assert device.peerapi_url is not None
    request = urllib.request.Request(
        f"{device.peerapi_url}/v0/wol",
        data=urllib.parse.urlencode({"mac": mac}).encode(),
        method="POST",
    )
    # Never send this through a proxy from the environment, and never follow a
    # redirect elsewhere: the request must go straight to the chosen device.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects())
    try:
        with opener.open(request, timeout=WAKE_TIMEOUT) as response:
            body = response.read(MAX_REPLY_BYTES + 1)
        if len(body) > MAX_REPLY_BYTES:
            raise ValueError("Reply too large")
        result = json.loads(body)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 403:
            raise TailscaleError(
                f"{device.name} refused the request. It has to be signed in to the same "
                "Tailscale account as this Steam Deck, without a tag."
            ) from error
        if error.code == 404:
            raise TailscaleError(
                f"{device.name} can't send wake signals. Update Tailscale on it."
            ) from error
        raise TailscaleError(
            f"{device.name} couldn't wake your PC (error {error.code})."
        ) from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise TailscaleError(f"Couldn't reach {device.name} through Tailscale.") from error

    if not isinstance(result, dict) or not result.get("SentTo"):
        raise TailscaleError(f"{device.name} couldn't send the wake signal.")


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Turns any redirect into an error instead of following it."""

    def redirect_request(self, *args, **kwargs):
        return None
