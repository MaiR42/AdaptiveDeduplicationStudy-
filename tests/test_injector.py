"""Minimal checks for the duplicate injector. Run: python -m unittest discover tests"""

import csv
import json
import tempfile
import unittest

from pathlib import Path

from src.data.duplicate_injector import inject_duplicates, load_scenario

RAW = Path("data/raw/linearroad-small.dat")
SCENARIOS = sorted(Path("scenarios").glob("S*.json"))


def read_trace(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


class InjectorTests(unittest.TestCase):

    def run_injector(self, scenario, seed=7):
        directory = tempfile.mkdtemp()
        output = Path(directory) / "trace.csv"
        manifest = inject_duplicates(
            str(RAW), str(output), seed=seed, scenario=scenario
        )
        return output, manifest

    def test_same_seed_same_trace(self):
        scenario = load_scenario("scenarios/S6.json")
        first, _ = self.run_injector(scenario, seed=11)
        second, _ = self.run_injector(scenario, seed=11)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_all_scenarios_are_consistent(self):
        for path in SCENARIOS:
            with self.subTest(scenario=path.name):
                scenario = load_scenario(str(path))
                output, manifest = self.run_injector(scenario)
                rows = read_trace(output)

                times = [int(row["arrival_time"]) for row in rows]
                self.assertEqual(times, sorted(times), "trace not ordered")

                first_arrival = {}
                duplicates = 0
                for row in rows:
                    source = row["source_event_id"]
                    if row["is_duplicate"] == "0":
                        self.assertNotIn(source, first_arrival)
                        first_arrival[source] = int(row["arrival_time"])
                    else:
                        duplicates += 1
                        self.assertIn(source, first_arrival,
                                      "copy before its original")
                        self.assertGreater(int(row["arrival_time"]),
                                           first_arrival[source])

                fraction = duplicates / manifest["total_original_events"]
                self.assertAlmostEqual(
                    fraction, scenario["duplicate_fraction"], delta=0.01
                )
                self.assertEqual(manifest["arrival_time_unit"], "us")

    def test_legacy_mode_matches_fixed_delay(self):
        directory = tempfile.mkdtemp()
        output = Path(directory) / "legacy.csv"
        inject_duplicates(str(RAW), str(output), duplicate_fraction=0.1,
                          delay_seconds=10, seed=42)
        rows = read_trace(output)
        arrival = {}
        for row in rows:
            if row["is_duplicate"] == "0":
                arrival[row["source_event_id"]] = int(row["arrival_time"])
            else:
                delay = int(row["arrival_time"]) - arrival[row["source_event_id"]]
                self.assertEqual(delay, 10_000_000)


if __name__ == "__main__":
    unittest.main()
