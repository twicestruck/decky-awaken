import asyncio
import unittest
from unittest import mock

from awaken import probe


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


class ConfirmMacTests(unittest.IsolatedAsyncioTestCase):
    async def test_waits_for_the_kernel_to_learn_the_mac(self):
        answers = iter([None, None, "1A:2B:3C:4D:5E:6F"])
        with (
            mock.patch.object(probe.socket, "socket"),
            mock.patch.object(probe, "lookup_neighbor_mac", side_effect=lambda ip: next(answers)),
        ):
            self.assertEqual(await probe.confirm_mac("192.168.1.20"), "1A:2B:3C:4D:5E:6F")

    async def test_gives_up_when_nothing_answers(self):
        with (
            mock.patch.object(probe.socket, "socket"),
            mock.patch.object(probe, "lookup_neighbor_mac", return_value=None),
        ):
            self.assertIsNone(await probe.confirm_mac("192.168.1.20", timeout=0.15))


if __name__ == "__main__":
    unittest.main()
