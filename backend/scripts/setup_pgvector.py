"""Explicit PostgreSQL setup. Neither app startup nor search creates tables."""

from __future__ import annotations

import argparse
import os

from app.config import DEFAULT_EMBEDDING_MODEL, EXPECTED_EMBEDDING_DIM
from app.integrations.cohere import embed_texts
from app.retrieval import evaluate_retrieval, load_policies


def seed(conn) -> int:
    policies = load_policies()
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS casetrail_cohere_policies (
                policy_id TEXT NOT NULL,
                version TEXT NOT NULL,
                effective_date TIMESTAMPTZ NOT NULL,
                title TEXT NOT NULL,
                text TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                embedding vector({EXPECTED_EMBEDDING_DIM}) NOT NULL,
                PRIMARY KEY (policy_id, version, embedding_model)
            )
        """)
        cur.execute(
            "SELECT policy_id, version, title, text, effective_date "
            "FROM casetrail_cohere_policies WHERE embedding_model = %s",
            (DEFAULT_EMBEDDING_MODEL,),
        )
        existing = set(cur.fetchall())
        changed = [
            p for p in policies
            if (p.policy_id, p.version, p.title, p.text, p.effective_date) not in existing
        ]
        for i in range(0, len(changed), 96):
            batch = changed[i:i + 96]
            vectors = embed_texts([f"{p.title}. {p.text}" for p in batch], "search_document")
            for p, vector in zip(batch, vectors, strict=True):
                cur.execute("""
                    INSERT INTO casetrail_cohere_policies
                        (policy_id, version, effective_date, title, text, embedding_model, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
                    ON CONFLICT (policy_id, version, embedding_model) DO UPDATE SET
                        effective_date = EXCLUDED.effective_date, title = EXCLUDED.title,
                        text = EXCLUDED.text, embedding = EXCLUDED.embedding
                """, (p.policy_id, p.version, p.effective_date, p.title, p.text,
                      DEFAULT_EMBEDDING_MODEL, vector))
    return len(changed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluate", action="store_true",
                        help="Only evaluate the seed using ten Cohere queries.")
    args = parser.parse_args()
    missing = [k for k in ("DATABASE_URL", "COHERE_API_KEY") if not os.getenv(k, "").strip()]
    if missing:
        print("Missing configuration: " + ", ".join(missing))
        return 1
    try:
        import psycopg
    except ImportError:
        print("Install requirements-pgvector.txt first.")
        return 1
    try:
        if args.evaluate:
            result = evaluate_retrieval(backend="pgvector")
            print(f"pgvector raw hits: top1={result['top1_hits']}/10, top3={result['top3_hits']}/10")
            for row in result["results"]:
                if not row["top1_hit"]:
                    print(row)
        else:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
                count = seed(conn)
            print(f"Seeded {count} changed policies ({DEFAULT_EMBEDDING_MODEL}, "
                  f"{EXPECTED_EMBEDDING_DIM} dimensions).")
    except Exception as exc:
        print(f"Setup or evaluation failed ({type(exc).__name__}). "
              "Check your database, vector extension, permissions and Cohere key.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
