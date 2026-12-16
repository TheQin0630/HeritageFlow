import unittest
from unittest.mock import patch

from src.engine.film_audio import frames_for_voice
from src.engine.run_film import load_plan


class FilmTests(unittest.TestCase):
    def test_frames_round_up_including_head_and_tail(self):
        self.assertEqual(frames_for_voice(4, 2, 24), 96)
        self.assertEqual(frames_for_voice(4, 3.4633, 24), 101)
        with self.assertRaises(ValueError):
            frames_for_voice(4, 0, 24)

    def test_four_shots_have_museum_evidence(self):
        shots = load_plan()["shots"]
        self.assertEqual(
            [s["role"] for s in shots], ["handle", "horse", "cup", "reveal"]
        )
        for i, shot in enumerate(shots, 1):
            semantic = shot["semantic"]
            self.assertEqual(semantic["shot_id"], i)
            self.assertEqual(semantic["narration_zh"], shot["line"])
            self.assertTrue(semantic["target_claim_ids"])
            self.assertTrue(
                all(b["source_id"] == "sxhm_ewer" for b in semantic["evidence_bundles"])
            )

    @patch("src.engine.run_film.sha256_file", return_value="invalid")
    def test_modified_source_rejected(self, _digest):
        with self.assertRaisesRegex(ValueError, "checksum"):
            load_plan()
