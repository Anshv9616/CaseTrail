"""Start, inspect, list or review investigations from the CLI."""

from __future__ import annotations

import argparse
import json

from app.config import get_settings
from app.graph.service import CaseTrailService
from app.storage.investigations import DuplicateReviewError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run, inspect, and review CaseTrail LangGraph investigations."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start a new investigation and pause for review.")
    p_start.add_argument("--case", required=True, dest="case_id")
    p_start.add_argument("--minute", required=True, type=int)
    settings = get_settings()
    p_start.add_argument("--planner", default=settings.planner_mode, choices=["local", "groq"])
    p_start.add_argument("--retrieval", default=settings.retrieval_backend, choices=["keyword", "pgvector"])

    p_status = sub.add_parser("status", help="Inspect a saved investigation.")
    p_status.add_argument("--run-id", required=True)

    p_review = sub.add_parser("review", help="Resume a paused investigation with human decision.")
    p_review.add_argument("--run-id", required=True)
    p_review.add_argument("--decision", required=True, choices=["ROUTINE", "ESCALATE", "WAIT"])
    p_review.add_argument("--note", default="")

    sub.add_parser("list", help="List archived and pending investigations.")

    args = parser.parse_args(argv)
    service = CaseTrailService()
    try:
        if args.command == "start":
            out = service.start_investigation(
                args.case_id,
                args.minute,
                planner_mode=args.planner,
                retrieval_backend=args.retrieval,
            )
            print(json.dumps(out, indent=2))
        elif args.command == "status":
            print(json.dumps(service.get_investigation(args.run_id), indent=2))
        elif args.command == "review":
            out = service.resume_review(args.run_id, args.decision, args.note)
            print(json.dumps(out, indent=2))
        elif args.command == "list":
            print(json.dumps(service.list_investigations(), indent=2))
        return 0
    except DuplicateReviewError as exc:
        print(f"Conflict (409): {exc}")
        return 2
    except (KeyError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
