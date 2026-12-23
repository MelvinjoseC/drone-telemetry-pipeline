"""
anomaly_detector.py
────────────────────────────────────────────────────────
Real-time telemetry stream anomaly detection engine for
unmanned aerial vehicles (UAVs / drones).

Evaluates safety ceilings, power limits, speed thresholds,
motor thermal stress, rapid kinetic descent, and geofence compliance.

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import os
from typing import Any, Dict, List, Optional
from telemetry_model import check_geofence_containment

# Configurable regulatory and safety thresholds
DEFAULT_MAX_ALTITUDE = float(os.environ.get("MAX_ALTITUDE_METERS", "120.0"))
DEFAULT_MAX_SPEED = float(os.environ.get("MAX_SPEED_KMH", "100.0"))
DEFAULT_LOW_BATTERY = float(os.environ.get("LOW_BATTERY_THRESHOLD", "25.0"))
DEFAULT_CRITICAL_BATTERY = float(os.environ.get("CRITICAL_BATTERY_THRESHOLD", "15.0"))
DEFAULT_MAX_MOTOR_TEMP = float(os.environ.get("MAX_MOTOR_TEMP_C", "85.0"))
DEFAULT_MAX_DESCENT_RATE = float(os.environ.get("MAX_DESCENT_RATE_MS", "8.0"))
DEFAULT_MAX_WIND_SPEED = float(os.environ.get("MAX_WIND_SPEED_KMH", "45.0"))


def detect_anomalies(
    payload: Dict[str, Any],
    max_altitude: float = DEFAULT_MAX_ALTITUDE,
    max_speed: float = DEFAULT_MAX_SPEED,
    low_battery: float = DEFAULT_LOW_BATTERY,
    critical_battery: float = DEFAULT_CRITICAL_BATTERY,
    max_motor_temp: float = DEFAULT_MAX_MOTOR_TEMP,
    max_descent_rate: float = DEFAULT_MAX_DESCENT_RATE,
    geofence_polygon: Optional[List[List[float]]] = None,
    bounding_box: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluate telemetry against regulatory safety boundaries, flight kinetics,
    thermal parameters, and geofence limits.

    Returns a list of anomaly incident descriptors (if any).
    """
    anomalies: List[Dict[str, Any]] = []

    altitude = float(payload.get("altitude_m", 0.0))
    speed = float(payload.get("speed_kmh", 0.0))
    battery = float(payload.get("battery_pct", 100.0))
    flight_mode = str(payload.get("flight_mode", "AUTO")).upper()
    status = str(payload.get("status", "flying")).lower()

    # 1. Regulatory Altitude Ceiling Breach (FAA / DGCA 120m / 400ft AGL)
    if altitude > max_altitude:
        anomalies.append(
            {
                "code": "ALTITUDE_CEILING_BREACH",
                "severity": "HIGH",
                "message": (
                    f"Altitude {altitude}m exceeds legal regulatory ceiling of"
                    f" {max_altitude}m"
                ),
                "metric_value": altitude,
                "threshold": max_altitude,
            }
        )

    # 2. Overspeed Condition
    if speed > max_speed:
        anomalies.append(
            {
                "code": "OVERSPEED_CONDITION",
                "severity": "MEDIUM",
                "message": (
                    f"Ground speed {speed} km/h exceeds maximum safe operational limit of"
                    f" {max_speed} km/h"
                ),
                "metric_value": speed,
                "threshold": max_speed,
            }
        )

    # 3. Battery Degradation & Critical Low Power
    if battery <= critical_battery:
        anomalies.append(
            {
                "code": "CRITICAL_BATTERY",
                "severity": "CRITICAL",
                "message": (
                    f"Battery at {battery}% is below emergency return-to-home"
                    f" threshold of {critical_battery}%"
                ),
                "metric_value": battery,
                "threshold": critical_battery,
            }
        )
    elif battery <= low_battery:
        anomalies.append(
            {
                "code": "LOW_BATTERY_WARNING",
                "severity": "WARNING",
                "message": (
                    f"Battery at {battery}% requires immediate landing"
                    f" preparation (threshold {low_battery}%)"
                ),
                "metric_value": battery,
                "threshold": low_battery,
            }
        )

    # 4. Motor Thermal Stress / Overheating
    motor_temp = payload.get("motor_temp_c")
    if motor_temp is not None:
        try:
            m_temp = float(motor_temp)
            if m_temp > max_motor_temp:
                severity = "CRITICAL" if m_temp > (max_motor_temp + 15.0) else "HIGH"
                anomalies.append(
                    {
                        "code": "MOTOR_OVERHEAT",
                        "severity": severity,
                        "message": (
                            f"Motor core temperature {m_temp}°C exceeds safety threshold of"
                            f" {max_motor_temp}°C"
                        ),
                        "metric_value": m_temp,
                        "threshold": max_motor_temp,
                    }
                )
        except (ValueError, TypeError):
            pass

    # 5. Rapid Kinetic Descent / Freefall Warning
    climb_rate = payload.get("climb_rate_ms")
    if climb_rate is not None:
        try:
            c_rate = float(climb_rate)
            # Negative climb rate indicates descent
            if c_rate < -abs(max_descent_rate) and flight_mode not in (
                "LANDING",
                "LANDED",
            ):
                anomalies.append(
                    {
                        "code": "UNCONTROLLED_RAPID_DESCENT",
                        "severity": "HIGH",
                        "message": (
                            f"Descent rate of {abs(c_rate):.1f} m/s exceeds max allowable"
                            f" safe descent ({max_descent_rate} m/s) outside landing sequence"
                        ),
                        "metric_value": c_rate,
                        "threshold": -abs(max_descent_rate),
                    }
                )
        except (ValueError, TypeError):
            pass

    # 6. Geofence Boundary Containment Evaluation
    lat = payload.get("latitude")
    lon = payload.get("longitude")
    if lat is not None and lon is not None:
        try:
            lat_f = float(lat)
            lon_f = float(lon)
            # Evaluate bounding box or polygon geofence if supplied
            active_poly = geofence_polygon or payload.get("geofence_polygon")
            active_bbox = bounding_box or payload.get("geofence_bounding_box")

            if active_poly or active_bbox:
                if not check_geofence_containment(
                    lat_f, lon_f, geofence_polygon=active_poly, bounding_box=active_bbox
                ):
                    anomalies.append(
                        {
                            "code": "GEOFENCE_BREACH",
                            "severity": "CRITICAL",
                            "message": (
                                f"Drone coordinates ({lat_f:.6f}, {lon_f:.6f}) have breached"
                                " the designated operational flight geofence"
                            ),
                            "metric_value": lat_f,
                            "threshold": 0.0,
                        }
                    )
        except (ValueError, TypeError):
            pass

    # 7. Emergency State
    if flight_mode == "EMERGENCY" or status == "emergency":
        anomalies.append(
            {
                "code": "EMERGENCY_STATE_ACTIVE",
                "severity": "CRITICAL",
                "message": f"Drone is in an active emergency state (mode={flight_mode}, status={status})",
                "metric_value": 1.0,
                "threshold": 0.0,
            }
        )

    return anomalies
