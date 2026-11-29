"""Checking whether a PC is on, without installing anything on it.

Two signals are combined:

1. A TCP connection attempt to a few common ports. If the PC accepts *or
   refuses* the connection it is definitely on. A firewall that silently drops
   the attempt gives no answer either way.
2. The kernel's neighbour (ARP) table. Sending those connection attempts makes
   the kernel ask "who has this IP?" on the local network. Every running PC
   answers that question, even with its firewall up, so a completed entry
   means the PC is on.

The ARP signal only works when the Deck and the PC are on the same local
network, which is also what Wake-on-LAN needs.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
from dataclasses import dataclass

from .network import lookup_neighbor_mac

# SMB, Remote Desktop, SSH and Steam Remote Play. Any of them answering is enough.
PROBE_PORTS = (445, 3389, 22, 27036)
CONNECT_TIMEOUT = 1.5
RESOLVE_TIMEOUT = 3.0


@dataclass(frozen=True)
class ProbeResult:
    online: bool
    # MAC address of the device that answered for this IP, when it is on the
    # same local network. Used to spot a mistyped MAC address.
    mac: str | None = None


async def resolve_ipv4(address: str) -> str | None:
    """Return the IPv4 address for an IP or hostname, or ``None`` if it can't be resolved."""
    try:
        return str(ipaddress.IPv4Address(address))
    except ValueError:
        pass

    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(address, None, family=socket.AF_INET, type=socket.SOCK_STREAM),
            RESOLVE_TIMEOUT,
        )
    except (OSError, asyncio.TimeoutError):
        return None
    return infos[0][4][0] if infos else None


async def _answers_tcp(ip: str, port: int, timeout: float) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
    except ConnectionRefusedError:
        return True  # The PC answered; nothing is listening on this port.
    except (OSError, asyncio.TimeoutError):
        return False

    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


async def probe(ip: str) -> ProbeResult:
    """Check whether the device at the IPv4 address ``ip`` is on."""
    answers = await asyncio.gather(
        *(_answers_tcp(ip, port, CONNECT_TIMEOUT) for port in PROBE_PORTS)
    )
    mac = lookup_neighbor_mac(ip)
    return ProbeResult(online=any(answers) or mac is not None, mac=mac)


async def confirm_mac(ip: str, timeout: float = 1.0) -> str | None:
    """Return the MAC address of the device at ``ip`` on the local network, if any.

    Sends one empty UDP packet so the kernel looks the address up, then reads
    the answer from the neighbour table. Used to check that a device answering
    to a PC's name really is that PC.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        with contextlib.suppress(OSError):
            sock.sendto(b"", (ip, 9))
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        mac = lookup_neighbor_mac(ip)
        if mac or asyncio.get_running_loop().time() >= deadline:
            return mac
        await asyncio.sleep(0.1)
