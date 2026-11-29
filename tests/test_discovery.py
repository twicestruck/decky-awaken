import ipaddress
import unittest
from unittest import mock

from awaken import discovery
from awaken.network import Neighbor, Route
from awaken.probe import ProbeResult

GATEWAY = Route("wlan0", "0.0.0.0", "192.168.1.1", "0.0.0.0", 0x3, 600)
NEIGHBORS = [
    Neighbor("192.168.1.1", "AA:BB:CC:DD:EE:01", "wlan0"),  # The router: left out.
    Neighbor("192.168.1.5", "AA:BB:CC:DD:EE:05", "wlan0"),  # The Deck itself: left out.
    Neighbor("192.168.1.110", "0A:1B:2C:3D:4E:5F", "wlan0"),  # The PC.
    Neighbor("192.168.1.40", "AA:BB:CC:DD:EE:40", "wlan0"),  # A phone.
    Neighbor("192.168.1.30", "AA:BB:CC:DD:EE:30", "wlan0"),  # A smart plug, no name.
    Neighbor("10.9.9.9", "AA:BB:CC:DD:EE:99", "eth9"),  # Not on the searched network.
]
ROUTER_NAMES = {"192.168.1.110": "GamingPC", "192.168.1.40": "Phone"}


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def router_name(ip):
            return ROUTER_NAMES.get(ip)

        async def resolve(names):
            return {"gamingpc": "192.168.1.110"} if "GamingPC" in names else {}

        self.knock = mock.AsyncMock()
        for patcher in (
            mock.patch.object(
                discovery.network,
                "local_networks",
                return_value=[ipaddress.IPv4Network("192.168.1.0/24")],
            ),
            mock.patch.object(discovery.network, "default_gateway", return_value=GATEWAY),
            mock.patch.object(discovery.network, "local_address_for", return_value="192.168.1.5"),
            mock.patch.object(discovery.network, "read_neighbors", return_value=NEIGHBORS),
            mock.patch.object(discovery, "_knock", self.knock),
            mock.patch.object(discovery, "router_name", side_effect=router_name),
            mock.patch.object(discovery.mdns, "resolve", mock.AsyncMock(side_effect=resolve)),
            mock.patch.object(discovery, "SEARCH_WAIT", 0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def test_lists_devices_with_likely_pcs_first(self):
        devices = await discovery.search()
        self.assertEqual(
            [(d.ip, d.name, d.answers_to_name) for d in devices],
            [
                ("192.168.1.110", "GamingPC", True),
                ("192.168.1.40", "Phone", False),
                ("192.168.1.30", None, False),
            ],
        )

    async def test_knocks_on_every_address_except_the_router_and_the_deck(self):
        await discovery.search()
        networks, skip = self.knock.await_args.args
        self.assertEqual(networks, [ipaddress.IPv4Network("192.168.1.0/24")])
        self.assertEqual(skip, {"192.168.1.1", "192.168.1.5"})


class RouterNameTests(unittest.IsolatedAsyncioTestCase):
    async def lookup(self, result):
        with mock.patch.object(discovery.socket, "getnameinfo", **result):
            return await discovery.router_name("192.168.1.110")

    async def test_uses_the_first_part_of_the_name(self):
        self.assertEqual(await self.lookup({"return_value": ("GamingPC.lan", "0")}), "GamingPC")

    async def test_ignores_made_up_and_missing_names(self):
        self.assertIsNone(await self.lookup({"return_value": ("192-168-1-110.lan", "0")}))
        self.assertIsNone(await self.lookup({"side_effect": OSError("no name")}))


class FindPcTests(unittest.IsolatedAsyncioTestCase):
    def patch(
        self, *, answers=None, probe_result=None, resolved="192.168.1.110", router="GamingPC"
    ):
        for patcher in (
            mock.patch.object(
                discovery.mdns, "resolve", mock.AsyncMock(return_value=answers or {})
            ),
            mock.patch.object(
                discovery.probe,
                "probe",
                mock.AsyncMock(return_value=probe_result or ProbeResult(False)),
            ),
            mock.patch.object(
                discovery.probe, "resolve_ipv4", mock.AsyncMock(return_value=resolved)
            ),
            mock.patch.object(discovery, "router_name", mock.AsyncMock(return_value=router)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def test_finds_a_pc_by_name(self):
        self.patch(
            answers={"gamingpc": "192.168.1.110"},
            probe_result=ProbeResult(True, "0a:1b:2c:3d:4e:5f"),
        )
        found = await discovery.find_pc("GamingPC", None)
        self.assertEqual(
            (found.ip, found.mac, found.hostname),
            ("192.168.1.110", "0A:1B:2C:3D:4E:5F", "GamingPC"),
        )

    async def test_finding_by_address_suggests_a_name_the_pc_answers_to(self):
        self.patch(
            answers={"gamingpc": "192.168.1.110"},
            probe_result=ProbeResult(True, "0A:1B:2C:3D:4E:5F"),
        )
        found = await discovery.find_pc(None, "192.168.1.110")
        self.assertEqual(found.hostname, "GamingPC")

    async def test_unverified_names_are_not_suggested(self):
        self.patch(answers={}, probe_result=ProbeResult(True, "0A:1B:2C:3D:4E:5F"))
        found = await discovery.find_pc(None, "192.168.1.110")
        self.assertIsNone(found.hostname)

    async def test_name_that_does_not_answer(self):
        self.patch()
        with self.assertRaises(discovery.FindError) as caught:
            await discovery.find_pc("GamingPC", None)
        self.assertEqual(caught.exception.field, "hostname")

    async def test_pc_on_another_network(self):
        self.patch(probe_result=ProbeResult(True, None))
        with self.assertRaisesRegex(discovery.FindError, "different network"):
            await discovery.find_pc(None, "10.0.0.5")

    async def test_nothing_answers_at_the_address(self):
        self.patch()
        with self.assertRaisesRegex(discovery.FindError, "Nothing answered"):
            await discovery.find_pc(None, "192.168.1.110")


if __name__ == "__main__":
    unittest.main()
