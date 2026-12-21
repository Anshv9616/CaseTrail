"""Central local configuration for CaseTrail."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT.parent / ".env", override=False)

DATA_DIR = PROJECT_ROOT / "data"
CASES_FIXTURE_PATH = DATA_DIR / "cases.json"
PRIOR_CASES_PATH = DATA_DIR / "prior_cases.json"
POLICIES_PATH = DATA_DIR / "policies.json"
RETRIEVAL_EVAL_PATH = DATA_DIR / "retrieval_eval.json"
CHECKPOINTS_DB_PATH = DATA_DIR / "checkpoints.db"
STORE_DB_PATH = DATA_DIR / "casetrail.db"
DEFAULT_EMBEDDING_MODEL = "embed-v4.0"
EXPECTED_EMBEDDING_DIM = 1024


@dataclass(frozen=True)
class Settings:
    """Runtime settings with safe offline defaults (never exposes secret values)."""

    cases_path: Path = CASES_FIXTURE_PATH
    prior_cases_path: Path = PRIOR_CASES_PATH
    policies_path: Path = POLICIES_PATH
    checkpoints_db_path: Path = CHECKPOINTS_DB_PATH
    store_db_path: Path = STORE_DB_PATH
    planner_mode: str = "local"
    retrieval_backend: str = "keyword"
    groq_configured: bool = False
    groq_model: str = ""
    pgvector_configured: bool = False
    embedding_model: str = DEFAULT_EMBEDDING_MODEL


def get_settings() -> Settings:
    """Load settings from environment without ever returning raw secrets."""
    groq_key_present = bool(os.getenv("GROQ_API_KEY", "").strip())
    groq_model = os.getenv("GROQ_MODEL", "").strip()
    db_url_present = bool(os.getenv("DATABASE_URL", "").strip())
    cohere_key_present = bool(os.getenv("COHERE_API_KEY", "").strip())
    backend = os.getenv("RETRIEVAL_BACKEND", "keyword").strip().lower()
    planner = os.getenv("PLANNER_MODE", "local").strip().lower()
    return Settings(
        cases_path=CASES_FIXTURE_PATH,
        prior_cases_path=PRIOR_CASES_PATH,
        policies_path=POLICIES_PATH,
        checkpoints_db_path=CHECKPOINTS_DB_PATH,
        store_db_path=STORE_DB_PATH,
        planner_mode="groq" if planner == "groq" else "local",
        retrieval_backend="pgvector" if backend == "pgvector" else "keyword",
        groq_configured=groq_key_present and bool(groq_model),
        groq_model=groq_model,
        pgvector_configured=db_url_present and cohere_key_present,
    )

