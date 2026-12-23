"""
compact_partitions.py
────────────────────────────────────────────────────────
Data Lake Small File Compaction & Partition Optimizer.

Scans Hive-partitioned S3 prefixes (year=YYYY/month=MM/day=DD/hour=HH/),
identifies partitions burdened with fragmented small individual JSON files,
compacts them into unified Newline-Delimited JSON (NDJSON) batch blocks,
and cleans up obsolete small files.

Solves the S3 small files problem, accelerating Athena/Presto SQL query
runtimes and slashing S3 GET request costs.

Usage:
    python scripts/compact_partitions.py --bucket drone-telemetry-data --dry-run
    python scripts/compact_partitions.py --bucket drone-telemetry-data --prefix telemetry/year=2024/

Author: Melvin Chacko Jose
────────────────────────────────────────────────────────
"""

import argparse
import json
import os
import posixpath
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

import boto3


def list_partition_objects(
    s3_client: Any, bucket: str, prefix: str
) -> Dict[str, List[Dict[str, Any]]]:
    """
    List all JSON objects in bucket grouped by their leaf partition directory.
    Ignores already compacted batch files and manifest indices.
    """
    paginator = s3_client.get_paginator("list_objects_v2")
    partitions: Dict[str, List[Dict[str, Any]]] = {}

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            # Skip manifests and already compacted batches
            basename = posixpath.basename(key)
            if (
                basename.startswith("_manifest")
                or basename.startswith("batch_")
                or basename.startswith("compacted_")
                or not key.endswith(".json")
            ):
                continue

            partition_dir = posixpath.dirname(key)
            partition_prefix = f"{partition_dir}/" if partition_dir else ""
            partitions.setdefault(partition_prefix, []).append(obj)

    return partitions


def compact_partition(
    s3_client: Any,
    bucket: str,
    partition_prefix: str,
    objects: List[Dict[str, Any]],
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Download individual small JSON records from a partition, merge into
    a single NDJSON body, upload compacted file, and remove legacy keys.
    """
    print(f"[COMPACT] Partition: {partition_prefix} ({len(objects)} individual files)")

    if dry_run:
        total_size = sum(o["Size"] for o in objects)
        return {
            "partition": partition_prefix,
            "status": "DRY_RUN",
            "files_to_compact": len(objects),
            "bytes_to_merge": total_size,
        }

    records: List[Dict[str, Any]] = []
    keys_to_delete = []

    for obj in objects:
        key = obj["Key"]
        try:
            resp = s3_client.get_object(Bucket=bucket, Key=key)
            content = resp["Body"].read().decode("utf-8")
            data = json.loads(content)
            records.append(data)
            keys_to_delete.append({"Key": key})
        except Exception as e:
            print(f"   [WARN] Skipping corrupted object {key}: {e}", file=sys.stderr)

    if not records:
        return {"partition": partition_prefix, "status": "SKIPPED_EMPTY"}

    # Build compacted NDJSON body
    ndjson_body = "\n".join(json.dumps(r) for r in records) + "\n"
    now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    unique_suffix = uuid.uuid4().hex[:8]
    compacted_key = f"{partition_prefix}compacted_{now_str}_{len(records)}_records_{unique_suffix}.ndjson"

    # 1. Write compacted file
    s3_client.put_object(
        Bucket=bucket,
        Key=compacted_key,
        Body=ndjson_body.encode("utf-8"),
        ContentType="application/x-ndjson",
    )
    print(f"   [OK] Uploaded compacted batch: {compacted_key}")

    # 2. Delete old small files in chunks of 1000 (S3 DeleteObjects limit)
    deleted_count = 0
    delete_errors: List[Dict[str, Any]] = []
    chunk_size = 1000
    for i in range(0, len(keys_to_delete), chunk_size):
        chunk = keys_to_delete[i : i + chunk_size]
        del_resp = s3_client.delete_objects(
            Bucket=bucket, Delete={"Objects": chunk, "Quiet": False}
        )
        deleted_count += len(del_resp.get("Deleted", []))
        errors = del_resp.get("Errors", [])
        if errors:
            delete_errors.extend(errors)
            for err in errors:
                print(
                    f"   [WARN] Failed deleting {err.get('Key')}: {err.get('Message')}",
                    file=sys.stderr,
                )

    print(f"   [OK] Purged {deleted_count} individual small files.")

    return {
        "partition": partition_prefix,
        "status": "PARTIAL_SUCCESS" if delete_errors else "SUCCESS",
        "records_compacted": len(records),
        "compacted_key": compacted_key,
        "deleted_count": deleted_count,
        "delete_errors": len(delete_errors),
    }


def parse_args():
    parser = argparse.ArgumentParser(description="S3 Telemetry Partition Compactor CLI")
    parser.add_argument(
        "--bucket",
        required=True,
        type=str,
        help="S3 bucket name containing telemetry data",
    )
    parser.add_argument(
        "--prefix",
        type=str,
        default="telemetry/",
        help="S3 partition prefix to inspect (default: 'telemetry/')",
    )
    parser.add_argument(
        "--region",
        type=str,
        default=os.getenv("AWS_REGION", "us-east-1"),
        help="AWS region (default: us-east-1)",
    )
    parser.add_argument(
        "--min-files",
        type=int,
        default=5,
        help="Minimum number of files in partition required to trigger compaction (default: 5)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report candidate partitions without performing compaction or deletions",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    s3_client = boto3.client("s3", region_name=args.region)

    print("[INFO] Scanning S3 data lake partitions...")
    print(f"   Bucket   : {args.bucket}")
    print(f"   Prefix   : {args.prefix}")
    print(f"   Dry Run  : {args.dry_run}")
    print("-" * 50)

    partitions = list_partition_objects(s3_client, args.bucket, args.prefix)

    candidate_count = 0
    total_files = 0
    for prefix, objs in partitions.items():
        if len(objs) >= args.min_files:
            candidate_count += 1
            total_files += len(objs)
            compact_partition(
                s3_client, args.bucket, prefix, objs, dry_run=args.dry_run
            )

    print("-" * 50)
    print(
        f"[COMPACTION SUMMARY] Processed {candidate_count} partition(s) with {total_files} total files."
    )


if __name__ == "__main__":
    main()
