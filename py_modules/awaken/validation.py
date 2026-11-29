"""Validation and normalisation of user input.

The frontend sends whatever the user typed; these helpers turn it into clean
values or raise :class:`ValidationError` with a message that can be shown
directly in the UI.
"""

from __future__ import annotations

import ipaddress
import re

MAX_NAME_LENGTH = 40
MAX_HOSTNAME_LENGTH = 253
MAX_RELAY_NAME_LENGTH = 64

_MAC_SEPARATORS = re.compile(r"[\s:.\-]")
_HEX_12 = re.compile(r"[0-9A-Fa-f]{12}")
_HOSTNAME_LABEL = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")
_RELAY_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class ValidationError(ValueError):
    """Raised when a user-supplied value is invalid.

    ``field`` names the form field the message belongs to, so the UI can show
    the message next to the right input.
    """

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def normalize_mac(value: object) -> str:
    """Return ``value`` as an upper-case, colon-separated MAC address.

    Accepts the common notations: ``AA:BB:CC:DD:EE:FF``, ``AA-BB-CC-DD-EE-FF``
    (Windows), ``AABB.CCDD.EEFF`` and ``AABBCCDDEEFF``.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("mac", "Enter the PC's MAC address.")

    digits = _MAC_SEPARATORS.sub("", value)
    if not _HEX_12.fullmatch(digits):
        raise ValidationError(
            "mac", "That doesn't look like a MAC address. It should look like 1A:2B:3C:4D:5E:6F."
        )

    octets = [digits[i : i + 2].upper() for i in range(0, 12, 2)]
    first = int(octets[0], 16)
    if digits.upper() in ("000000000000", "FFFFFFFFFFFF") or first & 0x01:
        raise ValidationError(
            "mac", "That isn't a network card's MAC address. Check it and try again."
        )
    return ":".join(octets)


def normalize_name(value: object) -> str:
    """Return a trimmed display name for a PC."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("name", "Give your PC a name.")

    name = " ".join(value.split())
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError("name", f"Keep the name under {MAX_NAME_LENGTH} characters.")
    return name


def normalize_address(value: object) -> str | None:
    """Return a cleaned IPv4 address or hostname, or ``None`` if left blank.

    The address is optional: waking only needs the MAC address, but the
    address lets the plugin check whether the PC is on.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("address", "Enter an IP address like 192.168.1.20.")

    address = value.strip()
    if not address:
        return None

    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return _normalize_hostname(address)

    if ip.version != 4:
        raise ValidationError("address", "Use the PC's IPv4 address, like 192.168.1.20.")
    if ip.is_loopback or ip.is_multicast or ip.is_unspecified or address == "255.255.255.255":
        raise ValidationError(
            "address", "That address can't belong to a PC. Check it and try again."
        )
    return str(ip)


def normalize_device_name(value: object) -> str | None:
    """Return a PC's network name (its Windows "Device name"), or ``None`` if blank.

    Accepts ``GamingPC`` or ``GamingPC.local`` and keeps the user's spelling for
    display; lookups ignore case.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("hostname", "Enter the PC's device name, like DESKTOP-ABC1234.")

    name = value.strip().rstrip(".")
    if name.lower().endswith(".local"):
        name = name[: -len(".local")]
    if not name:
        return None
    if not _HOSTNAME_LABEL.fullmatch(name):
        raise ValidationError(
            "hostname",
            "Enter the PC's device name, like DESKTOP-ABC1234. "
            "It only has letters, numbers and hyphens.",
        )
    return name


def normalize_tailscale_device(
    device_id: object, device_name: object, field: str = "relay"
) -> tuple[str | None, str | None]:
    """Validate a Tailscale device chosen in a PC's settings, or ``(None, None)`` for none.

    ``field`` is the form field to report problems on.
    """
    if device_id in (None, ""):
        return None, None
    if not isinstance(device_id, str) or not _RELAY_ID.fullmatch(device_id):
        raise ValidationError(field, "Choose the Tailscale device again.")

    display = device_name.strip() if isinstance(device_name, str) else ""
    return device_id, display[:MAX_RELAY_NAME_LENGTH] or "Tailscale device"


def is_ipv4(address: str | None) -> bool:
    """Return ``True`` if ``address`` is an IPv4 address rather than a hostname."""
    try:
        ipaddress.IPv4Address(address or "")
    except ValueError:
        return False
    return True


def _normalize_hostname(address: str) -> str:
    hostname = address.rstrip(".").lower()
    labels = hostname.split(".")
    valid = (
        0 < len(hostname) <= MAX_HOSTNAME_LENGTH
        and all(_HOSTNAME_LABEL.fullmatch(label) for label in labels)
        # A name made only of digits and dots is a mistyped IP address.
        and not all(label.isdigit() for label in labels)
    )
    if not valid:
        raise ValidationError(
            "address", "Enter an IP address like 192.168.1.20, or the PC's network name."
        )
    return hostname
