"""Decky Loader entry point for Deck WoL.

The public methods of ``Plugin`` are called from the frontend through
``callable()`` in ``src/backend.ts``. Expected problems (invalid input, no
network) are returned as ``{"ok": False, "error": ...}`` so the UI can show a
friendly message; only unexpected bugs raise.
"""

from __future__ import annotations

import asyncio
import os
import time

from deck_wol import probe, wol
from deck_wol.storage import Pc, PcStore
from deck_wol.validation import ValidationError, is_ipv4, normalize_address, normalize_mac

import decky

# How long to keep checking for a PC to come online after waking it. A cold
# boot with a slow disk can take a couple of minutes.
WAKE_WATCH_TIMEOUT = 180.0
WAKE_WATCH_INTERVAL = 3.0

SETTINGS_FILE = "settings.json"


class Plugin:
    async def _main(self) -> None:
        settings_path = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, SETTINGS_FILE)
        self.store = PcStore(settings_path, decky.logger)
        self.wake_watches: dict[str, asyncio.Task[None]] = {}
        decky.logger.info("Deck WoL started with %d saved PC(s)", len(self.store.all()))

    async def _unload(self) -> None:
        for task in list(self.wake_watches.values()):
            task.cancel()
        self.wake_watches.clear()

    # --- Saved PCs -----------------------------------------------------------

    async def list_pcs(self) -> list[dict]:
        return [pc.to_dict() for pc in self.store.all()]

    async def save_pc(self, data: dict) -> dict:
        """Add a PC, or update one when ``data["id"]`` matches a saved PC."""
        try:
            pc = self.store.save(data)
        except ValidationError as error:
            return {"ok": False, "field": error.field, "error": error.message}
        except OSError as error:
            decky.logger.error("Could not save settings: %s", error)
            return {"ok": False, "field": "general", "error": "Couldn't save your settings."}

        decky.logger.info("Saved PC %r", pc.name)
        return {"ok": True, "pc": pc.to_dict()}

    async def remove_pc(self, pc_id: str) -> bool:
        self._stop_wake_watch(pc_id)
        try:
            removed = self.store.remove(pc_id)
        except OSError as error:
            decky.logger.error("Could not save settings: %s", error)
            return False
        if removed:
            decky.logger.info("Removed PC %s", pc_id)
        return removed

    # --- Waking --------------------------------------------------------------

    async def wake_pc(self, pc_id: str) -> dict:
        pc = self.store.get(pc_id)
        if pc is None:
            return {"ok": False, "error": "This PC isn't saved anymore."}

        target_ip = pc.address if is_ipv4(pc.address) else None
        try:
            wol.send_magic_packet(pc.mac, target_ip)
        except OSError as error:
            decky.logger.warning("Could not send the wake signal to %r: %s", pc.name, error)
            return {
                "ok": False,
                "error": "Couldn't send the wake signal. Check that your Steam Deck is "
                "connected to your network.",
            }

        decky.logger.info("Sent wake signal to %r (%s)", pc.name, pc.mac)
        if pc.address:
            self._start_wake_watch(pc)
        return {"ok": True, "watching": pc.address is not None}

    def _start_wake_watch(self, pc: Pc) -> None:
        self._stop_wake_watch(pc.id)
        self.wake_watches[pc.id] = asyncio.get_running_loop().create_task(self._watch_wake(pc))

    def _stop_wake_watch(self, pc_id: str) -> None:
        task = self.wake_watches.pop(pc_id, None)
        if task:
            task.cancel()

    async def _watch_wake(self, pc: Pc) -> None:
        """Tell the frontend when a PC we just woke comes online, or that it didn't."""
        assert pc.address is not None
        deadline = time.monotonic() + WAKE_WATCH_TIMEOUT
        online = False
        try:
            while not online and time.monotonic() < deadline:
                ip = await probe.resolve_ipv4(pc.address)
                online = ip is not None and (await probe.probe(ip)).online
                if not online:
                    await asyncio.sleep(WAKE_WATCH_INTERVAL)
        finally:
            if self.wake_watches.get(pc.id) is asyncio.current_task():
                del self.wake_watches[pc.id]

        decky.logger.info("%r %s", pc.name, "is online" if online else "did not come online")
        await decky.emit("wake_finished", pc.id, pc.name, online)

    # --- Status --------------------------------------------------------------

    async def get_statuses(self) -> dict[str, dict]:
        """Return the current status of every saved PC, keyed by PC id."""
        pcs = self.store.all()
        statuses = await asyncio.gather(*(self._status(pc) for pc in pcs))
        return {pc.id: status for pc, status in zip(pcs, statuses, strict=True)}

    async def _status(self, pc: Pc) -> dict:
        waking = pc.id in self.wake_watches
        if pc.address is None:
            return {"state": "waking" if waking else "unknown", "reason": "no_address"}

        ip = await probe.resolve_ipv4(pc.address)
        if ip is None:
            return {"state": "waking" if waking else "offline", "reason": "unresolved"}

        result = await probe.probe(ip)
        if not result.online:
            return {"state": "waking" if waking else "offline"}
        return {
            "state": "online",
            "seen_mac": result.mac,
            "mac_mismatch": result.mac is not None and result.mac != pc.mac,
        }

    async def detect_mac(self, address: str) -> dict:
        """Find the MAC address of the device at ``address``. The PC must be on."""
        try:
            normalized = normalize_address(address)
        except ValidationError as error:
            return {"ok": False, "error": error.message}
        if normalized is None:
            return {"ok": False, "error": "Enter the PC's IP address first."}

        ip = await probe.resolve_ipv4(normalized)
        if ip is None:
            return {"ok": False, "error": f"Couldn't find {normalized} on your network."}

        result = await probe.probe(ip)
        if result.mac:
            try:
                return {"ok": True, "mac": normalize_mac(result.mac)}
            except ValidationError:
                pass
        if result.online:
            return {
                "ok": False,
                "error": "Found the PC, but it's on a different network, so its MAC address "
                "can't be read. Enter it manually.",
            }
        return {
            "ok": False,
            "error": "Nothing answered at that address. Turn the PC on, check the IP address, "
            "and try again.",
        }
