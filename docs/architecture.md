# 📐 Architecture — Drone Telemetry Pipeline

A resilient, scalable, and production-grade IoT telemetry pipeline streaming live drone data to AWS Cloud for real-time analytics, automated anomaly detection, geofence compliance, and long-term storage in a Hive-partitioned S3 data lake.

---

## 1. End-to-End System Architecture

```
┌──────────────────────────────────────┐
│  Drone Fleet Simulator & Replay CLI  │
│  (Docker / LocalStack / Python)      │
│  • Multi-drone concurrent fleet      │
│  • Waypoint navigation (Patrol/Drop) │
│  • Serpentine solar survey grid      │
│  • Thermodynamic motor & wind physics│
│  • Emergency Return-to-Launch (RTL)  │
└──────────────────┬───────────────────┘
                   │ MQTT over TLS (Port 8883)
                   │ Mutual TLS (X.509 Device Certificates)
                   ▼
┌──────────────────────────────────────┐
│  AWS IoT Core                        │
│  • Thing Registry & IoT Policies     │
│  • IoT Topic Rule: 'drones/telemetry'│
│  • Partition Key: ${drone_id}        │
└──────────────────┬───────────────────┘
                   │
                   ▼
┌──────────────────────────────────────┐
│  Kinesis Data Streams (KMS Encrypted)│
│  • On-Demand Streaming Throughput    │
│  • Shard Ordering Guarantees         │
│  • 24-Hour Buffer Retention          │
└──────────────────┬───────────────────┘
                   │ Batch Trigger (10 records)
                   │ Supports ReportBatchItemFailures
                   ▼
┌────────────────────────────────────────────────────────┐
│  AWS Lambda (Telemetry Processor & Analytics)          │
│  • Strict schema & boundary validation                 │
│  • Ray-casting spatial geofence containment            │
│  • Real-time anomaly detection (Ceiling, Speed, Temp)  │
│  • Micro-batching & NDJSON partition manifests         │
│  • Rolling stream aggregation & Haversine metrics      │
│  • Debounced SNS emergency incident alerts             │
│  • Structured JSON logs with CloudWatch Insights       │
└────────────┬─────────────────────────────┬─────────────┘
             │                             │
             │ Normal Telemetry            │ Poison-Pills / Corrupted
             ▼                             ▼
┌───────────────────────────────┐ ┌───────────────────────────────┐
│  S3 Telemetry Data Lake       │ │  S3 Dead-Letter Quarantine    │
│  • SSE-AES256 / SSE-KMS CMK   │ │  Prefix: dead-letter/year=... │
│  • Hive Partitioning:         │ │  • Prevents shard retries     │
│    telemetry/year=YYYY/...    │ │  • Enables root-cause audit   │
│  • Partition Manifest Indices │ └───────────────────────────────┘
│  • Automated S3 Compactor CLI │
│  • 30d Glacier / 90d Expiry   │
│  • Server Access Logging      │
└────────────┬──────────────────┘
             │
             ├────────────────────────────────┬───────────────────────────────┐
             ▼                                ▼                               ▼
┌───────────────────────────────┐ ┌───────────────────────────────┐ ┌───────────────────────────────┐
│  AWS Glue Data Catalog        │ │  CloudWatch & SNS Alerts      │ │  Interactive Mission Web HUD │
│  • Database: drone_telemetry  │ │  • CloudWatch Metric Alarms   │ │  • Leaflet dark map tracking  │
│  • Table: telemetry_records   │ │  • Consumer Lag (IteratorAge) │ │  • Live flight gauges (HUD)  │
│  • Partition Projection       │ │  • Real-time SNS Alerts Topic │ │  • Geofence corridor status   │
└────────────┬──────────────────┘ └───────────────────────────────┘ └───────────────────────────────┘
             │
             ▼
┌───────────────────────────────┐
│  Amazon Athena / QuickSight   │
│  • Serverless SQL Analytics   │
│  • Live Fleet Maps & Trends   │
└───────────────────────────────┘
```

---

## 2. Key Architecture Design Principles

### Why Kinesis Data Streams Over Direct Ingestion?

| Design Decision | Without Kinesis Buffer | With Kinesis Data Streams |
|---|---|---|
| **Spike Resiliency** | Sudden drone traffic spikes throttle Lambda concurrency. | Millions of records buffered safely with zero data loss. |
| **Record Ordering** | No strict guarantee across multiple concurrent lambdas. | Telemetry strictly ordered per drone via `${drone_id}` partition key. |
| **Compute Efficiency** | 1 Lambda invocation per MQTT packet (costly). | Ingests micro-batches (10–500 records), slashing invocation costs. |

### Dead-Letter Queue (DLQ) & Poison-Pill Isolation

Unparseable packets or out-of-range payloads are intercepted by `quarantine_record()` and immediately stored in `s3://${BUCKET}/dead-letter/` with full debug context. The Lambda returns clean batch item IDs to Kinesis, preventing poison records from stalling shard consumer throughput.

### Hive-Compatible Partition Projection & Micro-Batch Manifests

Using S3 key formatting:
```
telemetry/year=YYYY/month=MM/day=DD/hour=HH/batch_YYYYMMDDTHHMMSSZ_N_records.ndjson
```
Coupled with AWS Glue Partition Projection and partition `_manifest_*.json` metadata headers, Amazon Athena queries execute in milliseconds with zero partition crawler overhead.

### Spatial Geofencing with Ray-Casting Containment

Boundary validation utilizes the Jordan curve theorem (even-odd rule) ray-casting algorithm directly within the validation model (`telemetry_model.py`), evaluating polygonal geofences and bounding-box corridors with zero external C-dependencies.
