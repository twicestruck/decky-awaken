"""Working out whether each saved PC is on.

For each PC, the plugin uses the most accurate check available:

1. **By name (mDNS):** ask the network for the PC's device name. An awake PC
   answers within milliseconds and an asleep one doesn't, so this is accurate
   to a few seconds in both directions. Once a PC has answered by name, two
   missed answers in a row mean it's off.
2. **By address:** for PCs without a name, or that never answered to it,
   try the PC's IP address (see ``probe.py``). This detects "on" quickly but
   can take up to a minute to notice "off".

It also notices when the Steam Deck is on a different network from the PC
(away from home), using the MAC address of the router. The home checks can't
work from there, so it shows "Away from home" instead of a misleading
"Offline", along with whether the Tailscale device that wakes the PC is online.
"""

from __future__ import annotations

import asyncio
import dataclasses
import ipaddress
import logging
import math
import time
from dataclasses import dataclass

from . import mdns, network, probe, tailscale
from .storage import Pc, PcStore
from .validation import is_ipv4

MISSES_BEFORE_OFFLINE = 2
CACHE_SECONDS = 1.0  # Checks closer together than this share one result.
# While away from home, still look for the PC now and then, in case the home
# router was replaced (which changes its MAC address)...
AWAY_LOOKUP_INTERVAL = 300.0
# ...and keep looking on every check for a while after waking it from away.
LOOK_AFTER_WAKE = 120.0

ONLINE = {"state": "online"}
OFFLINE = {"state": "offline"}
AWAY = {"state": "away"}
NO_NETWORK = {"state": "no_network"}
# A VPN, such as a Tailscale exit node, takes the home network's traffic.
DIVERTED = {"state": "no_network", "reason": "diverted"}


@dataclass
class _Memory:
    answers_to_name: bool = False
    misses: int = 0
    last_status: dict | None = None
    last_away_lookup: float = -math.inf
    look_until: float = -math.inf

    @classmethod
    def for_pc(cls, pc: Pc) -> _Memory:
        # A PC's last address is only ever learned from an answer to its name,
        # so a saved one means the PC answers to its name, even after a restart.
        return cls(answers_to_name=bool(pc.hostname and pc.last_ip))


class StatusMonitor:
    def __init__(self, store: PcStore, logger: logging.Logger | None = None) -> None:
        self._store = store
        self._log = logger or logging.getLogger(__name__)
        self._memory: dict[str, _Memory] = {}
        self._lock = asyncio.Lock()
        self._cached: dict[str, dict] | None = None
        self._cached_at = -math.inf
        # Bumped whenever a PC is edited or a fresh check is requested, so a
        # check that was already running doesn't save outdated results.
        self._generation = 0
        self._warned_mdns = False

    async def check(self) -> dict[str, dict]:
        """Return ``{pc id: status}`` for every saved PC.

        Callers that arrive while a check is running wait for it and share the
        result, so the network is never asked the same thing twice at once.
        """
        async with self._lock:
            if self._cached is not None and time.monotonic() - self._cached_at < CACHE_SECONDS:
                return dict(self._cached)
            generation = self._generation
            statuses = await self._check_all(generation)
            if generation == self._generation:
                self._cached, self._cached_at = statuses, time.monotonic()
            return dict(statuses)

    def is_away(self, pc: Pc, network_id: str | None) -> bool:
        """True when the Deck is on a different network from the one the PC was seen on."""
        return bool(pc.home_network and network_id and network_id != pc.home_network)

    def forget(self, pc_id: str) -> None:
        """Drop what was learned about a PC, after it's edited or removed."""
        self._memory.pop(pc_id, None)
        self._invalidate()

    def refresh_soon(self) -> None:
        """Make the next check ask the network again instead of reusing the last result."""
        self._invalidate()

    def look_for_soon(self, pc_id: str) -> None:
        """Look for the PC on every check for a while, even if the Deck seems to be away."""
        pc = self._store.get(pc_id)
        memory = self._memory.get(pc_id) or (_Memory.for_pc(pc) if pc else _Memory())
        memory.look_until = time.monotonic() + LOOK_AFTER_WAKE
        self._memory[pc_id] = memory
        self._invalidate()

    def _invalidate(self) -> None:
        self._generation += 1
        self._cached = None

    async def _check_all(self, generation: int) -> dict[str, dict]:
        pcs = self._store.all()
        if not pcs:
            return {}
        if network.default_gateway() is None:
            return {pc.id: dict(NO_NETWORK) for pc in pcs}

        network_id = network.current_network_id()
        now = time.monotonic()
        away = {pc.id: self.is_away(pc, network_id) for pc in pcs}
        # At home, nothing can be checked while a VPN takes the traffic.
        unreachable = (
            {pc.id for pc in pcs if not away[pc.id]} if network.traffic_diverted() else set()
        )
        # Work on copies, and only keep them if nothing changed meanwhile.
        memories = {
            pc.id: dataclasses.replace(self._memory.get(pc.id) or _Memory.for_pc(pc)) for pc in pcs
        }
        look_away: set[str] = set()
        names = []
        for pc in pcs:
            memory = memories[pc.id]
            if pc.id in unreachable:
                continue
            if away[pc.id]:
                due = now - memory.last_away_lookup >= AWAY_LOOKUP_INTERVAL
                if not due and now >= memory.look_until:
                    continue
                memory.last_away_lookup = now
                look_away.add(pc.id)
            if pc.hostname:
                names.append(pc.hostname)

        answers, names_work = await self._lookup(names)
        # Away from home, Tailscale knows whether the device that wakes a PC is
        # online. Only ask when it's needed.
        uses_tailscale = any(away[pc.id] and pc.relay_id for pc in pcs)
        tailnet = await tailscale.state() if uses_tailscale else None
        statuses = await asyncio.gather(
            *(
                _constant(DIVERTED)
                if pc.id in unreachable
                else self._check_pc(
                    pc,
                    memories[pc.id],
                    network_id,
                    away[pc.id],
                    pc.id in look_away,
                    answers,
                    names_work,
                    tailnet,
                )
                for pc in pcs
            )
        )
        if generation == self._generation:
            self._memory.update(memories)
        return {pc.id: status for pc, status in zip(pcs, statuses, strict=True)}

    async def _lookup(self, names: list[str]) -> tuple[dict[str, str], bool]:
        if not names:
            return {}, True
        try:
            return await mdns.resolve(names), True
        except mdns.MdnsUnavailable as error:
            if not self._warned_mdns:
                self._log.warning("Checking PCs by name isn't available: %s", error)
                self._warned_mdns = True
            return {}, False

    async def _check_pc(
        self,
        pc: Pc,
        memory: _Memory,
        network_id: str | None,
        away: bool,
        look_away: bool,
        answers: dict[str, str],
        names_work: bool,
        tailnet: tailscale.State | None = None,
    ) -> dict:
        status = await self._decide(
            pc, memory, network_id, away, look_away, answers, names_work, tailnet
        )
        memory.last_status = status
        return dict(status)

    async def _decide(
        self,
        pc: Pc,
        memory: _Memory,
        network_id: str | None,
        away: bool,
        look_away: bool,
        answers: dict[str, str],
        names_work: bool,
        tailnet: tailscale.State | None,
    ) -> dict:
        if pc.hostname:
            ip = answers.get(mdns.normalize_name(pc.hostname))
            # On a network other than home, another device could have the same
            # name, so it only counts if its MAC address is the PC's.
            if ip and (not away or await probe.confirm_mac(ip) == pc.mac):
                memory.answers_to_name, memory.misses = True, 0
                self._learn(pc, last_ip=ip, home_network=network_id)
                return ONLINE

        if away:
            if look_away and await self._found_by_address(pc, network_id):
                return ONLINE
            return _away_status(pc, tailnet)

        if pc.hostname and memory.answers_to_name and names_work:
            memory.misses += 1
            if memory.misses < MISSES_BEFORE_OFFLINE and memory.last_status == ONLINE:
                return ONLINE  # One lost answer isn't enough to say "off".
            return OFFLINE

        return await self._check_address(pc, network_id)

    async def _found_by_address(self, pc: Pc, network_id: str | None) -> bool:
        """While "away", check whether the PC is really here (say, behind a new router).

        Only for an IPv4 address on a network the Deck is directly connected
        to, and only if the device there has the PC's MAC address.
        """
        target = pc.address or pc.last_ip
        if not target or not is_ipv4(target):
            return False
        ip = ipaddress.IPv4Address(target)
        if not any(ip in net for net in network.home_networks()):
            return False
        if await probe.confirm_mac(target) != pc.mac:
            return False
        self._learn(pc, home_network=network_id)
        return True

    async def _check_address(self, pc: Pc, network_id: str | None) -> dict:
        target = pc.address or pc.last_ip
        if target is None:
            # Without a name or address there's nothing to check. With a name
            # that hasn't answered yet, the PC is most likely asleep.
            return OFFLINE if pc.hostname else {"state": "unknown", "reason": "no_address"}

        ip = await probe.resolve_ipv4(target)
        if ip is None:
            return {"state": "offline", "reason": "unresolved"}

        result = await probe.probe(ip)
        if not result.online:
            return OFFLINE
        if result.mac is not None and result.mac != pc.mac:
            if pc.address is None:
                # The last known IP now belongs to another device.
                return OFFLINE
            return {"state": "online", "mac_mismatch": True}
        if result.mac == pc.mac:
            self._learn(pc, home_network=network_id)
        return ONLINE

    def _learn(self, pc: Pc, **values: str | None) -> None:
        current = self._store.get(pc.id)
        if current is None or (current.hostname, current.address, current.mac) != (
            pc.hostname,
            pc.address,
            pc.mac,
        ):
            return  # The PC was edited or removed while it was being checked.
        try:
            self._store.learn(pc.id, **values)
        except OSError as error:
            self._log.error("Could not save settings: %s", error)


def _away_status(pc: Pc, tailnet: tailscale.State | None) -> dict:
    """The status of a PC while the Steam Deck is away from home.

    The PC's own state can't be checked from away. ``relay_online`` says
    whether the Tailscale device that wakes it is reachable, and ``reason``
    explains when Tailscale on the Deck is missing, off or signed out.
    """
    if tailnet is None or not pc.relay_id:
        return dict(AWAY)
    if not tailnet.installed:
        return {"state": "away", "reason": "tailscale_missing"}
    if tailnet.stopped:
        return {"state": "away", "reason": "tailscale_off"}
    if tailnet.needs_sign_in:
        return {"state": "away", "reason": "tailscale_sign_in"}
    if not tailnet.running:
        return dict(AWAY)  # Unreadable or still connecting: nothing useful to add.
    relay = tailnet.device(pc.relay_id)
    if relay is None:
        return {"state": "away", "relay_online": False, "relay_missing": True}
    return {"state": "away", "relay_online": relay.online}


async def _constant(status: dict) -> dict:
    return dict(status)
