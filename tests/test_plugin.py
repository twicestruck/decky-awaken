"""Tests for main.py, the API the frontend calls, using a stand-in ``decky`` module."""

import asyncio
import logging
import sys
import tempfile
import types
import unittest
from unittest import mock

decky = types.ModuleType("decky")
decky.logger = logging.getLogger("deck-wol-tests")
decky.DECKY_PLUGIN_SETTINGS_DIR = ""
decky.emit = mock.AsyncMock()
sys.modules["decky"] = decky

from deck_wol.probe import ProbeResult  # noqa: E402

import main  # noqa: E402  (must come after the stand-in module is registered)

MAC = "1A:2B:3C:4D:5E:6F"


class PluginTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        decky.DECKY_PLUGIN_SETTINGS_DIR = directory.name
        decky.emit.reset_mock()

        self.plugin = main.Plugin()
        await self.plugin._main()
        self.addAsyncCleanup(self.plugin._unload)

    async def add_pc(self, **overrides):
        result = await self.plugin.save_pc({"name": "Gaming PC", "mac": MAC, **overrides})
        self.assertTrue(result["ok"], result)
        return result["pc"]

    def patch_probe(self, online, mac=None, ip="192.168.1.20"):
        resolve = mock.patch.object(main.probe, "resolve_ipv4", mock.AsyncMock(return_value=ip))
        check = mock.patch.object(
            main.probe, "probe", mock.AsyncMock(return_value=ProbeResult(online=online, mac=mac))
        )
        resolve.start()
        check.start()
        self.addCleanup(resolve.stop)
        self.addCleanup(check.stop)


class SavedPcTests(PluginTestCase):
    async def test_add_list_and_remove(self):
        pc = await self.add_pc(address="192.168.1.20")

        self.assertEqual(await self.plugin.list_pcs(), [pc])
        self.assertTrue(await self.plugin.remove_pc(pc["id"]))
        self.assertEqual(await self.plugin.list_pcs(), [])

    async def test_invalid_input_returns_the_field_and_message(self):
        result = await self.plugin.save_pc({"name": "Gaming PC", "mac": "not a mac"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["field"], "mac")
        self.assertIn("MAC address", result["error"])

    async def test_non_dict_input_is_rejected(self):
        result = await self.plugin.save_pc("Gaming PC")
        self.assertEqual(result["field"], "general")


class WakeTests(PluginTestCase):
    async def test_unknown_pc(self):
        result = await self.plugin.wake_pc("missing")
        self.assertFalse(result["ok"])

    async def test_sends_packet_using_the_saved_ip(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=False)

        with mock.patch.object(main.wol, "send_magic_packet") as send:
            result = await self.plugin.wake_pc(pc["id"])

        send.assert_called_once_with(MAC, "192.168.1.20")
        self.assertEqual(result, {"ok": True, "watching": True})

    async def test_hostname_is_not_resolved_before_waking(self):
        pc = await self.add_pc(address="gaming-pc")
        self.patch_probe(online=False)

        with mock.patch.object(main.wol, "send_magic_packet") as send:
            await self.plugin.wake_pc(pc["id"])

        send.assert_called_once_with(MAC, None)

    async def test_without_an_address_nothing_is_watched(self):
        pc = await self.add_pc()
        with mock.patch.object(main.wol, "send_magic_packet"):
            result = await self.plugin.wake_pc(pc["id"])

        self.assertEqual(result, {"ok": True, "watching": False})
        self.assertEqual(self.plugin.wake_watches, {})

    async def test_network_error_is_reported(self):
        pc = await self.add_pc()
        with mock.patch.object(main.wol, "send_magic_packet", side_effect=OSError("unreachable")):
            result = await self.plugin.wake_pc(pc["id"])

        self.assertFalse(result["ok"])
        self.assertIn("connected to your network", result["error"])

    async def test_reports_when_the_pc_comes_online(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=True, mac=MAC)

        with mock.patch.object(main.wol, "send_magic_packet"):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.wake_watches[pc["id"]]

        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", True)
        self.assertEqual(self.plugin.wake_watches, {})

    async def test_reports_when_the_pc_does_not_come_online(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=False)

        with (
            mock.patch.object(main, "WAKE_WATCH_TIMEOUT", 0.05),
            mock.patch.object(main, "WAKE_WATCH_INTERVAL", 0.01),
            mock.patch.object(main.wol, "send_magic_packet"),
        ):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.wake_watches[pc["id"]]

        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", False)

    async def test_removing_a_pc_stops_its_watch(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=False)

        with mock.patch.object(main.wol, "send_magic_packet"):
            await self.plugin.wake_pc(pc["id"])
        task = self.plugin.wake_watches[pc["id"]]
        await self.plugin.remove_pc(pc["id"])

        with self.assertRaises(asyncio.CancelledError):
            await task
        decky.emit.assert_not_awaited()


class StatusTests(PluginTestCase):
    async def test_pc_without_address_has_unknown_status(self):
        pc = await self.add_pc()
        statuses = await self.plugin.get_statuses()
        self.assertEqual(statuses[pc["id"]], {"state": "unknown", "reason": "no_address"})

    async def test_online_and_offline(self):
        pc = await self.add_pc(address="192.168.1.20")

        self.patch_probe(online=True, mac=MAC)
        online = (await self.plugin.get_statuses())[pc["id"]]
        self.assertEqual(online, {"state": "online", "seen_mac": MAC, "mac_mismatch": False})

        self.patch_probe(online=False)
        offline = (await self.plugin.get_statuses())[pc["id"]]
        self.assertEqual(offline, {"state": "offline"})

    async def test_flags_a_mac_address_mismatch(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=True, mac="AA:BB:CC:DD:EE:FF")

        status = (await self.plugin.get_statuses())[pc["id"]]
        self.assertTrue(status["mac_mismatch"])

    async def test_unresolvable_hostname_is_offline(self):
        pc = await self.add_pc(address="gaming-pc")
        self.patch_probe(online=False, ip=None)

        status = (await self.plugin.get_statuses())[pc["id"]]
        self.assertEqual(status, {"state": "offline", "reason": "unresolved"})

    async def test_waking_pc(self):
        pc = await self.add_pc(address="192.168.1.20")
        self.patch_probe(online=False)

        with mock.patch.object(main.wol, "send_magic_packet"):
            await self.plugin.wake_pc(pc["id"])

        self.assertEqual((await self.plugin.get_statuses())[pc["id"]]["state"], "waking")


class DetectMacTests(PluginTestCase):
    async def test_finds_mac_of_a_device_on_the_same_network(self):
        self.patch_probe(online=True, mac="1a:2b:3c:4d:5e:6f")
        self.assertEqual(await self.plugin.detect_mac("192.168.1.20"), {"ok": True, "mac": MAC})

    async def test_requires_an_address(self):
        result = await self.plugin.detect_mac("  ")
        self.assertFalse(result["ok"])

    async def test_device_on_another_network(self):
        self.patch_probe(online=True, mac=None)
        result = await self.plugin.detect_mac("10.0.0.5")
        self.assertIn("different network", result["error"])

    async def test_nothing_answers(self):
        self.patch_probe(online=False)
        result = await self.plugin.detect_mac("192.168.1.20")
        self.assertIn("Nothing answered", result["error"])


if __name__ == "__main__":
    unittest.main()
