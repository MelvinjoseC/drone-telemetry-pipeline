import json
import os
import sys
import tempfile
import unittest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts")))

from flight_replay import FlightReplayer, load_flight_log  # noqa: E402


class TestFlightReplay(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ndjson_path = os.path.join(self.temp_dir.name, "test_flight.ndjson")
        self.records = [
            {
                "drone_id": "DRONE-TEST",
                "timestamp": "2024-01-15T10:00:00Z",
                "latitude": 10.85,
                "longitude": 76.27,
                "altitude_m": 45.0,
                "speed_kmh": 30.0,
                "battery_pct": 98.0,
            },
            {
                "drone_id": "DRONE-TEST",
                "timestamp": "2024-01-15T10:00:02Z",
                "latitude": 10.851,
                "longitude": 76.271,
                "altitude_m": 50.0,
                "speed_kmh": 35.0,
                "battery_pct": 97.5,
            },
        ]
        with open(self.ndjson_path, "w", encoding="utf-8") as f:
            for r in self.records:
                f.write(json.dumps(r) + "\n")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_load_flight_log_ndjson(self):
        loaded = load_flight_log(self.ndjson_path)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["drone_id"], "DRONE-TEST")

    def test_flight_replayer_dry_run(self):
        replayer = FlightReplayer(
            records=self.records,
            speed_multiplier=10.0,  # Fast replay
            restamp_time=True,
            dry_run=True,
        )
        summary = replayer.replay()
        self.assertEqual(summary["total_records"], 2)
        self.assertEqual(summary["sent"], 2)
        self.assertEqual(summary["errors"], 0)
        # Caller records must not be mutated when restamp_time=True
        self.assertEqual(self.records[0]["timestamp"], "2024-01-15T10:00:00Z")

    def test_load_flight_log_csv_and_types(self):
        csv_path = os.path.join(self.temp_dir.name, "test_flight.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write("drone_id,timestamp,latitude,longitude,altitude_m,has_anomaly\n")
            f.write("007,2024-01-15T10:00:00Z,10.85,76.27,45,false\n")

        loaded = load_flight_log(csv_path)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["drone_id"], "007")
        self.assertIsInstance(loaded[0]["drone_id"], str)
        self.assertEqual(loaded[0]["altitude_m"], 45)
        self.assertIs(loaded[0]["has_anomaly"], False)


if __name__ == "__main__":
    unittest.main()
