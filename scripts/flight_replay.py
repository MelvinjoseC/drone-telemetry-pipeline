"""
flight_replay.py
────────────────────────────────────────────────────────
Flight Telemetry Replay Engine.

Reads historical or synthetic flight telemetry logs (NDJSON / CSV)
and streams them into Kinesis, LocalStack, or stdout with accurate
inter-record timing and configurable speed acceleration multipliers.

Useful for:
- Incident post-mortems and flight recreation
- Load and boundary testing
- Offline replay into staging environments

Usage:
    python scripts/flight_replay.py --file logs/mission_01.ndjson --speed 2.0 --dry-run
    python scripts/flight_replay.py --stream DroneDataStream --file flight.ndjson

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

import boto3


def parse_ndjson(file_path: str) -> Iterator[Dict[str, Any]]:
    """Yield records line-by-line from a Newline-Delimited JSON file."""
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as e:
                    print(f"[WARN] Skipping malformed JSON line: {e}", file=sys.stderr)


_STRING_FIELDS = {
    "drone_id",
    "timestamp",
    "flight_mode",
    "status",
    "geofence_id",
    "source",
    "schema_version",
    "processed_at",
}


def parse_csv(file_path: str) -> Iterator[Dict[str, Any]]:
    """Yield records from a CSV file with type-aware numeric and boolean casting."""
    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            record: Dict[str, Any] = {}
            for k, v in row.items():
                if v is None or v == "":
                    continue
                val_str = v.strip()
                if k in _STRING_FIELDS:
                    record[k] = val_str
                    continue
                lower_val = val_str.lower()
                if lower_val == "true":
                    record[k] = True
                    continue
                if lower_val == "false":
                    record[k] = False
                    continue
                try:
                    num = float(val_str)
                    record[k] = (
                        int(val_str)
                        if num.is_integer()
                        and "." not in val_str
                        and "e" not in lower_val
                        else num
                    )
                except ValueError:
                    record[k] = val_str
            yield record


def load_flight_log(file_path: str) -> List[Dict[str, Any]]:
    """Detect file format and parse records."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Flight log file not found: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".ndjson", ".json", ".jsonl"):
        records = list(parse_ndjson(file_path))
    elif ext == ".csv":
        records = list(parse_csv(file_path))
    else:
        raise ValueError(f"Unsupported file format: {ext}. Expected .ndjson or .csv")

    if not records:
        raise ValueError(f"No valid telemetry records found in {file_path}")
    return records


class FlightReplayer:
    def __init__(
        self,
        records: List[Dict[str, Any]],
        speed_multiplier: float = 1.0,
        restamp_time: bool = True,
        stream_name: Optional[str] = None,
        region_name: str = "us-east-1",
        endpoint_url: Optional[str] = None,
        dry_run: bool = False,
    ):
        self.records = records
        self.speed = max(0.1, speed_multiplier)
        self.restamp = restamp_time
        self.stream_name = stream_name
        self.dry_run = dry_run

        self.kinesis_client = None
        if not dry_run and stream_name:
            self.kinesis_client = boto3.client(
                "kinesis", region_name=region_name, endpoint_url=endpoint_url
            )

    def parse_record_time(self, record: Dict[str, Any]) -> datetime:
        """Parse ISO timestamp or fallback to current time."""
        ts_str = record.get("timestamp")
        if ts_str:
            try:
                return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
            except Exception:
                pass
        return datetime.now(timezone.utc)

    def replay(self) -> Dict[str, Any]:
        """Execute playback sequence."""
        if not self.records:
            return {
                "total_records": 0,
                "sent": 0,
                "errors": 0,
                "speed": self.speed,
            }

        total = len(self.records)
        print(f"[REPLAY START] Replaying {total} records at {self.speed}x speed...")

        sent_count = 0
        error_count = 0
        prev_dt = self.parse_record_time(self.records[0])

        for idx, rec in enumerate(self.records):
            cur_dt = self.parse_record_time(rec)
            delta_seconds = max(0.0, (cur_dt - prev_dt).total_seconds())

            if idx > 0 and delta_seconds > 0:
                sleep_duration = delta_seconds / self.speed
                # Cap max inter-record sleep to 5s during replay
                sleep_duration = min(sleep_duration, 5.0)
                time.sleep(sleep_duration)

            prev_dt = cur_dt

            # Copy record so restamping does not mutate caller-owned records
            payload = dict(rec)
            if self.restamp:
                payload["timestamp"] = (
                    datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                )

            drone_id = str(payload.get("drone_id", "DRONE-REPLAY"))
            raw_payload = json.dumps(payload)

            if self.dry_run or not self.kinesis_client:
                print(
                    f"[{idx + 1}/{total}] [DRY-RUN] Replayed -> {drone_id} | "
                    f"Alt: {payload.get('altitude_m', 0)}m | Bat: {payload.get('battery_pct', 0)}%"
                )
                sent_count += 1
            else:
                try:
                    self.kinesis_client.put_record(
                        StreamName=self.stream_name,
                        Data=raw_payload.encode("utf-8"),
                        PartitionKey=drone_id,
                    )
                    sent_count += 1
                    print(
                        f"[{idx + 1}/{total}] Streamed -> {drone_id} | Time: {payload['timestamp']}"
                    )
                except Exception as e:
                    error_count += 1
                    print(f"[{idx + 1}/{total}] [ERROR] Failed to push to Kinesis: {e}")

        summary = {
            "total_records": total,
            "sent": sent_count,
            "errors": error_count,
            "speed": self.speed,
        }
        print(f"[REPLAY FINISHED] {sent_count}/{total} records replayed successfully.")
        return summary


def parse_args():
    parser = argparse.ArgumentParser(description="Drone Telemetry Flight Replay CLI")
    parser.add_argument(
        "--file",
        required=True,
        type=str,
        help="Path to .ndjson or .csv recorded flight log",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Replay speed multiplier (e.g. 1.0 = real-time, 2.0 = double speed)",
    )
    parser.add_argument(
        "--stream",
        type=str,
        default=os.getenv("KINESIS_STREAM", "DroneDataStream"),
        help="Target Kinesis stream name",
    )
    parser.add_argument(
        "--region",
        type=str,
        default=os.getenv("AWS_REGION", "us-east-1"),
        help="AWS region",
    )
    parser.add_argument(
        "--endpoint-url",
        type=str,
        default=os.getenv("AWS_ENDPOINT_URL"),
        help="Optional custom endpoint (e.g. LocalStack http://localhost:4566)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate playback to console without streaming to AWS",
    )
    parser.add_argument(
        "--no-restamp",
        action="store_true",
        help="Preserve original log timestamps without re-stamping to current time",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    records = load_flight_log(args.file)
    replayer = FlightReplayer(
        records=records,
        speed_multiplier=args.speed,
        restamp_time=not args.no_restamp,
        stream_name=args.stream,
        region_name=args.region,
        endpoint_url=args.endpoint_url,
        dry_run=args.dry_run,
    )
    replayer.replay()


if __name__ == "__main__":
    main()
