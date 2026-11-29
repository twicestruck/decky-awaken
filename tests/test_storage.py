import glob
import json
import os
import tempfile
import unittest
from unittest import mock

from awaken.storage import MAX_PCS, PcStore
from awaken.validation import ValidationError

GAMING_PC = {"name": "Gaming PC", "mac": "1a-2b-3c-4d-5e-6f", "address": "192.168.1.20"}


class PcStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "settings", "settings.json")

    def test_starts_empty_without_a_settings_file(self):
        self.assertEqual(PcStore(self.path).all(), [])

    def test_saves_normalised_pc_and_reloads_it(self):
        pc = PcStore(self.path).save(GAMING_PC)

        self.assertEqual(pc.mac, "1A:2B:3C:4D:5E:6F")
        self.assertTrue(pc.id)
        self.assertEqual(PcStore(self.path).all(), [pc])
        with open(self.path, encoding="utf-8") as file:
            self.assertEqual(json.load(file)["version"], 2)

    def test_updates_existing_pc_in_place(self):
        store = PcStore(self.path)
        first = store.save(GAMING_PC)
        second = store.save({"name": "Office PC", "mac": "1A:2B:3C:4D:5E:70"})

        renamed = store.save({**first.to_dict(), "name": "Living room PC"})

        self.assertEqual(renamed.id, first.id)
        self.assertEqual([pc.name for pc in store.all()], ["Living room PC", "Office PC"])
        self.assertEqual(store.get(second.id), second)

    def test_unknown_id_creates_a_new_pc(self):
        pc = PcStore(self.path).save({**GAMING_PC, "id": "does-not-exist"})
        self.assertNotEqual(pc.id, "does-not-exist")

    def test_rejects_duplicate_names_and_macs(self):
        store = PcStore(self.path)
        store.save(GAMING_PC)

        with self.assertRaises(ValidationError) as caught:
            store.save({**GAMING_PC, "name": "gaming pc", "mac": "1A:2B:3C:4D:5E:70"})
        self.assertEqual(caught.exception.field, "name")

        with self.assertRaises(ValidationError) as caught:
            store.save({**GAMING_PC, "name": "Other PC"})
        self.assertEqual(caught.exception.field, "mac")

    def test_invalid_input_is_not_saved(self):
        store = PcStore(self.path)
        with self.assertRaises(ValidationError):
            store.save({"name": "Gaming PC", "mac": "nope"})
        self.assertEqual(store.all(), [])
        self.assertFalse(os.path.exists(self.path))

    def test_limits_number_of_pcs(self):
        store = PcStore(self.path)
        for index in range(MAX_PCS):
            store.save({"name": f"PC {index}", "mac": f"1A:2B:3C:4D:5E:{index:02X}"})
        with self.assertRaises(ValidationError):
            store.save({"name": "One too many", "mac": "1A:2B:3C:4D:5F:00"})

    def test_removes_pc(self):
        store = PcStore(self.path)
        pc = store.save(GAMING_PC)

        self.assertTrue(store.remove(pc.id))
        self.assertFalse(store.remove(pc.id))
        self.assertEqual(PcStore(self.path).all(), [])

    def test_unreadable_file_is_set_aside_not_lost(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as file:
            file.write("{not json")

        self.assertEqual(PcStore(self.path).all(), [])
        [backup] = glob.glob(self.path + ".*.broken")
        with open(backup, encoding="utf-8") as file:
            self.assertEqual(file.read(), "{not json")

    def test_a_failed_save_changes_nothing(self):
        store = PcStore(self.path)
        store.save(GAMING_PC)
        with open(self.path, encoding="utf-8") as file:
            before = file.read()

        with (
            mock.patch("awaken.storage.json.dump", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            store.save({"name": "Office PC", "mac": "0A:1B:2C:3D:4E:5F"})

        self.assertEqual([pc.name for pc in store.all()], ["Gaming PC"])
        with open(self.path, encoding="utf-8") as file:
            self.assertEqual(file.read(), before)  # The old file is untouched.

    def test_a_file_in_an_unexpected_format_is_set_aside(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump({"pcs": "not a list"}, file)
        self.assertEqual(PcStore(self.path).all(), [])
        self.assertEqual(len(glob.glob(self.path + ".*.broken")), 1)

    def test_invalid_entries_are_skipped(self):
        os.makedirs(os.path.dirname(self.path))
        valid = {"id": "abc", **GAMING_PC}
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 1, "pcs": [valid, {"id": "def", "name": "Broken", "mac": "x"}]}, file
            )

        store = PcStore(self.path)
        self.assertEqual([pc.id for pc in store.all()], ["abc"])
        # Saving would leave the invalid PC out, so a copy of the file is kept.
        store.learn("abc", last_ip="192.168.1.110")
        [backup] = glob.glob(self.path + ".*.broken")
        with open(backup, encoding="utf-8") as file:
            self.assertIn("Broken", file.read())

    def test_an_earlier_copy_is_never_replaced(self):
        os.makedirs(os.path.dirname(self.path))
        for content in ("{first", "{second"):
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(content)
            PcStore(self.path)
        self.assertEqual(len(glob.glob(self.path + ".*.broken")), 2)


class VersionTwoTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "settings.json")
        self.store = PcStore(self.path)

    def test_loads_version_one_settings(self):
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump({"version": 1, "pcs": [{"id": "abc", **GAMING_PC}]}, file)

        pc = PcStore(self.path).get("abc")

        self.assertEqual((pc.name, pc.address), ("Gaming PC", "192.168.1.20"))
        self.assertIsNone(pc.hostname)
        self.assertIsNone(pc.relay_id)

    def test_saves_device_name_and_relay(self):
        pc = self.store.save(
            {
                "name": "Gaming PC",
                "mac": "0A:1B:2C:3D:4E:5F",
                "hostname": "GamingPC.local",
                "relay_id": "nRouter123CNTRL",
                "relay_name": "home-router",
            }
        )
        self.assertEqual(
            (pc.hostname, pc.relay_id, pc.relay_name),
            ("GamingPC", "nRouter123CNTRL", "home-router"),
        )
        self.assertEqual(PcStore(self.path).get(pc.id), pc)

    def test_ignores_fields_from_newer_test_builds(self):
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 3, "pcs": [{"id": "abc", **GAMING_PC, "status_device_id": "nPc1"}]},
                file,
            )
        self.assertEqual(PcStore(self.path).get("abc").name, "Gaming PC")

    def test_learned_values_cannot_be_set_from_the_ui(self):
        pc = self.store.save(
            {**GAMING_PC, "last_ip": "10.0.0.9", "home_network": "AA:BB:CC:DD:EE:01"}
        )
        self.assertIsNone(pc.last_ip)
        self.assertIsNone(pc.home_network)

    def test_learning_writes_only_when_something_changes(self):
        pc = self.store.save(GAMING_PC)
        self.store.learn(pc.id, last_ip="192.168.1.20", home_network="aa:bb:cc:dd:ee:01")
        self.assertEqual(PcStore(self.path).get(pc.id).home_network, "AA:BB:CC:DD:EE:01")

        modified = os.path.getmtime(self.path)
        os.utime(self.path, (modified - 100, modified - 100))
        self.store.learn(pc.id, last_ip="192.168.1.20")
        self.assertEqual(os.path.getmtime(self.path), modified - 100)

    def test_editing_keeps_learned_values_unless_the_pc_changed(self):
        pc = self.store.save({**GAMING_PC, "hostname": "GamingPC"})
        self.store.learn(pc.id, last_ip="192.168.1.20", home_network="AA:BB:CC:DD:EE:01")

        renamed = self.store.save({**pc.to_dict(), "name": "Living room PC"})
        self.assertEqual(renamed.last_ip, "192.168.1.20")

        retargeted = self.store.save({**renamed.to_dict(), "hostname": "OtherPC"})
        self.assertIsNone(retargeted.last_ip)
        self.assertEqual(retargeted.home_network, "AA:BB:CC:DD:EE:01")


if __name__ == "__main__":
    unittest.main()
