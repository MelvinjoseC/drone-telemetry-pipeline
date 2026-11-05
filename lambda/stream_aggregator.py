"""
stream_aggregator.py
────────────────────────────────────────────────────────
Stream Aggregator & Rolling Flight Window Analytics.

Computes real-time streaming metrics across sliding windows
for each drone in flight:
- Trajectory distance accumulated (Haversine formula)
- Speed kinematics (average, max ground speed)
- Altitude envelop (min, max, average)
- Energy consumption rate (% battery consumed per minute)
- Safety anomaly frequency

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance in meters between two coordinates."""
    earth_radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_m * c


@dataclass
class DroneFlightMetrics:
    drone_id: str
    record_count: int = 0
    total_distance_m: float = 0.0
    speeds: List[float] = field(default_factory=list)
    altitudes: List[float] = field(default_factory=list)
    batteries: List[float] = field(default_factory=list)
    anomalies_count: int = 0
    first_timestamp: Optional[str] = None
    last_timestamp: Optional[str] = None
    last_lat: Optional[float] = None
    last_lon: Optional[float] = None
    flight_modes: List[str] = field(default_factory=list)

    def ingest(self, record: Dict[str, Any]) -> None:
        """Incorporate a single telemetry record into rolling metrics."""
        self.record_count += 1
        ts = record.get("timestamp")
        if self.first_timestamp is None:
            self.first_timestamp = ts
        self.last_timestamp = ts

        lat = float(record.get("latitude", 0.0))
        lon = float(record.get("longitude", 0.0))
        alt = float(record.get("altitude_m", 0.0))
        speed = float(record.get("speed_kmh", 0.0))
        battery = float(record.get("battery_pct", 100.0))
        flight_mode = str(record.get("flight_mode", "AUTO"))

        self.speeds.append(speed)
        self.altitudes.append(alt)
        self.batteries.append(battery)
        if flight_mode not in self.flight_modes:
            self.flight_modes.append(flight_mode)

        if record.get("has_anomaly") or record.get("anomalies"):
            self.anomalies_count += len(record.get("anomalies", [])) or 1

        if self.last_lat is not None and self.last_lon is not None:
            dist = haversine_distance(self.last_lat, self.last_lon, lat, lon)
            self.total_distance_m += dist

        self.last_lat = lat
        self.last_lon = lon

    def to_dict(self) -> Dict[str, Any]:
        """Summarize window metrics as JSON-serializable dictionary."""
        avg_speed = sum(self.speeds) / len(self.speeds) if self.speeds else 0.0
        max_speed = max(self.speeds) if self.speeds else 0.0
        min_alt = min(self.altitudes) if self.altitudes else 0.0
        max_alt = max(self.altitudes) if self.altitudes else 0.0
        avg_alt = sum(self.altitudes) / len(self.altitudes) if self.altitudes else 0.0

        battery_drain = 0.0
        if len(self.batteries) >= 2:
            battery_drain = max(0.0, self.batteries[0] - self.batteries[-1])

        # Calculate time span in seconds
        duration_sec = 0.0
        if self.first_timestamp and self.last_timestamp:
            try:
                t0 = datetime.fromisoformat(self.first_timestamp.replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(self.last_timestamp.replace("Z", "+00:00"))
                duration_sec = max(0.0, (t1 - t0).total_seconds())
            except Exception:
                pass

        return {
            "drone_id": self.drone_id,
            "window_generated_at": datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "record_count": self.record_count,
            "duration_seconds": round(duration_sec, 1),
            "distance_flown_meters": round(self.total_distance_m, 2),
            "speed_kmh": {
                "avg": round(avg_speed, 2),
                "max": round(max_speed, 2),
            },
            "altitude_m": {
                "min": round(min_alt, 2),
                "max": round(max_alt, 2),
                "avg": round(avg_alt, 2),
            },
            "battery": {
                "start_pct": self.batteries[0] if self.batteries else 100.0,
                "current_pct": self.batteries[-1] if self.batteries else 100.0,
                "drain_pct": round(battery_drain, 2),
            },
            "anomalies_detected": self.anomalies_count,
            "active_flight_modes": self.flight_modes,
        }


def aggregate_stream_records(
    records: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    Partition incoming records by drone_id and compute window analytics summary.
    Returns mapping of {drone_id -> metric_summary_dict}.
    """
    aggregators: Dict[str, DroneFlightMetrics] = {}

    for record in records:
        drone_id = record.get("drone_id", "UNKNOWN")
        if drone_id not in aggregators:
            aggregators[drone_id] = DroneFlightMetrics(drone_id=drone_id)
        aggregators[drone_id].ingest(record)

    return {d_id: agg.to_dict() for d_id, agg in aggregators.items()}
