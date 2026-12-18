from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents.graphrag import is_safe_readonly_cypher
from app.core.llm import _strip_code_fences
from app.models.schemas import ExtractionOutput, GraphStats
from app.services.catalog import (
    ArtistCatalog,
    normalize_artist_name,
    strip_leading_the,
)
from app.services.knowledge_sources import parse_relevant_sections_from_extract


def test_normalize_artist_name_unifies_variants():
    assert normalize_artist_name("Jay-Z") == normalize_artist_name("Jay Z")
    assert normalize_artist_name("Beyoncé") == "beyonce"
    assert normalize_artist_name("Simon & Garfunkel") == "simon and garfunkel"
    assert strip_leading_the(normalize_artist_name("The Beatles")) == "beatles"


def test_catalog_lookup_matches_aliases(tmp_path: Path):
    csv_file = tmp_path / "artists.csv"
    csv_file.write_text(
        "artist_name,artist_genre,artist_img,artist_id,country,\n"
        'The Beatles,"classic rock, rock",https://img.example/beatles.jpg,3WrFJ7ztbogyGnTHbHJFl2,United Kingdom,\n'
        'Jay-Z,"east coast hip hop, hip hop",https://img.example/jayz.jpg,3nFkdlSjzX9mRTtwJOzdyB,United States,\n',
        encoding="utf-8",
    )

    catalog = ArtistCatalog(csv_file)
    catalog.load()

    beatles = catalog.lookup("beatles")
    assert beatles is not None
    assert beatles.canonical_id == "sp:3WrFJ7ztbogyGnTHbHJFl2"
    assert beatles.genres == ["classic rock", "rock"]

    jayz = catalog.lookup("Jay Z")
    assert jayz is not None
    assert jayz.name == "Jay-Z"
    assert catalog.lookup("sp:3nFkdlSjzX9mRTtwJOzdyB") is not None


def test_readonly_cypher_guard():
    assert is_safe_readonly_cypher("MATCH (a:Artist) RETURN a LIMIT 10")
    assert is_safe_readonly_cypher(
        "CALL db.index.vector.queryNodes('artist_embedding_idx', 5, $vec) YIELD node RETURN node"
    )
    assert not is_safe_readonly_cypher("MATCH (a:Artist) DELETE a")
    assert not is_safe_readonly_cypher("CREATE (a:Artist {name: 'Hack'}) RETURN a")
    assert not is_safe_readonly_cypher("MATCH (a:Artist) SET a.name = 'x' RETURN a")
    assert not is_safe_readonly_cypher("MATCH (a) RETURN a; DROP CONSTRAINT x")


def test_extraction_schema_parsing():
    raw = """```json
    {
      "is_music_artist": true,
      "style_summary": "Canadian rapper blending hip-hop and R&B.",
      "inspired_by": [{"target_name": "Kanye West", "evidence": "Cited 808s as a major influence.", "confidence": 0.95}],
      "collaborated_with": [{"target_name": "Rihanna", "evidence": "Multiple hit singles together.", "confidence": 0.98}]
    }
    ```"""
    parsed = ExtractionOutput.model_validate_json(_strip_code_fences(raw))
    assert parsed.is_music_artist is True
    assert len(parsed.inspired_by) == 1
    assert parsed.inspired_by[0].target_name == "Kanye West"


def test_parse_relevant_sections_keeps_only_musical_sections():
    sample = (
        "Drake is a Canadian rapper and singer.\n\n"
        "== Early life ==\nHe grew up in Toronto.\n\n"
        "== Musical style and influences ==\nHe was inspired by Kanye West and Lil Wayne.\n\n"
        "== Legal issues ==\nVarious unrelated legal details.\n"
    )
    excerpt = parse_relevant_sections_from_extract(sample)
    assert "Canadian rapper" in excerpt
    assert "Kanye West" in excerpt
    assert "Legal issues" not in excerpt


def test_fastapi_routes_with_mock_lifespan():
    mock_driver = MagicMock()
    mock_driver.verify_connectivity = AsyncMock(return_value=None)
    mock_driver.close = AsyncMock(return_value=None)

    with (
        patch("app.main.create_neo4j_driver", return_value=mock_driver),
        patch("app.main.ensure_schema", AsyncMock(return_value=None)),
        patch(
            "app.routers.graph.get_graph_stats",
            AsyncMock(
                return_value=GraphStats(
                    total_artists=100,
                    enriched_artists=10,
                    inspired_edges=25,
                    collaborated_edges=15,
                )
            ),
        ),
    ):
        from app.main import app

        with TestClient(app) as client:
            health_res = client.get("/health")
            assert health_res.status_code == 200
            assert health_res.json()["status"] == "ok"

            stats_res = client.get("/graph/stats")
            assert stats_res.status_code == 200
            assert stats_res.json()["enriched_artists"] == 10
