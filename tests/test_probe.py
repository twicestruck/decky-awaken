import asyncio
import os
import tempfile
import unittest
from unittest import mock

from deck_wol import probe

ARP_TABLE = """\
IP address       HW type     Flags       HW address            Mask     Device
192.168.1.1      0x1         0x2         aa:bb:cc:dd:ee:01     *        wlan0
192.168.1.20     0x1         0x2         1a:2b:3c:4d:5e:6f     *        wlan0
192.168.1.30     0x1         0x0         00:00:00:00:00:00     *        wlan0
"""


class LookupNeighborMacTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp()
        with os.fdopen(handle, "w") as table:
            table.write(ARP_TABLE)
        self.addCleanup(os.remove, self.path)

    def test_returns_mac_for_completed_entry(self):
        self.assertEqual(probe.lookup_neighbor_mac("192.168.1.20", self.path), "1A:2B:3C:4D:5E:6F")

    def test_ignores_incomplete_and_missing_entries(self):
        self.assertIsNone(probe.lookup_neighbor_mac("192.168.1.30", self.path))
        self.assertIsNone(probe.lookup_neighbor_mac("192.168.1.40", self.path))

    def test_missing_table_is_not_an_error(self):
        self.assertIsNone(probe.lookup_neighbor_mac("192.168.1.20", "/nonexistent/arp"))


class ResolveIpv4Tests(unittest.TestCase):
    def test_ip_addresses_are_returned_as_is(self):
        self.assertEqual(asyncio.run(probe.resolve_ipv4("192.168.1.20")), "192.168.1.20")

    def test_unresolvable_hostname_returns_none(self):
        async def resolve():
            loop = asyncio.get_running_loop()
            with mock.patch.object(loop, "getaddrinfo", side_effect=OSError("not found")):
                return await probe.resolve_ipv4("gaming-pc")

        self.assertIsNone(asyncio.run(resolve()))


class ProbeTests(unittest.TestCase):
    def run_probe(self, connect_error=None, neighbor_mac=None):
        async def open_connection(_ip, _port):
            if connect_error:
                raise connect_error
            writer = mock.Mock()
            writer.wait_closed = mock.AsyncMock()
            return mock.Mock(), writer

        with (
            mock.patch.object(probe.asyncio, "open_connection", open_connection),
            mock.patch.object(probe, "lookup_neighbor_mac", return_value=neighbor_mac),
        ):
            return asyncio.run(probe.probe("192.168.1.20"))

    def test_accepted_connection_means_online(self):
        self.assertTrue(self.run_probe().online)

    def test_refused_connection_means_online(self):
        self.assertTrue(self.run_probe(connect_error=ConnectionRefusedError()).online)

    def test_firewalled_pc_is_found_through_the_neighbor_table(self):
        result = self.run_probe(connect_error=TimeoutError(), neighbor_mac="1A:2B:3C:4D:5E:6F")
        self.assertTrue(result.online)
        self.assertEqual(result.mac, "1A:2B:3C:4D:5E:6F")

    def test_no_answer_means_offline(self):
        result = self.run_probe(connect_error=OSError("host unreachable"))
        self.assertFalse(result.online)
        self.assertIsNone(result.mac)


if __name__ == "__main__":
    unittest.main()
