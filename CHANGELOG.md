# Changelog

All notable changes to the **Drone Telemetry Data Pipeline** project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [2.2.0] — 2026-12-23

### 🔧 Fixed
- **Schema & Finite Float Hardening (`lambda/telemetry_model.py`)**: Rejected `NaN`, `Inf`, and `bool` inputs across all numeric fields; enforced documented bounds on `motor_temp_c`, `climb_rate_ms`, and `wind_speed_kmh`; added `LANDED` to `VALID_FLIGHT_MODES`.
- **Geofence Polygon Boundary Containment**: Added segment-collinearity check (`_is_point_on_segment`) so points on horizontal or western vertical boundary edges reliably pass containment, and guarded malformed polygons or inverted bounding boxes.
- **Lambda Micro-Batching & DLQ Isolation (`lambda/lambda_function.py`)**: Deferred SNS alerts and `success_count` updates until `store_batch_to_s3()` succeeds, prevented failed batch flushes from re-queueing already-quarantined poison pills, sanitized S3 keys against path traversal, and added UUID suffixes to eliminate sub-second S3 batch/manifest/DLQ key collisions.
- **SNS Cooldown Cache**: Added expired-entry eviction and SNS failure rollback to `_ALERT_COOLDOWN_CACHE`.
- **Stream Aggregator Chronology & Domain Safety (`lambda/stream_aggregator.py`)**: Clamped Haversine radicands to `[0.0, 1.0]` and sorted per-drone records chronologically before trajectory distance and battery drain calculations.
- **Simulator Physics & Polar Safety (`device-simulator/`)**: Passed configured `--interval` to waypoint navigation and vertical velocity physics, halted battery drain while `LANDED`, implemented `hover_seconds` dwell support, and guarded polar cosine division.
- **Operational CLIs (`scripts/`)**: Fixed S3 `DeleteObjects` `Quiet: True` count bug and Windows path handling in `compact_partitions.py`; removed in-place record mutation and improved CSV typing in `flight_replay.py`; deduplicated checks and passed AWS region in `health_check.py`; guarded `ZeroDivisionError` in `benchmark_publisher.py`.
- **Terraform Kinesis Configuration (`infrastructure/terraform/main.tf`)**: Conditionally scoped `shard_count` to `PROVISIONED` stream mode so `ON_DEMAND` provisioning succeeds.

### 🛡️ Security & IaC
- **Terraform KMS & Encryption Hardening**: Added conditional Lambda IAM KMS permissions (`lambda_kms_policy`), enabled SNS topic encryption, CloudWatch Log Group CMK encryption, and Athena SSE-KMS support.
- **Least-Privilege IoT Policy**: Scoped `aws_iot_policy.drone_policy` to account, region, and `drones/telemetry` topic ARNs instead of wildcard `*`.
- **Glue Catalog Schema Sync**: Added `motor_temp_c`, `climb_rate_ms`, `wind_speed_kmh`, `geofence_id`, and `anomalies` columns to `aws_glue_catalog_table.telemetry_records`.
- **Dashboard XSS Prevention**: Replaced raw `innerHTML` interpolation in `dashboard/index.html` with DOM node rendering and added distinct scenario flight paths.

### 🚀 Added
- **Wind Anomaly Rule (`lambda/anomaly_detector.py`)**: Activated `HIGH_WIND_WARNING` evaluation using `DEFAULT_MAX_WIND_SPEED` and added null-safe metric parsing.
- **Batch Stream Analytics Logging**: Wired `aggregate_stream_records` into `lambda_handler` to emit structured batch flight summaries.
- **Unified Tooling & Expanded Tests**: Added `pyproject.toml`, cross-platform `Makefile` clean, expanded `test_local_pipeline.py` to cover `BATCH_NDJSON` + manifest mode, and grew unit tests from 39 to 52 passing cases.

---

## [2.1.0] — 2026-11-05

### 🚀 Added
- **Spatial Geofencing Engine & GeoJSON RFC 7946 Export**: Implemented ray-casting point-in-polygon containment (`is_point_in_polygon`) and bounding-box validation in `telemetry_model.py` with zero external dependencies, plus `to_geojson_feature()` for mapping integrations.
- **Extended Telemetry Kinetics & Thermodynamics**: Added physical metrics for motor core temperature (`motor_temp_c`), vertical climb/descent velocity (`climb_rate_ms`), ambient wind velocity (`wind_speed_kmh`), and geofence tracking.
- **Expanded Anomaly Detection Rules**: Added real-time evaluation for `GEOFENCE_BREACH`, motor thermal stress (`MOTOR_OVERHEAT`), and uncontrolled freefall / sink rates (`UNCONTROLLED_RAPID_DESCENT`).
- **Debounced Amazon SNS Incident Alerts**: Added real-time push alerts (`publish_anomaly_alert`) in `lambda_function.py` for CRITICAL and HIGH severity anomalies with configurable in-memory cooldown caching to prevent alert storms.
- **Partition Manifest Indexing**: Added `write_partition_manifest()` to generate metadata catalogs (`_manifest_*.json`) alongside micro-batches for instantaneous Athena partition discovery without full crawler scans.
- **Solar Survey Photogrammetry Mission & RTL Failsafe**: Added `build_inspection_survey()` (serpentine lawnmower pattern) and `build_emergency_rtl()` autopilot failsafe in `scenarios.py` and `drone_publisher.py`.
- **Historical Flight Log Replay CLI**: Created `scripts/flight_replay.py` to replay recorded flight logs (NDJSON / CSV) into Kinesis, LocalStack, or stdout with variable speed multipliers (1x–10x) and dynamic timestamp re-stamping.
- **Sliding Stream Window Aggregator**: Created `lambda/stream_aggregator.py` computing rolling flight statistics (Haversine trajectory distance, average/max speed, altitude envelope, and battery consumption rate).
- **S3 Data Lake Partition Compactor**: Created `scripts/compact_partitions.py` to identify fragmented small JSON files in S3 data lake partitions and consolidate them into compact NDJSON batch blocks.
- **Mission Operations Web HUD**: Added zero-dependency responsive dark-mode dashboard in `dashboard/index.html` (Leaflet.js + Tailwind CSS) featuring live GPS marker tracking, geofence highlighting, flight gauges, and real-time safety incident feed.
- **Expanded Unit Test Suite**: Added `tests/test_geofence.py`, `tests/test_stream_aggregator.py`, and `tests/test_flight_replay.py`, bringing total test suite to 39 passing tests.

### 🛡️ Security & IaC
- **KMS Customer-Managed Key (CMK) Encryption**: Provisioned configurable KMS key (`aws_kms_key.telemetry_cmk`) with 365-day automated rotation and KMS alias for envelope encryption across S3 and Kinesis.
- **Terraform Alerting & Shard Backlog Alarm**: Added `aws_sns_topic` publishing IAM policies for Lambda and provisioned CloudWatch `kinesis_iterator_age_alarm` for detecting consumer processing backlog.
- **Bandit AST Security Scanner**: Integrated Bandit static application security scanner (`bandit -ll`) into `.github/workflows/ci.yml`.

---

## [2.0.0] — 2026-09-24

### 🚀 Added
- **Multi-Drone Fleet Simulation**: Added `FleetSimulator` class in `drone_publisher.py` supporting concurrent multi-drone simulation with independent flight dynamics, battery physics, and staggered tick offsets.
- **Waypoint Navigation & Mission Scenarios**: Introduced `scenarios.py` with Haversine distance, bearing calculations, and mission profiles (`--scenario patrol` for perimeter inspection, `--scenario delivery` for cargo drop and RTL).
- **Strict Telemetry Data Model**: Created `lambda/telemetry_model.py` enforcing schema version `1.0.0`, type casting, and physical domain boundaries (`lat [-90, 90]`, `alt [0, 5000m]`, `speed [0, 400 km/h]`, `battery [0, 100%]`).
- **Dead-Letter Queue (DLQ) Quarantine**: Implemented `quarantine_record()` in `lambda_function.py` to isolate corrupt or unparseable payloads to `dead-letter/year=...` without stalling Kinesis shard processing.
- **Real-Time Flight Anomaly Detection**: Created `lambda/anomaly_detector.py` to evaluate regulatory altitude ceiling breaches (> 120m AGL), overspeed conditions (> 100 km/h), low battery warnings (< 25%), and critical failsafes (< 15%).
- **Micro-Batch S3 Storage**: Implemented `store_batch_to_s3()` supporting partition-aligned line-delimited JSON (`.ndjson`) files, cutting S3 PUT API requests by up to 90%.
- **AWS Glue Data Catalog & Athena Table**: Provisioned Glue Database, external partitioned table with Partition Projection, and Athena Workgroup in Terraform IaC.
- **CloudWatch Operational Dashboard**: Added CloudWatch dashboard as code monitoring ingestion throughput, byte rates, Lambda duration percentiles (p50/p95/p99), and error rates.
- **S3 Server Access Logging**: Provisioned dedicated access logging bucket and lifecycle retention for CIS/compliance auditability.
- **LocalStack Offline Development**: Added LocalStack container service in `docker-compose.yml` with auto-initialization script (`scripts/localstack-init.sh`).
- **High-Throughput Load Benchmark Harness**: Added `scripts/benchmark_publisher.py` to evaluate pipeline serialization speed and latency percentiles under multi-threaded load.
- **Comprehensive Diagnostic CLI**: Overhauled `scripts/health_check.py` with AWS STS caller identity, S3 access, and Kinesis stream reachability checks.
- **Developer Automation**: Added cross-platform `Makefile` and `.pre-commit-config.yaml` git hooks.
- **Test Coverage & CI Matrix**: Expanded unit tests to 29 test cases, added `.coveragerc`, configured Python 3.11/3.12 CI matrix with pip caching, and added offline E2E pipeline test (`scripts/test_local_pipeline.py`).
- **Telemetry Schema Specification**: Added `docs/telemetry_schema.md` documenting field types, units, anomaly codes, and DLQ formats.

### 🛡️ Security
- Tightened IAM least-privilege policies for Lambda execution, restricting S3 write actions strictly to `telemetry/*` and `dead-letter/*` prefixes.
- Enforced S3 server-side encryption with AES256, versioning, and public access blocks across all buckets.

### 🔧 Fixed
- Fixed Ruff `E402` module-level import order linting issue in `tests/test_simulator.py`.
- Formatted entire Python codebase according to PEP 8 / Ruff standard formatting rules.
- Fixed S3 lifecycle rule filter block in Terraform IaC to eliminate validation deprecation warnings.

---

## [1.0.0] — 2024-01-15

### Added
- Initial release of the single drone telemetry publisher with Paho MQTT.
- AWS IoT Core topic rule routing to Amazon Kinesis Data Stream.
- AWS Lambda consumer writing individual JSON records to Amazon S3.
- Base Terraform configuration for S3, Kinesis, IAM, and Lambda.
- Basic GitHub Actions CI workflow with flake8 and unit tests.
