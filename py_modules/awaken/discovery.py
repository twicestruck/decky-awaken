"""Finding PCs on the home network, so users don't have to type addresses.

The search runs only when the user asks for it:

1. Send an empty UDP packet to every address on the Deck's local network.
   Sending makes the kernel ask "who has this address?" on the network, and
   every device that's on replies with its MAC address, firewall or not.
2. Read the devices that replied from the kernel's neighbour table.
3. Ask the router's DNS for each device's name (routers know them from
   handing out addresses), and check which names the devices answer to
   themselves over mDNS. Those can be found by name later even if their IP
   address changes.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import mdns, network, probe
from .validation import ValidationError, normalize_mac

SEARCH_WAIT = 2.0  # Time for devices to answer the kernel's "who has" questions.
NAME_TIMEOUT = 1.5
# Name lookups get their own few threads. A lookup that times out keeps its
# thread until the DNS server gives up, so on Python's shared ones it could hold
# up other work, like a wake request.
_PARALLEL_NAME_LOOKUPS = 8
_NAME_LOOKUP_THREADS = ThreadPoolExecutor(_PARALLEL_NAME_LOOKUPS, thread_name_prefix="awaken-names")
_PACKETS_PER_SOCKET = 64  # Stay well inside one socket's send buffer.


@dataclass(frozen=True)
class FoundDevice:
    ip: str
    mac: str
    # The name the router knows the device by, e.g. "GamingPC".
    name: str | None = None
    # True when the device answers to that name itself (mDNS), so Awaken can
    # find it by name and show its status quickly.
    answers_to_name: bool = False

    def to_dict(self) -> dict:
        return {
            "ip": self.ip,
            "mac": self.mac,
            "name": self.name,
            "answers_to_name": self.answers_to_name,
        }


class FindError(Exception):
    """A PC couldn't be found. ``field`` names the form field the message belongs to."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


async def search() -> list[FoundDevice]:
    """Return the devices that are on in the Deck's local network, most likely PCs first."""
    networks = network.local_networks()
    gateway = network.default_gateway()
    skip = {gateway.gateway} if gateway else set()
    skip |= {
        address
        for address in (network.local_address_for(str(net.network_address + 1)) for net in networks)
        if address
    }

    await _knock(networks, skip)
    await asyncio.sleep(SEARCH_WAIT)

    neighbors = []
    seen = set()
    for neighbor in network.read_neighbors():
        key = (neighbor.ip, neighbor.mac)  # The same device can show up on two interfaces.
        if key in seen or neighbor.ip in skip:
            continue
        if any(ipaddress.IPv4Address(neighbor.ip) in net for net in networks):
            seen.add(key)
            neighbors.append(neighbor)

    limit = asyncio.Semaphore(_PARALLEL_NAME_LOOKUPS)

    async def name_of(ip: str) -> str | None:
        async with limit:
            return await router_name(ip)

    names = await asyncio.gather(*(name_of(neighbor.ip) for neighbor in neighbors))

    named = [name for name in names if name]
    try:
        answers = await mdns.resolve(named) if named else {}
    except mdns.MdnsUnavailable:
        answers = {}

    devices = [
        FoundDevice(
            ip=neighbor.ip,
            mac=neighbor.mac,
            name=name,
            answers_to_name=bool(name) and answers.get(mdns.normalize_name(name)) == neighbor.ip,
        )
        for neighbor, name in zip(neighbors, names, strict=True)
    ]
    return sorted(
        devices,
        key=lambda d: (not d.answers_to_name, d.name is None, (d.name or "").lower(), _ip_key(d)),
    )


def _ip_key(device: FoundDevice) -> int:
    return int(ipaddress.IPv4Address(device.ip))


async def _knock(networks: list[ipaddress.IPv4Network], skip: set[str]) -> None:
    targets = [str(host) for net in networks for host in net.hosts() if str(host) not in skip]
    for start in range(0, len(targets), _PACKETS_PER_SOCKET):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            for ip in targets[start : start + _PACKETS_PER_SOCKET]:
                with contextlib.suppress(OSError):
                    sock.sendto(b"", (ip, 9))  # The "discard" port; nothing is expected back.
        await asyncio.sleep(0.02)


async def router_name(ip: str) -> str | None:
    """Return the name the network's DNS (usually the router) has for ``ip``, if any."""
    loop = asyncio.get_running_loop()
    try:
        host, _ = await asyncio.wait_for(
            loop.run_in_executor(
                _NAME_LOOKUP_THREADS, socket.getnameinfo, (ip, 0), socket.NI_NAMEREQD
            ),
            NAME_TIMEOUT,
        )
    except (OSError, asyncio.TimeoutError):
        return None
    label = host.split(".")[0]
    # Some routers make up names from the address, like "192-168-1-20"; those don't help.
    if not label or label.replace("-", "").isdigit():
        return None
    return label


@dataclass(frozen=True)
class FoundPc:
    ip: str
    mac: str
    hostname: str | None


async def find_pc(hostname: str | None, address: str | None) -> FoundPc:
    """Find a PC that's on by its device name or address, and read its MAC address.

    Raises :class:`FindError` explaining what to check if it can't be found.
    """
    ip = None
    if hostname:
        try:
            ip = (await mdns.resolve([hostname])).get(mdns.normalize_name(hostname))
        except mdns.MdnsUnavailable:
            ip = None
        if ip is None and not address:
            raise FindError(
                "hostname",
                f"Couldn't find {hostname} on your network. Make sure the PC is on, "
                "and check its device name.",
            )

    if ip is None and address:
        ip = await probe.resolve_ipv4(address)
        if ip is None:
            raise FindError("address", f"Couldn't find {address} on your network.")
    if ip is None:
        raise FindError("hostname", "Enter the PC's device name first.")

    result = await probe.probe(ip)  # Also makes the kernel learn its MAC address.
    if result.mac is None:
        if result.online:
            raise FindError(
                "mac",
                "Found the PC, but it's on a different network, so its MAC address can't be "
                "read. Enter it manually.",
            )
        raise FindError(
            "hostname" if hostname else "address",
            "Nothing answered. Turn the PC on, check that it's connected, and try again.",
        )
    try:
        mac = normalize_mac(result.mac)
    except ValidationError as error:
        raise FindError("mac", error.message) from error

    if not hostname:
        hostname = await _verified_name(ip)
    return FoundPc(ip=ip, mac=mac, hostname=hostname)


async def _verified_name(ip: str) -> str | None:
    """Suggest a device name for ``ip``, but only one the PC itself answers to."""
    name = await router_name(ip)
    if not name:
        return None
    try:
        answers = await mdns.resolve([name])
    except mdns.MdnsUnavailable:
        return None
    return name if answers.get(mdns.normalize_name(name)) == ip else None
