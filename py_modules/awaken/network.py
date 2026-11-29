"""Facts about the Steam Deck's own network connection, read from the kernel.

Everything here reads standard Linux files (``/proc/net/route`` and
``/proc/net/arp``) or asks the kernel which route it would use, so none of it
needs root or sends traffic beyond what the caller asks for.
"""

from __future__ import annotations

import ipaddress
import socket
import struct
from dataclasses import dataclass

ROUTE_TABLE_PATH = "/proc/net/route"
ARP_TABLE_PATH = "/proc/net/arp"

_ROUTE_UP = 0x0001  # RTF_UP
_ROUTE_GATEWAY = 0x0002  # RTF_GATEWAY
_ARP_COMPLETE = 0x02  # ATF_COM

# Virtual interfaces that don't lead to the home network: Tailscale and other
# VPNs, containers and loopback.
_IGNORED_INTERFACES = ("lo", "tailscale", "docker", "veth", "virbr", "tun", "wg", "zt", "ppp")
# Only real network connections are ever searched: Wi-Fi, Ethernet and USB
# adapters (e.g. a dock).
_SEARCH_INTERFACES = ("wl", "en", "eth", "usb")

# Never search more than 256 addresses: larger networks are narrowed to the
# /24 around the Deck's own address. Knocking on more addresses at once can
# overflow the kernel's neighbour table (1024 entries by default).
_MAX_SEARCH_PREFIX = 24


@dataclass(frozen=True)
class Neighbor:
    ip: str
    mac: str
    interface: str


@dataclass(frozen=True)
class Route:
    interface: str
    destination: str
    gateway: str
    mask: str
    flags: int
    metric: int


def read_neighbors(table_path: str = ARP_TABLE_PATH) -> list[Neighbor]:
    """Return the devices the kernel has resolved on the local network.

    ``/proc/net/arp`` rows look like::

        IP address    HW type  Flags  HW address         Mask  Device
        192.168.1.20  0x1      0x2    1a:2b:3c:4d:5e:6f  *     wlan0
    """
    try:
        with open(table_path, encoding="ascii", errors="replace") as table:
            rows = table.read().splitlines()[1:]
    except OSError:
        return []

    neighbors = []
    for row in rows:
        fields = row.split()
        if len(fields) < 6:
            continue
        try:
            complete = int(fields[2], 16) & _ARP_COMPLETE
        except ValueError:
            continue
        if complete:
            neighbors.append(Neighbor(ip=fields[0], mac=fields[3].upper(), interface=fields[5]))
    return neighbors


def lookup_neighbor_mac(ip: str, table_path: str = ARP_TABLE_PATH) -> str | None:
    """Return the MAC address the kernel has resolved for ``ip``, if any."""
    return next((n.mac for n in read_neighbors(table_path) if n.ip == ip), None)


def read_routes(table_path: str = ROUTE_TABLE_PATH) -> list[Route]:
    """Return the kernel's main IPv4 routing table, skipping virtual interfaces."""
    try:
        with open(table_path, encoding="ascii", errors="replace") as table:
            rows = table.read().splitlines()[1:]
    except OSError:
        return []

    routes = []
    for row in rows:
        fields = row.split()
        if len(fields) < 8 or fields[0].startswith(_IGNORED_INTERFACES):
            continue
        try:
            routes.append(
                Route(
                    interface=fields[0],
                    destination=_hex_to_ip(fields[1]),
                    gateway=_hex_to_ip(fields[2]),
                    flags=int(fields[3], 16),
                    metric=int(fields[6]),
                    mask=_hex_to_ip(fields[7]),
                )
            )
        except (ValueError, struct.error):
            continue
    return routes


def _hex_to_ip(value: str) -> str:
    # The kernel prints addresses as little-endian hex, e.g. 0101A8C0 = 192.168.1.1.
    return socket.inet_ntoa(struct.pack("<I", int(value, 16)))


def default_gateway(routes: list[Route] | None = None) -> Route | None:
    """Return the default route (the router), preferring the lowest metric."""
    candidates = [
        route
        for route in (read_routes() if routes is None else routes)
        if route.destination == "0.0.0.0"
        and route.mask == "0.0.0.0"
        and route.flags & _ROUTE_UP
        and route.flags & _ROUTE_GATEWAY
    ]
    return min(candidates, key=lambda route: route.metric, default=None)


def current_network_id() -> str | None:
    """Return an identifier for the network the Deck is on: its router's MAC address.

    Used to tell whether the Deck is at home (on the same network as a PC) or
    somewhere else, without sending anything to the network.
    """
    gateway = default_gateway()
    return lookup_neighbor_mac(gateway.gateway) if gateway else None


def home_interface_address() -> str | None:
    """Return the Deck's address on the network its router is on, e.g. its Wi-Fi address."""
    gateway = default_gateway()
    return local_address_for(gateway.gateway) if gateway else None


def _connected(routes: list[Route]) -> list[tuple[Route, ipaddress.IPv4Network]]:
    """The networks the Deck is directly connected to, with their routes."""
    found = []
    for route in routes:
        if not route.flags & _ROUTE_UP or route.flags & _ROUTE_GATEWAY:
            continue
        if route.destination == "0.0.0.0" or route.mask == "0.0.0.0":
            continue
        try:
            found.append((route, ipaddress.IPv4Network(f"{route.destination}/{route.mask}")))
        except ValueError:
            continue
    return found


def home_networks(routes: list[Route] | None = None) -> list[ipaddress.IPv4Network]:
    """Return the private networks the Deck is on over Wi-Fi, Ethernet or USB, at full size."""
    networks = []
    for route, network in _connected(read_routes() if routes is None else routes):
        if not route.interface.startswith(_SEARCH_INTERFACES):
            continue
        if network.prefixlen > 30 or not network.is_private or network.is_link_local:
            continue
        if network not in networks:
            networks.append(network)
    return networks


def traffic_diverted(routes: list[Route] | None = None) -> bool:
    """Whether a VPN, such as a Tailscale exit node, takes the local network's traffic.

    The kernel then sends even packets for the router through the VPN instead
    of Wi-Fi or Ethernet, so nothing Awaken sends reaches the PC directly.
    """
    routes = read_routes() if routes is None else routes
    gateway = default_gateway(routes)
    own = local_address_for(gateway.gateway) if gateway else None
    if gateway is None or own is None:
        return False
    on_router_network = [
        net for route, net in _connected(routes) if route.interface == gateway.interface
    ]
    if not on_router_network:
        return False  # Can't tell, for example on a point-to-point link.
    return not any(ipaddress.IPv4Address(own) in net for net in on_router_network)


def local_networks(routes: list[Route] | None = None) -> list[ipaddress.IPv4Network]:
    """Return the local networks the Deck is directly connected to, sized for a search."""
    networks = []
    for network in home_networks(routes):
        if network.prefixlen < _MAX_SEARCH_PREFIX:
            own = local_address_for(str(network.network_address + 1))
            if own is None:
                continue
            network = ipaddress.IPv4Network(f"{own}/24", strict=False)
        if network not in networks:
            networks.append(network)
    return networks


def local_address_for(target_ip: str) -> str | None:
    """Return the Deck's IPv4 address on the network that leads to ``target_ip``.

    Connecting a UDP socket sends nothing; it only asks the kernel which route
    and source address it would use.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect((target_ip, 9))
            return probe.getsockname()[0]
    except OSError:
        return None
