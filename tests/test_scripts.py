import io
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts")))
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../device-simulator"))
)

import benchmark_publisher  # noqa: E402
import compact_partitions  # noqa: E402
import health_check  # noqa: E402


class TestOperationalScripts(unittest.TestCase):
    def test_list_and_compact_partitions(self):
        mock_s3 = MagicMock()
        mock_paginator = MagicMock()
        mock_paginator.paginate.return_value = [
            {
                "Contents": [
                    {
                        "Key": "telemetry/year=2026/month=12/day=23/hour=01/a.json",
                        "Size": 100,
                    },
                    {
                        "Key": "telemetry/year=2026/month=12/day=23/hour=01/b.json",
                        "Size": 120,
                    },
                    {
                        "Key": "telemetry/year=2026/month=12/day=23/hour=01/_manifest_1.json",
                        "Size": 50,
                    },
                    {
                        "Key": "telemetry/year=2026/month=12/day=23/hour=01/compacted_old.ndjson",
                        "Size": 300,
                    },
                ]
            }
        ]
        mock_s3.get_paginator.return_value = mock_paginator

        partitions = compact_partitions.list_partition_objects(
            mock_s3, "test-bucket", "telemetry/"
        )
        prefix = "telemetry/year=2026/month=12/day=23/hour=01/"
        self.assertIn(prefix, partitions)
        self.assertEqual(len(partitions[prefix]), 2)

        # Dry run should not upload or delete
        dry_res = compact_partitions.compact_partition(
            mock_s3, "test-bucket", prefix, partitions[prefix], dry_run=True
        )
        self.assertEqual(dry_res["status"], "DRY_RUN")
        self.assertEqual(dry_res["bytes_to_merge"], 220)
        mock_s3.put_object.assert_not_called()

        # Live compaction with Quiet=False delete verification
        mock_s3.get_object.side_effect = [
            {"Body": io.BytesIO(b'{"drone_id": "DRONE-1"}')},
            {"Body": io.BytesIO(b'{"drone_id": "DRONE-2"}')},
        ]
        mock_s3.delete_objects.return_value = {
            "Deleted": [{"Key": "a.json"}, {"Key": "b.json"}],
            "Errors": [],
        }

        res = compact_partitions.compact_partition(
            mock_s3, "test-bucket", prefix, partitions[prefix], dry_run=False
        )
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["records_compacted"], 2)
        self.assertEqual(res["deleted_count"], 2)
        delete_arg = mock_s3.delete_objects.call_args[1]["Delete"]
        self.assertFalse(delete_arg["Quiet"])

    def test_benchmark_handles_records_less_than_threads(self):
        res = benchmark_publisher.run_benchmark(
            total_records=2, concurrency=4, validate=False
        )
        self.assertEqual(res["total_records"], 2)
        self.assertEqual(res["valid_records"], 0)
        self.assertGreater(res["total_bytes"], 0)

    def test_health_check_runs_once(self):
        report = {"checks": {}}
        with (
            patch("health_check.check_config") as mock_cfg,
            patch("health_check.check_dependencies") as mock_deps,
        ):
            ok = health_check.run_health_checks(verify_aws=False, report=report)
            self.assertTrue(ok)
            mock_cfg.assert_called_once_with(report)
            mock_deps.assert_called_once_with(report)


if __name__ == "__main__":
    unittest.main()
