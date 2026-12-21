"""Provider-free contracts for Cohere v2, PostgreSQL seeding and vector retrieval."""

from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx
import pytest

from app.config import DEFAULT_EMBEDDING_MODEL, EXPECTED_EMBEDDING_DIM
from app.integrations.cohere import embed_texts
from app.retrieval import PgVectorPolicyAdapter, load_policies, retrieve_policies
from scripts.setup_pgvector import seed

CUTOFF = datetime(2026, 1, 1, 9, 12, tzinfo=timezone.utc)


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv("COHERE_API_KEY", "synthetic-key")
    conn = MagicMock()
    conn.__enter__.return_value = conn
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1,)
    cursor.fetchall.return_value = []
    adapter = PgVectorPolicyAdapter(database_url="postgresql://example/mock",
                                    conn_factory=lambda url: conn)
    return conn, cursor, adapter


@pytest.fixture
def cohere(monkeypatch):
    def respond(url, *, headers, json, timeout):
        assert url == "https://api.cohere.com/v2/embed"
        assert headers["Authorization"] == "Bearer synthetic-key"
        assert json["model"] == DEFAULT_EMBEDDING_MODEL == "embed-v4.0"
        assert json["embedding_types"] == ["float"]
        assert json["output_dimension"] == EXPECTED_EMBEDDING_DIM == 1024
        vectors = [[0.01] * EXPECTED_EMBEDDING_DIM for _ in json["texts"]]
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"embeddings": {"float": vectors}})

    post = MagicMock(side_effect=respond)
    monkeypatch.setattr("app.integrations.cohere.httpx.post", post)
    return post


def search(adapter):
    return retrieve_policies("denied transfer 127 files", CUTOFF,
                             required_policy_id="P3", backend="pgvector",
                             pgvector_adapter=adapter)


def test_pgvector_missing_config_falls_back_to_keyword_search(cohere):
    result = search(PgVectorPolicyAdapter(database_url=""))
    assert result.backend_requested == "pgvector"
    assert result.backend_used == "keyword"
    assert "fell back to local keyword search" in result.warning
    assert any(p["policy_id"] == "P3" for p in result.passages)
    cohere.assert_not_called()


@pytest.mark.parametrize("values", [[1.0] * 384, [float("nan")] * 1024, [0.0] * 1024])
def test_pgvector_rejects_bad_embedding_and_falls_back(database, cohere, values):
    cohere.side_effect = None
    cohere.return_value.json.return_value = {"embeddings": {"float": [values]}}
    result = search(database[2])
    assert result.backend_used == "keyword"
    assert "ValueError" in result.warning


def test_pgvector_parameterized_cosine_query_contract(database, cohere):
    _, cursor, adapter = database
    p = next(p for p in load_policies() if p.policy_id == "P3" and p.version == "1.0")
    cursor.fetchall.return_value = [(p.policy_id, p.version, p.effective_date,
                                     p.title, p.text, 0.89)]
    result = search(adapter)
    assert result.backend_used == "pgvector" and result.warning is None
    assert result.raw_hit_policy_ids == ["P3"]
    sql, params = cursor.execute.call_args.args
    assert "DISTINCT ON (policy_id)" in sql and "effective_date DESC" in sql
    assert "effective_date <=" in sql and "<=>" in sql
    assert params[:2] == (CUTOFF, "embed-v4.0") and params[3] == 3
    assert "denied transfer" not in sql
    payload = cohere.call_args.kwargs["json"]
    assert payload["input_type"] == "search_query"
    assert payload["texts"] == ["denied transfer 127 files"]


def test_seed_batches_documents_and_skips_existing(database, cohere):
    conn, cursor, _ = database
    docs = load_policies()
    assert seed(conn) == len(docs)
    payload = cohere.call_args.kwargs["json"]
    assert payload["input_type"] == "search_document"
    assert payload["texts"] == [f"{p.title}. {p.text}" for p in docs]
    sql = " ".join(call.args[0] for call in cursor.execute.call_args_list)
    assert "vector(1024)" in sql and "ON CONFLICT" in sql
    assert "casetrail_cohere_policies" in sql and "DROP" not in sql
    cursor.fetchall.return_value = [(p.policy_id, p.version, p.title, p.text, p.effective_date)
                                    for p in docs]
    assert seed(conn) == 0
    cohere.assert_called_once()


def test_missing_seed_does_not_spend_request(database, cohere):
    _, cursor, adapter = database
    cursor.fetchone.return_value = None
    assert search(adapter).backend_used == "keyword"
    cohere.assert_not_called()


def test_timeout_has_safe_warning(database, cohere):
    cohere.side_effect = httpx.ReadTimeout("synthetic-key")
    result = search(database[2])
    assert result.backend_used == "keyword"
    assert "synthetic-key" not in result.warning
    assert "ReadTimeout" in result.warning


def test_embedding_batch_size_must_match(database, cohere):
    cohere.side_effect = None
    cohere.return_value.json.return_value = {"embeddings": {"float": []}}
    with pytest.raises(ValueError, match="batch size"):
        embed_texts(["example"], "search_query")
