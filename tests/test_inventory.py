import json
import os
import tempfile
import unittest
from pathlib import Path

from patching.inventory import InventoryError, load_inventory

HERE = Path(__file__).resolve().parent.parent


def write(payload):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(payload, handle)
    handle.close()
    return handle.name


def base():
    return {
        "generated_at": "2026-12-26T00:00:00Z",
        "environment": "prod",
        "stages": [{"rank": 1, "name": "canary"}, {"rank": 2, "name": "wave-1"}],
        "instances": [
            {"name": "web-01", "group": "web", "stage": "canary", "last_checkin_days": 0.5, "critical_updates": 0, "reboot_pending_days": 0},
            {"name": "web-02", "group": "web", "stage": "wave-1", "last_checkin_days": 1.0, "critical_updates": 2, "reboot_pending_days": 1},
        ],
    }


class LoadTests(unittest.TestCase):
    def test_reads_the_sample(self):
        inventory = load_inventory(HERE / "samples" / "inventory.json")
        self.assertEqual(inventory.instance_count, 11)
        self.assertEqual(len(inventory.stages), 4)
        self.assertEqual(inventory.stages[0].name, "canary")
        self.assertEqual(inventory.stage_rank("wave-2"), 3)

    def test_reads_a_minimal_inventory(self):
        inventory = load_inventory(write(base()))
        self.assertEqual(inventory.instance_count, 2)
        self.assertEqual(inventory.instances[1].critical_updates, 2)
        self.assertTrue(inventory.instances[1].needs_work)

    def test_an_instance_with_no_work_is_not_marked(self):
        self.assertFalse(load_inventory(write(base())).instances[0].needs_work)

    def test_an_unknown_stage_rank_is_none(self):
        self.assertIsNone(load_inventory(write(base())).stage_rank("retired"))

    def test_a_missing_key_is_refused(self):
        payload = base()
        del payload["environment"]
        with self.assertRaisesRegex(InventoryError, "missing environment"):
            load_inventory(write(payload))

    def test_no_stages_is_refused(self):
        payload = base()
        payload["stages"] = []
        with self.assertRaisesRegex(InventoryError, "no lifecycle stages"):
            load_inventory(write(payload))

    def test_duplicate_ranks_are_refused(self):
        payload = base()
        payload["stages"][1]["rank"] = 1
        with self.assertRaisesRegex(InventoryError, "share rank"):
            load_inventory(write(payload))

    def test_duplicate_stage_names_are_refused(self):
        payload = base()
        payload["stages"][1]["name"] = "canary"
        with self.assertRaisesRegex(InventoryError, "appears twice"):
            load_inventory(write(payload))

    def test_an_instance_in_an_unknown_stage_is_refused(self):
        payload = base()
        payload["instances"][0]["stage"] = "ghost"
        with self.assertRaisesRegex(InventoryError, "unknown stage"):
            load_inventory(write(payload))

    def test_a_duplicate_instance_is_refused(self):
        payload = base()
        payload["instances"][1]["name"] = "web-01"
        with self.assertRaisesRegex(InventoryError, "appears twice"):
            load_inventory(write(payload))

    def test_a_negative_checkin_is_refused(self):
        payload = base()
        payload["instances"][0]["last_checkin_days"] = -1
        with self.assertRaisesRegex(InventoryError, "below 0"):
            load_inventory(write(payload))

    def test_no_instances_is_refused(self):
        payload = base()
        payload["instances"] = []
        with self.assertRaisesRegex(InventoryError, "no instances"):
            load_inventory(write(payload))


if __name__ == "__main__":
    unittest.main()
