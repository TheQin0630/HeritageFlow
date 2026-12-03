#!/usr/bin/env python3
"""Regression test suite for HeritageFlow (zero external dependencies)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import run_demo
from src.kb.retriever import ArtifactHybridRetriever
from src.paths import ARTIFACTS_DIR, OUT_OF_KB_EVAL_QUERIES_PATH
from src.planner.planner import (
    _infer_transition_and_kv_policy,
    _parse_llm_json_content,
    generate_grounded_plan_offline,
    strip_negations,
)


class TestSanitizerAndLlmJson(unittest.TestCase):
    def test_strip_negations_and_crossfade_and_cjk(self) -> None:
        raw = (
            "A matte silver Tang ewer, no brass coating, without modern glass, "
            "slow dolly-in 银壶特写, then smoothly cross-fades into a palace hall."
        )
        clean, removed = strip_negations(raw)
        self.assertGreaterEqual(len(removed), 3)
        self.assertNotIn("no brass", clean.lower())
        self.assertNotIn("without modern", clean.lower())
        self.assertNotIn("cross-fade", clean.lower())
        self.assertNotIn("银壶", clean)
        self.assertTrue(clean.endswith("."))

    def test_strip_negations_preserves_not_only(self) -> None:
        raw = "The light reveals not only the matte silver body, but also the gilt horse relief."
        clean, removed = strip_negations(raw)
        self.assertEqual(removed, [])
        self.assertIn("not only the matte silver body", clean)

    def test_parse_llm_json_with_markdown_fences(self) -> None:
        fenced = '```json\n{"shots": [{"shot_id": 1}]}\n```'
        parsed = _parse_llm_json_content(fenced)
        self.assertEqual(parsed["shots"][0]["shot_id"], 1)


class TestKvRouting(unittest.TestCase):
    def test_museum_to_historical_jump_resets_kv(self) -> None:
        prev = {
            "shot_role": "macro_craft_reveal",
            "key_entities": ["goujian_sword"],
            "primary_motion": "slow macro glide",
        }
        curr = {
            "shot_role": "ancient_bronze_forging",
            "key_entities": ["bronze_foundry", "goujian_sword"],
            "primary_motion": "molten bronze poured into clay molds",
        }
        trans, policy, _, reason = _infer_transition_and_kv_policy(
            idx=1,
            shot=curr,
            prev_shot=prev,
            artifact_entities={"goujian_sword"},
            has_reference=False,
        )
        self.assertEqual(trans, "hard_cut")
        self.assertEqual(policy, "reset_kv_cache")
        self.assertIn("jump", reason)

    def test_in_scene_evolution_keeps_kv(self) -> None:
        prev = {
            "shot_role": "lighting_and_craft",
            "key_entities": ["changxin_palace_lamp"],
            "primary_motion": "oil flame flickers",
        }
        curr = {
            "shot_role": "eco_engineering_demo",
            "key_entities": ["changxin_palace_lamp", "lamp_smoke_flow"],
            "primary_motion": "curved bronze shade slides smoothly",
        }
        trans, policy, _, _ = _infer_transition_and_kv_policy(
            idx=1,
            shot=curr,
            prev_shot=prev,
            artifact_entities={"changxin_palace_lamp"},
            has_reference=False,
        )
        self.assertEqual(trans, "continuous")
        self.assertEqual(policy, "keep_and_decay_kv")

    def test_return_to_artifact_reanchors_with_ref(self) -> None:
        prev = {
            "shot_role": "historical_scene",
            "key_entities": ["dancing_horse"],
            "involves_artifact": False,
            "primary_motion": "horse dances",
        }
        curr = {
            "shot_role": "artifact_return",
            "key_entities": ["gilt_silver_ewer"],
            "involves_artifact": True,
            "primary_motion": "macro close-up",
        }
        trans, policy, _, _ = _infer_transition_and_kv_policy(
            idx=2,
            shot=curr,
            prev_shot=prev,
            artifact_entities={"gilt_silver_ewer"},
            has_reference=True,
        )
        self.assertEqual(trans, "return_to_artifact")
        self.assertEqual(policy, "reanchor_reference")


class TestRunDemoOverridesAndQuoting(unittest.TestCase):
    def test_same_basename_intro_and_return_refs_do_not_collide(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            dir_a = tmp / "front"
            dir_b = tmp / "detail"
            dir_a.mkdir()
            dir_b.mkdir()
            img_a = dir_a / "photo.jpg"
            img_b = dir_b / "photo.jpg"
            img_a.write_bytes(b"front-bytes")
            img_b.write_bytes(b"detail-bytes")

            base_manifest = tmp / "base_manifest.json"
            base_manifest.write_text(
                json.dumps(
                    {
                        "artifact_id": "qin_kneeling_archer",
                        "shots": [
                            {"shot_id": 1, "kv_cache_policy": "init_from_anchor"},
                            {"shot_id": 2, "kv_cache_policy": "reset_kv_cache"},
                            {"shot_id": 3, "kv_cache_policy": "reset_kv_cache"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            _, manifest, ref_files = run_demo.prepare_run_manifest(
                base_manifest_path=base_manifest,
                stage_dir=tmp / "stage",
                artifact_id="qin_kneeling_archer",
                ref_image=str(img_a),
                ref_fit="pad",
                return_ref_image=str(img_b),
                return_ref_fit="crop",
            )
            self.assertEqual(len(ref_files), 2)
            dest_names = [dest for _, dest in ref_files]
            self.assertNotEqual(dest_names[0], dest_names[1])
            self.assertEqual(manifest["shots"][0]["reference_image"], dest_names[0])
            self.assertEqual(manifest["shots"][-1]["reference_image"], dest_names[1])
            self.assertEqual(manifest["shots"][0]["kv_cache_policy"], "init_from_reference")
            self.assertEqual(manifest["shots"][-1]["kv_cache_policy"], "reanchor_reference")

    def test_shell_quote_path_preserves_tilde_and_quotes_spaces(self) -> None:
        self.assertEqual(run_demo.shell_quote_path("~/projects/CausVid"), "~/projects/CausVid")
        self.assertEqual(run_demo.shell_quote_path("~/my dir/a b"), "~/'my dir/a b'")
        self.assertEqual(run_demo.shell_quote_path("/tmp/dir with space"), "'/tmp/dir with space'")


class TestRetrieverAndOfflinePlans(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = ArtifactHybridRetriever()

    def test_all_12_artifacts_match_and_compile_cleanly(self) -> None:
        for fp in sorted(ARTIFACTS_DIR.glob("*.json")):
            rec = json.loads(fp.read_text(encoding="utf-8"))
            m = rec["metadata"]
            q = f"请为{m['dynasty']}{m['name_zh']}设计多镜头历史叙事视频规划"
            pack = self.retriever.get_knowledge_pack(q, top_k=4)
            self.assertTrue(pack["matched"], f"failed to match {rec['artifact_id']}")
            self.assertEqual(pack["primary_artifact"]["artifact_id"], rec["artifact_id"])
            plan = generate_grounded_plan_offline(q, pack)
            self.assertGreaterEqual(len(plan["shots"]), 2)
            for s in plan["shots"]:
                _, removed = strip_negations(s["shot_prompt_en"])
                self.assertEqual(removed, [], f"negation leaked in {rec['artifact_id']}: {removed}")

    def test_out_of_kb_queries_rejected(self) -> None:
        queries = json.loads(OUT_OF_KB_EVAL_QUERIES_PATH.read_text(encoding="utf-8"))
        for item in queries:
            pack = self.retriever.get_knowledge_pack(item["query"], top_k=4)
            self.assertFalse(
                pack["matched"],
                f"Expected rejection for {item['qid']} ({item['query']}), got {pack.get('primary_artifact')}",
            )


class TestV4ShotSpecsAndArchetypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = ArtifactHybridRetriever()

    def test_v4_shot_specs_validation_clean(self) -> None:
        from src.kb.validate_kb import validate_shot_specs

        spec_cnt, errs = validate_shot_specs(strict_authentic_images=True)
        self.assertGreaterEqual(spec_cnt, 4)
        self.assertEqual(errs, [], f"V4 shot specs validation errors: {errs}")

    def test_archetype_two_layer_inheritance_for_non_spec_artifact(self) -> None:
        # Artifact without dedicated shot_spec should still inherit V4 archetype defaults
        pack = self.retriever.get_knowledge_pack("请为王希孟千里江山图设计多镜头视频", top_k=4)
        self.assertTrue(pack["matched"])
        plan = generate_grounded_plan_offline("请为王希孟千里江山图设计多镜头视频", pack)
        self.assertEqual(plan["shots"][0]["archetype_id"], "scroll_painting")
        self.assertIn(plan["shots"][0]["camera_motion_budget"], {"low", "medium", "high"})
        self.assertEqual(plan["shots"][0]["reference_fit"], "crop")

    def test_v4_spec_explicit_frames_and_save_roundtrip(self) -> None:
        from src.planner.planner import save_plan_as_shot_spec

        pack = self.retriever.get_knowledge_pack("请为曾侯乙编钟设计多镜头历史叙事视频", top_k=4)
        plan = generate_grounded_plan_offline("请为曾侯乙编钟设计多镜头历史叙事视频", pack)
        self.assertEqual(plan["shot_spec_version"], "v4")
        self.assertEqual(plan["shots"][1]["num_latent_frames"], 24)
        with tempfile.TemporaryDirectory() as tmpdir:
            out_fp = save_plan_as_shot_spec(plan, out_path=Path(tmpdir) / "test_spec.json", category_zh="青铜器")
            saved = json.loads(out_fp.read_text(encoding="utf-8"))
            self.assertEqual(saved["spec_version"], "v4")
            self.assertEqual(saved["archetype"], "青铜器")
            self.assertEqual(len(saved["shots"]), len(plan["shots"]))


if __name__ == "__main__":
    unittest.main()
