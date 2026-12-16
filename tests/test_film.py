import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.engine.film_audio import (
    _extract_audio_base64,
    frames_for_voice,
    prepare_audio,
    synthesize_gemini_tts,
)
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

    def test_extract_audio_base64_supports_steps_and_output_audio(self):
        self.assertEqual(
            _extract_audio_base64({"output_audio": {"data": "QUJD"}}), "QUJD"
        )
        steps_payload = {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "audio", "data": "WFla"}],
                }
            ]
        }
        self.assertEqual(_extract_audio_base64(steps_payload), "WFla")

    def test_synthesize_gemini_tts_writes_wav_bytes(self):
        fake_wav = b"RIFF" + b"\x00" * 2048
        fake_resp = MagicMock()
        fake_resp.__enter__.return_value.read.return_value = json.dumps(
            {"output_audio": {"data": base64.b64encode(fake_wav).decode("ascii")}}
        ).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            out_wav = Path(tmp) / "voice_01_raw.wav"
            with patch("urllib.request.urlopen", return_value=fake_resp):
                synthesize_gemini_tts("测试旁白", out_wav, api_key="AQ.test")
            self.assertEqual(out_wav.read_bytes(), fake_wav)

    def test_prepare_audio_auto_falls_back_to_tingting_on_gemini_error(self):
        shots = [{"line": "第一句。", "seconds": 4}]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with (
                patch(
                    "src.engine.film_audio.resolve_gemini_api_key",
                    return_value="AQ.test",
                ),
                patch(
                    "src.engine.film_audio.synthesize_gemini_tts",
                    side_effect=RuntimeError("network offline"),
                ),
                patch(
                    "src.engine.film_audio._synthesize_macos_say",
                    side_effect=lambda _t, p, _v, _r: (p.write_bytes(b"0" * 2048) or p),
                ) as mock_say,
                patch("subprocess.run"),
                patch("src.engine.film_audio.probe_audio_duration_sec", return_value=2.0),
                patch(
                    "src.engine.film_audio.validate_shot_audio_timeline",
                    return_value=[{"shot_id": 1}],
                ),
            ):
                report = prepare_audio(
                    shots, tmp_dir, "ffmpeg", "Tingting", 178, tts_engine="auto"
                )
            self.assertEqual(mock_say.call_count, 1)
            self.assertEqual(report, [{"shot_id": 1}])
            self.assertIn("Tingting", shots[0]["tts_provider"])
            self.assertIn("fallback", shots[0]["tts_provider"])

    def test_prepare_audio_explicit_gemini_fails_without_key(self):
        shots = [{"line": "第一句。", "seconds": 4}]
        with tempfile.TemporaryDirectory() as tmp:
            with patch("src.engine.film_audio.resolve_gemini_api_key", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                    prepare_audio(
                        shots, Path(tmp), "ffmpeg", "Tingting", 178, tts_engine="gemini"
                    )
