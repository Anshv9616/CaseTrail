from __future__ import annotations

import os
from typing import Any

import httpx

API_BASE_URL = os.getenv("CASETRAIL_API_URL", "http://127.0.0.1:8000").rstrip("/")


def api_get(path: str, params: dict[str, Any] | None = None) -> tuple[Any | None, str | None]:
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"{API_BASE_URL}{path}", params=params)
        if resp.status_code >= 400:
            detail = resp.json().get("detail", f"HTTP {resp.status_code}")
            return None, str(detail)
        return resp.json(), None
    except httpx.ConnectError:
        return None, (
            f"Cannot reach CaseTrail API at {API_BASE_URL}. "
            "Start uvicorn in Terminal 1 first."
        )
    except Exception as exc:  # noqa: BLE001 — show clean user-facing error
        return None, f"API request failed ({type(exc).__name__})."


def api_post(path: str, payload: dict[str, Any]) -> tuple[Any | None, str | None]:
    try:
        with httpx.Client(timeout=75.0) as client:
            resp = client.post(f"{API_BASE_URL}{path}", json=payload)
        if resp.status_code >= 400:
            detail = resp.json().get("detail", f"HTTP {resp.status_code}")
            return None, str(detail)
        return resp.json(), None
    except httpx.ConnectError:
        return None, (
            f"Cannot reach CaseTrail API at {API_BASE_URL}. "
            "Start uvicorn in Terminal 1 first."
        )
    except Exception as exc:  # noqa: BLE001
        return None, f"API request failed ({type(exc).__name__})."
