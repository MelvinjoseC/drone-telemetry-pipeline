import os
import sys
import unittest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../lambda")))

from stream_aggregator import (  # noqa: E402
    DroneFlightMetrics,
    aggregate_stream_records,
    haversine_distance,
)


class TestStreamAggregator(unittest.TestCase):
    def test_haversine_distance(self):
        # Known coordinates ~111km apart per degree latitude
        dist = haversine_distance(0.0, 0.0, 1.0, 0.0)
        self.assertAlmostEqual(dist, 111195.0, delta=1000.0)

    def test_drone_flight_metrics_ingest(self):
        metrics = DroneFlightMetrics(drone_id="DRONE-01")
        record1 = {
            "drone_id": "DRONE-01",
            "timestamp": "2024-01-15T10:00:00Z",
            "latitude": 10.0,
            "longitude": 76.0,
            "altitude_m": 50.0,
            "speed_kmh": 30.0,
            "battery_pct": 90.0,
            "flight_mode": "AUTO",
        }
        record2 = {
            "drone_id": "DRONE-01",
            "timestamp": "2024-01-15T10:01:00Z",
            "latitude": 10.005,
            "longitude": 76.005,
            "altitude_m": 80.0,
            "speed_kmh": 40.0,
            "battery_pct": 88.0,
            "flight_mode": "AUTO",
        }

        metrics.ingest(record1)
        metrics.ingest(record2)

        summary = metrics.to_dict()
        self.assertEqual(summary["record_count"], 2)
        self.assertEqual(summary["duration_seconds"], 60.0)
        self.assertGreater(summary["distance_flown_meters"], 0.0)
        self.assertEqual(summary["speed_kmh"]["avg"], 35.0)
        self.assertEqual(summary["speed_kmh"]["max"], 40.0)
        self.assertEqual(summary["altitude_m"]["min"], 50.0)
        self.assertEqual(summary["altitude_m"]["max"], 80.0)
        self.assertEqual(summary["battery"]["drain_pct"], 2.0)

    def test_aggregate_stream_records_multiple_drones(self):
        records = [
            {
                "drone_id": "DRONE-A",
                "timestamp": "2024-01-15T10:00:00Z",
                "latitude": 10.0,
                "longitude": 76.0,
                "altitude_m": 50.0,
                "speed_kmh": 30.0,
                "battery_pct": 95.0,
            },
            {
                "drone_id": "DRONE-B",
                "timestamp": "2024-01-15T10:00:00Z",
                "latitude": 12.0,
                "longitude": 77.0,
                "altitude_m": 60.0,
                "speed_kmh": 45.0,
                "battery_pct": 80.0,
            },
        ]
        results = aggregate_stream_records(records)
        self.assertIn("DRONE-A", results)
        self.assertIn("DRONE-B", results)
        self.assertEqual(results["DRONE-A"]["record_count"], 1)
        self.assertEqual(results["DRONE-B"]["record_count"], 1)

    def test_antipodal_haversine_and_out_of_order_aggregation(self):
        # Antipodal points should not raise math domain error
        dist = haversine_distance(0.0, 0.0, 0.0, 180.0)
        self.assertGreater(dist, 20_000_000.0)

        out_of_order = [
            {
                "drone_id": "DRONE-Z",
                "timestamp": "2024-01-15T10:02:00Z",
                "latitude": 10.005,
                "longitude": 76.005,
                "altitude_m": None,
                "speed_kmh": 40.0,
                "battery_pct": 85.0,
            },
            {
                "drone_id": "DRONE-Z",
                "timestamp": "2024-01-15T10:00:00Z",
                "latitude": 10.0,
                "longitude": 76.0,
                "altitude_m": 50.0,
                "speed_kmh": 30.0,
                "battery_pct": 90.0,
            },
        ]
        summary = aggregate_stream_records(out_of_order)["DRONE-Z"]
        self.assertEqual(summary["duration_seconds"], 120.0)
        self.assertEqual(summary["battery"]["start_pct"], 90.0)
        self.assertEqual(summary["battery"]["current_pct"], 85.0)
        self.assertEqual(summary["battery"]["drain_pct"], 5.0)


if __name__ == "__main__":
    unittest.main()
