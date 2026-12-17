import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.engine import film_gpu, run_film, wan_adapter


class FilmGPU(unittest.TestCase):
    def test_direct_modes_stage_four_grounded_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for engine in ("wan", "causvid"):
                folder = Path(tmp) / engine
                jobs = film_gpu.stage(run_film.load_plan(), engine, folder)["shots"]
                self.assertEqual(len(jobs), 4)
                for i, job in enumerate(jobs, 1):
                    ref = folder / job["reference_image"]
                    self.assertEqual(wan_adapter.digest(ref), job["sha256"])
                    if engine == "wan":
                        self.assertEqual(wan_adapter.validate_job(ref.parent), job)
                    else:
                        self.assertEqual(job["shot_id"], i)
                        self.assertEqual(job["kv_cache_policy"], "reanchor_reference")

    def test_failed_gpu_never_reaches_voice_or_photo_fallback(self):
        with patch.object(film_gpu, "generate_clips", side_effect=RuntimeError("busy")), \
             patch.object(run_film, "prepare_audio") as audio:
            with self.assertRaisesRegex(RuntimeError, "busy"):
                run_film.main(["--planner", "static", "--video-engine", "wan"])
            audio.assert_not_called()

    def test_worker_shell_syntax(self):
        subprocess.run(["bash", "-n"], input=film_gpu.WORKER, text=True, check=True)
