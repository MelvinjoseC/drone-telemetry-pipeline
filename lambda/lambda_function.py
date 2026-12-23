"""
lambda_function.py
────────────────────────────────────────────────────────
AWS Lambda triggered by Kinesis Data Stream.
Processes drone telemetry records, detects anomalies,
publishes SNS alerts for critical safety violations,
and stores telemetry to S3 partitioned data lake with
partition manifest cataloging.

Trigger : Kinesis Data Stream (DroneDataStream)
Output  : S3 bucket (drone-telemetry-data)
          Path: telemetry/year=YYYY/month=MM/day=DD/hour=HH/...
Alerts  : Amazon SNS topic (Critical Anomaly Alerts)
Author  : Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import base64
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import boto3
from anomaly_detector import detect_anomalies
from stream_aggregator import aggregate_stream_records
from telemetry_model import validate_telemetry

# ── Logging ───────────────────────────────────────
logger = logging.getLogger()
logger.setLevel(logging.INFO)


def log_json(level: str, message: str, extra: Optional[Dict[str, Any]] = None):
    """Output structured JSON log to stdout for CloudWatch ingestion."""
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "level": level.upper(),
        "message": message,
    }
    if extra:
        record.update(extra)
    print(json.dumps(record))


# ── AWS Clients & Configuration ────────────────────
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
s3 = boto3.client("s3", region_name=AWS_REGION)
sns = boto3.client("sns", region_name=AWS_REGION)

# Read S3 & SNS config from environment variables
S3_BUCKET = os.environ.get("S3_BUCKET", "drone-telemetry-data")
DEAD_LETTER_PREFIX = os.environ.get("DEAD_LETTER_PREFIX", "dead-letter")
ENABLE_QUARANTINE = os.environ.get("ENABLE_QUARANTINE", "true").lower() in (
    "true",
    "1",
    "yes",
)
AGGREGATION_MODE = os.environ.get("AGGREGATION_MODE", "RECORD").upper()
ENABLE_PARTITION_MANIFEST = os.environ.get(
    "ENABLE_PARTITION_MANIFEST", "false"
).lower() in ("true", "1", "yes")

SNS_ALERT_TOPIC_ARN = os.environ.get("SNS_ALERT_TOPIC_ARN", "")
ENABLE_SNS_ALERTS = os.environ.get("ENABLE_SNS_ALERTS", "true").lower() in (
    "true",
    "1",
    "yes",
)
try:
    ALERT_COOLDOWN_SECONDS = max(0, int(os.environ.get("ALERT_COOLDOWN_SECONDS", "60")))
except ValueError:
    ALERT_COOLDOWN_SECONDS = 60

# In-memory execution context cooldown cache: "drone_id:code" -> last_sent_timestamp
_ALERT_COOLDOWN_CACHE: Dict[str, float] = {}
_MAX_COOLDOWN_CACHE_SIZE = 1024


# ── S3 Key Builder ────────────────────────────────
def build_s3_key(drone_id: str, timestamp_str: str) -> str:
    """
    Build a Hive-compatible partitioned S3 path for easy querying via Athena/Glue.
    Example: telemetry/year=2024/month=01/day=15/hour=10/DRONE-001_2024-01-15T10-30-00Z.json
    """
    safe_drone_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(drone_id or "UNKNOWN"))
    try:
        dt = datetime.fromisoformat(str(timestamp_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
    except Exception:
        dt = datetime.now(timezone.utc)

    ts_part = dt.strftime("%Y-%m-%dT%H-%M-%S")
    if dt.microsecond:
        ts_part = f"{ts_part}.{dt.microsecond:06d}"
    ts_part += "Z"

    return (
        f"telemetry/"
        f"year={dt.year}/month={dt.month:02d}/day={dt.day:02d}/hour={dt.hour:02d}/"
        f"{safe_drone_id}_{ts_part}.json"
    )


# ── Process single record ─────────────────────────
def process_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Decode and validate one Kinesis record."""
    try:
        # Kinesis data is base64 encoded
        raw = base64.b64decode(record["kinesis"]["data"]).decode("utf-8")
    except Exception as e:
        raise ValueError(f"Failed to base64 decode record data: {str(e)}")

    try:
        payload = json.loads(raw)
    except Exception as e:
        raise ValueError(f"Failed to parse JSON payload: {str(e)}")

    validated = validate_telemetry(payload)

    # Anomaly evaluation
    anomalies = detect_anomalies(validated)
    validated["anomalies"] = anomalies
    validated["has_anomaly"] = len(anomalies) > 0

    # Add processing metadata
    validated["processed_at"] = (
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    validated["source"] = "kinesis-lambda-pipeline"

    return validated


# ── Store to S3 ───────────────────────────────────
def store_to_s3(payload: Dict[str, Any]) -> str:
    """Write telemetry record to S3 as JSON."""
    key = build_s3_key(payload["drone_id"], payload["timestamp"])
    body = json.dumps(payload, indent=2)

    s3.put_object(Bucket=S3_BUCKET, Key=key, Body=body, ContentType="application/json")
    return key


def write_partition_manifest(
    prefix: str, batch_key: str, group: List[Dict[str, Any]]
) -> str:
    """
    Generate an S3 partition manifest cataloging batch contents, timestamp bounds,
    and schema version for optimized analytics queries.
    """
    timestamps = [g["timestamp"] for g in group if "timestamp" in g]
    drones = list({g["drone_id"] for g in group if "drone_id" in g})
    anomaly_total = sum(1 for g in group if g.get("has_anomaly"))

    manifest = {
        "manifest_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "partition_prefix": prefix,
        "batch_file": batch_key,
        "record_count": len(group),
        "unique_drones": drones,
        "min_timestamp": min(timestamps) if timestamps else None,
        "max_timestamp": max(timestamps) if timestamps else None,
        "anomaly_records": anomaly_total,
    }

    now_utc = datetime.now(timezone.utc)
    unique_suffix = uuid.uuid4().hex[:8]
    manifest_key = (
        f"{prefix}_manifest_{now_utc.strftime('%Y%m%dT%H%M%SZ')}_{unique_suffix}.json"
    )
    s3.put_object(
        Bucket=S3_BUCKET,
        Key=manifest_key,
        Body=json.dumps(manifest, indent=2),
        ContentType="application/json",
    )
    return manifest_key


def store_batch_to_s3(payloads: List[Dict[str, Any]]) -> List[str]:
    """
    Micro-batch write: Aggregate multiple telemetry payloads into partition-aligned
    Newline-Delimited JSON (NDJSON) files in S3.
    Reduces S3 PutObject request volume and mitigates the small file problem.
    """
    if not payloads:
        return []

    partitions: Dict[str, List[Dict[str, Any]]] = {}
    for p in payloads:
        try:
            dt = datetime.fromisoformat(p["timestamp"].replace("Z", "+00:00"))
        except Exception:
            dt = datetime.now(timezone.utc)

        prefix = (
            f"telemetry/year={dt.year}/month={dt.month:02d}/"
            f"day={dt.day:02d}/hour={dt.hour:02d}/"
        )
        partitions.setdefault(prefix, []).append(p)

    written_keys = []
    now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for prefix, group in partitions.items():
        ndjson_body = "\n".join(json.dumps(item) for item in group) + "\n"
        unique_suffix = uuid.uuid4().hex[:8]
        key = f"{prefix}batch_{now_str}_{len(group)}_records_{unique_suffix}.ndjson"

        s3.put_object(
            Bucket=S3_BUCKET,
            Key=key,
            Body=ndjson_body.encode("utf-8"),
            ContentType="application/x-ndjson",
        )
        written_keys.append(key)

        if ENABLE_PARTITION_MANIFEST:
            try:
                write_partition_manifest(prefix, key, group)
            except Exception as m_err:
                log_json(
                    "WARN",
                    f"Failed to write partition manifest: {m_err}",
                    {"error": str(m_err), "prefix": prefix},
                )

    return written_keys


# ── Dead-Letter Queue Quarantine ───────────────────
def quarantine_record(
    record: Dict[str, Any], error_message: str, sequence_number: Optional[str] = None
) -> str:
    """
    Quarantine corrupt or invalid telemetry record to dead-letter prefix in S3.
    Prevents unrecoverable poison-pill records from stalling Kinesis shard processing.
    """
    now = datetime.now(timezone.utc)
    seq = re.sub(r"[^A-Za-z0-9_-]", "_", str(sequence_number or "unknown"))
    unique_suffix = uuid.uuid4().hex[:8]
    dt_path = f"year={now.year}/month={now.month:02d}/day={now.day:02d}"
    key = (
        f"{DEAD_LETTER_PREFIX}/{dt_path}/"
        f"dlq_{now.strftime('%Y%m%dT%H%M%SZ')}_{seq}_{unique_suffix}.json"
    )

    raw_data = ""
    try:
        raw_data = base64.b64decode(record.get("kinesis", {}).get("data", "")).decode(
            "utf-8", errors="replace"
        )
    except Exception:
        raw_data = str(record.get("kinesis", {}).get("data", ""))

    dlq_payload = {
        "quarantined_at": now.isoformat().replace("+00:00", "Z"),
        "error": str(error_message),
        "sequence_number": sequence_number,
        "approximate_arrival_timestamp": record.get("kinesis", {}).get(
            "approximateArrivalTimestamp"
        ),
        "raw_payload_preview": raw_data[:2048],
    }

    s3.put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=json.dumps(dlq_payload, indent=2),
        ContentType="application/json",
    )
    return key


# ── SNS Anomaly Alerting with Debounce Cooldown ────
def publish_anomaly_alert(
    payload: Dict[str, Any], anomalies: List[Dict[str, Any]]
) -> Optional[str]:
    """
    Publish real-time notification to SNS for CRITICAL or HIGH severity anomalies.
    Applies cooldown deduplication to prevent flooding subscribers during ongoing incidents.
    """
    if not ENABLE_SNS_ALERTS or not SNS_ALERT_TOPIC_ARN:
        return None

    # Filter to high severity anomalies
    actionable = [a for a in anomalies if a.get("severity") in ("CRITICAL", "HIGH")]
    if not actionable:
        return None

    drone_id = payload.get("drone_id", "UNKNOWN")
    now_time = time.time()

    # Evict expired entries when cache grows large across warm invocations
    if len(_ALERT_COOLDOWN_CACHE) >= _MAX_COOLDOWN_CACHE_SIZE:
        expired_keys = [
            k
            for k, ts in _ALERT_COOLDOWN_CACHE.items()
            if now_time - ts >= ALERT_COOLDOWN_SECONDS
        ]
        for k in expired_keys:
            _ALERT_COOLDOWN_CACHE.pop(k, None)

    # Determine which anomalies are outside cooldown period
    pending = []
    previous_timestamps: Dict[str, float] = {}
    for anom in actionable:
        cache_key = f"{drone_id}:{anom.get('code')}"
        last_sent = _ALERT_COOLDOWN_CACHE.get(cache_key, 0.0)
        if now_time - last_sent >= ALERT_COOLDOWN_SECONDS:
            pending.append(anom)
            if cache_key in _ALERT_COOLDOWN_CACHE:
                previous_timestamps[cache_key] = last_sent
            _ALERT_COOLDOWN_CACHE[cache_key] = now_time

    if not pending:
        return None

    subject = f"[UAV ALERT] Flight Anomaly Detected: {drone_id}"
    message_payload = {
        "alert": "DRONE_TELEMETRY_ANOMALY",
        "drone_id": drone_id,
        "timestamp": payload.get("timestamp"),
        "location": {
            "latitude": payload.get("latitude"),
            "longitude": payload.get("longitude"),
            "altitude_m": payload.get("altitude_m"),
        },
        "flight_mode": payload.get("flight_mode"),
        "battery_pct": payload.get("battery_pct"),
        "anomalies": pending,
    }

    try:
        response = sns.publish(
            TopicArn=SNS_ALERT_TOPIC_ARN,
            Subject=subject[:100],  # SNS Subject max 100 characters
            Message=json.dumps(message_payload, indent=2),
        )
        msg_id = response.get("MessageId")
        log_json(
            "INFO",
            f"Published anomaly alert to SNS for {drone_id}",
            {"message_id": msg_id, "anomalies_count": len(pending)},
        )
        return msg_id
    except Exception as e:
        # Roll back cooldown entries so transient SNS failures do not suppress alerts
        for anom in pending:
            cache_key = f"{drone_id}:{anom.get('code')}"
            if cache_key in previous_timestamps:
                _ALERT_COOLDOWN_CACHE[cache_key] = previous_timestamps[cache_key]
            else:
                _ALERT_COOLDOWN_CACHE.pop(cache_key, None)
        log_json(
            "ERROR",
            f"Failed to publish SNS alert: {str(e)}",
            {"drone_id": drone_id, "error": str(e)},
        )
        return None


def _emit_anomaly_events(payload: Dict[str, Any]) -> None:
    """Log and publish SNS alerts when processed telemetry contains anomalies."""
    if payload.get("has_anomaly"):
        log_json(
            "WARN",
            f"Flight anomalies detected for {payload['drone_id']}",
            {
                "drone_id": payload["drone_id"],
                "anomalies": payload["anomalies"],
            },
        )
        publish_anomaly_alert(payload, payload["anomalies"])


# ── Main handler ──────────────────────────────────
def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Triggered by Kinesis stream.
    Processes batch of drone telemetry records.
    Supports ReportBatchItemFailures for resilient processing.
    """
    records = event.get("Records", [])
    log_json(
        "INFO",
        f"Processing {len(records)} Kinesis records",
        {"batch_size": len(records)},
    )

    batch_item_failures: List[Dict[str, str]] = []
    success_count = 0
    error_count = 0
    quarantine_count = 0
    batch_items: List[Dict[str, Any]] = []
    stored_payloads: List[Dict[str, Any]] = []

    for record in records:
        sequence_number = record.get("kinesis", {}).get("sequenceNumber")
        try:
            payload = process_record(record)

            if AGGREGATION_MODE == "BATCH_NDJSON":
                batch_items.append({"payload": payload, "sequence": sequence_number})
            else:
                s3_key = store_to_s3(payload)
                log_json(
                    "INFO",
                    "Telemetry record processed and stored successfully",
                    {
                        "drone_id": payload["drone_id"],
                        "altitude_m": payload["altitude_m"],
                        "speed_kmh": payload["speed_kmh"],
                        "battery_pct": payload["battery_pct"],
                        "s3_key": s3_key,
                    },
                )
                _emit_anomaly_events(payload)
                stored_payloads.append(payload)
                success_count += 1

        except Exception as e:
            log_json(
                "ERROR",
                f"Failed to process record: {str(e)}",
                {"error": str(e), "sequence_number": sequence_number},
            )
            error_count += 1

            # Check if this is an unrecoverable validation/parse poison-pill
            if ENABLE_QUARANTINE and isinstance(e, (ValueError, json.JSONDecodeError)):
                try:
                    dlq_key = quarantine_record(record, str(e), sequence_number)
                    log_json(
                        "WARN",
                        f"Poison-pill record quarantined to DLQ: {dlq_key}",
                        {"dlq_key": dlq_key, "sequence_number": sequence_number},
                    )
                    quarantine_count += 1
                    continue
                except Exception as dlq_err:
                    log_json(
                        "ERROR",
                        f"Failed to quarantine record to DLQ: {str(dlq_err)}",
                        {"error": str(dlq_err)},
                    )

            if sequence_number:
                batch_item_failures.append({"itemIdentifier": sequence_number})

    # Flush aggregated batch to S3 if running in micro-batching mode
    if AGGREGATION_MODE == "BATCH_NDJSON" and batch_items:
        batch_payloads = [item["payload"] for item in batch_items]
        try:
            written_keys = store_batch_to_s3(batch_payloads)
            log_json(
                "INFO",
                f"Aggregated {len(batch_payloads)} records into {len(written_keys)} NDJSON batch files",
                {"s3_batch_keys": written_keys, "record_count": len(batch_payloads)},
            )
            for payload in batch_payloads:
                _emit_anomaly_events(payload)
            stored_payloads.extend(batch_payloads)
            success_count += len(batch_payloads)
        except Exception as batch_err:
            log_json(
                "ERROR",
                f"Failed to write aggregated batch to S3: {str(batch_err)}",
                {"error": str(batch_err)},
            )
            error_count += len(batch_items)
            # Re-report only non-quarantined batch items as failed
            seen_failures = {f["itemIdentifier"] for f in batch_item_failures}
            for item in batch_items:
                seq = item["sequence"]
                if seq and seq not in seen_failures:
                    batch_item_failures.append({"itemIdentifier": seq})
                    seen_failures.add(seq)

    if stored_payloads:
        try:
            stream_metrics = aggregate_stream_records(stored_payloads)
            total_dist = round(
                sum(m["distance_flown_meters"] for m in stream_metrics.values()), 2
            )
            log_json(
                "INFO",
                "Batch stream analytics computed",
                {
                    "active_drones": len(stream_metrics),
                    "total_distance_meters": total_dist,
                    "drone_ids": list(stream_metrics.keys()),
                },
            )
        except Exception as agg_err:
            log_json(
                "WARN",
                f"Stream metrics aggregation skipped: {agg_err}",
                {"error": str(agg_err)},
            )

    log_json(
        "INFO",
        "Batch execution completed",
        {
            "success_count": success_count,
            "error_count": error_count,
            "quarantine_count": quarantine_count,
            "failures_reported": len(batch_item_failures),
        },
    )

    return {"batchItemFailures": batch_item_failures}
