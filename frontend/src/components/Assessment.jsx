import {
  ShieldCheck,
  TriangleAlert,
  Clock3,
  CheckCircle2,
  BookOpen,
  ChevronRight,
  Link2,
  SlidersHorizontal,
} from "lucide-react";
import { reveal } from "./Evidence";

const verdicts = {
  ESCALATE: [
    TriangleAlert,
    "text-red-700 bg-red-50 border-red-100",
    "Escalate",
  ],
  WAIT: [Clock3, "text-amber-800 bg-amber-50 border-amber-100", "Wait"],
  ROUTINE: [
    CheckCircle2,
    "text-emerald-700 bg-emerald-50 border-emerald-100",
    "Routine",
  ],
};

export default function Assessment({
  policy,
  run,
  source,
  onPolicy,
  onSettings,
  options,
}) {
  const [Icon, style, label] = verdicts[policy.recommendation];
  const docs = run?.guide_passages || (source ? [source] : []);
  const rule = docs.find((d) => d.policy_id === policy.rule_id);
  const planner = run?.planner_mode || options.planner_mode;
  const retrieval = run?.retrieval_backend || options.retrieval_backend;
  return (
    <section className="card flex flex-col">
      <header className="section-title">
        <ShieldCheck />
        Policy assessment
        <span className="ml-auto muted-tag">{run ? "Report" : "Preview"}</span>
      </header>
      <div className="p-5 sm:px-6 grow">
        <div className={"rounded-xl p-4 border " + style}>
          <div className="flex items-center gap-2 text-lg font-semibold">
            <Icon size={21} />
            {label}
          </div>
          <p className="mt-1.5 text-sm leading-relaxed text-slate-700">
            {policy.reason}
          </p>
        </div>
        {policy.missing_evidence?.length > 0 && label === "Wait" && (
          <p className="mt-3 text-sm text-slate-600">
            Missing evidence · {policy.missing_evidence.join(", ")}
          </p>
        )}
        <div className="eyebrow mt-5">Supporting evidence</div>
        <div className="flex flex-wrap gap-2 mt-2">
          {policy.evidence_ids.map((id) => (
            <button
              className="inline-flex items-center gap-1.5 text-blue-700 bg-blue-50 rounded-md font-mono text-xs font-medium px-2 py-1.5 hover:bg-blue-100"
              key={id}
              onClick={() => reveal(id)}
            >
              <Link2 size={13} />
              {id}
            </button>
          ))}
        </div>
        {rule && (
          <>
            <div className="eyebrow mt-5">Matched policy</div>
            <button
              onClick={() =>
                onPolicy([rule, ...docs.filter((d) => d !== rule)])
              }
              className="flex items-center text-left gap-2 text-sm font-medium w-full mt-2 hover:text-blue-700"
            >
              <BookOpen size={17} className="text-slate-500 shrink-0" />
              {rule.policy_id} · {rule.title}
              <ChevronRight size={16} className="ml-auto shrink-0" />
            </button>
          </>
        )}
      </div>
      <button
        onClick={onSettings}
        className="flex items-center gap-2 px-6 py-4 border-t border-slate-100 text-slate-500 text-[13px] hover:text-blue-700 text-left"
      >
        <SlidersHorizontal size={16} />
        {planner === "groq" ? "Groq" : "Local"} planner <span>·</span>{" "}
        {retrieval === "pgvector" ? "Cohere + pgvector" : "Keyword search"}
        <ChevronRight size={15} className="ml-auto" />
      </button>
    </section>
  );
}
