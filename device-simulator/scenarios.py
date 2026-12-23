"""
scenarios.py
────────────────────────────────────────────────────────
Flight scenarios and waypoint navigation engine for drone
telemetry simulation.

Provides realistic flight profiles:
- Perimeter Patrol (surveillance / boundary inspection)
- Point-to-point Delivery (transit, cargo drop, RTL)
- Lawnmower Inspection (photogrammetry / solar farm grid)
- Emergency Return-to-Launch (failsafe response)

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import math
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class Waypoint:
    lat: float
    lon: float
    altitude_m: float
    speed_kmh: float
    hover_seconds: float = 0.0


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth in meters.
    """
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


def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate initial compass bearing from start to destination in degrees (0 - 360).
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_lambda = math.radians(lon2 - lon1)

    x = math.sin(delta_lambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - (
        math.sin(phi1) * math.cos(phi2) * math.cos(delta_lambda)
    )
    initial_bearing = math.atan2(x, y)
    bearing_deg = (math.degrees(initial_bearing) + 360.0) % 360.0
    return round(bearing_deg, 1)


class WaypointNavigator:
    """
    Sequences a drone through an ordered list of waypoints.
    Updates GPS coordinates, altitude, heading, and speed on each step.
    """

    def __init__(self, waypoints: List[Waypoint]):
        if not waypoints:
            raise ValueError("Waypoints list cannot be empty.")
        self.waypoints = waypoints
        self.current_idx = 0
        self.is_completed = False
        self._hover_remaining = 0.0

    def step(
        self,
        current_lat: float,
        current_lon: float,
        current_alt: float,
        interval_seconds: float,
    ) -> Tuple[float, float, float, float, float, bool]:
        """
        Advance position towards current target waypoint.

        Returns (new_lat, new_lon, new_alt, new_speed, new_heading, reached_destination).
        """
        if self.is_completed:
            target = self.waypoints[-1]
            return (
                target.lat,
                target.lon,
                target.altitude_m,
                0.0,
                0.0,
                True,
            )

        dt_sec = max(0.1, float(interval_seconds))
        target = self.waypoints[self.current_idx]

        # Handle active hover dwell at waypoint before advancing
        if self._hover_remaining > 0.0:
            self._hover_remaining = max(0.0, self._hover_remaining - dt_sec)
            if self._hover_remaining == 0.0:
                self.current_idx += 1
                if self.current_idx >= len(self.waypoints):
                    self.is_completed = True
            return (
                target.lat,
                target.lon,
                target.altitude_m,
                0.0,
                0.0,
                self.is_completed,
            )

        dist_to_target = haversine_distance(
            current_lat, current_lon, target.lat, target.lon
        )
        bearing = calculate_bearing(current_lat, current_lon, target.lat, target.lon)

        speed_ms = (target.speed_kmh * 1000.0) / 3600.0
        step_dist = speed_ms * dt_sec
        max_alt_step = 3.0 * dt_sec

        # Climb / descend towards target altitude
        alt_diff = target.altitude_m - current_alt
        alt_step = min(abs(alt_diff), max_alt_step) * (1 if alt_diff >= 0 else -1)
        new_alt = max(0.0, current_alt + alt_step)

        # Check if waypoint horizontal position reached
        if dist_to_target <= step_dist or dist_to_target < 2.0:
            new_lat = target.lat
            new_lon = target.lon
            # Wait for vertical altitude convergence before marking waypoint reached
            if abs(target.altitude_m - new_alt) > 0.5:
                return (
                    new_lat,
                    new_lon,
                    new_alt,
                    target.speed_kmh,
                    bearing,
                    False,
                )

            new_alt = target.altitude_m
            if target.hover_seconds > 0.0:
                self._hover_remaining = target.hover_seconds
                return (
                    new_lat,
                    new_lon,
                    new_alt,
                    0.0,
                    bearing,
                    False,
                )

            self.current_idx += 1
            if self.current_idx >= len(self.waypoints):
                self.is_completed = True
            return (
                new_lat,
                new_lon,
                new_alt,
                target.speed_kmh,
                bearing,
                self.is_completed,
            )

        # Move intermediate distance along bearing
        rad_bearing = math.radians(bearing)
        cos_lat = max(1e-6, math.cos(math.radians(current_lat)))
        delta_lat = (step_dist * math.cos(rad_bearing)) / 111320.0
        delta_lon = (step_dist * math.sin(rad_bearing)) / (111320.0 * cos_lat)

        new_lat = current_lat + delta_lat
        new_lon = current_lon + delta_lon

        return (
            new_lat,
            new_lon,
            new_alt,
            target.speed_kmh,
            bearing,
            False,
        )


def build_perimeter_patrol(start_lat: float, start_lon: float) -> List[Waypoint]:
    """Build a rectangular perimeter inspection path."""
    return [
        Waypoint(start_lat, start_lon, altitude_m=30.0, speed_kmh=15.0),
        Waypoint(start_lat + 0.003, start_lon, altitude_m=60.0, speed_kmh=35.0),
        Waypoint(
            start_lat + 0.003,
            start_lon + 0.004,
            altitude_m=60.0,
            speed_kmh=40.0,
        ),
        Waypoint(start_lat, start_lon + 0.004, altitude_m=50.0, speed_kmh=35.0),
        Waypoint(start_lat, start_lon, altitude_m=10.0, speed_kmh=15.0),
        Waypoint(start_lat, start_lon, altitude_m=0.0, speed_kmh=0.0),
    ]


def build_delivery_mission(start_lat: float, start_lon: float) -> List[Waypoint]:
    """Build a point-to-point delivery and return mission."""
    dest_lat = start_lat + 0.008
    dest_lon = start_lon + 0.006
    return [
        Waypoint(start_lat, start_lon, altitude_m=20.0, speed_kmh=10.0),
        Waypoint(
            start_lat + 0.002,
            start_lon + 0.001,
            altitude_m=80.0,
            speed_kmh=50.0,
        ),
        Waypoint(dest_lat, dest_lon, altitude_m=80.0, speed_kmh=55.0),
        Waypoint(dest_lat, dest_lon, altitude_m=2.0, speed_kmh=5.0),  # Dropoff
        Waypoint(dest_lat, dest_lon, altitude_m=80.0, speed_kmh=40.0),  # Ascend
        Waypoint(start_lat, start_lon, altitude_m=60.0, speed_kmh=50.0),  # RTL
        Waypoint(start_lat, start_lon, altitude_m=0.0, speed_kmh=0.0),  # Touchdown
    ]


def build_inspection_survey(
    start_lat: float,
    start_lon: float,
    rows: int = 3,
    length_deg: float = 0.003,
    spacing_deg: float = 0.001,
    altitude_m: float = 45.0,
) -> List[Waypoint]:
    """
    Build a serpentine / lawnmower photogrammetry survey grid.
    Commonly used for solar farm, civil infrastructure, and pipeline inspections.
    """
    waypoints = [Waypoint(start_lat, start_lon, altitude_m=altitude_m, speed_kmh=20.0)]
    for r in range(rows):
        lat_offset = r * spacing_deg
        if r % 2 == 0:
            waypoints.append(
                Waypoint(
                    start_lat + lat_offset,
                    start_lon + length_deg,
                    altitude_m=altitude_m,
                    speed_kmh=28.0,
                )
            )
        else:
            waypoints.append(
                Waypoint(
                    start_lat + lat_offset,
                    start_lon,
                    altitude_m=altitude_m,
                    speed_kmh=28.0,
                )
            )
    # Final return to base
    waypoints.append(Waypoint(start_lat, start_lon, altitude_m=10.0, speed_kmh=20.0))
    waypoints.append(Waypoint(start_lat, start_lon, altitude_m=0.0, speed_kmh=0.0))
    return waypoints


def build_emergency_rtl(
    current_lat: float,
    current_lon: float,
    home_lat: float,
    home_lon: float,
    safe_transit_alt: float = 50.0,
) -> List[Waypoint]:
    """
    Build immediate failsafe Return-To-Launch mission.
    Climbs to clear ground obstacles, transits directly home, and lands.
    """
    return [
        Waypoint(current_lat, current_lon, altitude_m=safe_transit_alt, speed_kmh=15.0),
        Waypoint(home_lat, home_lon, altitude_m=safe_transit_alt, speed_kmh=45.0),
        Waypoint(home_lat, home_lon, altitude_m=15.0, speed_kmh=15.0),
        Waypoint(home_lat, home_lon, altitude_m=0.0, speed_kmh=0.0),
    ]
