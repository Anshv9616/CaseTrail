import { useEffect, useState } from "react";
import { ChevronRight, History as Log } from "lucide-react";
import { request, date, clock } from "../api";

export default function History({ open, busy }) {
  const [rows, setRows] = useState(null);
  const [filter, setFilter] = useState("All");
  const [error, setError] = useState("");
  const [query, search] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    request("/investigations", null, abort.signal)
      .then(setRows)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, []);
  const matches = rows?.filter(
    (r) =>
      (filter === "All" ||
        (r.human_decision ? "Completed" : "Pending") === filter) &&
      (r.run_id + " " + r.case_id).toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <section>
      <h1 className="mb-6">Review history</h1>
      <div className="card">
        <header className="flex flex-wrap items-center gap-3 p-5 border-b border-slate-100">
          <Log size={19} />
          <h2 className="mr-auto">Saved investigations</h2>
          <input
            type="search"
            className="border border-slate-200 rounded-lg p-2 text-sm max-w-full"
            placeholder="Search case or run ID"
            aria-label="Search history"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <select
            className="border border-slate-200 rounded-lg p-2 text-sm"
            aria-label="Review status"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            {["All", "Pending", "Completed"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </header>
        {error || !matches?.length ? (
          <p className="p-12 text-center text-slate-500">
            {error ||
              (!rows
                ? "Loading history…"
                : rows.length
                  ? "No matching investigations."
                  : "Run an investigation to save it here.")}
          </p>
        ) : (
          matches.map((r) => (
            <button
              key={r.run_id}
              disabled={busy}
              onClick={() => open(r.run_id)}
              className="w-full flex items-center gap-4 py-5 px-6 border-b border-slate-100 last:border-0 hover:bg-blue-50 text-left"
            >
              <div className="grow flex flex-wrap gap-3 items-center justify-between text-sm">
                <div className="sm:w-60">
                  <strong>
                    {r.case_id} · +{r.minute}m
                  </strong>
                  <p className="text-xs text-slate-500 mt-1">{r.run_id}</p>
                </div>
                <div className="text-slate-600">
                  {date(r.created_at)} · {clock(r.created_at)} UTC
                  <p className="text-xs mt-1">
                    Evidence cutoff {clock(r.cutoff)} UTC
                  </p>
                </div>
                <div className="sm:w-48">
                  Proposed · {r.proposed_recommendation}
                  <p className="text-blue-700 mt-1 text-xs">
                    {r.human_decision
                      ? "Reviewed · " + r.human_decision.decision
                      : "Pending review"}
                  </p>
                </div>
              </div>
              <ChevronRight size={18} />
            </button>
          ))
        )}
      </div>
    </section>
  );
}
