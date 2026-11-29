import os
import tempfile
import unittest
from unittest import mock

from awaken import network

ARP_TABLE = """\
IP address       HW type     Flags       HW address            Mask     Device
192.168.1.1      0x1         0x2         aa:bb:cc:dd:ee:01     *        wlan0
192.168.1.20     0x1         0x2         1a:2b:3c:4d:5e:6f     *        wlan0
192.168.1.30     0x1         0x0         00:00:00:00:00:00     *        wlan0
"""

# Wi-Fi on 192.168.1.0/24 via 192.168.1.1, plus Tailscale and a big wired network.
ROUTE_TABLE = """\
Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
eth0\t00000000\t0100000A\t0003\t0\t0\t100\t00000000\t0\t0\t0
wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0
eth0\t0000000A\t00000000\t0001\t0\t0\t100\t0000FFFF\t0\t0\t0
eth1\t0000A8C0\t00000000\t0001\t0\t0\t100\t00FCFFFF\t0\t0\t0
tailscale0\t00000064\t00000000\t0001\t0\t0\t0\t0000C0FF\t0\t0\t0
"""


def write_temp(test, content):
    handle, path = tempfile.mkstemp()
    with os.fdopen(handle, "w") as file:
        file.write(content)
    test.addCleanup(os.remove, path)
    return path


class NeighborTests(unittest.TestCase):
    def setUp(self):
        self.path = write_temp(self, ARP_TABLE)

    def test_reads_completed_entries_only(self):
        neighbors = network.read_neighbors(self.path)
        self.assertEqual(
            [(n.ip, n.mac, n.interface) for n in neighbors],
            [
                ("192.168.1.1", "AA:BB:CC:DD:EE:01", "wlan0"),
                ("192.168.1.20", "1A:2B:3C:4D:5E:6F", "wlan0"),
            ],
        )

    def test_looks_up_one_address(self):
        self.assertEqual(
            network.lookup_neighbor_mac("192.168.1.20", self.path), "1A:2B:3C:4D:5E:6F"
        )
        self.assertIsNone(network.lookup_neighbor_mac("192.168.1.30", self.path))
        self.assertIsNone(network.lookup_neighbor_mac("192.168.1.40", self.path))

    def test_missing_table_is_not_an_error(self):
        self.assertEqual(network.read_neighbors("/nonexistent/arp"), [])


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.routes = network.read_routes(write_temp(self, ROUTE_TABLE))

    def test_parses_routes_and_skips_vpn_interfaces(self):
        self.assertEqual({route.interface for route in self.routes}, {"wlan0", "eth0", "eth1"})
        wifi_default = self.routes[0]
        self.assertEqual(
            (wifi_default.destination, wifi_default.gateway, wifi_default.mask),
            ("0.0.0.0", "192.168.1.1", "0.0.0.0"),
        )

    def test_default_gateway_prefers_lowest_metric(self):
        self.assertEqual(network.default_gateway(self.routes).gateway, "10.0.0.1")

    def test_no_default_gateway_without_a_default_route(self):
        local_only = [route for route in self.routes if route.destination != "0.0.0.0"]
        self.assertIsNone(network.default_gateway(local_only))

    def test_local_networks_are_sized_for_a_search(self):
        own_address = {"10.0.0.1": "10.0.4.7", "192.168.0.1": "192.168.2.9"}
        with mock.patch.object(network, "local_address_for", side_effect=own_address.get):
            networks = network.local_networks(self.routes)
        # The /24 is kept; the /16 and the /22 are narrowed to the /24 around the Deck.
        self.assertEqual(
            [str(net) for net in networks], ["192.168.1.0/24", "10.0.4.0/24", "192.168.2.0/24"]
        )

    def test_home_networks_keep_their_full_size(self):
        self.assertEqual(
            [str(net) for net in network.home_networks(self.routes)],
            ["192.168.1.0/24", "10.0.0.0/16", "192.168.0.0/22"],
        )

    def test_notices_when_a_vpn_takes_the_local_traffic(self):
        wifi_only = [route for route in self.routes if route.interface == "wlan0"]
        for own_address, diverted in (("192.168.1.5", False), ("100.101.102.104", True)):
            with (
                self.subTest(own_address=own_address),
                mock.patch.object(network, "local_address_for", return_value=own_address),
            ):
                self.assertEqual(network.traffic_diverted(wifi_only), diverted)

    def test_cannot_tell_without_a_router_or_its_network(self):
        defaults_only = [route for route in self.routes if route.destination == "0.0.0.0"]
        with mock.patch.object(network, "local_address_for", return_value="100.101.102.104"):
            self.assertFalse(network.traffic_diverted(defaults_only))
            self.assertFalse(network.traffic_diverted([]))

    def test_current_network_is_identified_by_the_router_mac(self):
        wifi_only = [route for route in self.routes if route.interface == "wlan0"]
        with (
            mock.patch.object(network, "read_routes", return_value=wifi_only),
            mock.patch.object(
                network, "lookup_neighbor_mac", return_value="AA:BB:CC:DD:EE:01"
            ) as lookup,
        ):
            self.assertEqual(network.current_network_id(), "AA:BB:CC:DD:EE:01")
        lookup.assert_called_once_with("192.168.1.1")


if __name__ == "__main__":
    unittest.main()
