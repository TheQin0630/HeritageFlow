"""Unit tests for generic film catalog & generation API helpers in src/api/server.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.api.server import (
    FEATURED_FILM_ARTIFACTS,
    _discover_shot_clip_dirs,
    _list_rendered_films,
    _resolve_film_python,
)
from src.engine.run_film import resolve_shot_visual_sources


class FilmApiTests(unittest.TestCase):
    def test_featured_stage1_artifacts_include_all_four_core_items(self) -> None:
        ids = {item["artifact_id"] for item in FEATURED_FILM_ARTIFACTS}
        self.assertEqual(
            ids,
            {
                "tang_gilt_silver_ewer",
                "qin_kneeling_archer",
                "tang_sancai_camel_musicians",
                "five_dynasties_han_xizai_night_banquet",
            },
        )

    def test_list_rendered_films_returns_structured_metadata(self) -> None:
        films = _list_rendered_films()
        self.assertIsInstance(films, list)
        if films:
            first = films[0]
            self.assertIn("film_id", first)
            self.assertIn("url", first)
            self.assertIn("visual_mode", first)
            self.assertIn(
                first["visual_mode"],
                {"photo", "model", "hybrid", "authentic_photo", "model_clips"},
            )
            self.assertIsInstance(first["shots"], list)

    def test_discover_shot_clip_dirs_and_python_resolver(self) -> None:
        py = _resolve_film_python()
        self.assertTrue(py)
        dirs = _discover_shot_clip_dirs()
        self.assertIsInstance(dirs, list)

    def test_model_mode_rejects_missing_shot_without_silent_fallback(self) -> None:
        shots = [{"role": "s1"}, {"role": "s2"}, {"role": "s3"}, {"role": "s4"}]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for i in (1, 2, 3):
                (tmp_dir / f"shot_{i:02d}.mp4").write_bytes(b"mp4")
            with self.assertRaises(FileNotFoundError):
                resolve_shot_visual_sources(
                    shots, visual_mode="model", shot_clips_dir=tmp_dir
                )
            # Hybrid mode with explicit shots 2,3 succeeds and binds only 2,3
            hybrid = resolve_shot_visual_sources(
                shots,
                visual_mode="hybrid",
                shot_clips_dir=tmp_dir,
                hybrid_model_shots={2, 3},
            )
            self.assertIsNone(hybrid[0])
            self.assertEqual(hybrid[1].name, "shot_02.mp4")
            self.assertEqual(hybrid[2].name, "shot_03.mp4")
            self.assertIsNone(hybrid[3])


if __name__ == "__main__":
    unittest.main()
