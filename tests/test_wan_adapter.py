import json
import tempfile
import unittest
from pathlib import Path

from src.engine.wan_adapter import stage, validate_job


class WanJobTests(unittest.TestCase):
    def test_stage_isolated_job_and_reject_modified_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "han"
            stage(job)
            self.assertEqual(validate_job(job)["frames"], 49)
            with self.assertRaises(FileExistsError):
                stage(job)
            (job / "input.jpg").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "image"):
                validate_job(job)

    def test_reject_invalid_temporal_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "bad"
            stage(job)
            cfg = validate_job(job)
            cfg["frames"] = 48
            (job / "job.json").write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError, "frames"):
                validate_job(job)
