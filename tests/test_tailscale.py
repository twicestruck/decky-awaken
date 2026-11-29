import asyncio
import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from unittest import mock

from awaken import tailscale

ROUTER_ID = "nRouter123CNTRL"
PC_ID = "nPc456CNTRL"


def status_json(peerapi_url="http://100.101.102.103:41641", router_online=True, state="Running"):
    return {
        "BackendState": state,
        "Self": {"ID": "nDeck", "HostName": "steamdeck"},
        "Peer": {
            "key1": {
                "ID": ROUTER_ID,
                "HostName": "HOME-ROUTER",
                "DNSName": "home-router.tail1234.ts.net.",
                "OS": "linux",
                "Online": router_online,
                "PeerAPIURL": ["http://[fd7a:115c:a1e0::1]:41641", peerapi_url],
            },
            "key2": {
                "ID": PC_ID,
                "HostName": "GamingPC",
                "DNSName": "gamingpc.tail1234.ts.net.",
                "OS": "windows",
                "Online": False,
                "PeerAPIURL": [],
            },
        },
    }


class ParseStateTests(unittest.TestCase):
    def test_lists_devices_online_first(self):
        state = tailscale.parse_state(status_json())
        self.assertTrue(state.running)
        self.assertEqual([d.name for d in state.devices], ["home-router", "gamingpc"])
        router, pc = state.devices
        self.assertEqual((router.id, router.os, router.online), (ROUTER_ID, "linux", True))
        self.assertEqual(router.peerapi_url, "http://100.101.102.103:41641")
        self.assertEqual((pc.os, pc.online, pc.peerapi_url), ("windows", False, None))
        self.assertEqual(state.device(PC_ID), pc)
        self.assertIsNone(state.device("nGone"))

    def test_states_that_are_not_connected(self):
        stopped = tailscale.parse_state(status_json(state="Stopped"))
        self.assertFalse(stopped.running)
        self.assertFalse(stopped.needs_sign_in)
        self.assertEqual(stopped.devices, ())
        self.assertTrue(tailscale.parse_state({"BackendState": "NeedsLogin"}).needs_sign_in)
        self.assertEqual(tailscale.parse_state("nonsense"), tailscale.State(installed=True))
        self.assertFalse(tailscale.parse_state("nonsense").known)


class FakeCli:
    """A stand-in `tailscale` command that keeps its connection state in a file.

    `status --json` prints the state; `up` and `down` change it, unless the
    test has made them fail, hang or do nothing. Every call is logged.
    """

    def __init__(self, test):
        directory = tempfile.TemporaryDirectory()
        test.addCleanup(directory.cleanup)
        self.dir = directory.name
        self.path = os.path.join(self.dir, "tailscale")
        self.set_state("Running")
        self.set_behaviour("normal")
        with open(self.path, "w") as script:
            script.write(
                f"""#!/bin/sh
dir="{self.dir}"
echo "$*" >> "$dir/calls"
behaviour=$(cat "$dir/behaviour")
case "$1" in
  status) cat "$dir/status.json" ;;
  up|down)
    case "$behaviour" in
      denied) echo "Access denied: prefs write access denied" >&2; exit 1 ;;
      broken) echo "something odd happened" >&2; exit 1 ;;
      hang) exec sleep 30 ;;
      ignore) exit 0 ;;
      expired) cp "$dir/signin.json" "$dir/status.json"; exec sleep 30 ;;
    esac
    if [ "$1" = up ]; then new=running; else new=stopped; fi
    cp "$dir/$new.json" "$dir/status.json" ;;
esac
"""
            )
        os.chmod(self.path, os.stat(self.path).st_mode | stat.S_IEXEC)
        for name, state in (
            ("running.json", "Running"),
            ("stopped.json", "Stopped"),
            ("signin.json", "NeedsLogin"),
        ):
            with open(os.path.join(self.dir, name), "w") as file:
                json.dump(status_json(state=state), file)
        patcher = mock.patch.object(tailscale, "find_cli", return_value=self.path)
        patcher.start()
        test.addCleanup(patcher.stop)

    def set_state(self, state):
        with open(os.path.join(self.dir, "status.json"), "w") as file:
            json.dump(status_json(state=state), file)

    def set_behaviour(self, behaviour):
        with open(os.path.join(self.dir, "behaviour"), "w") as file:
            file.write(behaviour)

    def calls(self):
        try:
            with open(os.path.join(self.dir, "calls")) as file:
                return [line.strip() for line in file if not line.startswith("status")]
        except FileNotFoundError:
            return []


class StateTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_the_state_from_the_tailscale_command(self):
        FakeCli(self)
        state = await tailscale.state()
        self.assertTrue(state.running)
        self.assertEqual(state.devices[0].id, ROUTER_ID)

    async def test_not_installed(self):
        with mock.patch.object(tailscale, "find_cli", return_value=None):
            self.assertEqual(await tailscale.state(), tailscale.State(installed=False))

    async def test_a_hung_command_means_installed_but_unknown(self):
        with (
            mock.patch.object(tailscale, "find_cli", return_value="/opt/tailscale/tailscale"),
            mock.patch.object(tailscale, "_run", mock.AsyncMock(side_effect=asyncio.TimeoutError)),
        ):
            self.assertEqual(await tailscale.state(), tailscale.State(installed=True))

    async def test_unreadable_output_means_installed_but_unknown(self):
        cli = FakeCli(self)
        with open(os.path.join(cli.dir, "status.json"), "w") as file:
            file.write("not json")
        self.assertEqual(await tailscale.state(), tailscale.State(installed=True))

    def test_finds_the_command_where_the_deck_installer_puts_it(self):
        with (
            mock.patch.object(tailscale.shutil, "which", return_value=None),
            mock.patch.object(
                tailscale.os, "access", side_effect=lambda p, _m: p == "/opt/tailscale/tailscale"
            ),
        ):
            self.assertEqual(tailscale.find_cli(), "/opt/tailscale/tailscale")


class SetRunningTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cli = FakeCli(self)
        for patcher in (
            mock.patch.object(tailscale, "SWITCH_TIMEOUT", 0.5),
            mock.patch.object(tailscale, "CONNECT_TIMEOUT", 0.3),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def test_turns_on_with_a_bare_up(self):
        self.cli.set_state("Stopped")
        state = await tailscale.set_running(True)
        self.assertTrue(state.running)
        self.assertEqual(self.cli.calls(), ["up"])  # No flags, so no settings change.

    async def test_turns_off_with_down(self):
        state = await tailscale.set_running(False)
        self.assertFalse(state.running)
        self.assertEqual(self.cli.calls(), ["down"])

    async def test_does_nothing_when_already_in_that_state(self):
        await tailscale.set_running(True)
        self.assertEqual(self.cli.calls(), [])

    async def test_never_starts_a_sign_in(self):
        self.cli.set_state("NeedsLogin")
        with self.assertRaisesRegex(tailscale.TailscaleError, "sign in again"):
            await tailscale.set_running(True)
        self.assertEqual(self.cli.calls(), [])

    async def test_permission_refused(self):
        self.cli.set_state("Stopped")
        self.cli.set_behaviour("denied")
        with self.assertRaisesRegex(tailscale.TailscaleError, "isn't allowed"):
            await tailscale.set_running(True)

    async def test_other_command_failures_are_explained(self):
        self.cli.set_state("Stopped")
        self.cli.set_behaviour("broken")
        with self.assertRaisesRegex(tailscale.TailscaleError, "something odd happened"):
            await tailscale.set_running(True)

    async def test_gives_up_if_it_never_connects(self):
        self.cli.set_state("Stopped")
        self.cli.set_behaviour("ignore")
        with self.assertRaisesRegex(tailscale.TailscaleError, "didn't connect"):
            await tailscale.set_running(True)

    async def test_an_expired_sign_in_shows_up_as_a_sign_in_problem(self):
        self.cli.set_state("Stopped")
        self.cli.set_behaviour("expired")  # `up` switches to NeedsLogin, then waits.
        with self.assertRaisesRegex(tailscale.TailscaleError, "sign in again"):
            await tailscale.set_running(True)

    async def test_turning_off_still_runs_while_it_is_connecting(self):
        # "Starting" isn't off: left alone, it would connect a moment later.
        self.cli.set_state("Starting")
        state = await tailscale.set_running(False)
        self.assertEqual(self.cli.calls(), ["down"])
        self.assertTrue(state.stopped)

    async def test_turning_off_still_runs_when_the_state_is_unknown(self):
        with mock.patch.object(
            tailscale, "state", mock.AsyncMock(return_value=tailscale.State(installed=True))
        ):
            await tailscale.set_running(False)
        self.assertEqual(self.cli.calls(), ["down"])

    async def test_gives_up_if_the_command_hangs(self):
        self.cli.set_state("Stopped")
        self.cli.set_behaviour("hang")
        with self.assertRaisesRegex(tailscale.TailscaleError, "too long"):
            await tailscale.set_running(True)

    async def test_not_installed(self):
        with (
            mock.patch.object(tailscale, "find_cli", return_value=None),
            self.assertRaisesRegex(tailscale.TailscaleError, "isn't installed"),
        ):
            await tailscale.set_running(True)


class FakePeerApi(BaseHTTPRequestHandler):
    """Plays the router's PeerAPI wake endpoint, or misbehaves on request."""

    reply_status = 200
    reply = "normal"  # Or "redirect", "huge", "cut-off".
    requests: ClassVar[list] = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        FakePeerApi.requests.append((self.path, urllib.parse.parse_qs(body)))
        if self.reply == "redirect":
            self.send_response(302)
            # Back to this same server, so following it would show up as a request.
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.reply in ("huge", "cut-off"):
            self.send_response(200)
            self.send_header("Content-Length", "100" if self.reply == "cut-off" else "200000")
            self.end_headers()
            self.wfile.write(b"{" if self.reply == "cut-off" else b" " * 200000)
            return
        if self.reply_status != 200:
            self.send_error(self.reply_status, "no WoL access")
            return
        payload = json.dumps({"SentTo": ["br-lan"], "Errors": None}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        # Only reached by following a redirect, which must never happen.
        FakePeerApi.requests.append((self.path, {}))
        payload = json.dumps({"SentTo": ["br-lan"], "Errors": None}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class WakeThroughTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakePeerApi.requests = []
        FakePeerApi.reply_status = 200
        FakePeerApi.reply = "normal"
        self.server = HTTPServer(("127.0.0.1", 0), FakePeerApi)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def use_state(self, **kwargs):
        current = tailscale.parse_state(status_json(peerapi_url=self.url, **kwargs))
        patcher = mock.patch.object(tailscale, "state", mock.AsyncMock(return_value=current))
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_asks_the_router_to_send_the_wake_signal(self):
        self.use_state()
        name = await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")
        self.assertEqual(name, "home-router")
        self.assertEqual(FakePeerApi.requests, [("/v0/wol", {"mac": ["0A:1B:2C:3D:4E:5F"]})])

    async def test_refused_request_explains_the_account_rule(self):
        self.use_state()
        FakePeerApi.reply_status = 403
        with self.assertRaisesRegex(tailscale.TailscaleError, "same Tailscale account"):
            await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")

    async def test_never_goes_through_a_proxy(self):
        self.use_state()
        unreachable_proxy = "http://127.0.0.1:9"
        with mock.patch.dict(
            os.environ,
            {"http_proxy": unreachable_proxy, "HTTP_PROXY": unreachable_proxy, "no_proxy": ""},
        ):
            self.assertEqual(
                await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F"), "home-router"
            )

    async def test_device_without_the_wake_feature(self):
        self.use_state()
        FakePeerApi.reply_status = 404
        with self.assertRaisesRegex(tailscale.TailscaleError, "Update Tailscale on it"):
            await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")

    async def test_offline_or_missing_device(self):
        self.use_state(router_online=False)
        with self.assertRaisesRegex(tailscale.TailscaleError, "offline"):
            await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")
        with self.assertRaisesRegex(tailscale.TailscaleError, "Choose it again"):
            await tailscale.wake_through("nGone", "0A:1B:2C:3D:4E:5F")

    async def test_misbehaving_replies_are_errors_not_crashes(self):
        self.use_state()
        for reply in ("redirect", "huge", "cut-off"):
            FakePeerApi.reply = reply
            with self.subTest(reply=reply), self.assertRaises(tailscale.TailscaleError):
                await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")
        self.assertEqual(len(FakePeerApi.requests), 3)  # The redirect was never followed.

    async def test_unreachable_device(self):
        self.use_state()
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaisesRegex(tailscale.TailscaleError, "Couldn't reach"):
            await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")

    async def test_tailscale_off_signed_out_or_missing_on_the_deck(self):
        cases = (
            (tailscale.State(installed=True, backend_state="Stopped"), "turned off"),
            (tailscale.State(installed=True, backend_state="NeedsLogin"), "sign in again"),
            (tailscale.State(installed=False), "isn't installed"),
            (tailscale.State(installed=True), "Couldn't read"),
            (tailscale.State(installed=True, backend_state="Starting"), "still connecting"),
        )
        for current, message in cases:
            with (
                self.subTest(message=message),
                mock.patch.object(tailscale, "state", mock.AsyncMock(return_value=current)),
                self.assertRaisesRegex(tailscale.TailscaleError, message),
            ):
                await tailscale.wake_through(ROUTER_ID, "0A:1B:2C:3D:4E:5F")


if __name__ == "__main__":
    unittest.main()
