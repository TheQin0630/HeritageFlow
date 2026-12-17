"""Unit tests for generic film catalog & generation API helpers in src/api/server.py."""

from __future__ import annotations

import unittest

from src.api.server import (
    FEATURED_FILM_ARTIFACTS,
    _discover_shot_clip_dirs,
    _list_rendered_films,
    _resolve_film_python,
)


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
            self.assertIn(first["visual_mode"], {"authentic_photo", "model_clips"})
            self.assertIsInstance(first["shots"], list)

    def test_discover_shot_clip_dirs_and_python_resolver(self) -> None:
        py = _resolve_film_python()
        self.assertTrue(py)
        dirs = _discover_shot_clip_dirs()
        self.assertIsInstance(dirs, list)


if __name__ == "__main__":
    unittest.main()
