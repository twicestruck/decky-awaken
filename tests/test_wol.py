import socket
import unittest
from unittest import mock

from awaken import wol

MAC = "1A:2B:3C:4D:5E:6F"


class BuildMagicPacketTests(unittest.TestCase):
    def test_packet_layout(self):
        packet = wol.build_magic_packet(MAC)
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet[:6], b"\xff" * 6)
        self.assertEqual(packet[6:], bytes.fromhex("1A2B3C4D5E6F") * 16)

    def test_rejects_wrong_length(self):
        with self.assertRaises(ValueError):
            wol.build_magic_packet("1A:2B:3C")


class SendMagicPacketTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("awaken.wol.socket.socket")
        self.socket_class = patcher.start()
        self.addCleanup(patcher.stop)
        self.sock = self.socket_class.return_value.__enter__.return_value

    def sent_destinations(self):
        return [call.args[1] for call in self.sock.sendto.call_args_list]

    def test_broadcasts_without_an_address(self):
        with mock.patch.object(wol, "home_interface_address", return_value=None):
            wol.send_magic_packet(MAC)

        self.sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.bind.assert_not_called()
        self.assertEqual(self.sent_destinations(), [("255.255.255.255", 9)] * wol.SEND_COUNT)
        for call in self.sock.sendto.call_args_list:
            self.assertEqual(call.args[0], wol.build_magic_packet(MAC))

    def test_without_an_address_uses_the_routers_network(self):
        # Not left to the default route, which a VPN could own.
        with mock.patch.object(wol, "home_interface_address", return_value="192.168.1.5"):
            wol.send_magic_packet(MAC)
        self.sock.bind.assert_called_once_with(("192.168.1.5", 0))

    def test_a_failing_bind_falls_back_to_the_default_route(self):
        self.sock.bind.side_effect = OSError("address gone")
        with mock.patch.object(wol, "home_interface_address", return_value="192.168.1.5"):
            wol.send_magic_packet(MAC)
        self.assertEqual(self.sent_destinations(), [("255.255.255.255", 9)] * wol.SEND_COUNT)

    def test_uses_the_interface_that_reaches_the_pc(self):
        with mock.patch.object(wol, "local_address_for", return_value="192.168.1.5"):
            wol.send_magic_packet(MAC, "192.168.1.20")

        self.sock.bind.assert_called_once_with(("192.168.1.5", 0))
        expected = [("255.255.255.255", 9), ("192.168.1.20", 9)] * wol.SEND_COUNT
        self.assertEqual(self.sent_destinations(), expected)

    def test_direct_copy_failing_is_not_an_error(self):
        def sendto(_packet, destination):
            if destination[0] != "255.255.255.255":
                raise OSError("host unreachable")

        self.sock.sendto.side_effect = sendto
        with mock.patch.object(wol, "local_address_for", return_value=None):
            wol.send_magic_packet(MAC, "192.168.1.20")

    def test_broadcast_failing_is_an_error(self):
        self.sock.sendto.side_effect = OSError("network is unreachable")
        with self.assertRaises(OSError):
            wol.send_magic_packet(MAC)


if __name__ == "__main__":
    unittest.main()
