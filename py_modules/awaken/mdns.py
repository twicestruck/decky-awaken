"""Finding PCs by name with multicast DNS (mDNS, RFC 6762).

mDNS is how devices on a home network find each other by name without a DNS
server: a device asks the whole network "who is gamingpc.local?" and that PC
answers with its address. Windows 10 and 11, macOS and most Linux desktops
answer, and Windows' firewall allows it by default.

It's a good "is it on?" signal: a running PC answers within milliseconds and a
sleeping or shut-down one doesn't answer at all.

Queries are sent the standard way, from port 5353 to the mDNS group, because
Windows ignores the shortcut "legacy" queries sent from other ports. The
socket shares port 5353 with any mDNS service already running on the Deck.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
import socket
import struct
import sys
from collections.abc import Iterable

from . import network

MDNS_GROUP = "224.0.0.251"
MDNS_PORT = 5353
DEFAULT_TIMEOUT = 1.5
# Multicast over Wi-Fi is sometimes lost, so the question is asked twice. Not
# sooner: devices don't repeat an answer within a second (RFC 6762, section 6).
RESEND_AFTER = 1.0

_TYPE_A = 1
_CLASS_IN = 1
_RESPONSE_FLAG = 0x8000
_OPCODE_AND_RCODE = 0x780F  # Both must be zero in an mDNS answer (RFC 6762, section 18).
_CLASS_MASK = 0x7FFF  # The top bit of the class is mDNS's "cache flush" flag.
_DEVICE_NAME = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")


class MdnsUnavailable(OSError):
    """The Deck couldn't open the mDNS socket, so names can't be looked up."""


def normalize_name(name: str) -> str:
    """Return the bare, lower-case device name: ``GamingPC.local`` -> ``gamingpc``."""
    name = name.strip().rstrip(".").lower()
    return name[: -len(".local")] if name.endswith(".local") else name


def build_query(names: Iterable[str]) -> bytes:
    """Build one mDNS query asking for the IPv4 address of each ``<name>.local``."""
    questions = [
        _encode_name(f"{name}.local") + struct.pack("!HH", _TYPE_A, _CLASS_IN) for name in names
    ]
    header = struct.pack("!HHHHHH", 0, 0, len(questions), 0, 0, 0)
    return header + b"".join(questions)


def _encode_name(name: str) -> bytes:
    encoded = b""
    for label in name.split("."):
        raw = label.encode("ascii")
        if not 0 < len(raw) < 64:
            raise ValueError(f"Invalid DNS label in {name!r}")
        encoded += bytes([len(raw)]) + raw
    return encoded + b"\x00"


def parse_a_records(packet: bytes) -> dict[str, list[str]]:
    """Return ``{device name: [IPv4 addresses]}`` from an mDNS response.

    Queries (including our own, which the network echoes back) yield an empty
    result. In a malformed packet, the records before the problem still count.
    """
    records: dict[str, list[str]] = {}
    try:
        _id, flags, questions, answers, authorities, additionals = struct.unpack_from(
            "!HHHHHH", packet
        )
        if not flags & _RESPONSE_FLAG or flags & _OPCODE_AND_RCODE:
            return {}

        offset = 12
        for _ in range(questions):
            _, offset = _decode_name(packet, offset)
            offset += 4  # type and class

        for _ in range(answers + authorities + additionals):
            name, offset = _decode_name(packet, offset)
            rtype, rclass, ttl, length = struct.unpack_from("!HHIH", packet, offset)
            offset += 10
            data = packet[offset : offset + length]
            offset += length
            # A TTL of 0 is a "goodbye": the device is going away (RFC 6762, section 10.1).
            if rtype == _TYPE_A and rclass & _CLASS_MASK == _CLASS_IN and len(data) == 4 and ttl:
                records.setdefault(normalize_name(name), []).append(socket.inet_ntoa(data))
    except (struct.error, IndexError, ValueError):
        pass
    return records


def _decode_name(packet: bytes, offset: int) -> tuple[str, int]:
    """Decode a DNS name, following compression pointers. Returns (name, next offset)."""
    labels: list[str] = []
    end = None
    jumps = 0
    while True:
        length = packet[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:  # Pointer to a name earlier in the packet.
            jumps += 1
            if jumps > 20:
                raise ValueError("Too many compression pointers")
            if end is None:
                end = offset + 2
            offset = struct.unpack_from("!H", packet, offset)[0] & 0x3FFF
            continue
        labels.append(packet[offset + 1 : offset + 1 + length].decode("utf-8", errors="replace"))
        offset += 1 + length
    return ".".join(labels), end if end is not None else offset


class _AnswerCollector(asyncio.DatagramProtocol):
    def __init__(self, wanted: set[str]) -> None:
        self.wanted = wanted
        self.found: dict[str, str] = {}
        self.done = asyncio.get_running_loop().create_future()

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        for name, addresses in parse_a_records(data).items():
            if name in self.wanted and name not in self.found:
                self.found[name] = _reachable_address(addresses, addr[0])
        if self.wanted <= self.found.keys() and not self.done.done():
            self.done.set_result(None)


def _reachable_address(addresses: list[str], sender: str) -> str:
    """Pick the PC's address on this network from the ones it answered with.

    A PC can have several (VPN or virtual adapters). The one it answered from
    is the one this network can reach, unless a router passed the answer on,
    so then one on a network the Deck is connected to is preferred.
    """
    if sender in addresses:
        return sender
    networks = network.home_networks()
    for address in addresses:
        with contextlib.suppress(ValueError):
            if any(ipaddress.IPv4Address(address) in net for net in networks):
                return address
    return addresses[0]


def _open_socket(interface_ip: str | None) -> socket.socket:
    """Open a socket on port 5353 that sends and receives on the home network.

    ``interface_ip`` is the Deck's address on that network. Pinning the socket
    to it keeps the question off VPN interfaces such as Tailscale's.
    """
    interface = socket.inet_aton(interface_ip or "0.0.0.0")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if sys.platform == "darwin":
            # Only needed to share the port with macOS's own mDNS service when
            # developing on a Mac. Linux shares it with SO_REUSEADDR.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        # Bound to the mDNS group address rather than to every address, so only
        # mDNS's multicast traffic arrives here, not packets sent straight to
        # this port from any network the Deck is on (such as Tailscale).
        # Answers to a query sent from port 5353 are multicast too (RFC 6762).
        sock.bind((MDNS_GROUP, MDNS_PORT))
        sock.setsockopt(
            socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(MDNS_GROUP) + interface
        )
        if interface_ip:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, interface)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        sock.setblocking(False)
    except OSError:
        sock.close()
        raise
    return sock


async def resolve(names: Iterable[str], timeout: float = DEFAULT_TIMEOUT) -> dict[str, str]:
    """Look up several device names at once.

    Returns ``{normalized name: IPv4 address}`` for the names that answered
    within ``timeout`` seconds. Raises :class:`MdnsUnavailable` if the query
    can't be sent at all.
    """
    # Names come from users and from the network; skip any that can't be a
    # device name rather than failing the whole lookup.
    wanted = {normalize_name(name) for name in names if name}
    wanted = {name for name in wanted if _DEVICE_NAME.fullmatch(name)}
    if not wanted:
        return {}

    try:
        sock = _open_socket(network.home_interface_address())
    except OSError as error:
        raise MdnsUnavailable(error.errno, f"Can't use mDNS: {error.strerror or error}") from error

    query = build_query(sorted(wanted))
    loop = asyncio.get_running_loop()
    transport, collector = await loop.create_datagram_endpoint(
        lambda: _AnswerCollector(wanted), sock=sock
    )
    try:
        transport.sendto(query, (MDNS_GROUP, MDNS_PORT))
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.shield(collector.done), RESEND_AFTER)
        if not collector.done.done():
            transport.sendto(query, (MDNS_GROUP, MDNS_PORT))
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.shield(collector.done), timeout - RESEND_AFTER)
        return dict(collector.found)
    finally:
        transport.close()
