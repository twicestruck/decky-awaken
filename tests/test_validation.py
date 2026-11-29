import unittest

from awaken.validation import (
    ValidationError,
    is_ipv4,
    normalize_address,
    normalize_device_name,
    normalize_mac,
    normalize_name,
    normalize_tailscale_device,
)


class NormalizeMacTests(unittest.TestCase):
    def test_accepts_common_notations(self):
        for value in (
            "1a:2b:3c:4d:5e:6f",
            "1A-2B-3C-4D-5E-6F",
            "1a2b.3c4d.5e6f",
            "1A2B3C4D5E6F",
            "  1a 2b 3c 4d 5e 6f  ",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_mac(value), "1A:2B:3C:4D:5E:6F")

    def test_rejects_malformed_values(self):
        for value in (
            "",
            "   ",
            None,
            42,
            "1A:2B:3C:4D:5E",
            "1A:2B:3C:4D:5E:6F:70",
            "GG:2B:3C:4D:5E:6F",
        ):
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                normalize_mac(value)
            self.assertEqual(caught.exception.field, "mac")

    def test_rejects_addresses_that_cannot_be_a_network_card(self):
        for value in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF", "01:00:5E:00:00:01"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_mac(value)


class NormalizeNameTests(unittest.TestCase):
    def test_trims_and_collapses_whitespace(self):
        self.assertEqual(normalize_name("  Gaming   PC "), "Gaming PC")

    def test_rejects_empty_and_long_names(self):
        for value in ("", "   ", None, "x" * 41):
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                normalize_name(value)
            self.assertEqual(caught.exception.field, "name")


class NormalizeAddressTests(unittest.TestCase):
    def test_blank_means_no_address(self):
        for value in (None, "", "   "):
            with self.subTest(value=value):
                self.assertIsNone(normalize_address(value))

    def test_accepts_ipv4_and_hostnames(self):
        self.assertEqual(normalize_address(" 192.168.1.20 "), "192.168.1.20")
        self.assertEqual(normalize_address("Gaming-PC"), "gaming-pc")
        self.assertEqual(normalize_address("gaming-pc.local."), "gaming-pc.local")

    def test_rejects_unusable_addresses(self):
        for value in (
            "::1",
            "fe80::1",
            "127.0.0.1",
            "0.0.0.0",
            "224.0.0.1",
            "255.255.255.255",
            "192.168.1",
            "192.168.1.300",
            "-pc",
            "my pc",
            "pc_name",
            42,
        ):
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                normalize_address(value)
            self.assertEqual(caught.exception.field, "address")


class IsIpv4Tests(unittest.TestCase):
    def test_distinguishes_ips_from_hostnames(self):
        self.assertTrue(is_ipv4("192.168.1.20"))
        self.assertFalse(is_ipv4("gaming-pc"))
        self.assertFalse(is_ipv4(None))


class NormalizeDeviceNameTests(unittest.TestCase):
    def test_accepts_windows_device_names(self):
        self.assertEqual(normalize_device_name(" GamingPC "), "GamingPC")
        self.assertEqual(normalize_device_name("DESKTOP-ABC1234.local"), "DESKTOP-ABC1234")
        self.assertEqual(normalize_device_name("gamingpc.LOCAL."), "gamingpc")

    def test_blank_means_no_name(self):
        for value in (None, "", "  ", ".local"):
            with self.subTest(value=value):
                self.assertIsNone(normalize_device_name(value))

    def test_rejects_names_a_pc_cannot_have(self):
        for value in ("my pc", "pc.lan", "-pc", "pc_1", "x" * 64, 42):
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                normalize_device_name(value)
            self.assertEqual(caught.exception.field, "hostname")


class NormalizeRelayTests(unittest.TestCase):
    def test_off_when_not_chosen(self):
        self.assertEqual(normalize_tailscale_device(None, "anything"), (None, None))
        self.assertEqual(normalize_tailscale_device("", ""), (None, None))

    def test_keeps_the_id_and_a_display_name(self):
        self.assertEqual(
            normalize_tailscale_device("nAbc123CNTRL", " home-router "),
            ("nAbc123CNTRL", "home-router"),
        )
        self.assertEqual(
            normalize_tailscale_device("nAbc123CNTRL", None), ("nAbc123CNTRL", "Tailscale device")
        )

    def test_rejects_odd_ids(self):
        with self.assertRaises(ValidationError) as caught:
            normalize_tailscale_device("../etc", "x", "relay")
        self.assertEqual(caught.exception.field, "relay")


if __name__ == "__main__":
    unittest.main()
