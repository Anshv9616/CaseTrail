"""FastAPI service lifetime and routes."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request

from app.api.requests import StartInvestigationRequest, SubmitReviewRequest
from app.cases import evaluate_policy
from app.config import get_settings
from app.graph import CaseTrailService
from app.retrieval import active_policies_at
from app.storage.investigations import DuplicateReviewError


def create_app(service: CaseTrailService | None = None) -> FastAPI:
    """Create a FastAPI app; tests may inject an isolated temporary service."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owns_service = service is None
        active = service if service is not None else CaseTrailService()
        app.state.service = active
        try:
            yield
        finally:
            if owns_service:
                active.close()

    api = FastAPI(
        title="CaseTrail — Agentic AI Security Investigation Platform",
        description=(
            "Replay simulated sign-in alerts, run stateful LangGraph investigations, "
            "and review reports with evidence and policy citations. A human analyst "
            "makes the final decision. All cases use synthetic data."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    def _svc(request: Request) -> CaseTrailService:
        return request.app.state.service

    @api.get("/health")
    def health() -> dict[str, Any]:
        settings = get_settings()
        return {
            "status": "ok",
            "synthetic_only": True,
            "default_planner_mode": settings.planner_mode,
            "default_retrieval_backend": settings.retrieval_backend,
            "embedding_model": settings.embedding_model,
            "groq_configured": settings.groq_configured,
            "pgvector_configured": settings.pgvector_configured,
        }

    @api.get("/cases")
    def get_cases(request: Request) -> list[dict[str, Any]]:
        return [
            {"case_id": c.case_id, "title": c.title}
            for c in _svc(request).events.cases.values()
        ]

    @api.get("/cases/{case_id}/replay")
    def get_case_replay(
        request: Request,
        case_id: str,
        minute: int = Query(..., ge=0, le=240),
    ) -> dict[str, Any]:
        try:
            packet = _svc(request).events.replay(case_id, minute)
            assessment = evaluate_policy(packet)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        payload = packet.model_dump(mode="json")
        payload["policy"] = assessment.model_dump(mode="json")
        payload["policy_source"] = next(
            (doc.model_dump(mode="json") for doc in active_policies_at(packet.cutoff)
             if doc.policy_id == assessment.rule_id),
            None,
        )
        return payload

    @api.post("/investigations", status_code=201)
    def start_investigation(
        body: StartInvestigationRequest,
        request: Request,
    ) -> dict[str, Any]:
        svc = _svc(request)
        try:
            return svc.start_investigation(
                body.case_id,
                body.minute,
                planner_mode=body.planner_mode,
                retrieval_backend=body.retrieval_backend,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"Case '{body.case_id}' not found."
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 — hide paths & raw exceptions
            raise HTTPException(
                status_code=500, detail="Investigation could not be started."
            ) from exc

    @api.get("/investigations/{run_id}")
    def get_investigation(run_id: str, request: Request) -> dict[str, Any]:
        svc = _svc(request)
        try:
            return svc.get_investigation(run_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"Investigation '{run_id}' not found."
            ) from exc

    @api.post("/investigations/{run_id}/review")
    def submit_review(
        run_id: str,
        body: SubmitReviewRequest,
        request: Request,
    ) -> dict[str, Any]:
        svc = _svc(request)
        try:
            return svc.resume_review(run_id, body.decision, body.note)
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"Investigation '{run_id}' not found."
            ) from exc
        except DuplicateReviewError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 — hide paths & raw exceptions
            raise HTTPException(
                status_code=500, detail="Review could not be processed."
            ) from exc

    @api.get("/investigations")
    def list_all_investigations(request: Request) -> list[dict[str, Any]]:
        svc = _svc(request)
        return svc.list_investigations()

    return api


app = create_app()
