import asyncio
import ipaddress
import socket
import struct
import unittest
from unittest import mock

from awaken import mdns


def name_bytes(name):
    return b"".join(bytes([len(label)]) + label.encode() for label in name.split(".")) + b"\x00"


def a_record(name_field, ip, rclass=0x8001, ttl=120):
    return name_field + struct.pack("!HHIH", 1, rclass, ttl, 4) + socket.inet_aton(ip)


def response(*records, flags=0x8400):
    return struct.pack("!HHHHHH", 0, flags, 0, len(records), 0, 0) + b"".join(records)


class PacketTests(unittest.TestCase):
    def test_normalizes_names(self):
        self.assertEqual(mdns.normalize_name(" GamingPC.local. "), "gamingpc")
        self.assertEqual(mdns.normalize_name("GamingPC"), "gamingpc")

    def test_builds_one_query_for_several_names(self):
        query = mdns.build_query(["gamingpc", "office"])
        self.assertEqual(struct.unpack_from("!HHHHHH", query), (0, 0, 2, 0, 0, 0))
        self.assertIn(name_bytes("gamingpc.local") + struct.pack("!HH", 1, 1), query)
        self.assertIn(name_bytes("office.local") + struct.pack("!HH", 1, 1), query)

    def test_parses_a_records_with_cache_flush_and_compression(self):
        first = a_record(name_bytes("GamingPC.local"), "192.168.1.110")
        # A second record for the same name, as a pointer to offset 12 (the first name).
        second = a_record(b"\xc0\x0c", "172.20.0.1")
        self.assertEqual(
            mdns.parse_a_records(response(first, second)),
            {"gamingpc": ["192.168.1.110", "172.20.0.1"]},
        )

    def test_a_goodbye_is_not_an_answer(self):
        # A device going to sleep or shutting down withdraws its name with a TTL of 0.
        goodbye = a_record(name_bytes("GamingPC.local"), "192.168.1.110", ttl=0)
        self.assertEqual(mdns.parse_a_records(response(goodbye)), {})

    def test_keeps_the_good_records_before_a_broken_one(self):
        good = a_record(name_bytes("GamingPC.local"), "192.168.1.110")
        odd_name = a_record(b"\x04\xff\xfeab\x05local\x00", "192.168.1.120")
        cut_off = struct.pack("!HHHHHH", 0, 0x8400, 0, 3, 0, 0) + good + odd_name
        self.assertEqual(
            mdns.parse_a_records(cut_off),
            {"gamingpc": ["192.168.1.110"], "\ufffd\ufffdab": ["192.168.1.120"]},
        )

    def test_ignores_error_replies(self):
        record = a_record(name_bytes("GamingPC.local"), "192.168.1.110")
        self.assertEqual(mdns.parse_a_records(response(record, flags=0x8403)), {})

    def test_picks_an_address_on_this_network_when_a_router_passed_the_answer_on(self):
        with mock.patch.object(
            mdns.network, "home_networks", return_value=[ipaddress.IPv4Network("192.168.1.0/24")]
        ):
            self.assertEqual(
                mdns._reachable_address(["172.20.0.1", "192.168.1.110"], "192.168.1.1"),
                "192.168.1.110",
            )
            self.assertEqual(
                mdns._reachable_address(["172.20.0.1", "192.168.1.110"], "172.20.0.1"),
                "172.20.0.1",
            )

    def test_ignores_queries_and_garbage(self):
        self.assertEqual(mdns.parse_a_records(mdns.build_query(["gamingpc"])), {})
        self.assertEqual(mdns.parse_a_records(b"\x00\x01"), {})
        looping = response(b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 120, 4) + b"\x00" * 4)
        self.assertEqual(mdns.parse_a_records(looping), {})


class FakeResponder(asyncio.DatagramProtocol):
    """Answers mDNS queries on 127.0.0.1 the way a PC would."""

    def __init__(self, records, ignore_first=False):
        self.records = records  # {name: ip}
        self.ignore_first = ignore_first
        self.queries = 0

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.queries += 1
        if self.ignore_first and self.queries == 1:
            return  # Simulate a lost packet.
        answers = [
            a_record(name_bytes(f"{name}.local"), ip)
            for name, ip in self.records.items()
            if name_bytes(f"{name}.local") in data
        ]
        if answers:
            self.transport.sendto(response(*answers), addr)


class ResolveTests(unittest.IsolatedAsyncioTestCase):
    async def start_responder(self, records, ignore_first=False):
        loop = asyncio.get_running_loop()
        transport, responder = await loop.create_datagram_endpoint(
            lambda: FakeResponder(records, ignore_first), local_addr=("127.0.0.1", 0)
        )
        self.addCleanup(transport.close)
        host, port = transport.get_extra_info("sockname")

        def open_socket(_interface_ip):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("127.0.0.1", 0))
            sock.setblocking(False)
            return sock

        for patcher in (
            mock.patch.object(mdns, "MDNS_GROUP", host),
            mock.patch.object(mdns, "MDNS_PORT", port),
            mock.patch.object(mdns, "_open_socket", open_socket),
            mock.patch.object(mdns, "RESEND_AFTER", 0.05),
            mock.patch.object(mdns.network, "home_interface_address", return_value=None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        return responder

    async def test_finds_names_that_answer(self):
        await self.start_responder({"gamingpc": "127.0.0.1", "office": "127.0.0.1"})
        found = await mdns.resolve(["GamingPC", "office.local", "missing"], timeout=0.2)
        self.assertEqual(found, {"gamingpc": "127.0.0.1", "office": "127.0.0.1"})

    async def test_prefers_the_address_the_pc_answered_from(self):
        # The PC lists a virtual adapter first; it answered from 127.0.0.1.
        await self.start_responder({"gamingpc": "172.20.0.1"})
        responder_record = {"gamingpc": ["172.20.0.1", "127.0.0.1"]}
        with mock.patch.object(mdns, "parse_a_records", return_value=responder_record):
            found = await mdns.resolve(["gamingpc"], timeout=0.2)
        self.assertEqual(found, {"gamingpc": "127.0.0.1"})

    async def test_asks_again_when_the_first_answer_is_lost(self):
        responder = await self.start_responder({"gamingpc": "127.0.0.1"}, ignore_first=True)
        found = await mdns.resolve(["gamingpc"], timeout=0.5)
        self.assertEqual(found, {"gamingpc": "127.0.0.1"})
        self.assertEqual(responder.queries, 2)

    async def test_returns_early_once_everything_answered(self):
        await self.start_responder({"gamingpc": "127.0.0.1"})
        start = asyncio.get_running_loop().time()
        await mdns.resolve(["gamingpc"], timeout=5)
        self.assertLess(asyncio.get_running_loop().time() - start, 1)

    async def test_skips_names_that_cannot_be_looked_up(self):
        await self.start_responder({"gamingpc": "127.0.0.1"})
        odd_names = ["Wohnzimmer-\u00fc", "x" * 70, "two.labels", "-dash"]
        found = await mdns.resolve(["GamingPC", *odd_names], timeout=0.2)
        self.assertEqual(found, {"gamingpc": "127.0.0.1"})

    async def test_no_names_means_no_query(self):
        with mock.patch.object(mdns, "_open_socket") as open_socket:
            self.assertEqual(await mdns.resolve(["", "  "]), {})
        open_socket.assert_not_called()

    def test_socket_only_listens_for_mdns_multicast(self):
        # Bound to the group address, not to every address: packets sent
        # straight to port 5353 from another network never arrive.
        with mock.patch.object(mdns.socket, "socket") as socket_class:
            sock = mdns._open_socket("192.168.1.5")
        self.assertIs(sock, socket_class.return_value)
        sock.bind.assert_called_once_with(("224.0.0.251", 5353))

    async def test_socket_problems_are_reported(self):
        with (
            mock.patch.object(mdns, "_open_socket", side_effect=OSError(98, "in use")),
            mock.patch.object(mdns.network, "home_interface_address", return_value=None),
            self.assertRaises(mdns.MdnsUnavailable),
        ):
            await mdns.resolve(["gamingpc"])


if __name__ == "__main__":
    unittest.main()
