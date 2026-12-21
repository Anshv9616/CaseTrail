"""Search Cohere policy vectors in PostgreSQL."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from app.config import DEFAULT_EMBEDDING_MODEL
from app.integrations.cohere import embed_texts
from app.retrieval.corpus import MAX_PASSAGES, PolicyDocument, format_passage
from app.schemas import ensure_utc


class PgVectorPolicyAdapter:
    """Rank only the most recent active version of each seeded policy."""

    def __init__(self, database_url: str | None = None, conn_factory: Any | None = None):
        self.database_url = (
            os.getenv("DATABASE_URL", "") if database_url is None else database_url
        ).strip()
        self._conn_factory = conn_factory

    def _connect(self):
        if self._conn_factory is not None:
            return self._conn_factory(self.database_url)
        import psycopg

        return psycopg.connect(self.database_url, connect_timeout=5)

    def search(
        self, query: str, cutoff: datetime, *, top_k: int = MAX_PASSAGES
    ) -> list[dict[str, Any]]:
        if not query.strip():
            return []
        if not self.database_url or not os.getenv("COHERE_API_KEY", "").strip():
            raise RuntimeError("Cohere and PostgreSQL configuration required.")
        cutoff_utc = ensure_utc(cutoff)
        sql = """
            WITH active AS (
                SELECT DISTINCT ON (policy_id)
                    policy_id, version, effective_date, title, text, embedding
                FROM casetrail_cohere_policies
                WHERE effective_date <= %s AND embedding_model = %s
                ORDER BY policy_id, effective_date DESC, version DESC
            )
            SELECT policy_id, version, effective_date, title, text,
                   1 - (embedding <=> %s::vector) AS similarity
            FROM active
            ORDER BY similarity DESC, policy_id ASC
            LIMIT %s
        """
        with self._connect() as conn:
            with conn.cursor() as cur:
                # Verify a usable seed before spending a Cohere request.
                cur.execute(
                    "SELECT 1 FROM casetrail_cohere_policies "
                    "WHERE effective_date <= %s AND embedding_model = %s LIMIT 1",
                    (cutoff_utc, DEFAULT_EMBEDDING_MODEL),
                )
                if cur.fetchone() is None:
                    raise RuntimeError("No active policy embeddings. Run setup_pgvector.")
                vector = embed_texts([query], "search_query")[0]
                cur.execute(sql, (cutoff_utc, DEFAULT_EMBEDDING_MODEL, vector, top_k))
                rows = cur.fetchall()

        return [
            format_passage(
                PolicyDocument(policy_id=pid, version=version, effective_date=date,
                               title=title, text=text),
                score,
            )
            for pid, version, date, title, text, score in rows
        ]
