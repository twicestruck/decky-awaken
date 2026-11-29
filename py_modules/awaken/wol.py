"""Wake-on-LAN magic packets.

A magic packet is 6 bytes of ``0xFF`` followed by the target MAC address
repeated 16 times. A network card with Wake-on-LAN enabled looks for that
pattern in any frame it receives, so it is sent as a UDP broadcast that every
device on the local network sees.
"""

from __future__ import annotations

import contextlib
import socket

from .network import home_interface_address, local_address_for

BROADCAST_ADDRESS = "255.255.255.255"
WOL_PORT = 9  # The "discard" port, the conventional Wake-on-LAN port.
SEND_COUNT = 3  # UDP has no delivery guarantee, so send a few copies.


def build_magic_packet(mac: str) -> bytes:
    """Build the magic packet for a normalised ``AA:BB:CC:DD:EE:FF`` MAC address."""
    mac_bytes = bytes.fromhex(mac.replace(":", ""))
    if len(mac_bytes) != 6:
        raise ValueError(f"Expected a 6-byte MAC address, got {mac!r}")
    return b"\xff" * 6 + mac_bytes * 16


def send_magic_packet(mac: str, target_ip: str | None = None) -> None:
    """Broadcast a magic packet for ``mac`` on the local network.

    The broadcast is sent from the network interface that reaches the PC's
    last known IPv4 address if it's given (useful when the Deck has more than
    one connection, like Wi-Fi plus a dock), or else the router's. Without
    that, a VPN's default route could take it. A copy is also sent straight to
    the PC's address.

    Raises :class:`OSError` if the packet can't be sent at all, for example
    when the Deck isn't connected to a network.
    """
    packet = build_magic_packet(mac)
    source = local_address_for(target_ip) if target_ip else home_interface_address()

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if source:
            # If the address went away meanwhile, fall back to the default route.
            with contextlib.suppress(OSError):
                sock.bind((source, 0))

        for _ in range(SEND_COUNT):
            sock.sendto(packet, (BROADCAST_ADDRESS, WOL_PORT))
            if target_ip:
                # Best effort only; the broadcast is what wakes the PC.
                with contextlib.suppress(OSError):
                    sock.sendto(packet, (target_ip, WOL_PORT))
