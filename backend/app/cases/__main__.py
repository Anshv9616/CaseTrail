"""Replay a case from the command line."""

from __future__ import annotations

import argparse
import json

from app.cases.policy import evaluate_policy
from app.cases.replay import replay_case
from app.schemas import PolicyAssessment, ReplayPacket


def format_replay(packet: ReplayPacket, assessment: PolicyAssessment | None = None) -> str:
    """Render a compact human-readable timeline and optional policy preview."""
    lines = [
        f"Case: {packet.case_id} ({packet.title})",
        f"Window: minute +{packet.minute:02d} | Cutoff (UTC): {packet.cutoff.isoformat().replace('+00:00', 'Z')}",
        f"Visible events ({len(packet.visible_events)}):",
    ]
    if not packet.visible_events:
        lines.append("  (none)")
    for event in packet.visible_events:
        ts = event.observed_at.isoformat().replace("+00:00", "Z")
        details_dict = event.details.model_dump(exclude={"source"}, exclude_none=True)
        lines.append(f"  - [{ts}] {event.event_id} ({event.source}): {details_dict}")

    lines.append(
        "Not yet observed from sources: "
        + (", ".join(packet.missing_sources) if packet.missing_sources else "none")
    )
    if assessment is not None:
        lines.append(
            f"Policy preview: {assessment.recommendation} (rule {assessment.rule_id}) | "
            f"approval={assessment.approval_status}"
        )
        lines.append(f"Reason: {assessment.reason}")
        lines.append(
            "Evidence IDs: "
            + (", ".join(assessment.evidence_ids) if assessment.evidence_ids else "none")
        )
        lines.append(
            "Missing required evidence: "
            + (
                ", ".join(assessment.missing_evidence)
                if assessment.missing_evidence
                else "none"
            )
        )
        lines.append(f"Advisory: {assessment.advisory_notice}")
    lines.append(f"Note: {packet.untrusted_data_notice}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Replay a synthetic CaseTrail case up to a UTC minute cutoff."
    )
    parser.add_argument("--case", required=True, dest="case_id", help="Case ID, e.g. DEMO-B")
    parser.add_argument(
        "--minute",
        required=True,
        type=int,
        help="Non-negative replay offset in minutes from case start time.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print the replay packet and policy preview as formatted JSON.",
    )
    args = parser.parse_args(argv)

    try:
        packet = replay_case(case_id=args.case_id, minute=args.minute)
        assessment = evaluate_policy(packet)
    except (KeyError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1

    if args.as_json:
        payload = packet.model_dump(mode="json")
        payload["policy"] = assessment.model_dump(mode="json")
        print(json.dumps(payload, indent=2))
    else:
        print(format_replay(packet, assessment=assessment))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
