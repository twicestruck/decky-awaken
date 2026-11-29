"""Saved PCs, stored as a small JSON file in the plugin's settings folder."""

from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import asdict, dataclass

from .validation import ValidationError, normalize_address, normalize_mac, normalize_name

SCHEMA_VERSION = 1
MAX_PCS = 20


@dataclass(frozen=True)
class Pc:
    id: str
    name: str
    mac: str
    # IPv4 address or hostname. Optional: only needed to show whether the PC is on.
    address: str | None = None

    @classmethod
    def from_dict(cls, data: object, pc_id: str | None = None) -> Pc:
        """Build a validated ``Pc`` from untrusted data (the UI or the settings file)."""
        if not isinstance(data, dict):
            raise ValidationError("general", "Invalid PC details.")
        return cls(
            id=pc_id or _require_id(data.get("id")),
            name=normalize_name(data.get("name")),
            mac=normalize_mac(data.get("mac")),
            address=normalize_address(data.get("address")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


def _require_id(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError("general", "Saved PC is missing its id.")
    return value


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

        Raises :class:`ValidationError` if the details are invalid.
        """
        existing_id = data.get("id") if isinstance(data, dict) else None
        existing = self.get(existing_id) if isinstance(existing_id, str) else None
        if existing is None and len(self._pcs) >= MAX_PCS:
            raise ValidationError("general", f"You can save up to {MAX_PCS} PCs.")

        pc = Pc.from_dict(data, pc_id=existing.id if existing else uuid.uuid4().hex)
        others = [other for other in self._pcs if other.id != pc.id]
        for other in others:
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
        return pcs

    def _set_aside(self, reason: str) -> None:
        """Keep an unreadable settings file for inspection instead of overwriting it."""
        backup = self._path + ".broken"
        self._log.error("Settings file %s was set aside as %s: %s", self._path, backup, reason)
        try:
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
