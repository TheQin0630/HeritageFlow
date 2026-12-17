#!/usr/bin/env python3
"""T5: Minimal Neo4j multimodal evidence subgraph store for the Tang gilt silver ewer.

Design rules:
  1. Idempotent MERGE imports (re-importing creates zero duplicate nodes or edges).
  2. Explicit Neo4jConnectionError on disconnect/auth failure — NEVER silently falls back to JSON.
  3. Supports official `neo4j` Bolt driver when installed, or Neo4j's built-in HTTP Transactional
     Cypher API (`/db/<db>/tx/commit`) with zero third-party dependencies.
  4. Multi-hop evidence queries return structured claims, annotated regions, and explicit
     evidence paths; unknown parts/motifs explicitly return `missing_evidence`.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.taxonomy import normalize_dynasty
from src.kb.region_evidence import load_region_registry
from src.paths import ARTIFACTS_DIR, AUDIO_REGISTRY_PATH, EVIDENCE_ASSETS_DIR, EVIDENCE_CONFIGS_DIR, SHOT_SPECS_DIR, VIDEO_REGISTRY_PATH

try:
    from neo4j import GraphDatabase  # type: ignore
except ImportError:  # pragma: no cover - HTTP Cypher API fallback
    GraphDatabase = None  # type: ignore


class Neo4jConnectionError(RuntimeError):
    """Raised whenever the Neo4j instance is unreachable, unauthorized, or returns a Cypher error."""


@dataclass(frozen=True)
class Neo4jConfig:
    http_url: str = "http://127.0.0.1:7474"
    bolt_uri: str = "bolt://127.0.0.1:7687"
    user: str = "neo4j"
    password: str = "heritageflow123"
    database: str = "neo4j"
    timeout_sec: float = 10.0

    @classmethod
    def from_env(cls) -> "Neo4jConfig":
        return cls(
            http_url=os.getenv("NEO4J_HTTP_URL", "http://127.0.0.1:7474").rstrip("/"),
            bolt_uri=os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
            user=os.getenv("NEO4J_USER", "neo4j"),
            password=os.getenv("NEO4J_PASSWORD", "heritageflow123"),
            database=os.getenv("NEO4J_DATABASE", "neo4j"),
            timeout_sec=float(os.getenv("NEO4J_TIMEOUT_SEC", "10.0")),
        )


class Neo4jEvidenceStore:
    """Real Neo4j client for HeritageFlow V5 artifact evidence subgraphs."""

    def __init__(self, config: Neo4jConfig | None = None, prefer_bolt: bool = True) -> None:
        self.config = config or Neo4jConfig.from_env()
        self.prefer_bolt = prefer_bolt and (GraphDatabase is not None)
        self._driver = None

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    def __enter__(self) -> "Neo4jEvidenceStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def run_cypher(self, query: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Execute a Cypher statement against a live Neo4j server; raises Neo4jConnectionError on failure."""
        params = parameters or {}
        if self.prefer_bolt and GraphDatabase is not None:
            return self._run_via_bolt(query, params)
        return self._run_via_http(query, params)

    def _run_via_bolt(self, query: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            if self._driver is None:
                self._driver = GraphDatabase.driver(
                    self.config.bolt_uri, auth=(self.config.user, self.config.password)
                )
            with self._driver.session(database=self.config.database) as session:
                res = session.run(query, params)
                return [dict(record) for record in res]
        except Exception as exc:
            raise Neo4jConnectionError(f"Neo4j Bolt query failed ({self.config.bolt_uri}): {exc}") from exc

    def _run_via_http(self, query: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        endpoint = f"{self.config.http_url}/db/{self.config.database}/tx/commit"
        payload = json.dumps({"statements": [{"statement": query, "parameters": params}]}).encode("utf-8")
        token = base64.b64encode(f"{self.config.user}:{self.config.password}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Basic {token}",
            },
        )
        try:
            open_request = urllib.request.urlopen
            if urllib.parse.urlsplit(endpoint).hostname in {"localhost", "127.0.0.1", "::1"}:
                open_request = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
            with open_request(req, timeout=self.config.timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise Neo4jConnectionError(f"Neo4j HTTP {exc.code} at {endpoint}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise Neo4jConnectionError(f"Cannot connect to Neo4j at {endpoint}: {exc}") from exc

        errors = body.get("errors") or []
        if errors:
            msg = "; ".join(f"{e.get('code')}: {e.get('message')}" for e in errors)
            raise Neo4jConnectionError(f"Neo4j Cypher error: {msg}")

        results = body.get("results") or []
        if not results:
            return []
        cols = results[0].get("columns") or []
        rows: list[dict[str, Any]] = []
        for entry in results[0].get("data") or []:
            vals = entry.get("row") or []
            rows.append(dict(zip(cols, vals)))
        return rows

    def ping(self) -> bool:
        rows = self.run_cypher("RETURN 1 AS ok")
        return bool(rows and rows[0].get("ok") == 1)

    def ensure_constraints(self) -> None:
        ddl = [
            "CREATE CONSTRAINT dynasty_name_unique IF NOT EXISTS FOR (d:Dynasty) REQUIRE d.name IS UNIQUE",
            "CREATE CONSTRAINT museum_name_unique IF NOT EXISTS FOR (m:Museum) REQUIRE m.name IS UNIQUE",
            "CREATE CONSTRAINT artifact_id_uniq IF NOT EXISTS FOR (a:Artifact) REQUIRE a.artifact_id IS UNIQUE",
            "CREATE CONSTRAINT part_id_uniq IF NOT EXISTS FOR (p:Part) REQUIRE p.part_id IS UNIQUE",
            "CREATE CONSTRAINT motif_id_uniq IF NOT EXISTS FOR (m:Motif) REQUIRE m.motif_id IS UNIQUE",
            "CREATE CONSTRAINT claim_id_uniq IF NOT EXISTS FOR (c:Claim) REQUIRE c.claim_id IS UNIQUE",
            "CREATE CONSTRAINT asset_id_uniq IF NOT EXISTS FOR (v:VisualAsset) REQUIRE v.asset_id IS UNIQUE",
            "CREATE CONSTRAINT region_id_uniq IF NOT EXISTS FOR (r:Region) REQUIRE r.region_id IS UNIQUE",
            "CREATE CONSTRAINT source_id_uniq IF NOT EXISTS FOR (s:Source) REQUIRE s.source_id IS UNIQUE",
            "CREATE CONSTRAINT passage_id_uniq IF NOT EXISTS FOR (p:Passage) REQUIRE p.passage_id IS UNIQUE",
            "CREATE CONSTRAINT audio_id_uniq IF NOT EXISTS FOR (au:AudioAsset) REQUIRE au.audio_id IS UNIQUE",
            "CREATE CONSTRAINT video_id_uniq IF NOT EXISTS FOR (vd:VideoAsset) REQUIRE vd.video_id IS UNIQUE",
        ]
        for stmt in ddl:
            self.run_cypher(stmt)

    def import_catalog(self) -> dict[str, int]:
        """Synchronize full 63-artifact catalog (Dynasty, Museum, Sources, Passages, Motifs, Claims, VisualAssets) idempotently."""
        rows = []
        source_rows = []
        passage_rows = []
        motif_rows = []
        claim_rows = []
        visual_rows = []

        for path in sorted(ARTIFACTS_DIR.glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            aid = record["artifact_id"]
            meta = record["metadata"]
            vspec = record.get("visual_spec", {})
            ncues = record.get("narrative_cues", {})
            raw = meta["dynasty"].strip()
            dynasty = meta.get("dynasty_norm") or normalize_dynasty(raw)
            if any(marker in raw for marker in ("；", "/", "商周", "汉晋")) or dynasty == "其他":
                dynasty = raw
            rows.append({
                "id": aid,
                "name": meta["name_zh"],
                "name_en": meta.get("name_en", ""),
                "raw": raw,
                "dynasty": dynasty,
                "museum": meta["collection_museum"].strip(),
                "category": meta.get("category", ""),
                "excavation_site": meta.get("excavation_site", ""),
            })

            sources = meta.get("sources", [])
            primary_source_id = None
            for src in sources:
                sid = f"{aid}__{src['source_id']}" if aid != "tang_gilt_silver_ewer" else src["source_id"]
                if primary_source_id is None:
                    primary_source_id = sid
                source_rows.append({
                    "source_id": sid,
                    "title": src.get("title", ""),
                    "institution": src.get("institution_or_author", ""),
                    "type": src.get("type", ""),
                    "url": src.get("url", ""),
                })

            passages = record.get("source_passages", [])
            for pas in passages:
                pid = f"{aid}__{pas['passage_id']}" if aid != "tang_gilt_silver_ewer" else pas["passage_id"]
                sid = f"{aid}__{pas['source_id']}" if aid != "tang_gilt_silver_ewer" else pas["source_id"]
                passage_rows.append({
                    "passage_id": pid,
                    "source_id": sid,
                    "topic": pas.get("topic", ""),
                    "content": pas.get("content", ""),
                    "fact_level": pas.get("fact_level", ""),
                })

            # Preserve silver ewer's dedicated hand-curated V5 subgraph; enrich all other artifacts from verified KB JSON
            if aid != "tang_gilt_silver_ewer":
                for idx, motif_text in enumerate(vspec.get("key_motifs", []), start=1):
                    mid = f"{aid}__motif_{idx:02d}"
                    motif_rows.append({
                        "artifact_id": aid,
                        "motif_id": mid,
                        "name_zh": str(motif_text).strip(),
                        "keywords": [str(motif_text).strip()],
                    })

                verified_facts = (ncues.get("fact_vs_inference_boundary") or {}).get("verified_facts", [])
                for idx, fact_text in enumerate(verified_facts, start=1):
                    cid = f"{aid}__kb_claim_{idx:02d}"
                    target_mid = f"{aid}__motif_{min(idx, max(1, len(vspec.get('key_motifs', [])))):02d}" if vspec.get("key_motifs") else None
                    claim_rows.append({
                        "artifact_id": aid,
                        "claim_id": cid,
                        "motif_id": target_mid,
                        "claim_text_zh": str(fact_text).strip(),
                        "evidence_boundary": "verified_kb_fact",
                        "source_id": primary_source_id,
                    })

                for idx, rel_img in enumerate((record.get("media_assets") or {}).get("reference_images", []), start=1):
                    visual_rows.append({
                        "artifact_id": aid,
                        "asset_id": f"{aid}__ref_img_{idx:02d}",
                        "rel_path": str(rel_img),
                        "source_id": primary_source_id,
                    })

        self.ensure_constraints()
        summary = self.run_cypher(
            """
            UNWIND $rows AS row
            MERGE (a:Artifact {artifact_id: row.id})
            SET a.name_zh = row.name,
                a.name_en = row.name_en,
                a.dynasty = row.raw,
                a.museum = row.museum,
                a.category = row.category,
                a.excavation_site = row.excavation_site
            MERGE (d:Dynasty {name: row.dynasty})
            MERGE (m:Museum {name: row.museum})
            MERGE (a)-[:BELONGS_TO_DYNASTY]->(d)
            MERGE (a)-[:HOUSED_IN]->(m)
            WITH a, d, m
            OPTIONAL MATCH (a)-[old:BELONGS_TO_DYNASTY|HOUSED_IN]->(previous)
            WHERE previous <> d AND previous <> m
            DELETE old
            RETURN count(DISTINCT a) AS artifacts, count(DISTINCT d) AS dynasties,
                   count(DISTINCT m) AS museums
            """, {"rows": rows},
        )[0]

        if source_rows:
            self.run_cypher(
                """
                UNWIND $rows AS row
                MERGE (s:Source {source_id: row.source_id})
                SET s.title = row.title,
                    s.institution = row.institution,
                    s.type = row.type,
                    s.url = row.url
                """,
                {"rows": source_rows},
            )
        if passage_rows:
            self.run_cypher(
                """
                UNWIND $rows AS row
                MERGE (p:Passage {passage_id: row.passage_id})
                SET p.topic = row.topic,
                    p.content = row.content,
                    p.fact_level = row.fact_level
                WITH p, row
                MATCH (s:Source {source_id: row.source_id})
                MERGE (p)-[:FROM_SOURCE]->(s)
                """,
                {"rows": passage_rows},
            )
        if motif_rows:
            self.run_cypher(
                """
                UNWIND $rows AS row
                MATCH (a:Artifact {artifact_id: row.artifact_id})
                MERGE (m:Motif {motif_id: row.motif_id})
                SET m.name_zh = row.name_zh,
                    m.keywords = row.keywords
                MERGE (a)-[:HAS_MOTIF]->(m)
                """,
                {"rows": motif_rows},
            )
        if claim_rows:
            self.run_cypher(
                """
                UNWIND $rows AS row
                MERGE (c:Claim {claim_id: row.claim_id})
                SET c.claim_text_zh = row.claim_text_zh,
                    c.evidence_boundary = row.evidence_boundary
                WITH c, row
                OPTIONAL MATCH (m:Motif {motif_id: row.motif_id})
                FOREACH (_ IN CASE WHEN m IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (m)-[:HAS_CLAIM]->(c)
                )
                WITH c, row
                OPTIONAL MATCH (s:Source {source_id: row.source_id})
                FOREACH (_ IN CASE WHEN s IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (c)-[:SUPPORTED_BY]->(s)
                )
                """,
                {"rows": claim_rows},
            )
        if visual_rows:
            self.run_cypher(
                """
                UNWIND $rows AS row
                MATCH (a:Artifact {artifact_id: row.artifact_id})
                MERGE (v:VisualAsset {asset_id: row.asset_id})
                SET v.rel_path = row.rel_path
                MERGE (a)-[:HAS_VISUAL_ASSET]->(v)
                WITH v, row
                OPTIONAL MATCH (s:Source {source_id: row.source_id})
                FOREACH (_ IN CASE WHEN s IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (v)-[:FROM_SOURCE]->(s)
                )
                """,
                {"rows": visual_rows},
            )

        return summary

    def catalog_graph(self, artifact_id: str) -> dict[str, Any] | None:
        rows = self.run_cypher(
            """
            MATCH (d:Dynasty)<-[:BELONGS_TO_DYNASTY]-(a:Artifact {artifact_id:$id})
                  -[:HOUSED_IN]->(m:Museum)
            RETURN d.name AS dynasty, m.name AS museum,
                [(d)<-[:BELONGS_TO_DYNASTY]-(b:Artifact) WHERE b <> a |
                    b{.artifact_id, .name_zh}] AS same_dynasty,
                [(m)<-[:HOUSED_IN]-(b:Artifact) WHERE b <> a |
                    b{.artifact_id, .name_zh}] AS same_museum
            """, {"id": artifact_id},
        )
        if not rows:
            return None
        evidence = self.run_cypher(
            """
            MATCH (:Artifact {artifact_id:$id})-[:HAS_PART|HAS_MOTIF]->(t)
            OPTIONAL MATCH (t)-[:HAS_CLAIM]->(c:Claim)-[:SUPPORTED_BY]->(ref)
            OPTIONAL MATCH (ref)-[:FROM_SOURCE]->(s:Source)
            WITH t, c, coalesce(s, ref) AS source
            RETURN coalesce(t.part_id, t.motif_id) AS target, t.name_zh AS name,
                   collect(DISTINCT c{.claim_text_zh, title:source.title, url:source.url}) AS claims
            ORDER BY target
            """, {"id": artifact_id},
        )
        return {**rows[0], "evidence": evidence}

    def import_silver_ewer_subgraph(
        self,
        artifact_path: Path | None = None,
        v5_spec_path: Path | None = None,
        regions_config_dir: Path = EVIDENCE_CONFIGS_DIR,
        derived_assets_dir: Path = EVIDENCE_ASSETS_DIR,
    ) -> dict[str, int]:
        """Idempotently MERGE the Tang gilt silver ewer multimodal evidence subgraph into Neo4j."""
        self.ensure_constraints()

        art_p = artifact_path or (ARTIFACTS_DIR / "tang_gilt_silver_ewer.json")
        spec_p = v5_spec_path or (SHOT_SPECS_DIR / "v5" / "tang_gilt_silver_ewer_artifact_only.json")
        artifact = json.loads(art_p.read_text(encoding="utf-8"))
        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        reg_cfg = load_region_registry("tang_gilt_silver_ewer", config_dir=regions_config_dir)

        derived_by_region: dict[str, dict[str, Any]] = {}
        derived_manifest_path = derived_assets_dir / "tang_gilt_silver_ewer" / "derived_manifest.json"
        if derived_manifest_path.exists():
            dm = json.loads(derived_manifest_path.read_text(encoding="utf-8"))
            derived_by_region = {r["region_id"]: r for r in dm.get("regions", [])}

        aid = artifact["artifact_id"]
        meta = artifact["metadata"]

        # 1. Artifact node
        self.run_cypher(
            """
            MERGE (a:Artifact {artifact_id: $artifact_id})
            SET a.name_zh = $name_zh,
                a.name_en = $name_en,
                a.dynasty = $dynasty,
                a.museum = $museum,
                a.category = $category
            """,
            {
                "artifact_id": aid,
                "name_zh": meta["name_zh"],
                "name_en": meta["name_en"],
                "dynasty": meta["dynasty"],
                "museum": meta["collection_museum"],
                "category": meta["category"],
            },
        )

        # 2. Sources & Passages
        for src in meta.get("sources", []):
            self.run_cypher(
                """
                MERGE (s:Source {source_id: $source_id})
                SET s.title = $title,
                    s.institution = $institution,
                    s.type = $type,
                    s.url = $url
                """,
                {
                    "source_id": src["source_id"],
                    "title": src.get("title", ""),
                    "institution": src.get("institution_or_author", ""),
                    "type": src.get("type", ""),
                    "url": src.get("url", ""),
                },
            )

        for pas in artifact.get("source_passages", []):
            self.run_cypher(
                """
                MERGE (p:Passage {passage_id: $passage_id})
                SET p.topic = $topic,
                    p.content = $content,
                    p.fact_level = $fact_level
                WITH p
                MATCH (s:Source {source_id: $source_id})
                MERGE (p)-[:FROM_SOURCE]->(s)
                """,
                {
                    "passage_id": pas["passage_id"],
                    "topic": pas.get("topic", ""),
                    "content": pas.get("content", ""),
                    "fact_level": pas.get("fact_level", ""),
                    "source_id": pas["source_id"],
                },
            )

        # 3. Parts & Motifs (explicit domain taxonomy for silver ewer)
        parts = [
            {
                "part_id": "full_leather_pouch_body_and_handle",
                "name_zh": "仿皮囊壶全器器型与提梁结构",
                "keywords": ["全貌", "整器", "皮囊壶", "器型", "提梁", "银链", "覆莲盖", "full_leather_pouch_body_and_handle"],
            },
            {
                "part_id": "full_ewer_identity_recap",
                "name_zh": "银壶整体工艺与胡汉融合形制回顾",
                "keywords": ["回顾", "整体", "总结", "胡汉融合", "full_ewer_identity_recap"],
            },
        ]
        for pt in parts:
            self.run_cypher(
                """
                MATCH (a:Artifact {artifact_id: $artifact_id})
                MERGE (p:Part {part_id: $part_id})
                SET p.name_zh = $name_zh,
                    p.keywords = $keywords
                MERGE (a)-[:HAS_PART]->(p)
                """,
                {"artifact_id": aid, **pt},
            )

        motifs = [
            {
                "motif_id": "gilt_dancing_horse_cup_relief",
                "name_zh": "壶腹鎏金舞马衔杯纹饰",
                "keywords": ["舞马", "舞马纹", "舞马纹饰", "舞马衔杯", "衔杯", "dancing horse", "gilt_dancing_horse_cup_relief"],
            }
        ]
        for mt in motifs:
            self.run_cypher(
                """
                MATCH (a:Artifact {artifact_id: $artifact_id})
                MERGE (m:Motif {motif_id: $motif_id})
                SET m.name_zh = $name_zh,
                    m.keywords = $keywords
                MERGE (a)-[:HAS_MOTIF]->(m)
                """,
                {"artifact_id": aid, **mt},
            )

        # 4. VisualAssets & Regions
        for asset in reg_cfg.get("assets", []):
            self.run_cypher(
                """
                MERGE (v:VisualAsset {asset_id: $asset_id})
                SET v.rel_path = $rel_path,
                    v.width = $width,
                    v.height = $height,
                    v.sha256 = $sha256,
                    v.has_alpha = $has_alpha
                WITH v
                MATCH (s:Source {source_id: $source_id})
                MERGE (v)-[:FROM_SOURCE]->(s)
                """,
                {
                    "asset_id": asset["asset_id"],
                    "rel_path": asset["rel_path"],
                    "width": int(asset["width"]),
                    "height": int(asset["height"]),
                    "sha256": asset["sha256"],
                    "has_alpha": bool(asset.get("has_alpha", False)),
                    "source_id": asset["source_id"],
                },
            )

        for reg in reg_cfg.get("regions", []):
            rid = reg["region_id"]
            dinfo = derived_by_region.get(rid, {})
            self.run_cypher(
                """
                MERGE (r:Region {region_id: $region_id})
                SET r.part_or_motif = $part_or_motif,
                    r.view_type = $view_type,
                    r.bbox_norm = $bbox_norm,
                    r.target_width = $target_width,
                    r.target_height = $target_height,
                    r.human_verified = $human_verified,
                    r.derived_path = $derived_path,
                    r.derived_sha256 = $derived_sha256
                WITH r
                MATCH (v:VisualAsset {asset_id: $asset_id})
                MERGE (r)-[:DERIVED_FROM]->(v)
                """,
                {
                    "region_id": rid,
                    "part_or_motif": reg["part_or_motif"],
                    "view_type": reg["view_type"],
                    "bbox_norm": list(reg["bbox_norm"]),
                    "target_width": int(reg.get("target_width", 832)),
                    "target_height": int(reg.get("target_height", 480)),
                    "human_verified": bool(reg.get("human_verified", False)),
                    "derived_path": dinfo.get("derived_path", ""),
                    "derived_sha256": dinfo.get("derived_sha256", ""),
                    "asset_id": reg["asset_id"],
                },
            )

            # Bind Region to Part or Motif
            target_id = reg["part_or_motif"]
            self.run_cypher(
                """
                MATCH (r:Region {region_id: $region_id})
                OPTIONAL MATCH (p:Part {part_id: $target_id})
                FOREACH (_ IN CASE WHEN p IS NOT NULL THEN [1] ELSE [] END | MERGE (p)-[:DEPICTED_IN]->(r))
                WITH r
                OPTIONAL MATCH (m:Motif {motif_id: $target_id})
                FOREACH (_ IN CASE WHEN m IS NOT NULL THEN [1] ELSE [] END | MERGE (m)-[:DEPICTED_IN]->(r))
                """,
                {"region_id": rid, "target_id": target_id},
            )

        # Also bind full_ewer_identity_recap -> ewer_full_clean
        self.run_cypher(
            """
            MATCH (p:Part {part_id: 'full_ewer_identity_recap'}), (r:Region {region_id: 'ewer_full_clean'})
            MERGE (p)-[:DEPICTED_IN]->(r)
            """
        )

        # 5. Claims from V5 shot contract
        for shot in spec.get("shots", []):
            for eb in shot.get("evidence_bundles", []):
                target_id = eb.get("target_part_or_motif") or shot["target_part_or_motif"]
                self.run_cypher(
                    """
                    MERGE (c:Claim {claim_id: $claim_id})
                    SET c.claim_text_zh = $claim_text_zh,
                        c.evidence_boundary = $evidence_boundary,
                        c.target_part_or_motif = $target_id
                    WITH c
                    MATCH (p:Passage {passage_id: $passage_id})
                    MERGE (c)-[:SUPPORTED_BY]->(p)
                    WITH c
                    OPTIONAL MATCH (pt:Part {part_id: $target_id})
                    FOREACH (_ IN CASE WHEN pt IS NOT NULL THEN [1] ELSE [] END | MERGE (pt)-[:HAS_CLAIM]->(c))
                    WITH c
                    OPTIONAL MATCH (mt:Motif {motif_id: $target_id})
                    FOREACH (_ IN CASE WHEN mt IS NOT NULL THEN [1] ELSE [] END | MERGE (mt)-[:HAS_CLAIM]->(c))
                    """,
                    {
                        "claim_id": eb["claim_id"],
                        "claim_text_zh": eb["claim_text_zh"],
                        "evidence_boundary": eb["evidence_boundary"],
                        "passage_id": eb["passage_id"],
                        "target_id": target_id,
                    },
                )

        return self.count_subgraph_stats(aid)

    def count_subgraph_stats(self, artifact_id: str) -> dict[str, int]:
        rows = self.run_cypher(
            """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[r1:HAS_PART|HAS_MOTIF]->(t)
            OPTIONAL MATCH (t)-[r2:HAS_CLAIM]->(c:Claim)-[r3:SUPPORTED_BY]->(p:Passage)-[r4:FROM_SOURCE]->(s:Source)
            OPTIONAL MATCH (t)-[r5:DEPICTED_IN]->(rg:Region)-[r6:DERIVED_FROM]->(va:VisualAsset)
            RETURN
              count(DISTINCT a) AS artifacts,
              count(DISTINCT t) AS parts_and_motifs,
              count(DISTINCT c) AS claims,
              count(DISTINCT p) AS passages,
              count(DISTINCT s) AS sources,
              count(DISTINCT rg) AS regions,
              count(DISTINCT va) AS visual_assets
            """,
            {"artifact_id": artifact_id},
        )
        return {k: int(v) for k, v in (rows[0] if rows else {}).items()}

    def query_evidence_for_target(
        self,
        artifact_id: str,
        target_query: str,
    ) -> dict[str, Any]:
        """Multi-hop Neo4j query returning traceable claims, regions, and graph paths for a part/motif.

        If no matching Part/Motif exists in Neo4j, returns `evidence_status='missing_evidence'`
        explicitly (never silently substitutes a full-artifact image).
        """
        q = target_query.strip()
        if not q:
            return {
                "found": False,
                "artifact_id": artifact_id,
                "query": target_query,
                "evidence_status": "missing_evidence",
                "missing_evidence_reason": "Empty target_query provided.",
                "claims": [],
                "regions": [],
                "evidence_paths": [],
            }

        matches = self.run_cypher(
            """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[rel:HAS_PART|HAS_MOTIF]->(t)
            WHERE coalesce(t.part_id, t.motif_id) = $q
               OR coalesce(t.part_id, t.motif_id) = ($artifact_id + '__' + $q)
               OR toLower(coalesce(t.name_zh, '')) CONTAINS toLower($q)
               OR (size(coalesce(t.name_zh, '')) >= 2 AND toLower($q) CONTAINS toLower(coalesce(t.name_zh, '')))
               OR any(kw IN coalesce(t.keywords, []) WHERE toLower($q) CONTAINS toLower(kw) OR toLower(kw) CONTAINS toLower($q))
            RETURN
              type(rel) AS rel_type,
              labels(t)[0] AS node_label,
              coalesce(t.part_id, t.motif_id) AS target_id,
              t.name_zh AS name_zh
            ORDER BY
              CASE
                WHEN coalesce(t.part_id, t.motif_id) = $q THEN 0
                WHEN coalesce(t.part_id, t.motif_id) = ($artifact_id + '__' + $q) THEN 0
                ELSE 1
              END,
              target_id
            LIMIT 1
            """,
            {"artifact_id": artifact_id, "q": q},
        )

        if not matches:
            return {
                "found": False,
                "artifact_id": artifact_id,
                "query": target_query,
                "evidence_status": "missing_evidence",
                "missing_evidence_reason": (
                    f"No Part/Motif node matched '{target_query}' under Artifact '{artifact_id}' in Neo4j; "
                    "do NOT silently substitute an unrelated or full-body image."
                ),
                "claims": [],
                "regions": [],
                "evidence_paths": [],
            }

        m = matches[0]
        target_id = m["target_id"]
        node_label = m["node_label"]
        rel_type = m["rel_type"]

        claim_rows = self.run_cypher(
            """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[:HAS_PART|HAS_MOTIF]->(t)
            WHERE coalesce(t.part_id, t.motif_id) = $target_id
            MATCH (t)-[:HAS_CLAIM]->(c:Claim)
            OPTIONAL MATCH (c)-[:SUPPORTED_BY]->(p:Passage)-[:FROM_SOURCE]->(s1:Source)
            OPTIONAL MATCH (c)-[:SUPPORTED_BY]->(s2:Source)
            WITH c, p, coalesce(s1, s2) AS s
            WHERE s IS NOT NULL
            RETURN
              c.claim_id AS claim_id,
              c.claim_text_zh AS claim_text_zh,
              c.evidence_boundary AS evidence_boundary,
              p.passage_id AS passage_id,
              s.source_id AS source_id,
              s.title AS source_title,
              s.url AS source_url
            ORDER BY c.claim_id
            """,
            {"artifact_id": artifact_id, "target_id": target_id},
        )

        region_rows = self.run_cypher(
            """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[:HAS_PART|HAS_MOTIF]->(t)
            WHERE coalesce(t.part_id, t.motif_id) = $target_id
            MATCH (t)-[:DEPICTED_IN]->(r:Region)-[:DERIVED_FROM]->(v:VisualAsset)-[:FROM_SOURCE]->(s:Source)
            RETURN
              r.region_id AS region_id,
              r.view_type AS view_type,
              r.bbox_norm AS bbox_norm,
              r.derived_path AS derived_path,
              r.derived_sha256 AS derived_sha256,
              r.human_verified AS human_verified,
              v.asset_id AS asset_id,
              v.rel_path AS source_rel_path,
              s.source_id AS source_id
            ORDER BY r.region_id
            """,
            {"artifact_id": artifact_id, "target_id": target_id},
        )

        evidence_paths: list[str] = []
        for c in claim_rows:
            evidence_paths.append(
                f"Artifact:{artifact_id} -[{rel_type}]-> {node_label}:{target_id} "
                f"-[HAS_CLAIM]-> Claim:{c['claim_id']} -[SUPPORTED_BY]-> Passage:{c['passage_id']} "
                f"-[FROM_SOURCE]-> Source:{c['source_id']}"
            )
        for r in region_rows:
            evidence_paths.append(
                f"Artifact:{artifact_id} -[{rel_type}]-> {node_label}:{target_id} "
                f"-[DEPICTED_IN]-> Region:{r['region_id']} -[DERIVED_FROM]-> VisualAsset:{r['asset_id']} "
                f"-[FROM_SOURCE]-> Source:{r['source_id']}"
            )

        status = "ready" if (claim_rows and region_rows) else "missing_visual_evidence"
        miss_reason = None if status == "ready" else f"Matched '{target_id}' has no bound Region/Claim in Neo4j."
        return {
            "found": True,
            "artifact_id": artifact_id,
            "query": target_query,
            "matched_node": m,
            "evidence_status": status,
            "missing_evidence_reason": miss_reason,
            "claims": claim_rows,
            "regions": region_rows,
            "evidence_paths": evidence_paths,
        }

    def import_audio_assets(self, registry_path: Path | None = None) -> dict[str, int]:
        """Idempotently import verified AudioAsset nodes and HAS_AUDIO edges into Neo4j."""
        self.ensure_constraints()
        reg_path = registry_path or AUDIO_REGISTRY_PATH
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        assets = list(reg.get("assets", [])) + list(reg.get("reference_records", []))

        for a in assets:
            dur = a.get("duration_sec")
            self.run_cypher(
                """
                MERGE (au:AudioAsset {audio_id: $audio_id})
                SET au.role = $role,
                    au.rel_path = $rel_path,
                    au.duration_sec = $duration_sec,
                    au.sha256 = $sha256,
                    au.license = $license,
                    au.title = $title,
                    au.text_zh = $text_zh,
                    au.shot_id = $shot_id,
                    au.voice_source = $voice_source,
                    au.is_official_museum_voice = $is_official_museum_voice,
                    au.historical_boundary_note = $historical_boundary_note,
                    au.source_url = $source_url,
                    au.audio_status = $audio_status,
                    au.status_label_zh = $status_label_zh,
                    au.source_object_type = $source_object_type,
                    au.redistribution_allowed = $redistribution_allowed
                """,
                {
                    "audio_id": a["audio_id"],
                    "role": a["role"],
                    "rel_path": a.get("rel_path", ""),
                    "duration_sec": float(dur) if dur is not None else None,
                    "sha256": a.get("sha256", ""),
                    "license": a.get("license", ""),
                    "title": a.get("title", a["audio_id"]),
                    "text_zh": a.get("text_zh", ""),
                    "shot_id": a.get("shot_id"),
                    "voice_source": a.get("voice_source", ""),
                    "is_official_museum_voice": bool(a.get("is_official_museum_voice", False)),
                    "historical_boundary_note": a.get("historical_boundary_note", ""),
                    "source_url": a.get("source_url") or a.get("source_basis_url", ""),
                    "audio_status": a.get("audio_status", "verified_local"),
                    "status_label_zh": a.get("status_label_zh", "已核验本地音频"),
                    "source_object_type": a.get("source_object_type", "local_verified_audio"),
                    "redistribution_allowed": bool(a.get("redistribution_allowed", True)),
                },
            )
            linked_artifacts: list[str] = []
            if a.get("artifact_id"):
                linked_artifacts.append(str(a["artifact_id"]))
            for aid in a.get("suitable_artifacts") or []:
                if str(aid) not in linked_artifacts:
                    linked_artifacts.append(str(aid))
            for aid in linked_artifacts:
                self.run_cypher(
                    """
                    MERGE (art:Artifact {artifact_id: $artifact_id})
                    WITH art
                    MATCH (au:AudioAsset {audio_id: $audio_id})
                    MERGE (art)-[:HAS_AUDIO]->(au)
                    """,
                    {"artifact_id": aid, "audio_id": a["audio_id"]},
                )

        rows = self.run_cypher(
            """
            MATCH (au:AudioAsset)
            OPTIONAL MATCH (art:Artifact)-[r:HAS_AUDIO]->(au)
            RETURN count(DISTINCT au) AS audio_assets, count(DISTINCT r) AS has_audio_edges
            """
        )
        return {
            "audio_assets": int(rows[0]["audio_assets"]),
            "has_audio_edges": int(rows[0]["has_audio_edges"]),
        }

    def import_video_assets(self, registry_path: Path | None = None) -> dict[str, int]:
        """Idempotently import verified VideoAsset nodes and HAS_VIDEO edges into Neo4j."""
        self.ensure_constraints()
        reg_path = registry_path or VIDEO_REGISTRY_PATH
        if not reg_path.exists():
            return {"video_assets": 0, "has_video_edges": 0}
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        assets = list(reg.get("assets", []))
        for v in assets:
            dur = v.get("duration_sec")
            self.run_cypher(
                """
                MERGE (vd:VideoAsset {video_id: $video_id})
                SET vd.title = $title,
                    vd.role = $role,
                    vd.rel_path = $rel_path,
                    vd.duration_sec = $duration_sec,
                    vd.sha256 = $sha256,
                    vd.author = $author,
                    vd.license = $license,
                    vd.source_url = $source_url,
                    vd.historical_boundary_note = $historical_boundary_note
                """,
                {
                    "video_id": v["video_id"],
                    "title": v.get("title", v["video_id"]),
                    "role": v.get("role", "museum_documentary"),
                    "rel_path": v.get("rel_path", ""),
                    "duration_sec": float(dur) if dur is not None else None,
                    "sha256": v.get("sha256", ""),
                    "author": v.get("author", ""),
                    "license": v.get("license", ""),
                    "source_url": v.get("source_url", ""),
                    "historical_boundary_note": v.get("historical_boundary_note", ""),
                },
            )
            linked = []
            if v.get("artifact_id"):
                linked.append(str(v["artifact_id"]))
            for aid in v.get("suitable_artifacts") or []:
                if str(aid) not in linked:
                    linked.append(str(aid))
            for aid in linked:
                self.run_cypher(
                    """
                    MERGE (art:Artifact {artifact_id: $artifact_id})
                    WITH art
                    MATCH (vd:VideoAsset {video_id: $video_id})
                    MERGE (art)-[:HAS_VIDEO]->(vd)
                    """,
                    {"artifact_id": aid, "video_id": v["video_id"]},
                )
        rows = self.run_cypher(
            """
            MATCH (vd:VideoAsset)
            OPTIONAL MATCH (art:Artifact)-[r:HAS_VIDEO]->(vd)
            RETURN count(DISTINCT vd) AS video_assets, count(DISTINCT r) AS has_video_edges
            """
        )
        return {
            "video_assets": int(rows[0]["video_assets"]),
            "has_video_edges": int(rows[0]["has_video_edges"]),
        }

    def import_multimodal_part_claims(self, claims_path: Path | None = None) -> dict[str, int]:
        """Idempotently import verified part-level claims for additional core artifacts (archer, camel)."""
        self.ensure_constraints()
        cpath = claims_path or (EVIDENCE_CONFIGS_DIR / "multimodal_part_claims.json")
        claims = json.loads(cpath.read_text(encoding="utf-8"))

        part_keywords_map: dict[str, list[str]] = {
            "body_armour": ["身甲", "肩甲", "铠甲", "甲片", "全貌", "跪姿", "跪射"],
            "shoe_tread": ["鞋底", "鞋纹", "针脚", "右鞋底", "鞋底纹路"],
            "hair_plaits": ["编发", "发髻", "偏髻", "发辫", "头饰"],
            "armour_ribbons": ["甲带", "连缀带", "甲片连缀带", "红带"],
            "surviving_pigment": ["彩绘", "朱红", "颜料", "残留彩绘"],
            "camel_base": ["骆驼", "底座", "全貌", "引颈长嘶", "三彩骆驼"],
            "back_platform": ["平台", "驼背平台", "毛毯", "彩毯", "菱格毯"],
            "seven_seated_men": ["乐手", "七名男乐手", "乐队", "奏乐", "汉服乐手", "乐器"],
            "standing_singer": ["女歌者", "中央女歌者", "歌唱", "站立女子"],
            "singer_dress": ["女歌者服饰", "高束腰长裙", "长裙"],
            "three_tier_eight_groups_65_bells": ["三层", "八组", "65件", "全貌", "曲尺形钟架", "铭文", "3755字"],
            "zhenggu_strike_zone": ["正鼓", "正鼓部", "正击", "一钟双音", "正面敲击"],
            "cegu_strike_zone": ["侧鼓", "侧鼓部", "侧击", "一钟双音", "侧面敲击", "错金铭文"],
            "original_1978_premiere_and_replica_boundary": ["1978", "原件首演", "测音", "复制件", "1984", "证据边界"],
            "bronze_warrior_pillar_and_beam": ["青铜武士", "武士立柱", "漆木横梁", "彩绘横梁"],
        }

        for idx, item in enumerate(claims, start=1):
            aid = str(item["artifact_id"])
            raw_part = str(item["part_or_motif_id"])
            part_id = f"{aid}__{raw_part}"
            claim_id = f"{aid}__claim_{raw_part}"
            source_id = f"{aid}__src_{idx:02d}"
            kws = part_keywords_map.get(raw_part, [str(item["part_name_zh"])])
            art_file = ARTIFACTS_DIR / f"{aid}.json"
            art_name = aid
            if art_file.exists():
                art_doc = json.loads(art_file.read_text(encoding="utf-8"))
                art_name = art_doc.get("metadata", {}).get("name_zh") or art_doc.get("name_zh", aid)

            self.run_cypher(
                """
                MERGE (a:Artifact {artifact_id: $artifact_id})
                ON CREATE SET a.name_zh = $name_zh
                MERGE (p:Part {part_id: $part_id})
                SET p.name_zh = $part_name_zh,
                    p.scope_note = $scope_note,
                    p.keywords = $keywords
                MERGE (a)-[:HAS_PART]->(p)
                MERGE (c:Claim {claim_id: $claim_id})
                SET c.claim_text_zh = $claim_text_zh,
                    c.cultural_meaning_zh = $cultural_meaning_zh,
                    c.evidence_boundary = $evidence_boundary,
                    c.cultural_meaning_boundary = $cultural_meaning_boundary,
                    c.scope_note = $scope_note
                MERGE (p)-[:HAS_CLAIM]->(c)
                MERGE (s:Source {source_id: $source_id})
                SET s.title = $source_title,
                    s.url = $source_url
                MERGE (c)-[:SUPPORTED_BY]->(s)
                """,
                {
                    "artifact_id": aid,
                    "name_zh": art_name,
                    "part_id": part_id,
                    "part_name_zh": item["part_name_zh"],
                    "keywords": kws,
                    "claim_id": claim_id,
                    "claim_text_zh": item["claim_text_zh"],
                    "cultural_meaning_zh": item["cultural_meaning_zh"],
                    "evidence_boundary": item["evidence_boundary"],
                    "cultural_meaning_boundary": item.get("cultural_meaning_boundary", ""),
                    "scope_note": item.get("scope_note", ""),
                    "source_id": source_id,
                    "source_title": item["source_title"],
                    "source_url": item["source_url"],
                },
            )

        rows = self.run_cypher(
            """
            MATCH (a:Artifact)-[:HAS_PART]->(p:Part)-[:HAS_CLAIM]->(c:Claim)
            WHERE a.artifact_id IN ['qin_kneeling_archer', 'tang_sancai_camel_musicians']
            RETURN count(DISTINCT a) AS artifacts, count(DISTINCT p) AS parts, count(DISTINCT c) AS claims
            """
        )
        return {
            "artifacts": int(rows[0]["artifacts"]),
            "parts": int(rows[0]["parts"]),
            "claims": int(rows[0]["claims"]),
        }

    def import_artifact_v5_regions(self, artifact_id: str) -> dict[str, int]:
        """Idempotently import VisualAsset, Region, and Part-[:DEPICTED_IN]->Region for any V5 artifact."""
        self.ensure_constraints()
        reg_path = EVIDENCE_CONFIGS_DIR / f"{artifact_id}_regions.json"
        if not reg_path.exists():
            raise FileNotFoundError(f"V5 region evidence registry not found: {reg_path}")
        reg = load_region_registry(artifact_id)

        derived_by_id: dict[str, dict[str, Any]] = {}
        derived_manifest_path = EVIDENCE_ASSETS_DIR / artifact_id / "derived_manifest.json"
        if derived_manifest_path.exists():
            dm = json.loads(derived_manifest_path.read_text(encoding="utf-8"))
            derived_by_id = {r["region_id"]: r for r in dm.get("regions", [])}

        for asset in reg.get("assets", []):
            self.run_cypher(
                """
                MERGE (a:Artifact {artifact_id: $artifact_id})
                MERGE (v:VisualAsset {asset_id: $asset_id})
                SET v.rel_path = $rel_path,
                    v.width = $width,
                    v.height = $height,
                    v.sha256 = $sha256,
                    v.notes = $notes
                MERGE (a)-[:HAS_VISUAL_ASSET]->(v)
                MERGE (s:Source {source_id: $source_id})
                MERGE (v)-[:FROM_SOURCE]->(s)
                """,
                {
                    "artifact_id": artifact_id,
                    "asset_id": asset["asset_id"],
                    "rel_path": asset["rel_path"],
                    "width": int(asset["width"]),
                    "height": int(asset["height"]),
                    "sha256": asset["sha256"],
                    "notes": asset.get("notes", ""),
                    "source_id": asset["source_id"],
                },
            )

        for r in reg.get("regions", []):
            rid = r["region_id"]
            dinfo = derived_by_id.get(rid, {})
            part_id = f"{artifact_id}__{r['part_or_motif']}"
            self.run_cypher(
                """
                MERGE (reg:Region {region_id: $region_id})
                SET reg.view_type = $view_type,
                    reg.bbox_norm = $bbox_norm,
                    reg.derived_path = $derived_path,
                    reg.derived_sha256 = $derived_sha256,
                    reg.human_verified = $human_verified,
                    reg.notes = $notes
                WITH reg
                MATCH (v:VisualAsset {asset_id: $asset_id})
                MERGE (reg)-[:DERIVED_FROM]->(v)
                WITH reg
                MATCH (a:Artifact {artifact_id: $artifact_id})
                MERGE (p:Part {part_id: $part_id})
                MERGE (a)-[:HAS_PART]->(p)
                MERGE (p)-[:DEPICTED_IN]->(reg)
                """,
                {
                    "artifact_id": artifact_id,
                    "region_id": rid,
                    "view_type": r["view_type"],
                    "bbox_norm": [float(x) for x in r["bbox_norm"]],
                    "derived_path": dinfo.get("derived_path", ""),
                    "derived_sha256": dinfo.get("derived_sha256", ""),
                    "human_verified": bool(r.get("human_verified", False)),
                    "notes": r.get("notes", ""),
                    "asset_id": r["asset_id"],
                    "part_id": part_id,
                },
            )

        rows = self.run_cypher(
            """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[:HAS_PART|HAS_MOTIF]->(t)-[:DEPICTED_IN]->(r:Region)
            RETURN count(DISTINCT r) AS regions
            """,
            {"artifact_id": artifact_id},
        )
        return {"artifact_id": artifact_id, "regions": int(rows[0]["regions"])}

    def query_audio_assets(self, artifact_id: str, role: str | None = None) -> list[dict[str, Any]]:
        """Query AudioAssets bound to an artifact, optionally filtered by role ('narration' / 'bgm' / 'timbre_sample')."""
        cypher = """
            MATCH (a:Artifact {artifact_id: $artifact_id})-[:HAS_AUDIO]->(au:AudioAsset)
            WHERE $role IS NULL OR au.role = $role
            RETURN
              au.audio_id AS audio_id,
              au.role AS role,
              au.shot_id AS shot_id,
              au.rel_path AS rel_path,
              au.duration_sec AS duration_sec,
              au.license AS license,
              au.text_zh AS text_zh,
              au.voice_source AS voice_source,
              au.is_official_museum_voice AS is_official_museum_voice,
              au.historical_boundary_note AS historical_boundary_note,
              au.audio_status AS audio_status,
              au.status_label_zh AS status_label_zh,
              au.source_object_type AS source_object_type,
              au.redistribution_allowed AS redistribution_allowed,
              au.source_url AS source_url,
              au.sha256 AS sha256
            ORDER BY coalesce(au.shot_id, 999), au.audio_id
        """
        return self.run_cypher(cypher, {"artifact_id": artifact_id, "role": role})


def main() -> None:
    parser = argparse.ArgumentParser(description="HeritageFlow V5 Neo4j evidence subgraph CLI")
    parser.add_argument("--import-catalog", action="store_true", help="Sync shared dynasty and museum nodes")
    parser.add_argument("--import-silver-ewer", action="store_true", help="Idempotently import silver ewer subgraph")
    parser.add_argument("--import-audio", action="store_true", help="Idempotently import verified AudioAssets")
    parser.add_argument("--import-part-claims", action="store_true", help="Idempotently import part claims")
    parser.add_argument("--import-regions", type=str, default=None, help="Import V5 visual regions for an artifact_id")
    parser.add_argument("--query", type=str, default=None, help="Query evidence path for a part/motif")
    parser.add_argument("--artifact", type=str, default="tang_gilt_silver_ewer")
    args = parser.parse_args()

    with Neo4jEvidenceStore() as store:
        if args.import_catalog:
            print(store.import_catalog())
        if args.import_silver_ewer:
            stats = store.import_silver_ewer_subgraph()
            print(json.dumps({"imported_silver_ewer": True, "stats": stats}, ensure_ascii=False, indent=2))
        if args.import_audio:
            stats = store.import_audio_assets()
            print(json.dumps({"imported_audio": True, "stats": stats}, ensure_ascii=False, indent=2))
        if args.import_part_claims:
            stats = store.import_multimodal_part_claims()
            print(json.dumps({"imported_part_claims": True, "stats": stats}, ensure_ascii=False, indent=2))
        if args.import_regions:
            stats = store.import_artifact_v5_regions(args.import_regions)
            print(json.dumps({"imported_regions": True, "stats": stats}, ensure_ascii=False, indent=2))
        if args.query:
            res = store.query_evidence_for_target(args.artifact, args.query)
            print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
