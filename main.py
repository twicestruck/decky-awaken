"""Decky Loader entry point for Awaken.

The public methods of ``Plugin`` are called from the frontend through
``callable()`` in ``src/backend.ts``. Expected problems (invalid input, no
network) are returned as ``{"ok": False, "error": ...}`` so the UI can show a
friendly message; only unexpected bugs raise.
"""

from __future__ import annotations

import asyncio
import math
import os
import time

from awaken import discovery, network, tailscale, wol
from awaken.status import StatusMonitor
from awaken.storage import Pc, PcStore
from awaken.validation import (
    ValidationError,
    is_ipv4,
    normalize_address,
    normalize_device_name,
)

import decky

# How long to wait for a PC to come online after waking it. A cold boot with
# a long memory check (common after a BIOS update) can take over a minute.
WAKE_WATCH_TIMEOUT = 120.0
WAKE_WATCH_INTERVAL = 2.0
# At home, the Tailscale device is only asked as a backup if the PC hasn't
# come online this long after the local wake signal.
BACKUP_WAKE_AFTER = 10.0

SETTINGS_FILE = "settings.json"
# Awaken used to be called Deck WoL, which kept its settings in this folder.
OLD_SETTINGS_FOLDER = "deck-wol"

DIVERTED_MESSAGE = (
    "Your Steam Deck can't reach your home network: a VPN or Tailscale exit node is taking its "
    "traffic. Allow local network (LAN) access for it, or turn it off at home."
)


class _WakeWatch:
    """A running wait for a woken PC to come online.

    A plain class on purpose: Decky loads this file without registering it as a
    module, and dataclasses defined here fail to build on recent Python.
    Keep dataclasses in py_modules/awaken instead.
    """

    def __init__(self, task: asyncio.Task[None], deadline: float) -> None:
        self.task = task
        self.deadline = deadline


class Plugin:
    async def _migration(self) -> None:
        """Bring saved PCs over from Deck WoL, without ever replacing Awaken's own."""
        old_settings = os.path.join(decky.DECKY_HOME, "settings", OLD_SETTINGS_FOLDER)
        new_file = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, SETTINGS_FILE)
        if os.path.isdir(old_settings) and not os.path.exists(new_file):
            decky.migrate_settings(old_settings)
            decky.logger.info("Moved saved PCs over from Deck WoL")

    async def _main(self) -> None:
        settings_path = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, SETTINGS_FILE)
        self.store = PcStore(settings_path, decky.logger)
        self.monitor = StatusMonitor(self.store, decky.logger)
        self.wake_watches: dict[str, _WakeWatch] = {}
        self.background: set[asyncio.Task[None]] = set()
        # MAC address -> the network it was just found on by Add PC or Find details.
        self.found_on: dict[str, str] = {}
        # One `tailscale up` or `down` at a time.
        self.tailscale_lock = asyncio.Lock()
        decky.logger.info("Awaken started with %d saved PC(s)", len(self.store.all()))

    async def _unload(self) -> None:
        for task in [watch.task for watch in self.wake_watches.values()] + list(self.background):
            task.cancel()
        self.wake_watches.clear()
        self.background.clear()

    # --- Saved PCs -----------------------------------------------------------

    async def list_pcs(self) -> list[dict]:
        return [_public(pc) for pc in self.store.all()]

    async def save_pc(self, data: dict) -> dict:
        """Add a PC, or update one when ``data["id"]`` matches a saved PC."""
        try:
            pc = self.store.save(data)
        except ValidationError as error:
            return {"ok": False, "field": error.field, "error": error.message}
        except OSError as error:
            decky.logger.error("Could not save settings: %s", error)
            return {"ok": False, "field": "general", "error": "Couldn't save your settings."}

        self.monitor.forget(pc.id)
        self._learn_home_network(pc)
        decky.logger.info("Saved PC %r", pc.name)
        return {"ok": True, "pc": _public(pc)}

    def _learn_home_network(self, pc: Pc) -> None:
        """Remember the home network of a PC that was just found here.

        Otherwise it's only learned once a status check sees the PC, which
        never happens for a PC saved without a device name or address.
        """
        found_on = self.found_on.get(pc.mac)
        if pc.home_network or not found_on or found_on != network.current_network_id():
            return
        try:
            self.store.learn(pc.id, home_network=found_on)
        except OSError as error:
            decky.logger.error("Could not save settings: %s", error)

    async def remove_pc(self, pc_id: str) -> bool:
        if not isinstance(pc_id, str):
            return False
        self._stop_wake_watch(pc_id)
        try:
            removed = self.store.remove(pc_id)
        except OSError as error:
            decky.logger.error("Could not save settings: %s", error)
            return False
        if removed:
            self.monitor.forget(pc_id)
            decky.logger.info("Removed PC %s", pc_id)
        return removed

    # --- Finding PCs ---------------------------------------------------------

    async def search_network(self) -> dict:
        """List the devices that are on in the local network, for picking a PC."""
        if not network.local_networks():
            return {"ok": False, "error": "Your Steam Deck isn't connected to a network."}
        if network.traffic_diverted():
            return {"ok": False, "error": DIVERTED_MESSAGE}

        found = await discovery.search()
        self._remember_found([device.mac for device in found])
        saved_macs = {pc.mac for pc in self.store.all()}
        decky.logger.info("Network search found %d device(s)", len(found))
        return {
            "ok": True,
            "devices": [
                {**device.to_dict(), "saved": device.mac in saved_macs} for device in found
            ],
        }

    async def find_details(self, hostname: str, address: str) -> dict:
        """Find a PC that's on by name or address, and return its MAC and IP address."""
        try:
            name = normalize_device_name(hostname)
            fixed = normalize_address(address)
        except ValidationError as error:
            return {"ok": False, "field": error.field, "error": error.message}
        if not name and not fixed:
            return {"ok": False, "field": "hostname", "error": "Enter the PC's device name first."}

        try:
            found = await discovery.find_pc(name, fixed)
        except discovery.FindError as error:
            return {"ok": False, "field": error.field, "error": error.message}
        self._remember_found([found.mac])
        return {"ok": True, "ip": found.ip, "mac": found.mac, "hostname": found.hostname}

    def _remember_found(self, macs: list[str]) -> None:
        network_id = network.current_network_id()
        if network_id:
            self.found_on = dict.fromkeys(macs, network_id)

    # --- Tailscale on the Steam Deck ------------------------------------------

    async def get_tailscale(self) -> dict:
        """Whether Tailscale is installed and connected, and the devices in the tailnet."""
        current = await tailscale.state()
        return {
            "installed": current.installed,
            "connected": current.running,
            "needs_sign_in": current.needs_sign_in,
            "devices": [device.to_dict() for device in current.devices],
        }

    async def set_tailscale(self, on: bool) -> dict:
        """Connect or disconnect Tailscale on the Steam Deck (the panel's toggle)."""
        if not isinstance(on, bool):
            return {"ok": False, "error": "Invalid request."}
        try:
            async with self.tailscale_lock:
                current = await tailscale.set_running(on)
        except tailscale.TailscaleError as error:
            decky.logger.warning("Could not turn Tailscale %s: %s", "on" if on else "off", error)
            return {"ok": False, "error": str(error)}
        decky.logger.info("Turned Tailscale %s", "on" if on else "off")
        self.monitor.refresh_soon()
        return {"ok": True, "connected": current.running}

    # --- Waking --------------------------------------------------------------

    async def wake_pc(self, pc_id: str) -> dict:
        pc = self.store.get(pc_id) if isinstance(pc_id, str) else None
        if pc is None:
            return {"ok": False, "error": "This PC isn't saved anymore."}

        away = self.monitor.is_away(pc, network.current_network_id())

        # The local broadcast is always sent: it's what wakes the PC at home,
        # and if "away" is wrong (say, after getting a new router) it still works.
        sent_locally = self._send_locally(pc, direct_ip=None if away else _direct_ip(pc))

        if away:
            self.monitor.look_for_soon(pc.id)
            if not pc.relay_id:
                return {"ok": True, "watching": False, "away": True}
            return await self._wake_from_away(pc)

        # A VPN takes the traffic, so the broadcast went into it: only the
        # Tailscale device at home can wake the PC.
        if network.traffic_diverted():
            if not pc.relay_id:
                return {"ok": False, "error": DIVERTED_MESSAGE}
            return await self._wake_from_away(pc)

        if not sent_locally:
            if not pc.relay_id:
                return {
                    "ok": False,
                    "error": "Couldn't send the wake signal. Check that your Steam Deck is "
                    "connected to your network.",
                }
            # The broadcast failed, so the Tailscale device is the only way.
            return await self._wake_from_away(pc)

        # At home the broadcast is normally enough. The Tailscale device is a
        # backup: asked right away if nothing can tell whether the PC woke,
        # otherwise only if the PC is still off after a while.
        watching = bool(pc.hostname or pc.address or pc.last_ip)
        relay_backup = bool(pc.relay_id) and sent_locally
        if relay_backup and not watching:
            self._in_background(self._wake_through_quietly(pc))
        if watching:
            self._start_wake_watch(pc, backup_later=relay_backup)
        return {"ok": True, "watching": watching}

    async def _wake_from_away(self, pc: Pc) -> dict:
        """Wake a PC through its Tailscale device, turning Tailscale on first if it's off."""
        assert pc.relay_id is not None
        was_off = False
        try:
            async with self.tailscale_lock:
                current = await tailscale.state()
                # Turned off, or still connecting: switch it on, or wait for it.
                # Never when signed out, or when its state couldn't be read.
                if current.known and not current.running and not current.needs_sign_in:
                    was_off = current.stopped
                    await tailscale.set_running(True)
                    if was_off:
                        decky.logger.info("Turned Tailscale on to wake %r", pc.name)
            relay_name = await tailscale.wake_through(pc.relay_id, pc.mac)
        except tailscale.TailscaleError as error:
            decky.logger.warning("Could not wake %r through Tailscale: %s", pc.name, error)
            # `tailscale up` may have worked even though connecting didn't.
            turned_on = was_off and not (await tailscale.state()).stopped
            return {"ok": False, "error": str(error), "tailscale_turned_on": turned_on}
        turned_on = was_off

        decky.logger.info("Woke %r through %s", pc.name, relay_name)
        self.monitor.refresh_soon()
        # Away from home, nothing can tell when the PC is on, so there's no wait.
        return {
            "ok": True,
            "watching": False,
            "relay_name": relay_name,
            "tailscale_turned_on": turned_on,
        }

    async def cancel_wake(self, pc_id: str) -> bool:
        """Stop waiting for a PC to come online."""
        if not isinstance(pc_id, str):
            return False
        stopped = self._stop_wake_watch(pc_id)
        self.monitor.refresh_soon()
        return stopped

    def _send_locally(self, pc: Pc, direct_ip: str | None) -> bool:
        try:
            wol.send_magic_packet(pc.mac, direct_ip)
        except OSError as error:
            decky.logger.warning("Could not send the wake signal to %r: %s", pc.name, error)
            return False
        decky.logger.info("Sent wake signal to %r (%s)", pc.name, pc.mac)
        return True

    async def _wake_through_quietly(self, pc: Pc) -> None:
        assert pc.relay_id is not None
        try:
            await tailscale.wake_through(pc.relay_id, pc.mac)
        except tailscale.TailscaleError as error:
            decky.logger.info("Backup wake through Tailscale didn't work: %s", error)
        except Exception:  # A backup must never break the wait it's part of.
            decky.logger.exception("Backup wake through Tailscale failed unexpectedly")
        else:
            decky.logger.info("Also asked %s to wake %r", pc.relay_name, pc.name)

    def _in_background(self, coroutine) -> None:
        task = asyncio.get_running_loop().create_task(coroutine)
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    def _start_wake_watch(self, pc: Pc, backup_later: bool) -> None:
        self._stop_wake_watch(pc.id)
        deadline = time.monotonic() + WAKE_WATCH_TIMEOUT
        task = asyncio.get_running_loop().create_task(self._watch_wake(pc, deadline, backup_later))
        self.wake_watches[pc.id] = _WakeWatch(task, deadline)

    def _stop_wake_watch(self, pc_id: str) -> bool:
        watch = self.wake_watches.pop(pc_id, None)
        if watch:
            watch.task.cancel()
        return watch is not None

    def _owns_watch(self, pc_id: str) -> bool:
        """Whether the running task is still the wait for this PC (not stopped or replaced)."""
        watch = self.wake_watches.get(pc_id)
        return watch is not None and watch.task is asyncio.current_task()

    async def _watch_wake(self, pc: Pc, deadline: float, backup_later: bool) -> None:
        """Tell the frontend when a PC we just woke comes online, or that it didn't.

        Stop waiting cancels this task. It also checks that it's still the
        current wait at each step, because before Python 3.12 a cancel can get
        lost inside asyncio.wait_for. Once a backup wake request has gone out,
        stopping can't take it back.
        """
        backup_at = time.monotonic() + BACKUP_WAKE_AFTER if backup_later else math.inf
        online = False
        current = True
        try:
            while not online and time.monotonic() < deadline:
                try:
                    status = (await self.monitor.check()).get(pc.id, {})
                except Exception:  # Keep waiting; one failed check isn't the answer.
                    decky.logger.exception("Status check failed while waiting for %r", pc.name)
                    status = {}
                # The details may have been edited meanwhile, say to fix the MAC address.
                pc = self.store.get(pc.id) or pc
                if not self._owns_watch(pc.id):
                    return
                # "A different device answered at its address" isn't the PC being on.
                online = status.get("state") == "online" and not status.get("mac_mismatch")
                if not online and time.monotonic() >= backup_at:
                    backup_at = math.inf
                    await self._wake_through_quietly(pc)
                if not online:
                    await asyncio.sleep(WAKE_WATCH_INTERVAL)
        finally:
            current = self._owns_watch(pc.id)
            if current:
                del self.wake_watches[pc.id]
        if not current:
            return

        decky.logger.info("%r %s", pc.name, "is online" if online else "did not come online")
        await decky.emit("wake_finished", pc.id, pc.name, online)

    # --- Status --------------------------------------------------------------

    async def get_statuses(self) -> dict[str, dict]:
        """Return the current status of every saved PC, keyed by PC id."""
        statuses = await self.monitor.check()
        now = time.monotonic()
        for pc_id, watch in self.wake_watches.items():
            status = statuses.get(pc_id)
            # A different device answering at its address isn't the PC being on.
            if status and (status["state"] != "online" or status.get("mac_mismatch")):
                seconds_left = max(0, round(watch.deadline - now))
                statuses[pc_id] = {**status, "state": "waking", "seconds_left": seconds_left}
        return statuses


def _public(pc: Pc) -> dict:
    """The PC's details as the frontend sees them, without internal bookkeeping."""
    return {
        "id": pc.id,
        "name": pc.name,
        "mac": pc.mac,
        "hostname": pc.hostname,
        "address": pc.address,
        "relay_id": pc.relay_id,
        "relay_name": pc.relay_name,
    }


def _direct_ip(pc: Pc) -> str | None:
    """The PC's last known IPv4 address, for an extra copy of the wake packet."""
    if is_ipv4(pc.address):
        return pc.address
    return pc.last_ip
