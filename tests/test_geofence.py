import os
import sys
import unittest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../lambda")))

from anomaly_detector import detect_anomalies  # noqa: E402
from telemetry_model import (  # noqa: E402
    check_geofence_containment,
    is_point_in_polygon,
    to_geojson_feature,
    validate_telemetry,
)


class TestGeofenceAndSpatial(unittest.TestCase):
    def setUp(self):
        # A simple square polygon around (10.0, 76.0) to (10.1, 76.1)
        self.polygon = [
            (10.0, 76.0),
            (10.1, 76.0),
            (10.1, 76.1),
            (10.0, 76.1),
        ]
        self.bbox = {
            "min_lat": 10.0,
            "max_lat": 10.1,
            "min_lon": 76.0,
            "max_lon": 76.1,
        }

    def test_point_in_polygon_inside(self):
        inside = is_point_in_polygon(10.05, 76.05, self.polygon)
        self.assertTrue(inside)

    def test_point_in_polygon_outside(self):
        outside = is_point_in_polygon(10.25, 76.05, self.polygon)
        self.assertFalse(outside)

    def test_point_on_polygon_boundary_edges(self):
        # Western vertical edge, southern horizontal edge, and corner vertex
        self.assertTrue(is_point_in_polygon(10.05, 76.0, self.polygon))
        self.assertTrue(is_point_in_polygon(10.0, 76.05, self.polygon))
        self.assertTrue(is_point_in_polygon(10.0, 76.0, self.polygon))
        # Degenerate polygon (< 3 vertices)
        self.assertFalse(is_point_in_polygon(10.0, 76.0, [(10.0, 76.0), (10.1, 76.1)]))

    def test_geofence_malformed_inputs(self):
        inverted_bbox = {
            "min_lat": 12.0,
            "max_lat": 10.0,
            "min_lon": 76.0,
            "max_lon": 77.0,
        }
        self.assertFalse(
            check_geofence_containment(11.0, 76.5, bounding_box=inverted_bbox)
        )
        self.assertFalse(
            check_geofence_containment(10.05, 76.05, geofence_polygon=[[10.0]])
        )
        self.assertFalse(
            check_geofence_containment(float("nan"), 76.05, bounding_box=self.bbox)
        )

    def test_check_geofence_containment_bbox(self):
        self.assertTrue(
            check_geofence_containment(10.05, 76.05, bounding_box=self.bbox)
        )
        self.assertFalse(
            check_geofence_containment(9.95, 76.05, bounding_box=self.bbox)
        )

    def test_geofence_breach_anomaly(self):
        breached_payload = {
            "altitude_m": 50.0,
            "speed_kmh": 30.0,
            "battery_pct": 80.0,
            "latitude": 10.35,  # outside bbox
            "longitude": 76.05,
        }
        anomalies = detect_anomalies(breached_payload, bounding_box=self.bbox)
        codes = [a["code"] for a in anomalies]
        self.assertIn("GEOFENCE_BREACH", codes)

    def test_to_geojson_feature(self):
        payload = {
            "drone_id": "DRONE-GEO",
            "timestamp": "2024-01-15T12:00:00Z",
            "latitude": 10.8505,
            "longitude": 76.2711,
            "altitude_m": 85.0,
            "speed_kmh": 40.0,
            "battery_pct": 90.0,
        }
        validated = validate_telemetry(payload)
        geojson = to_geojson_feature(validated)

        self.assertEqual(geojson["type"], "Feature")
        self.assertEqual(geojson["geometry"]["type"], "Point")
        self.assertEqual(
            geojson["geometry"]["coordinates"],
            [76.2711, 10.8505, 85.0],
        )
        self.assertEqual(geojson["properties"]["drone_id"], "DRONE-GEO")


if __name__ == "__main__":
    unittest.main()
