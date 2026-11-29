"""Saved PCs, stored as a small JSON file in the plugin's settings folder."""

from __future__ import annotations

import dataclasses
import ipaddress
import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass

from .validation import (
    ValidationError,
    normalize_address,
    normalize_device_name,
    normalize_mac,
    normalize_name,
    normalize_tailscale_device,
)

# Version 2 added hostname, relay_id/relay_name, last_ip and home_network.
# Version 1 files load as-is; the new fields start empty. Unknown fields are
# ignored, so files from newer test builds load too.
SCHEMA_VERSION = 2
MAX_PCS = 20


@dataclass(frozen=True)
class Pc:
    id: str
    name: str
    mac: str
    # The PC's own network name (its Windows "Device name"). Lets the plugin
    # find the PC even when its IP address changes.
    hostname: str | None = None
    # A fixed IP address or DNS name, for PCs that don't answer to their name.
    address: str | None = None
    # The Tailscale device at home that wakes this PC from anywhere.
    relay_id: str | None = None
    relay_name: str | None = None
    # Learned automatically, never typed by the user:
    last_ip: str | None = None  # Where the PC was last seen.
    home_network: str | None = None  # The home router's MAC address.

    @classmethod
    def from_dict(cls, data: object, pc_id: str | None = None) -> Pc:
        """Build a validated ``Pc`` from untrusted data (the UI or the settings file)."""
        if not isinstance(data, dict):
            raise ValidationError("general", "Invalid PC details.")
        relay_id, relay_name = normalize_tailscale_device(
            data.get("relay_id"), data.get("relay_name"), "relay"
        )
        return cls(
            id=pc_id or _require_id(data.get("id")),
            name=normalize_name(data.get("name")),
            mac=normalize_mac(data.get("mac")),
            hostname=normalize_device_name(data.get("hostname")),
            address=normalize_address(data.get("address")),
            relay_id=relay_id,
            relay_name=relay_name,
            last_ip=_learned_ip(data.get("last_ip")),
            home_network=_learned_mac(data.get("home_network")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


def _require_id(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError("general", "Saved PC is missing its id.")
    return value


def _learned_ip(value: object) -> str | None:
    try:
        return str(ipaddress.IPv4Address(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def _learned_mac(value: object) -> str | None:
    try:
        return normalize_mac(value) if isinstance(value, str) else None
    except ValidationError:
        return None


class PcStore:
    """Loads, validates and atomically saves the list of PCs."""

    def __init__(self, path: str, logger: logging.Logger | None = None) -> None:
        self._path = path
        self._log = logger or logging.getLogger(__name__)
        self._pcs: list[Pc] = self._load()

    def all(self) -> list[Pc]:
        return list(self._pcs)

    def get(self, pc_id: str) -> Pc | None:
        return next((pc for pc in self._pcs if pc.id == pc_id), None)

    def save(self, data: object) -> Pc:
        """Add a new PC, or update the existing one whose ``id`` matches.

        Only the fields the user edits are taken from ``data``. Raises
        :class:`ValidationError` if the details are invalid.
        """
        existing_id = data.get("id") if isinstance(data, dict) else None
        existing = self.get(existing_id) if isinstance(existing_id, str) else None
        if existing is None and len(self._pcs) >= MAX_PCS:
            raise ValidationError("general", f"You can save up to {MAX_PCS} PCs.")

        edited = {**data, "last_ip": None, "home_network": None} if isinstance(data, dict) else data
        pc = Pc.from_dict(edited, pc_id=existing.id if existing else uuid.uuid4().hex)
        if existing:
            same_target = (pc.hostname, pc.address) == (existing.hostname, existing.address)
            pc = dataclasses.replace(
                pc,
                last_ip=existing.last_ip if same_target else None,
                home_network=existing.home_network,
            )

        for other in self._pcs:
            if other.id == pc.id:
                continue
            if other.name.casefold() == pc.name.casefold():
                raise ValidationError("name", f"You already have a PC called {other.name}.")
            if other.mac == pc.mac:
                raise ValidationError("mac", f"{other.name} already uses this MAC address.")

        if existing:
            updated = [pc if other.id == pc.id else other for other in self._pcs]
        else:
            updated = [*self._pcs, pc]
        self._write(updated)
        return pc

    def learn(
        self, pc_id: str, *, last_ip: str | None = None, home_network: str | None = None
    ) -> None:
        """Remember where a PC was seen. Writes to disk only when something changed."""
        pc = self.get(pc_id)
        if pc is None:
            return
        learned = dataclasses.replace(
            pc,
            last_ip=last_ip or pc.last_ip,
            home_network=home_network or pc.home_network,
        )
        if learned != pc:
            self._write([learned if other.id == pc_id else other for other in self._pcs])

    def remove(self, pc_id: str) -> bool:
        remaining = [pc for pc in self._pcs if pc.id != pc_id]
        if len(remaining) == len(self._pcs):
            return False
        self._write(remaining)
        return True

    def _load(self) -> list[Pc]:
        try:
            with open(self._path, encoding="utf-8") as file:
                raw = json.load(file)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            self._set_aside(f"it could not be read ({error})")
            return []

        if not isinstance(raw, dict) or not isinstance(raw.get("pcs"), list):
            self._set_aside("it has an unexpected format")
            return []

        pcs: list[Pc] = []
        for entry in raw["pcs"]:
            try:
                pcs.append(Pc.from_dict(entry))
            except ValidationError as error:
                self._log.warning("Skipping an invalid saved PC: %s", error.message)
        if len(pcs) < len(raw["pcs"]):
            # The next save leaves the skipped PCs out, so keep a copy of them.
            self._set_aside("some saved PCs are invalid", keep=True)
        return pcs

    def _set_aside(self, reason: str, keep: bool = False) -> None:
        """Keep a copy of a settings file Awaken can't fully use, instead of overwriting it.

        Moves the file away, or with ``keep`` copies it. Each copy gets its own
        name, so an earlier one is never replaced.
        """
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = f"{self._path}.{stamp}.broken"
        number = 1
        while os.path.exists(backup):
            number += 1
            backup = f"{self._path}.{stamp}-{number}.broken"
        self._log.error("Settings file %s was copied to %s: %s", self._path, backup, reason)
        try:
            if keep:
                shutil.copyfile(self._path, backup)
            else:
                os.replace(self._path, backup)
        except OSError as error:
            self._log.error("Could not set the settings file aside: %s", error)

    def _write(self, pcs: list[Pc]) -> None:
        """Save ``pcs`` to disk, then make them the current list.

        Writing to a temporary file and renaming it means a crash or power loss
        mid-save leaves the previous file intact.
        """
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        temporary = self._path + ".tmp"
        content = {"version": SCHEMA_VERSION, "pcs": [pc.to_dict() for pc in pcs]}
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(content, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, self._path)
        self._pcs = pcs
