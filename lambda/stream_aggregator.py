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
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_m * c


def _parse_iso_timestamp(ts: Any) -> Optional[datetime]:
    """Parse ISO-8601 timestamp string into timezone-aware UTC datetime."""
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _num_or_default(value: Any, default: float) -> float:
    """Convert optional numeric value safely without crashing on None."""
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
        return num if math.isfinite(num) else default
    except (ValueError, TypeError):
        return default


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
    _first_dt: Optional[datetime] = field(default=None, repr=False)
    _last_dt: Optional[datetime] = field(default=None, repr=False)
    _start_battery: Optional[float] = field(default=None, repr=False)
    _end_battery: Optional[float] = field(default=None, repr=False)
    last_lat: Optional[float] = None
    last_lon: Optional[float] = None
    flight_modes: List[str] = field(default_factory=list)

    def ingest(self, record: Dict[str, Any]) -> None:
        """Incorporate a single telemetry record into rolling metrics."""
        self.record_count += 1
        ts = record.get("timestamp")
        parsed_dt = _parse_iso_timestamp(ts)

        lat = _num_or_default(record.get("latitude"), 0.0)
        lon = _num_or_default(record.get("longitude"), 0.0)
        alt = _num_or_default(record.get("altitude_m"), 0.0)
        speed = _num_or_default(record.get("speed_kmh"), 0.0)
        battery = _num_or_default(record.get("battery_pct"), 100.0)
        flight_mode = str(record.get("flight_mode") or "AUTO")

        if self.first_timestamp is None:
            self.first_timestamp = ts
            self._first_dt = parsed_dt
            self._start_battery = battery
        elif parsed_dt is not None and (
            self._first_dt is None or parsed_dt < self._first_dt
        ):
            self.first_timestamp = ts
            self._first_dt = parsed_dt
            self._start_battery = battery

        if self.last_timestamp is None:
            self.last_timestamp = ts
            self._last_dt = parsed_dt
            self._end_battery = battery
        elif parsed_dt is None or (
            self._last_dt is not None and parsed_dt >= self._last_dt
        ):
            self.last_timestamp = ts
            if parsed_dt is not None:
                self._last_dt = parsed_dt
            self._end_battery = battery

        self.speeds.append(speed)
        self.altitudes.append(alt)
        self.batteries.append(battery)
        if flight_mode not in self.flight_modes:
            self.flight_modes.append(flight_mode)

        if record.get("has_anomaly") or record.get("anomalies"):
            self.anomalies_count += len(record.get("anomalies") or []) or 1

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

        start_bat = (
            self._start_battery
            if self._start_battery is not None
            else (self.batteries[0] if self.batteries else 100.0)
        )
        end_bat = (
            self._end_battery
            if self._end_battery is not None
            else (self.batteries[-1] if self.batteries else 100.0)
        )
        battery_drain = (
            max(0.0, start_bat - end_bat) if len(self.batteries) >= 2 else 0.0
        )

        # Calculate time span in seconds
        duration_sec = 0.0
        if self._first_dt is not None and self._last_dt is not None:
            duration_sec = max(0.0, (self._last_dt - self._first_dt).total_seconds())
        elif self.first_timestamp and self.last_timestamp:
            t0 = _parse_iso_timestamp(self.first_timestamp)
            t1 = _parse_iso_timestamp(self.last_timestamp)
            if t0 and t1:
                duration_sec = max(0.0, (t1 - t0).total_seconds())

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
                "start_pct": start_bat,
                "current_pct": end_bat,
                "drain_pct": round(battery_drain, 2),
            },
            "anomalies_detected": self.anomalies_count,
            "active_flight_modes": self.flight_modes,
        }


def aggregate_stream_records(
    records: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    Partition incoming records by drone_id, sort chronologically by timestamp,
    and compute window analytics summary.
    Returns mapping of {drone_id -> metric_summary_dict}.
    """
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        drone_id = str(record.get("drone_id") or "UNKNOWN")
        grouped.setdefault(drone_id, []).append(record)

    results: Dict[str, Dict[str, Any]] = {}
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    for drone_id, drone_records in grouped.items():
        ordered = sorted(
            drone_records,
            key=lambda r: _parse_iso_timestamp(r.get("timestamp")) or epoch,
        )
        metrics = DroneFlightMetrics(drone_id=drone_id)
        for rec in ordered:
            metrics.ingest(rec)
        results[drone_id] = metrics.to_dict()

    return results
