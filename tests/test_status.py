import asyncio
import ipaddress
import os
import tempfile
import unittest
from unittest import mock

from awaken import mdns, status, tailscale
from awaken.probe import ProbeResult
from awaken.status import StatusMonitor
from awaken.storage import PcStore

MAC = "0A:1B:2C:3D:4E:5F"
HOME = "AA:BB:CC:DD:EE:01"  # The home router's MAC address.
HOTEL = "AA:BB:CC:DD:EE:99"


class StatusTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = PcStore(os.path.join(directory.name, "settings.json"))
        self.monitor = StatusMonitor(self.store)

        self.answers = {}  # What the PCs answer by name.
        self.probe_result = ProbeResult(online=False)
        self.network_id = HOME
        self.connected = True
        self.diverted = False  # A VPN takes the home network's traffic.

        async def resolve(names):
            return {
                mdns.normalize_name(n): self.answers[mdns.normalize_name(n)]
                for n in names
                if mdns.normalize_name(n) in self.answers
            }

        self.resolve = mock.AsyncMock(side_effect=resolve)
        self.confirm_mac = mock.AsyncMock(return_value=None)  # Who's at an address, by MAC.
        self.probe = mock.AsyncMock(side_effect=lambda ip: self.probe_result)
        for patcher in (
            mock.patch.object(status.mdns, "resolve", self.resolve),
            mock.patch.object(status.probe, "probe", self.probe),
            mock.patch.object(
                status.probe, "resolve_ipv4", mock.AsyncMock(side_effect=lambda a: a)
            ),
            mock.patch.object(
                status.network,
                "default_gateway",
                side_effect=lambda: object() if self.connected else None,
            ),
            mock.patch.object(
                status.network, "current_network_id", side_effect=lambda: self.network_id
            ),
            mock.patch.object(status, "CACHE_SECONDS", 0),
            mock.patch.object(status.probe, "confirm_mac", self.confirm_mac),
            mock.patch.object(
                status.network,
                "home_networks",
                return_value=[ipaddress.IPv4Network("192.168.1.0/24")],
            ),
            mock.patch.object(
                status.network, "traffic_diverted", side_effect=lambda: self.diverted
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, **fields):
        return self.store.save({"name": "Gaming PC", "mac": MAC, **fields})

    async def state(self, pc):
        return (await self.monitor.check())[pc.id]


class ByNameTests(StatusTestCase):
    async def test_answering_by_name_means_online_and_is_remembered(self):
        pc = self.add(hostname="GamingPC")
        self.answers["gamingpc"] = "192.168.1.110"

        self.assertEqual(await self.state(pc), {"state": "online"})
        learned = self.store.get(pc.id)
        self.assertEqual((learned.last_ip, learned.home_network), ("192.168.1.110", HOME))
        self.probe.assert_not_awaited()  # The slower address check isn't needed.

    async def test_two_missed_answers_in_a_row_mean_off(self):
        pc = self.add(hostname="GamingPC")
        self.answers["gamingpc"] = "192.168.1.110"
        await self.state(pc)

        del self.answers["gamingpc"]
        self.assertEqual(
            (await self.state(pc))["state"], "online"
        )  # One miss: could be a lost packet.
        self.assertEqual((await self.state(pc))["state"], "offline")
        self.probe.assert_not_awaited()

    async def test_an_answer_resets_the_missed_count(self):
        pc = self.add(hostname="GamingPC")
        self.answers["gamingpc"] = "192.168.1.110"
        await self.state(pc)
        del self.answers["gamingpc"]
        await self.state(pc)
        self.answers["gamingpc"] = "192.168.1.110"
        await self.state(pc)
        del self.answers["gamingpc"]
        self.assertEqual((await self.state(pc))["state"], "online")

    async def test_a_missed_answer_never_brings_back_an_old_away_status(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        self.assertEqual((await self.state(pc))["state"], "away")
        self.network_id = HOME  # Back home; the PC's first answer is lost.
        self.assertEqual((await self.state(pc))["state"], "offline")

    async def test_a_pc_known_to_answer_by_name_is_never_judged_by_address(self):
        # After a restart, a sleeping PC whose network card still answers for
        # its address must not show as online.
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, last_ip="192.168.1.110")
        self.probe_result = ProbeResult(online=True, mac=MAC)

        self.assertEqual(await self.state(pc), {"state": "offline"})
        self.probe.assert_not_awaited()

    async def test_last_address_now_used_by_another_device_is_not_the_pc(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, last_ip="192.168.1.110")
        self.resolve.side_effect = mdns.MdnsUnavailable(98, "in use")
        self.probe_result = ProbeResult(online=True, mac="11:22:33:44:55:66")
        self.assertEqual((await self.state(pc))["state"], "offline")

    async def test_name_only_pc_never_seen_is_offline(self):
        pc = self.add(hostname="GamingPC")
        self.assertEqual(await self.state(pc), {"state": "offline"})

    async def test_lookups_for_several_pcs_are_sent_together(self):
        self.add(hostname="GamingPC")
        self.store.save({"name": "Office PC", "mac": "0A:1B:2C:3D:4E:60", "hostname": "office"})
        await self.monitor.check()
        self.resolve.assert_awaited_once()
        self.assertEqual(sorted(self.resolve.await_args.args[0]), ["GamingPC", "office"])

    async def test_falls_back_when_name_lookups_are_unavailable(self):
        pc = self.add(hostname="GamingPC", address="192.168.1.110")
        self.resolve.side_effect = mdns.MdnsUnavailable(98, "in use")
        self.probe_result = ProbeResult(online=True, mac=MAC)
        self.assertEqual(await self.state(pc), {"state": "online"})


class ByAddressTests(StatusTestCase):
    async def test_fixed_address(self):
        pc = self.add(address="192.168.1.110")
        self.probe_result = ProbeResult(online=True, mac=MAC)
        self.assertEqual(await self.state(pc), {"state": "online"})
        self.assertEqual(self.store.get(pc.id).home_network, HOME)

        self.probe_result = ProbeResult(online=False)
        self.assertEqual(await self.state(pc), {"state": "offline"})

    async def test_warns_when_another_device_answers_at_a_fixed_address(self):
        pc = self.add(address="192.168.1.110")
        self.probe_result = ProbeResult(online=True, mac="11:22:33:44:55:66")
        self.assertEqual(await self.state(pc), {"state": "online", "mac_mismatch": True})

    async def test_nothing_to_check(self):
        pc = self.add()
        self.assertEqual(await self.state(pc), {"state": "unknown", "reason": "no_address"})


class NetworkTests(StatusTestCase):
    async def test_no_network(self):
        pc = self.add(hostname="GamingPC")
        self.connected = False
        self.assertEqual(await self.state(pc), {"state": "no_network"})

    async def test_a_vpn_taking_the_traffic_is_reported_instead_of_offline(self):
        pc = self.add(hostname="GamingPC", address="192.168.1.110")
        self.diverted = True
        self.assertEqual(await self.state(pc), {"state": "no_network", "reason": "diverted"})
        # Nothing is sent, since it would only go into the VPN.
        self.resolve.assert_not_awaited()
        self.probe.assert_not_awaited()

    async def test_a_vpn_doesnt_hide_being_away(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        self.diverted = True
        self.assertEqual(await self.state(pc), {"state": "away"})

    async def test_an_unknown_network_is_never_away(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.assertFalse(self.monitor.is_away(self.store.get(pc.id), None))
        self.assertFalse(self.monitor.is_away(self.store.get(pc.id), HOME))
        self.assertTrue(self.monitor.is_away(self.store.get(pc.id), HOTEL))

    async def test_away_from_home_stops_checking(self):
        pc = self.add(hostname="GamingPC", address="192.168.1.110")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL

        with mock.patch.object(status.time, "monotonic", return_value=1000.0):
            self.assertEqual(await self.state(pc), {"state": "away"})
            self.resolve.reset_mock()
            self.assertEqual(await self.state(pc), {"state": "away"})
        # The name is only asked again after a while, and the address never.
        self.resolve.assert_not_awaited()
        self.probe.assert_not_awaited()

    async def test_new_home_router_is_learned_when_the_pc_answers(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL  # Same home, new router.
        self.answers["gamingpc"] = "192.168.1.110"
        self.confirm_mac.return_value = MAC

        self.assertEqual(await self.state(pc), {"state": "online"})
        self.assertEqual(self.store.get(pc.id).home_network, HOTEL)

    async def test_another_device_with_the_same_name_elsewhere_is_not_the_pc(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        self.answers["gamingpc"] = "10.0.0.7"
        self.confirm_mac.return_value = "11:22:33:44:55:66"

        self.assertEqual(await self.state(pc), {"state": "away"})
        self.assertEqual(self.store.get(pc.id).home_network, HOME)

    async def test_pc_saved_by_address_is_found_again_after_a_router_change(self):
        pc = self.add(address="192.168.1.110")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL  # Same home, new router.
        self.confirm_mac.return_value = MAC

        self.assertEqual(await self.state(pc), {"state": "online"})
        self.assertEqual(self.store.get(pc.id).home_network, HOTEL)
        self.confirm_mac.assert_awaited_once_with("192.168.1.110")

    async def test_found_again_on_a_network_bigger_than_a_search(self):
        pc = self.add(address="192.168.5.12")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        self.confirm_mac.return_value = MAC
        with mock.patch.object(
            status.network, "home_networks", return_value=[ipaddress.IPv4Network("192.168.4.0/22")]
        ):
            self.assertEqual(await self.state(pc), {"state": "online"})

    async def test_addresses_elsewhere_are_never_checked_while_away(self):
        pc = self.add(address="172.16.5.9")  # Not on any network the Deck is connected to.
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL

        self.assertEqual(await self.state(pc), {"state": "away"})
        self.confirm_mac.assert_not_awaited()
        self.probe.assert_not_awaited()

    async def test_keeps_looking_for_a_while_after_a_wake(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        await self.state(pc)  # Uses up the regular lookup.
        self.resolve.reset_mock()

        self.monitor.look_for_soon(pc.id)
        await self.state(pc)
        await self.state(pc)
        self.assertEqual(self.resolve.await_count, 2)

    async def test_an_edit_during_a_check_is_not_overwritten(self):
        pc = self.add(hostname="GamingPC")

        async def answer_then_edit(names):
            # While this check runs, the user renames the PC's device name.
            self.store.save({**pc.to_dict(), "hostname": "OtherPC"})
            self.monitor.forget(pc.id)
            return {"gamingpc": "192.168.1.110"}

        self.resolve.side_effect = answer_then_edit
        await self.monitor.check()

        edited = self.store.get(pc.id)
        self.assertEqual(edited.hostname, "OtherPC")
        self.assertIsNone(edited.last_ip)  # Not the old name's address.

    async def test_look_for_soon_asks_again_right_away(self):
        pc = self.add(hostname="GamingPC")
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        await self.state(pc)
        self.resolve.reset_mock()

        self.monitor.look_for_soon(pc.id)
        await self.state(pc)
        self.resolve.assert_awaited_once()


class SharingTests(StatusTestCase):
    async def test_checks_never_run_at_the_same_time(self):
        pc = self.add(hostname="GamingPC")
        running, most = 0, 0

        async def slow_resolve(names):
            nonlocal running, most
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.01)
            running -= 1
            return {}

        self.resolve.side_effect = slow_resolve
        await asyncio.gather(self.state(pc), self.state(pc), self.state(pc))
        self.assertEqual(most, 1)

    async def test_a_check_started_before_a_change_is_not_reused(self):
        pc = self.add(hostname="GamingPC")
        release = asyncio.Event()

        async def waiting_resolve(names):
            await release.wait()
            return {"gamingpc": "192.168.1.110"}

        self.resolve.side_effect = waiting_resolve
        with mock.patch.object(status, "CACHE_SECONDS", 60):
            first = asyncio.ensure_future(self.state(pc))
            await asyncio.sleep(0)
            self.monitor.forget(pc.id)  # Edited while the check runs.
            release.set()
            await first
            self.resolve.reset_mock()
            await self.state(pc)
        self.resolve.assert_awaited_once()  # Asked again, not the old answer.

    async def test_checks_close_together_share_a_result(self):
        self.add(hostname="GamingPC")
        with mock.patch.object(status, "CACHE_SECONDS", 60):
            await self.monitor.check()
            await self.monitor.check()
        self.resolve.assert_awaited_once()

    async def test_forgetting_a_pc_starts_fresh(self):
        pc = self.add(hostname="GamingPC")
        self.answers["gamingpc"] = "192.168.1.110"
        await self.state(pc)
        self.monitor.forget(pc.id)
        del self.answers["gamingpc"]
        # Without the remembered "online", one missing answer already means off.
        self.assertEqual((await self.state(pc))["state"], "offline")


def tailnet(pc_online=True, router_online=True, state="Running"):
    if state != "Running":
        return tailscale.State(installed=True, backend_state=state)
    device = lambda id_, name, online: tailscale.Device(id_, name, "linux", online, None)  # noqa: E731
    return tailscale.State(
        installed=True,
        backend_state="Running",
        devices=(
            device("nPc", "gamingpc", pc_online),
            device("nRouter", "home-router", router_online),
        ),
    )


class AwayFromHomeTailscaleTests(StatusTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.tailnet = tailnet()
        self.state = mock.AsyncMock(side_effect=lambda: self.tailnet)
        patcher = mock.patch.object(status.tailscale, "state", self.state)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_away(self, **fields):
        pc = self.add(hostname="GamingPC", **fields)
        self.store.learn(pc.id, home_network=HOME)
        self.network_id = HOTEL
        return pc

    async def test_reports_whether_the_device_that_wakes_it_is_online(self):
        pc = self.add_away(relay_id="nRouter", relay_name="home-router")
        self.assertEqual(await self.state_of(pc), {"state": "away", "relay_online": True})

        self.tailnet = tailnet(router_online=False)
        self.assertEqual(await self.state_of(pc), {"state": "away", "relay_online": False})

    async def test_tailscale_off_or_signed_out_on_the_deck(self):
        pc = self.add_away(relay_id="nRouter", relay_name="home-router")
        self.tailnet = tailnet(state="Stopped")
        self.assertEqual(await self.state_of(pc), {"state": "away", "reason": "tailscale_off"})
        self.tailnet = tailnet(state="NeedsLogin")
        self.assertEqual(await self.state_of(pc), {"state": "away", "reason": "tailscale_sign_in"})

    async def test_unreadable_or_connecting_tailscale_promises_nothing(self):
        # Waking only turns Tailscale on when it's really off.
        pc = self.add_away(relay_id="nRouter", relay_name="home-router")
        for current in (tailscale.State(installed=True), tailnet(state="Starting")):
            self.tailnet = current
            with self.subTest(state=current.backend_state):
                self.assertEqual(await self.state_of(pc), {"state": "away"})

    async def test_tailscale_missing_or_wake_device_gone(self):
        pc = self.add_away(relay_id="nRouter", relay_name="home-router")
        self.tailnet = tailscale.State(installed=False)
        self.assertEqual(await self.state_of(pc), {"state": "away", "reason": "tailscale_missing"})

        self.tailnet = tailnet()
        pc = self.store.save({**pc.to_dict(), "relay_id": "nGone", "relay_name": "old-router"})
        self.assertEqual(
            await self.state_of(pc),
            {"state": "away", "relay_online": False, "relay_missing": True},
        )

    async def test_without_a_device_to_wake_through_tailscale_is_not_asked(self):
        pc = self.add_away()
        self.assertEqual(await self.state_of(pc), {"state": "away"})
        self.state.assert_not_awaited()

    async def test_at_home_tailscale_is_not_used(self):
        pc = self.add(hostname="GamingPC", relay_id="nRouter", relay_name="home-router")
        self.answers["gamingpc"] = "192.168.1.110"
        self.assertEqual(await self.state_of(pc), {"state": "online"})
        self.state.assert_not_awaited()

    async def state_of(self, pc):
        return (await self.monitor.check())[pc.id]


if __name__ == "__main__":
    unittest.main()
