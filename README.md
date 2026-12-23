# 🚁 Enterprise Drone Telemetry Data Pipeline — AWS Cloud

A high-performance, containerized, and production-ready IoT data pipeline that streams **live drone fleet telemetry** (GPS, altitude, speed, battery, heading, motor temperature, climb rate, wind gusts) to AWS Cloud for real-time validation, anomaly detection, spatial geofencing, dead-letter quarantine, and analytical querying.

[![CI Pipeline](https://github.com/MelvinjoseC/drone-telemetry-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/MelvinjoseC/drone-telemetry-pipeline/actions/workflows/ci.yml)
[![Python Version](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)](https://www.python.org/)
[![Terraform](https://img.shields.io/badge/IaC-Terraform%201.6%2B-623CE4)](https://www.terraform.io/)
[![Security: Bandit & Trivy](https://img.shields.io/badge/security-Bandit%20%7C%20Trivy-green)](https://github.com/aquasecurity/trivy)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📐 Enterprise Architecture

```
[Drone Fleet Simulator & Replay Engine]
                 │
                 │ Mutual TLS (MQTT 8883)
                 ▼
          [AWS IoT Core]
                 │
                 │ Topic Rule ($drone_id Partition Key)
                 ▼
   [Kinesis Data Streams (KMS Encrypted)]
                 │
                 │ Micro-batch trigger (ReportBatchItemFailures)
                 ▼
       [AWS Lambda Processor & Stream Analytics]
       ├── Strict Schema Validation (v1.1.0) & GeoJSON Export
       ├── Spatial Ray-Casting Geofence Containment
       ├── Real-time Anomaly Engine (Ceiling, Speed, Overheat, Descent)
       ├── Micro-batching & NDJSON Partition Manifests
       ├── Rolling Stream Window Aggregator (Haversine Distance)
       └── Debounced SNS Emergency Incident Alerts
                 │
        ┌────────┴────────────────────────┬────────────────────────────────┐
        ▼ Valid Telemetry                 ▼ Poison-Pill / Corrupted        ▼ Incident Trigger
 [S3 Telemetry Data Lake]       [S3 Dead-Letter Quarantine]       [Amazon SNS Alerts Topic]
 • Hive Partitioning:           • Prefix: dead-letter/year=...    • Critical & High flight alerts
   telemetry/year=YYYY/...      • Zero shard blockage             • Rate-limiting cooldown
 • Partition Manifest Headers   • Root-cause diagnostics          • Email / PagerDuty / OpsGenie
 • Automated S3 Compactor CLI
 • SSE-AES256 / KMS CMK Key
 • S3 Server Access Logs
        │
        ├─────────────────────────────────┬────────────────────────────────┐
        ▼                                 ▼                                ▼
 [AWS Glue Data Catalog]        [CloudWatch Operational Dashboard] [Mission Operations Web HUD]
 • Database: drone_telemetry    • Ingestion throughput & latency   • Leaflet.js real-time dark map
 • Table: telemetry_records     • Shard Consumer Lag (IteratorAge) • Flight gauges & battery SoC
 • Partition Projection         • DLQ quarantine error spikes      • Visual geofence violation alert
        │
        ▼
 [Amazon Athena / QuickSight]
 • Serverless SQL Analytics
 • Flight paths & fleet trends
```

---

## 🚀 Enterprise Feature Highlights

### 1. 🛸 Multi-Drone Fleet, Waypoints & Mission Scenarios
- **Fleet Simulator**: Simulate multiple drones concurrently (`--fleet-size N`) with independent flight dynamics, realistic battery discharge, and staggered operational phases.
- **Flight Scenarios**: Pre-configured mission profiles:
  - `--scenario patrol`: Perimeter surveillance and facility boundary inspection.
  - `--scenario delivery`: Point-to-point transit, cargo drop-off, and return.
  - `--scenario inspection`: Serpentine lawnmower photogrammetry grid (solar farms, agriculture).
- **Thermodynamic Motor & Wind Physics**: Simulates motor temperature convergence under climb/speed workloads and wind gust resistance.
- **Automatic Return-To-Launch (RTL)**: Failsafe autopilot automatically initiates emergency return and controlled landing when battery reaches critical (< 15%).

### 2. ⚡ Resilient & Cost-Efficient Stream Processing
- **Strict Data Model & GeoJSON Support**: Schema validation enforcing domain constraints, accompanied by standard RFC 7946 GeoJSON Point feature transformation.
- **Spatial Geofencing**: Ray-casting Jordan curve theorem algorithm detects unauthorized flight corridor breaches with zero external dependencies.
- **Dead-Letter Queue (DLQ) Quarantine**: Corrupt or malformed records are safely isolated to `s3://${BUCKET}/dead-letter/` with complete diagnostic metadata, preventing poison pills from stalling Kinesis shard processing.
- **Micro-Batching & Partition Manifests**: Supports partition-aligned line-delimited JSON (`.ndjson`) batch writes with `_manifest_*.json` index catalogs, reducing S3 `PutObject` API overhead by up to 90%.
- **Debounced SNS Incident Alerts**: Real-time push notifications for critical flight emergencies with in-memory execution cooldown caching to eliminate alert storms.

### 3. 🛡️ Hardened Infrastructure as Code (Terraform)
- **AWS KMS Customer-Managed Key (CMK)**: Configurable envelope encryption with automated 365-day key rotation across S3 data lake and Kinesis stream.
- **AWS Glue & Athena Data Lake**: Pre-provisioned Glue Catalog database, partitioned table with Athena Partition Projection, and analytical SQL templates.
- **CloudWatch Alarms & Operational Dashboard**: Alarms for Lambda execution errors, Kinesis read throughput throttles, and shard consumer backlog latency (`IteratorAge`).
- **Security Hardening**: S3 Server Access Logging bucket, versioning, 90-day lifecycle expiration, and IAM least-privilege scoping.

### 4. 👷 Modern DevSecOps & Platform Tooling
- **Mission Operations Web HUD (`dashboard/index.html`)**: Zero-build standalone web dashboard featuring Leaflet map tracking, dynamic geofence highlighting, flight gauges, and live event feeds.
- **Historical Flight Replay CLI (`scripts/flight_replay.py`)**: Replays recorded flight logs (NDJSON / CSV) into Kinesis or LocalStack at variable speeds (1x, 2x, 5x, 10x).
- **S3 Partition Compactor (`scripts/compact_partitions.py`)**: Discovers fragmented small JSON files in S3 partitions and consolidates them into compact NDJSON files to optimize Athena query scan times.
- **Rolling Stream Window Aggregator (`lambda/stream_aggregator.py`)**: Computes real-time sliding window analytics (Haversine distance traveled, average speed, battery drain rate).
- **Static Application Security Testing**: Automated AST vulnerability scanning via Bandit (`bandit -ll`) and Trivy IaC configuration scanning.

---

## 📁 Repository Structure

```
drone-telemetry-pipeline/
│
├── .github/workflows/
│   └── ci.yml                      # CI pipeline (Python matrix, Ruff, Bandit, Trivy, Coverage)
│
├── dashboard/
│   └── index.html                  # Mission Operations Console (Leaflet, Tailwind, HUD)
│
├── device-simulator/
│   ├── config.py                   # Environment-driven simulator settings
│   ├── drone_publisher.py          # Multi-drone fleet publisher with physics & scenarios
│   ├── scenarios.py                # Waypoint navigation, lawnmower survey, RTL failsafe
│   ├── Dockerfile                  # Lightweight Python container image
│   ├── requirements.txt            # Device runtime dependencies
│   └── certs/                      # Directory for mutual TLS X.509 certs
│
├── lambda/
│   ├── lambda_function.py          # Resilient Kinesis-S3 processor with DLQ & SNS alerts
│   ├── telemetry_model.py          # Domain data model, geofencing, GeoJSON converter
│   ├── anomaly_detector.py         # Real-time flight limits, descent & thermal rules
│   └── stream_aggregator.py        # Sliding window analytics & Haversine distance
│
├── infrastructure/
│   ├── terraform/                  # Terraform IaC (S3, KMS, Kinesis, Lambda, Glue, Athena, SNS)
│   ├── athena/                     # Analytical SQL query suite
│   └── aws_setup_guide.md          # Cloud deployment operations manual
│
├── scripts/
│   ├── health_check.py             # Diagnostic CLI for config, certs, and AWS resources
│   ├── benchmark_publisher.py      # High-throughput load and latency benchmark tool
│   ├── flight_replay.py            # Historical flight log replay CLI engine
│   ├── compact_partitions.py       # S3 data lake small file compaction optimizer
│   ├── localstack-init.sh          # Offline LocalStack AWS resource initialization
│   └── test_local_pipeline.py      # Offline end-to-end integration test runner
│
├── tests/
│   ├── test_lambda.py              # Tests for Lambda handler, DLQ, and batching
│   ├── test_simulator.py           # Tests for simulator physics, fleet, and waypoints
│   ├── test_telemetry_model.py     # Tests for data schema validation and boundaries
│   ├── test_anomaly_detector.py    # Tests for altitude, speed, and battery anomalies
│   ├── test_geofence.py            # Tests for polygon containment and GeoJSON export
│   ├── test_stream_aggregator.py   # Tests for Haversine distance and rolling metrics
│   ├── test_flight_replay.py       # Tests for flight log playback engine
│   └── test_scripts.py             # Tests for compactor, health check, and benchmark CLIs
│
├── docker-compose.yml              # LocalStack and Simulator multi-container stack
├── Makefile                        # Unified developer automation commands
├── pyproject.toml                  # Ruff, pytest, and coverage configuration
├── .pre-commit-config.yaml         # Git pre-commit linting and validation hooks
├── .coveragerc                     # Code coverage configuration
└── README.md                       # Project documentation
```

---

## ⚡ Quick Start

### 1. Developer Tooling (Makefile)

```bash
# View all available developer commands
make help

# Run linting with Ruff & Bandit security scan
make lint

# Run all unit tests
pytest

# Run tests with code coverage report
coverage run -m unittest discover -s tests && coverage report
```

### 2. Fleet Simulation & Mission Scenarios

```bash
# Run 2-drone fleet simulation locally (dry-run mode)
python device-simulator/drone_publisher.py --dry-run --fleet-size 2 --max-ticks 5

# Run photogrammetry inspection survey scenario
python device-simulator/drone_publisher.py --dry-run --scenario inspection --max-ticks 10

# Replay recorded flight log at 5x real-time speed
python scripts/flight_replay.py --file logs/mission.ndjson --speed 5.0 --dry-run
```

### 3. Mission Operations Dashboard

Launch the zero-dependency interactive operations HUD in any browser:
```bash
# Open in default browser
open dashboard/index.html   # macOS
start dashboard/index.html  # Windows
```

### 4. Data Lake Partition Compaction

```bash
# Identify and consolidate fragmented JSON files in S3
python scripts/compact_partitions.py --bucket drone-telemetry-data --dry-run
```

---

## 📄 License
This project is licensed under the MIT License.
