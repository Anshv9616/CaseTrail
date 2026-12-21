import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";

export function Dialog({ title, close, children, locked = false }) {
  const dialog = useRef(null);
  useEffect(() => {
    dialog.current.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        if (!locked) close();
      }}
      className="m-auto rounded-2xl p-6 shadow-xl max-h-[88dvh] w-[min(500px,92vw)] text-slate-900 backdrop:bg-slate-950/45"
    >
      <header className="mb-5 flex justify-between items-center">
        <h2>{title}</h2>
        <button disabled={locked} aria-label="Close" onClick={close}>
          <X size={19} />
        </button>
      </header>
      {children}
    </dialog>
  );
}

export function Options({ health, options, save }) {
  const [values, set] = useState(options);
  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        save(values);
      }}
    >
      <label>
        Investigation planner
        <select
          value={values.planner_mode}
          onChange={(e) => set({ ...values, planner_mode: e.target.value })}
        >
          <option value="local">Local rules</option>
          <option value="groq">Groq</option>
        </select>
      </label>
      {values.planner_mode === "groq" && (
        <p>
          Groq receives synthetic evidence and policy text.{" "}
          {!health.groq_configured &&
            "Missing configuration. Local rules will be used."}
        </p>
      )}
      <label>
        Policy retrieval
        <select
          value={values.retrieval_backend}
          onChange={(e) =>
            set({ ...values, retrieval_backend: e.target.value })
          }
        >
          <option value="keyword">Keyword search</option>
          <option value="pgvector">Cohere + PostgreSQL / pgvector</option>
        </select>
      </label>
      {values.retrieval_backend === "pgvector" && (
        <p>
          Cohere embeds the policy query for vector search.{" "}
          {!health.pgvector_configured &&
            "Missing configuration. Keyword search will be used."}
        </p>
      )}
      <p>Applies to new runs. External API requests may incur charges.</p>
      <button className="primary">Save settings</button>
    </form>
  );
}

export function Review({ run, submit, busy, error }) {
  const [decision, choose] = useState(run.proposed_recommendation);
  const [note, write] = useState("");
  const override = decision !== run.proposed_recommendation;
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        submit({ decision, note: note.trim() });
      }}
    >
      <p>
        {run.case_id} · +{run.minute}m · {run.run_id}
      </p>
      <div className="rounded-lg p-3 bg-slate-50 text-sm">
        {run.report.short_summary}
      </div>
      <label>
        Decision
        <select value={decision} onChange={(e) => choose(e.target.value)}>
          {["ESCALATE", "WAIT", "ROUTINE"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      <label>
        Reviewer note {override ? "(required for override)" : "(optional)"}
        <textarea
          rows={3}
          maxLength={500}
          required={override}
          value={note}
          onChange={(e) => write(e.target.value)}
        />
      </label>
      <p>Each investigation accepts one final decision.</p>
      {error && (
        <p role="alert" className="text-red-700!">
          {error}
        </p>
      )}
      <button
        disabled={busy || (override && !note.trim())}
        className="primary w-full"
      >
        {busy ? "Saving…" : "Submit decision"}
      </button>
    </form>
  );
}
