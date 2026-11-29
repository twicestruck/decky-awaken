import json
import os
import tempfile
import unittest

from deck_wol.storage import MAX_PCS, PcStore
from deck_wol.validation import ValidationError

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
            self.assertEqual(json.load(file)["version"], 1)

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
        with open(self.path + ".broken", encoding="utf-8") as file:
            self.assertEqual(file.read(), "{not json")

    def test_invalid_entries_are_skipped(self):
        os.makedirs(os.path.dirname(self.path))
        valid = {"id": "abc", **GAMING_PC}
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 1, "pcs": [valid, {"id": "def", "name": "Broken", "mac": "x"}]}, file
            )

        self.assertEqual([pc.id for pc in PcStore(self.path).all()], ["abc"])


if __name__ == "__main__":
    unittest.main()
