# 📡 Drone Telemetry Data Schema & Protocol Specification

This document details the telemetry packet structure, validation rules, anomaly definitions, spatial geofencing formats, and dead-letter queue storage format for the **Drone Telemetry Data Pipeline**.

---

## 1. Telemetry Payload Schema (`version: 1.1.0`)

Incoming telemetry packets are transmitted over MQTT as UTF-8 encoded JSON payloads.

### Field Definitions

| Field | Type | Required | Range / Enum | Description |
|---|---|---|---|---|
| `drone_id` | `string` | **Yes** | `^[A-Za-z0-9_-]{3,32}$` | Unique identifier of the UAV / drone thing. |
| `timestamp` | `string` | **Yes** | ISO-8601 UTC (e.g. `2024-01-15T10:30:00Z`) | Device timestamp when telemetry was captured. |
| `latitude` | `float` | **Yes** | `[-90.0, 90.0]` | WGS84 GPS latitude (6 decimal places precision). |
| `longitude` | `float` | **Yes** | `[-180.0, 180.0]` | WGS84 GPS longitude (6 decimal places precision). |
| `altitude_m` | `float` | **Yes** | `[0.0, 5000.0]` | Altitude Above Ground Level (AGL) in meters. |
| `speed_kmh` | `float` | **Yes** | `[0.0, 400.0]` | Ground speed in kilometers per hour. |
| `heading_deg` | `float` | No | `[0.0, 360.0)` | Compass heading in degrees (0° = North, 90° = East). |
| `battery_pct` | `float` | **Yes** | `[0.0, 100.0]` | Current battery state of charge (SoC). |
| `flight_mode` | `string` | No | `TAKEOFF`, `AUTO`, `LANDING`, `LANDED`, `HOVER`, `RTL`, `MANUAL`, `EMERGENCY` | Autopilot flight control mode. |
| `status` | `string` | No | `flying`, `grounded`, `emergency` | High-level operational status. |
| `motor_temp_c` | `float` | No | `[-40.0, 150.0]` | Motor coil temperature in Celsius. |
| `climb_rate_ms` | `float` | No | `[-50.0, 50.0]` | Vertical climb/descent velocity in meters/sec. |
| `wind_speed_kmh`| `float` | No | `[0.0, 200.0]` | Local ambient wind gust velocity. |
| `geofence_id` | `string` | No | string | Authorized geofence corridor identifier. |
| `schema_version`| `string` | Auto | `1.0.0` | Semantic version of telemetry schema. |
| `processed_at` | `string` | Auto | ISO-8601 UTC | Ingestion timestamp added by AWS Lambda processor. |
| `source` | `string` | Auto | `kinesis-lambda-pipeline` | Ingestion pipeline source provenance. |
| `has_anomaly` | `boolean` | Auto | `true` / `false` | Flag indicating whether flight limits were violated. |
| `anomalies` | `list` | Auto | List of anomaly objects | Details of detected flight boundary violations. |

---

## 2. Sample Telemetry Payload

```json
{
  "drone_id": "DRONE-001",
  "timestamp": "2024-01-15T10:30:00Z",
  "latitude": 10.8505,
  "longitude": 76.2711,
  "altitude_m": 85.5,
  "speed_kmh": 45.2,
  "heading_deg": 182.4,
  "battery_pct": 78.5,
  "flight_mode": "AUTO",
  "status": "flying",
  "motor_temp_c": 44.8,
  "climb_rate_ms": 1.25,
  "wind_speed_kmh": 14.1,
  "schema_version": "1.0.0",
  "processed_at": "2024-01-15T10:30:01.215Z",
  "source": "kinesis-lambda-pipeline",
  "has_anomaly": false,
  "anomalies": []
}
```

---

## 3. Real-Time Flight Anomalies

The Lambda stream processor continuously evaluates incoming records against regulatory flight limits and safety thresholds:

| Anomaly Code | Severity | Trigger Threshold | Recommended Action |
|---|---|---|---|
| `ALTITUDE_CEILING_BREACH` | **HIGH** | `altitude_m > 120.0m` (FAA / DGCA ceiling) | Automated descent to authorized altitude ceiling. |
| `OVERSPEED_CONDITION` | **MEDIUM** | `speed_kmh > 100.0 km/h` | Aerodynamic airbrake or engine throttle reduction. |
| `LOW_BATTERY_WARNING` | **WARNING** | `battery_pct <= 25.0%` | Alert pilot / telemetry operator to prepare for landing. |
| `CRITICAL_BATTERY` | **CRITICAL** | `battery_pct <= 15.0%` | Autopilot engages emergency Return-To-Launch (RTL). |
| `MOTOR_OVERHEAT` | **HIGH / CRITICAL** | `motor_temp_c > 85.0°C` | Throttle back motors or transition to hover cooling. |
| `UNCONTROLLED_RAPID_DESCENT` | **HIGH** | `climb_rate_ms < -8.0 m/s` (outside landing) | Deploy parachute recovery or increase vertical thrust. |
| `HIGH_WIND_WARNING` | **WARNING / HIGH** | `wind_speed_kmh > 45.0 km/h` | Reduce ground speed or abort high-altitude hover. |
| `GEOFENCE_BREACH` | **CRITICAL** | Coordinates outside corridor polygon/bounding box | Trigger failsafe RTL return into authorized air corridor. |
| `EMERGENCY_STATE_ACTIVE` | **CRITICAL** | `flight_mode == 'EMERGENCY'` | Immediate alert broadcast to air traffic control (ATC). |

---

## 4. GeoJSON Feature Format (RFC 7946)

Using `to_geojson_feature(record)`, telemetry records can be transformed into standard GeoJSON Point features for direct GIS, Leaflet, or Mapbox mapping:

```json
{
  "type": "Feature",
  "geometry": {
    "type": "Point",
    "coordinates": [76.2711, 10.8505, 85.5]
  },
  "properties": {
    "drone_id": "DRONE-001",
    "timestamp": "2024-01-15T10:30:00Z",
    "speed_kmh": 45.2,
    "battery_pct": 78.5,
    "flight_mode": "AUTO",
    "motor_temp_c": 44.8
  }
}
```
