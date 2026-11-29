"""Tests for main.py, the API the frontend calls, using a stand-in ``decky`` module."""

import asyncio
import importlib.util
import logging
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

decky = types.ModuleType("decky")
decky.logger = logging.getLogger("awaken-tests")
decky.DECKY_HOME = ""
decky.DECKY_PLUGIN_SETTINGS_DIR = ""
decky.emit = mock.AsyncMock()
decky.migrate_settings = mock.Mock()
sys.modules["decky"] = decky

from awaken import discovery, tailscale  # noqa: E402
from awaken.discovery import FoundDevice, FoundPc  # noqa: E402

import main  # noqa: E402  (must come after the stand-in module is registered)

MAC = "0A:1B:2C:3D:4E:5F"
HOME = "AA:BB:CC:DD:EE:01"


class PluginTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        decky.DECKY_PLUGIN_SETTINGS_DIR = directory.name
        decky.emit.reset_mock()

        self.plugin = main.Plugin()
        await self.plugin._main()
        self.addAsyncCleanup(self.plugin._unload)

        self.network_id = HOME
        self.diverted = False  # A VPN takes the home network's traffic.
        self.state = "offline"
        self.send = mock.Mock()
        self.relay = mock.AsyncMock(return_value="home-router")
        # Never the real Tailscale on the machine running the tests.
        self.tailnet = tailscale.State(installed=True, backend_state="Running")
        self.switch = mock.AsyncMock(side_effect=self.switch_tailscale)
        for patcher in (
            mock.patch.object(
                main.network, "current_network_id", side_effect=lambda: self.network_id
            ),
            mock.patch.object(main.network, "traffic_diverted", side_effect=lambda: self.diverted),
            mock.patch.object(
                main.tailscale, "state", mock.AsyncMock(side_effect=lambda: self.tailnet)
            ),
            mock.patch.object(main.tailscale, "set_running", self.switch),
            mock.patch.object(main.wol, "send_magic_packet", self.send),
            mock.patch.object(main.tailscale, "wake_through", self.relay),
            mock.patch.object(self.plugin.monitor, "check", self.fake_statuses),
            mock.patch.object(main, "WAKE_WATCH_INTERVAL", 0.01),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def switch_tailscale(self, on):
        self.tailnet = tailscale.State(installed=True, backend_state="Running" if on else "Stopped")
        return self.tailnet

    async def fake_statuses(self):
        return {pc.id: {"state": self.state} for pc in self.plugin.store.all()}

    async def add_pc(self, **overrides):
        result = await self.plugin.save_pc({"name": "Gaming PC", "mac": MAC, **overrides})
        self.assertTrue(result["ok"], result)
        return result["pc"]

    def seen_at_home(self, pc, last_ip=None):
        self.plugin.store.learn(pc["id"], home_network=HOME, last_ip=last_ip)


class LoadsLikeDeckyTests(unittest.TestCase):
    def test_main_py_loads_the_way_decky_loads_it(self):
        # decky_loader/plugin/sandboxed_plugin.py loads main.py under the name "_"
        # without adding it to sys.modules. Some Python features, such as
        # dataclasses, break when a module is loaded like that.
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
        spec = importlib.util.spec_from_file_location("_", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(callable(module.Plugin))


class MigrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = directory.name
        decky.DECKY_HOME = self.home
        decky.DECKY_PLUGIN_SETTINGS_DIR = os.path.join(self.home, "settings", "awaken")
        decky.migrate_settings.reset_mock()

    async def test_brings_saved_pcs_over_from_deck_wol(self):
        os.makedirs(os.path.join(self.home, "settings", "deck-wol"))
        await main.Plugin()._migration()
        decky.migrate_settings.assert_called_once_with(
            os.path.join(self.home, "settings", "deck-wol")
        )

    async def test_never_replaces_awakens_own_settings(self):
        os.makedirs(os.path.join(self.home, "settings", "deck-wol"))
        os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR)
        with open(os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json"), "w") as file:
            file.write("{}")
        await main.Plugin()._migration()
        decky.migrate_settings.assert_not_called()

    async def test_nothing_to_bring_over(self):
        await main.Plugin()._migration()
        decky.migrate_settings.assert_not_called()


class SavedPcTests(PluginTestCase):
    async def test_add_list_and_remove(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")

        self.assertEqual(await self.plugin.list_pcs(), [pc])
        self.assertEqual(
            set(pc),
            {
                "id",
                "name",
                "mac",
                "hostname",
                "address",
                "relay_id",
                "relay_name",
            },
        )
        self.assertTrue(await self.plugin.remove_pc(pc["id"]))
        self.assertEqual(await self.plugin.list_pcs(), [])

    async def test_invalid_input_returns_the_field_and_message(self):
        result = await self.plugin.save_pc({"name": "Gaming PC", "mac": MAC, "hostname": "my pc"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["field"], "hostname")

    async def test_non_dict_input_is_rejected(self):
        result = await self.plugin.save_pc("Gaming PC")
        self.assertEqual(result["field"], "general")


class WakeAtHomeTests(PluginTestCase):
    async def test_unknown_pc(self):
        self.assertFalse((await self.plugin.wake_pc("missing"))["ok"])

    async def test_sends_the_broadcast_and_waits_for_the_pc(self):
        pc = await self.add_pc(hostname="GamingPC")
        self.seen_at_home(pc, last_ip="192.168.1.110")

        result = await self.plugin.wake_pc(pc["id"])

        self.send.assert_called_once_with(MAC, "192.168.1.110")
        self.assertEqual(result, {"ok": True, "watching": True})
        self.relay.assert_not_awaited()

    async def test_reports_when_the_pc_comes_online(self):
        pc = await self.add_pc(hostname="GamingPC")
        await self.plugin.wake_pc(pc["id"])
        self.state = "online"
        await self.plugin.wake_watches[pc["id"]].task

        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", True)
        self.assertEqual(self.plugin.wake_watches, {})

    async def test_reports_when_the_pc_does_not_come_online(self):
        pc = await self.add_pc(hostname="GamingPC")
        with mock.patch.object(main, "WAKE_WATCH_TIMEOUT", 0.05):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.wake_watches[pc["id"]].task
        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", False)

    async def test_shows_waking_with_the_time_left(self):
        pc = await self.add_pc(hostname="GamingPC")
        await self.plugin.wake_pc(pc["id"])

        status = (await self.plugin.get_statuses())[pc["id"]]

        self.assertEqual(status["state"], "waking")
        self.assertIn(status["seconds_left"], (119, 120))

    async def test_stop_waiting(self):
        pc = await self.add_pc(hostname="GamingPC")
        await self.plugin.wake_pc(pc["id"])
        task = self.plugin.wake_watches[pc["id"]].task

        self.assertTrue(await self.plugin.cancel_wake(pc["id"]))

        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual((await self.plugin.get_statuses())[pc["id"]]["state"], "offline")
        decky.emit.assert_not_awaited()

    async def test_without_a_name_or_address_nothing_is_watched(self):
        pc = await self.add_pc()
        self.assertEqual(await self.plugin.wake_pc(pc["id"]), {"ok": True, "watching": False})
        self.assertEqual(self.plugin.wake_watches, {})

    async def test_network_error_is_reported(self):
        pc = await self.add_pc(hostname="GamingPC")
        self.send.side_effect = OSError("unreachable")
        result = await self.plugin.wake_pc(pc["id"])
        self.assertFalse(result["ok"])
        self.assertIn("connected to your network", result["error"])

    async def test_asks_the_tailscale_device_only_if_the_pc_is_still_off_later(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        self.seen_at_home(pc)

        with mock.patch.object(main, "BACKUP_WAKE_AFTER", 0.2):
            result = await self.plugin.wake_pc(pc["id"])
            await asyncio.sleep(0.1)  # The watch has checked a few times by now.
            self.relay.assert_not_awaited()  # Not straight away: the broadcast usually works.
            await asyncio.sleep(0.2)

        self.assertEqual(result, {"ok": True, "watching": True})
        self.relay.assert_awaited_once_with("nRouter", MAC)

    async def test_stop_waiting_also_cancels_the_backup_request(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        with mock.patch.object(main, "BACKUP_WAKE_AFTER", 0.05):
            await self.plugin.wake_pc(pc["id"])
            await asyncio.sleep(0.02)  # The watch is running and has checked by now.
            self.assertTrue(self.plugin.wake_watches)
            await self.plugin.cancel_wake(pc["id"])
            await asyncio.sleep(0.2)  # Long past when the backup would have gone.
        self.relay.assert_not_awaited()

    async def test_backup_request_goes_right_away_when_nothing_can_be_watched(self):
        pc = await self.add_pc(relay_id="nRouter", relay_name="home-router")
        result = await self.plugin.wake_pc(pc["id"])
        await asyncio.gather(*self.plugin.background)
        self.assertEqual(result, {"ok": True, "watching": False})
        self.relay.assert_awaited_once_with("nRouter", MAC)

    async def test_backup_tailscale_failure_is_not_an_error_at_home(self):
        pc = await self.add_pc(relay_id="nRouter", relay_name="home-router")
        self.relay.side_effect = tailscale.TailscaleError("offline")
        result = await self.plugin.wake_pc(pc["id"])
        await asyncio.gather(*self.plugin.background)
        self.assertTrue(result["ok"])  # The broadcast went out; the backup is extra.
        self.relay.assert_awaited_once()

    async def test_if_the_broadcast_fails_the_tailscale_device_is_used_instead(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        self.send.side_effect = OSError("unreachable")

        result = await self.plugin.wake_pc(pc["id"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["relay_name"], "home-router")
        self.relay.assert_awaited_once_with("nRouter", MAC)

        self.relay.side_effect = tailscale.TailscaleError("home-router is offline in Tailscale.")
        result = await self.plugin.wake_pc(pc["id"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "home-router is offline in Tailscale.")

    async def test_a_different_device_at_its_address_is_not_the_pc_waking(self):
        pc = await self.add_pc(address="192.168.1.110")
        with (
            mock.patch.object(main, "WAKE_WATCH_TIMEOUT", 0.05),
            mock.patch.object(
                self.plugin.monitor,
                "check",
                mock.AsyncMock(return_value={pc["id"]: {"state": "online", "mac_mismatch": True}}),
            ),
        ):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.wake_watches[pc["id"]].task
        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", False)

    async def test_a_different_device_at_its_address_still_shows_the_wait(self):
        pc = await self.add_pc(address="192.168.1.110")
        mismatch = {pc["id"]: {"state": "online", "mac_mismatch": True}}
        with mock.patch.object(self.plugin.monitor, "check", mock.AsyncMock(return_value=mismatch)):
            await self.plugin.wake_pc(pc["id"])
            status = (await self.plugin.get_statuses())[pc["id"]]
        # Otherwise "Online" would hide the wait, and with it "Stop waiting".
        self.assertEqual(status["state"], "waking")

    async def test_edits_during_the_wait_are_used_for_the_backup(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        with mock.patch.object(main, "BACKUP_WAKE_AFTER", 0.05):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.save_pc({**pc, "mac": "0A:1B:2C:3D:4E:60"})  # A typo fixed.
            await asyncio.sleep(0.15)
        self.relay.assert_awaited_once_with("nRouter", "0A:1B:2C:3D:4E:60")

    async def test_a_wait_that_was_stopped_never_reports_or_sends_the_backup(self):
        # Before Python 3.12 a cancel can be lost, so a wait also checks it's still current.
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        with (
            mock.patch.object(main, "WAKE_WATCH_TIMEOUT", 0.2),
            mock.patch.object(main, "BACKUP_WAKE_AFTER", 0.05),
        ):
            await self.plugin.wake_pc(pc["id"])
            watch = self.plugin.wake_watches.pop(pc["id"])  # Stopped, but not cancelled.
            await watch.task
        decky.emit.assert_not_awaited()
        self.relay.assert_not_awaited()

    async def test_stopping_and_waking_from_away_check_again_right_away(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        with mock.patch.object(self.plugin.monitor, "refresh_soon") as refresh_soon:
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.cancel_wake(pc["id"])
            self.assertEqual(refresh_soon.call_count, 1)

            self.seen_at_home(pc)
            self.network_id = "AA:BB:CC:DD:EE:99"  # Away.
            with mock.patch.object(self.plugin.monitor, "look_for_soon") as look_for_soon:
                await self.plugin.wake_pc(pc["id"])
            look_for_soon.assert_called_once_with(pc["id"])  # In case the router was replaced.
            self.assertEqual(refresh_soon.call_count, 2)

    async def test_a_wait_stopped_during_its_last_pause_never_reports(self):
        pc = await self.add_pc(hostname="GamingPC")
        with mock.patch.object(main, "WAKE_WATCH_TIMEOUT", 0.005):
            await self.plugin.wake_pc(pc["id"])
            await asyncio.sleep(0.002)  # Checked once, now pausing past the deadline.
            watch = self.plugin.wake_watches.pop(pc["id"])  # Stopped, but not cancelled.
            await watch.task
        decky.emit.assert_not_awaited()

    async def test_the_wait_survives_a_failing_check(self):
        pc = await self.add_pc(hostname="GamingPC")
        checks = mock.AsyncMock(side_effect=[RuntimeError("boom"), {pc["id"]: {"state": "online"}}])
        with mock.patch.object(self.plugin.monitor, "check", checks):
            await self.plugin.wake_pc(pc["id"])
            await self.plugin.wake_watches[pc["id"]].task
        decky.emit.assert_awaited_once_with("wake_finished", pc["id"], "Gaming PC", True)

    async def test_malformed_ids_are_rejected(self):
        for bad in (None, 42, ["x"], {"id": "x"}):
            with self.subTest(bad=bad):
                self.assertFalse((await self.plugin.wake_pc(bad))["ok"])
                self.assertFalse(await self.plugin.remove_pc(bad))
                self.assertFalse(await self.plugin.cancel_wake(bad))

    async def test_removing_a_pc_stops_its_watch(self):
        pc = await self.add_pc(hostname="GamingPC")
        await self.plugin.wake_pc(pc["id"])
        task = self.plugin.wake_watches[pc["id"]].task
        await self.plugin.remove_pc(pc["id"])

        with self.assertRaises(asyncio.CancelledError):
            await task
        decky.emit.assert_not_awaited()


RUNNING = tailscale.State(installed=True, backend_state="Running")
STOPPED = tailscale.State(installed=True, backend_state="Stopped")
SIGNED_OUT = tailscale.State(installed=True, backend_state="NeedsLogin")


class WakeAwayTests(PluginTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.network_id = "AA:BB:CC:DD:EE:99"  # Somewhere else.

    async def add_away_pc(self, **fields):
        pc = await self.add_pc(
            hostname="GamingPC", relay_id="nRouter", relay_name="home-router", **fields
        )
        self.seen_at_home(pc)
        return pc

    async def test_turns_tailscale_on_first_when_it_is_off(self):
        pc = await self.add_away_pc()
        self.tailnet = STOPPED

        result = await self.plugin.wake_pc(pc["id"])

        self.switch.assert_awaited_once_with(True)
        self.relay.assert_awaited_once_with("nRouter", MAC)
        self.assertEqual(
            result,
            {
                "ok": True,
                "watching": False,
                "relay_name": "home-router",
                "tailscale_turned_on": True,
            },
        )

    async def test_never_tries_to_sign_in(self):
        pc = await self.add_away_pc()
        self.tailnet = SIGNED_OUT
        self.relay.side_effect = tailscale.TailscaleError(tailscale.SIGN_IN_MESSAGE)

        result = await self.plugin.wake_pc(pc["id"])

        self.switch.assert_not_awaited()
        self.assertEqual(result["error"], tailscale.SIGN_IN_MESSAGE)

    async def test_does_not_switch_tailscale_when_its_state_is_unknown(self):
        pc = await self.add_away_pc()
        self.tailnet = tailscale.State(installed=True)  # `tailscale status` failed.
        self.relay.side_effect = tailscale.TailscaleError(tailscale.UNKNOWN_MESSAGE)

        result = await self.plugin.wake_pc(pc["id"])

        self.switch.assert_not_awaited()
        self.assertEqual(result["error"], tailscale.UNKNOWN_MESSAGE)
        self.assertFalse(result["tailscale_turned_on"])

    async def test_turning_tailscale_on_can_fail(self):
        pc = await self.add_away_pc()
        self.tailnet = STOPPED
        self.switch.side_effect = tailscale.TailscaleError(tailscale.PERMISSION_MESSAGE)

        result = await self.plugin.wake_pc(pc["id"])

        self.assertEqual(
            result,
            {"ok": False, "error": tailscale.PERMISSION_MESSAGE, "tailscale_turned_on": False},
        )
        self.relay.assert_not_awaited()

    async def test_waits_for_tailscale_that_is_still_connecting(self):
        pc = await self.add_away_pc()
        self.tailnet = tailscale.State(installed=True, backend_state="Starting")

        result = await self.plugin.wake_pc(pc["id"])

        self.switch.assert_awaited_once_with(True)
        self.assertTrue(result["ok"])
        self.assertFalse(result["tailscale_turned_on"])  # It was already on its way.

    async def test_says_tailscale_was_turned_on_even_if_waking_then_fails(self):
        pc = await self.add_away_pc()
        self.tailnet = STOPPED
        self.relay.side_effect = tailscale.TailscaleError("home-router is offline in Tailscale.")

        result = await self.plugin.wake_pc(pc["id"])

        self.assertFalse(result["ok"])
        self.assertTrue(result["tailscale_turned_on"])

    async def test_without_a_tailscale_device(self):
        pc = await self.add_pc(hostname="GamingPC")
        self.seen_at_home(pc, last_ip="192.168.1.110")

        result = await self.plugin.wake_pc(pc["id"])

        self.assertEqual(result, {"ok": True, "watching": False, "away": True})
        # Still sent in case "away" is wrong, but not aimed at the home address.
        self.send.assert_called_once_with(MAC, None)

    async def test_through_a_tailscale_device(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        self.seen_at_home(pc)

        result = await self.plugin.wake_pc(pc["id"])

        self.assertEqual(
            result,
            {
                "ok": True,
                "watching": False,
                "relay_name": "home-router",
                "tailscale_turned_on": False,
            },
        )
        self.relay.assert_awaited_once_with("nRouter", MAC)

    async def test_tailscale_problem_is_reported(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        self.seen_at_home(pc)
        self.relay.side_effect = tailscale.TailscaleError("home-router is offline in Tailscale.")

        result = await self.plugin.wake_pc(pc["id"])

        self.assertEqual(
            result,
            {
                "ok": False,
                "error": "home-router is offline in Tailscale.",
                "tailscale_turned_on": False,
            },
        )


class VpnAtHomeTests(PluginTestCase):
    """A VPN, such as a Tailscale exit node, takes the home network's traffic."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.diverted = True

    async def test_wakes_through_the_tailscale_device(self):
        pc = await self.add_pc(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        result = await self.plugin.wake_pc(pc["id"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["relay_name"], "home-router")
        self.relay.assert_awaited_once_with("nRouter", MAC)

    async def test_explains_why_without_a_tailscale_device(self):
        pc = await self.add_pc(hostname="GamingPC")
        result = await self.plugin.wake_pc(pc["id"])
        self.assertEqual(result, {"ok": False, "error": main.DIVERTED_MESSAGE})

    async def test_search_explains_why(self):
        with mock.patch.object(main.network, "local_networks", return_value=["net"]):
            result = await self.plugin.search_network()
        self.assertEqual(result, {"ok": False, "error": main.DIVERTED_MESSAGE})


class FindingTests(PluginTestCase):
    async def test_a_pc_found_here_is_saved_with_this_home_network(self):
        # So "away" works even for a PC that status checks can never see.
        found = FoundPc(ip="192.168.1.110", mac=MAC, hostname=None)
        with mock.patch.object(main.discovery, "find_pc", mock.AsyncMock(return_value=found)):
            await self.plugin.find_details("", "192.168.1.110")
        pc = await self.add_pc()
        self.assertEqual(self.plugin.store.get(pc["id"]).home_network, HOME)

    async def test_a_pc_found_on_another_network_is_not(self):
        found = FoundPc(ip="192.168.1.110", mac=MAC, hostname=None)
        with mock.patch.object(main.discovery, "find_pc", mock.AsyncMock(return_value=found)):
            await self.plugin.find_details("", "192.168.1.110")
        self.network_id = "AA:BB:CC:DD:EE:99"  # The Deck moved before saving.
        pc = await self.add_pc()
        self.assertIsNone(self.plugin.store.get(pc["id"]).home_network)

    async def test_find_details(self):
        found = FoundPc(ip="192.168.1.110", mac=MAC, hostname="GamingPC")
        with mock.patch.object(
            main.discovery, "find_pc", mock.AsyncMock(return_value=found)
        ) as find:
            result = await self.plugin.find_details("GamingPC.local", "")
        find.assert_awaited_once_with("GamingPC", None)
        self.assertEqual(
            result, {"ok": True, "ip": "192.168.1.110", "mac": MAC, "hostname": "GamingPC"}
        )

    async def test_find_details_needs_something_to_look_for(self):
        result = await self.plugin.find_details("", "")
        self.assertEqual(result["field"], "hostname")

    async def test_find_details_problem(self):
        error = discovery.FindError("hostname", "Couldn't find GamingPC on your network.")
        with mock.patch.object(main.discovery, "find_pc", mock.AsyncMock(side_effect=error)):
            result = await self.plugin.find_details("GamingPC", "")
        self.assertEqual(result, {"ok": False, "field": "hostname", "error": error.message})

    async def test_search_marks_pcs_already_saved(self):
        await self.add_pc(hostname="GamingPC")
        devices = [
            FoundDevice("192.168.1.110", MAC, "GamingPC", True),
            FoundDevice("192.168.1.40", "AA:BB:CC:DD:EE:40", "Phone", False),
        ]
        with (
            mock.patch.object(main.network, "local_networks", return_value=["net"]),
            mock.patch.object(main.discovery, "search", mock.AsyncMock(return_value=devices)),
        ):
            result = await self.plugin.search_network()
        self.assertEqual([d["saved"] for d in result["devices"]], [True, False])

    async def test_search_without_a_network(self):
        with mock.patch.object(main.network, "local_networks", return_value=[]):
            result = await self.plugin.search_network()
        self.assertFalse(result["ok"])

    async def test_tailscale_state(self):
        current = tailscale.parse_state(
            {
                "BackendState": "Running",
                "Peer": {
                    "k": {"ID": "nRouter", "HostName": "HOME-ROUTER", "OS": "linux", "Online": True}
                },
            }
        )
        with mock.patch.object(main.tailscale, "state", mock.AsyncMock(return_value=current)):
            result = await self.plugin.get_tailscale()
        self.assertEqual(
            result,
            {
                "installed": True,
                "connected": True,
                "needs_sign_in": False,
                "devices": [
                    {
                        "id": "nRouter",
                        "name": "HOME-ROUTER",
                        "os": "linux",
                        "online": True,
                    }
                ],
            },
        )

    async def test_tailscale_toggle(self):
        with mock.patch.object(
            main.tailscale, "set_running", mock.AsyncMock(return_value=STOPPED)
        ) as switch:
            self.assertEqual(
                await self.plugin.set_tailscale(False), {"ok": True, "connected": False}
            )
        switch.assert_awaited_once_with(False)

        error = tailscale.TailscaleError(tailscale.PERMISSION_MESSAGE)
        with mock.patch.object(main.tailscale, "set_running", mock.AsyncMock(side_effect=error)):
            result = await self.plugin.set_tailscale(True)
        self.assertEqual(result, {"ok": False, "error": tailscale.PERMISSION_MESSAGE})

        self.assertFalse((await self.plugin.set_tailscale("yes"))["ok"])


if __name__ == "__main__":
    unittest.main()
