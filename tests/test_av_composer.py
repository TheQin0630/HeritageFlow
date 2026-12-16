#!/usr/bin/env python3
"""Unit & integration tests for T8 (AV timeline composer, non-truncation, Neo4j AudioAsset & part claims)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine.av_composer import (
    AudioTimelineOverflowError,
    AudioToolingError,
    ShotAudioSpec,
    compose_av_timeline,
    load_silver_ewer_default_audio_specs,
    probe_audio_duration_sec,
    validate_shot_audio_timeline,
)
from src.kb.neo4j_store import Neo4jConnectionError, Neo4jEvidenceStore


def _live_neo4j_available() -> bool:
    try:
        with Neo4jEvidenceStore() as store:
            return store.ping()
    except Neo4jConnectionError:
        return False


class TestT8AudioVisualComposer(unittest.TestCase):
    def test_overflowing_narration_raises_explicit_error_without_silent_truncation(self) -> None:
        specs, _ = load_silver_ewer_default_audio_specs()
        # Shrink Shot 1 window to 2.0s while actual narration is ~4.4s -> must raise AudioTimelineOverflowError
        too_short = ShotAudioSpec(
            shot_id=1,
            shot_start_sec=0.0,
            shot_duration_sec=2.0,
            narration_path=specs[0].narration_path,
            audio_id=specs[0].audio_id,
        )
        with self.assertRaises(AudioTimelineOverflowError):
            validate_shot_audio_timeline([too_short])

    def test_silver_ewer_three_shot_narration_and_bgm_compose_cleanly(self) -> None:
        specs, bgm_path = load_silver_ewer_default_audio_specs()
        self.assertEqual(len(specs), 3)
        self.assertIsNotNone(bgm_path)
        with tempfile.TemporaryDirectory() as tmpdir:
            report = compose_av_timeline(
                specs,
                total_video_duration_sec=round(3 * (81 / 16.0), 4),
                out_dir=Path(tmpdir),
                bgm_path=bgm_path,
                output_stem="unit_av_test",
            )
            self.assertAlmostEqual(report["mixed_audio_duration_sec"], 15.1875, places=2)
            self.assertTrue(Path(report["mixed_audio_path"]).exists())
            self.assertEqual(len(report["shots"]), 3)
            self.assertTrue(all(s["fits_without_truncation"] for s in report["shots"]))
            self.assertTrue(all(s["headroom_margin_sec"] > 0.3 for s in report["shots"]))

    @unittest.skipUnless(_live_neo4j_available(), "Live local Neo4j instance not reachable on 127.0.0.1:7474")
    def test_neo4j_idempotent_audio_and_part_claims_import(self) -> None:
        with Neo4jEvidenceStore() as store:
            a1 = store.import_audio_assets()
            a2 = store.import_audio_assets()
            self.assertEqual(a1, a2)
            self.assertGreaterEqual(a1["audio_assets"], 6)

            ewer_audio = store.query_audio_assets("tang_gilt_silver_ewer")
            roles = {r["role"] for r in ewer_audio}
            self.assertIn("narration", roles)
            self.assertIn("bgm", roles)
            narrs = [r for r in ewer_audio if r["role"] == "narration"]
            self.assertEqual(len(narrs), 3)

            c1 = store.import_multimodal_part_claims()
            c2 = store.import_multimodal_part_claims()
            self.assertEqual(c1, c2)
            self.assertEqual(c1["artifacts"], 2)
            self.assertEqual(c1["parts"], 10)
            self.assertEqual(c1["claims"], 10)

    def test_wav_only_composition_works_without_external_afconvert_or_ffmpeg(self) -> None:
        specs, _ = load_silver_ewer_default_audio_specs()
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch("src.engine.av_composer.shutil.which", return_value=None), mock.patch(
                "src.engine.av_composer._find_ffmpeg", return_value=None
            ):
                report = compose_av_timeline(
                    specs,
                    total_video_duration_sec=round(3 * (81 / 16.0), 4),
                    out_dir=Path(tmpdir),
                    bgm_path=None,
                    output_stem="pure_wav_test",
                )
                self.assertAlmostEqual(report["mixed_audio_duration_sec"], 15.1875, places=2)
                self.assertTrue(Path(report["mixed_audio_path"]).exists())

    def test_missing_ogg_tooling_raises_clear_diagnostic_error(self) -> None:
        _, bgm_path = load_silver_ewer_default_audio_specs()
        self.assertIsNotNone(bgm_path)
        with mock.patch("src.engine.av_composer.shutil.which", return_value=None), mock.patch(
            "src.engine.av_composer._find_ffmpeg", return_value=None
        ):
            with self.assertRaises(AudioToolingError) as ctx:
                probe_audio_duration_sec(bgm_path)
            self.assertIn("afinfo not installed", str(ctx.exception))
            self.assertIn("ffprobe not installed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
