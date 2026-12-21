import { Activity, ClipboardCheck, ChevronDown } from "lucide-react";
import { reveal } from "./Evidence";

export default function Report({ run, review }) {
  const human = run.human_decision;
  return (
    <section className="card mb-6">
      <header className="section-title flex-wrap py-4">
        <ClipboardCheck />
        {human ? "Review complete" : "Awaiting review"}
        <span className="text-xs text-slate-500 font-mono">{run.run_id}</span>
        {!human && (
          <button className="primary sm:ml-auto" onClick={review}>
            Review decision
          </button>
        )}
      </header>
      <div className="p-6 text-sm space-y-3 leading-relaxed">
        {human && (
          <div className="bg-emerald-50 p-3 rounded-lg">
            <strong>
              {human.is_override ? "Overridden" : "Accepted"} · {human.decision}
            </strong>{" "}
            · {new Date(human.reviewed_at).toUTCString()}
            <p>{human.note}</p>
          </div>
        )}
        {run.fallback_used && (
          <p className="text-amber-900 bg-amber-50 rounded-lg p-3">
            {run.fallback_reason}
          </p>
        )}
        <div className="eyebrow">
          {run.report.mode} report · {run.planner_mode} planner ·{" "}
          {run.retrieval_backend} search
        </div>
        <p>{run.report.short_summary}</p>
        <p>{run.report.proposed_next_step}</p>
        <div className="flex flex-wrap gap-3">
          {run.report.evidence_refs.map((id) => (
            <button
              key={id}
              className="text-blue-700 underline"
              onClick={() => reveal(id)}
            >
              {id}
            </button>
          ))}
        </div>
        {run.report.unresolved_questions.map((q, i) => (
          <p key={i}>{q}</p>
        ))}
        {run.similar_cases_context?.map((c) => (
          <div key={c.case_id}>
            Historical comparison · {c.title} — {c.summary}
          </div>
        ))}
        <details className="group border-t border-slate-200 pt-3">
          <summary className="flex items-center gap-2 font-semibold cursor-pointer">
            <Activity size={16} />
            Execution trace · {run.trace.length} steps
            <ChevronDown className="ml-auto group-open:rotate-180" size={16} />
          </summary>
          {run.trace.map((t, i) => (
            <div
              className="border-b border-slate-100 py-2 font-mono text-xs"
              key={i}
            >
              {i + 1}. {t.step} · {t.tool} · {t.status} · {t.timing_ms} ms{" "}
              {t.evidence_id} {t.error}
            </div>
          ))}
        </details>
      </div>
    </section>
  );
}
