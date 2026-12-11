"""Unit tests for the taxonomy loader + embedding mapper (M6-T3)."""

from __future__ import annotations

from app.services.taxonomy import (
    TaxonomyMapper,
    Topic,
    canonical_ids,
    load_taxonomy,
    topic_catalog,
)


def test_taxonomy_loads_broadened_areas() -> None:
    ids = canonical_ids()
    # GenAI (original) plus the broadened DS/ML/AI areas all present.
    for topic_id in [
        "rag.chunking",
        "cml.trees_boosting",
        "dl.cnns",
        "cv.detection",
        "ts.forecasting",
        "stat.ab_testing",
        "data.sql",
        "dsa.dynamic_programming",
        "prod.metrics",
    ]:
        assert topic_id in ids
    assert len(load_taxonomy()) > 100  # taxonomy was broadened well past the v1 core


def test_topic_catalog_lists_id_and_label() -> None:
    catalog = topic_catalog()
    assert "rag.chunking — " in catalog
    assert "data.sql — " in catalog


def test_topic_embed_text_joins_label_and_aliases() -> None:
    t = Topic(id="x.y", area="A", label="SQL querying", aliases=("joins", "group by"))
    assert t.embed_text() == "SQL querying, joins, group by"


def _mapper_with(threshold: float = 0.45) -> TaxonomyMapper:
    topics = (
        Topic("ret.dense", "Retrieval", "Dense retrieval", ("vector search",)),
        Topic("ops.containers", "MLOps", "Containers", ("docker", "kubernetes")),
    )
    topic_vectors = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    query_vectors = {
        "vector databases": [0.9, 0.1, 0.0],  # closest to ret.dense
        "kubernetes": [0.0, 1.0, 0.0],  # exactly ops.containers
        "off topic": [0.0, 0.0, 1.0],  # orthogonal to both -> below threshold
    }
    return TaxonomyMapper(
        embed_docs=lambda texts: topic_vectors[: len(texts)],
        embed_query=lambda q: query_vectors[q],
        topics=topics,
        threshold=threshold,
    )


def test_mapper_picks_nearest_topic() -> None:
    mapper = _mapper_with()
    assert mapper.map_phrase("vector databases").topic_id == "ret.dense"
    assert mapper.map_phrase("kubernetes").topic_id == "ops.containers"


def test_mapper_drops_below_threshold() -> None:
    mapper = _mapper_with()
    result = mapper.map_phrase("off topic")
    assert result.topic_id is None and result.score < 0.45


def test_mapper_empty_phrase() -> None:
    mapper = _mapper_with()
    assert mapper.map_phrase("   ").topic_id is None
