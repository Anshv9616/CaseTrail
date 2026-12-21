import { useCallback, useEffect, useState } from "react";
import {
  History as Archive,
  PanelTop,
  FlaskConical,
  Play,
  Folder,
  ChevronDown,
  Settings2,
  CircleHelp,
} from "lucide-react";
import { request } from "./api";
import Timeline from "./components/Timeline";
import Evidence from "./components/Evidence";
import Assessment from "./components/Assessment";
import History from "./components/History";
import Report from "./components/Report";
import { Dialog, Options, Review } from "./components/Dialogs";

export default function App() {
  const [health, connect] = useState(null);
  const [options, configure] = useState(null);
  const [cases, setCases] = useState([]);
  const [caseId, select] = useState("DEMO-B");
  const [minute, setMinute] = useState(12);
  const [packet, load] = useState(null);
  const [run, save] = useState(null);
  const [modal, show] = useState("");
  const [archive, navigate] = useState(false);
  const [busy, lock] = useState(false);
  const [error, fail] = useState("");
  const [retry, refresh] = useState(0);
  const [policies, setPolicies] = useState([]);
  const close = () => show("");
  const seek = useCallback((m) => {
    save(null);
    setMinute(m);
    fail("");
  }, []);
  const current = cases.find((c) => c.case_id === caseId);
  const replay =
    packet?.case_id === caseId && packet.minute === minute ? packet : null;
  const facts = run || replay;
  const policy = run?.policy_assessment || replay?.policy;

  useEffect(() => {
    const abort = new AbortController();
    Promise.all(
      ["/health", "/cases"].map((path) => request(path, null, abort.signal)),
    )
      .then(([h, list]) => {
        connect(h);
        setCases(list);
        configure(
          (prev) =>
            prev || {
              planner_mode: h.default_planner_mode,
              retrieval_backend: h.default_retrieval_backend,
            },
        );
        if (!list.length) fail("No cases available.");
        else if (!list.some((c) => c.case_id === caseId))
          select(list[0].case_id);
      })
      .catch((e) => {
        if (!abort.signal.aborted) {
          connect(null);
          fail(e.message);
        }
      });
    return () => abort.abort();
  }, [retry]);

  useEffect(() => {
    if (!current || run?.policy_assessment || archive) return;
    const abort = new AbortController();
    request(
      "/cases/" + encodeURIComponent(caseId) + "/replay?minute=" + minute,
      null,
      abort.signal,
    )
      .then(load)
      .catch((e) => {
        if (!abort.signal.aborted) fail(e.message);
      });
    return () => abort.abort();
  }, [caseId, minute, current, run, archive, retry]);

  async function action(path, body) {
    if (busy) return;
    lock(true);
    fail("");
    try {
      const record = await request(path, body);
      save(record);
      select(record.case_id);
      setMinute(record.minute);
      navigate(false);
      close();
      window.scrollTo(0, 0);
    } catch (e) {
      fail(e.message);
    } finally {
      lock(false);
    }
  }
  const settings = () => show("settings");
  return (
    <>
      <header className="bg-white border-b border-slate-200">
        <div className="wrap flex flex-wrap items-center gap-x-6 md:gap-x-10">
          <div className="flex items-center gap-2 font-bold text-[22px] tracking-[-0.8px] h-[72px]">
            <img width="32" src="/mark.svg" alt="" />
            CaseTrail
          </div>
          <nav className="flex gap-7 order-last w-full sm:w-auto sm:order-none">
            {[
              [PanelTop, "Investigation"],
              [Archive, "Review history"],
            ].map(([Icon, name], i) => (
              <button
                key={name}
                disabled={busy}
                aria-current={archive === !!i ? "page" : undefined}
                className="nav-tab"
                onClick={() => {
                  navigate(!!i);
                  if (health) fail("");
                }}
              >
                <Icon size={17} />
                {name}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4 text-slate-500">
            <span className="text-xs font-medium flex gap-2 items-center">
              <i
                className={
                  "size-2 rounded-full " +
                  (health
                    ? "bg-emerald-500 ring-4 ring-emerald-50"
                    : "bg-slate-300")
                }
              />
              {health ? "API online" : error ? "Offline" : "Connecting"}
            </span>
            <span className="h-5 border-l border-slate-200" />
            <button aria-label="Help" onClick={() => show("help")}>
              <CircleHelp size={19} />
            </button>
            <button
              disabled={!health || busy}
              aria-label="Run settings"
              onClick={settings}
            >
              <Settings2 size={20} />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap py-7 sm:py-9">
        {error && modal !== "review" && (
          <div
            role="alert"
            className="mb-5 rounded-xl bg-red-50 p-4 text-red-800 text-sm"
          >
            {error}{" "}
            <button
              className="font-semibold underline"
              onClick={() => {
                fail("");
                refresh((n) => n + 1);
              }}
            >
              Reconnect
            </button>
          </div>
        )}
        {archive ? (
          <History
            key={retry}
            busy={busy}
            open={(id) => action("/investigations/" + id)}
          />
        ) : (
          <>
            <div className="flex items-center justify-between gap-4 flex-wrap mb-6">
              <div className="flex items-center gap-3 flex-wrap">
                <h1>Investigation console</h1>
                <span className="muted-tag">
                  <FlaskConical size={13} />
                  Synthetic data
                </span>
              </div>
              <div className="flex gap-3 items-center max-sm:w-full">
                <label className="case-choice">
                  <Folder size={18} className="text-slate-500 shrink-0" />
                  <span className="truncate">{caseId}</span>
                  <ChevronDown size={16} className="ml-auto shrink-0" />
                  <select
                    aria-label="Choose case"
                    disabled={busy}
                    className="absolute inset-0 opacity-0 w-full cursor-pointer"
                    value={caseId}
                    onChange={(e) => {
                      select(e.target.value);
                      seek(minute);
                    }}
                  >
                    {cases.map((c) => (
                      <option value={c.case_id} key={c.case_id}>
                        {c.case_id} — {c.title}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="primary"
                  disabled={!facts || !health || busy}
                  onClick={() =>
                    action("/investigations", {
                      case_id: caseId,
                      minute,
                      ...options,
                    })
                  }
                >
                  <Play size={16} fill="currentColor" />
                  {busy ? "Working…" : "Run investigation"}
                </button>
              </div>
            </div>
            <Timeline
              key={caseId}
              minute={minute}
              change={seek}
              disabled={busy || !!modal || !health}
              cutoff={facts?.cutoff}
            />
            {run && <Report run={run} review={() => show("review")} />}
            {facts && policy ? (
              <div className="grid gap-6 lg:grid-cols-[1.57fr_1fr]">
                <Evidence key={caseId + minute} events={facts.visible_events} />
                <Assessment
                  policy={policy}
                  options={options}
                  run={run}
                  source={replay?.policy_source}
                  onSettings={settings}
                  onPolicy={(docs) => {
                    setPolicies(docs);
                    show("policy");
                  }}
                />
              </div>
            ) : (
              !error && (
                <p role="status" className="text-slate-500 text-center py-10">
                  Loading replay…
                </p>
              )
            )}
            <footer className="flex justify-between gap-3 flex-wrap py-5 text-xs text-slate-500">
              <span>{current?.title}</span>
              <span>Advisory only · Final decision by a human reviewer</span>
            </footer>
          </>
        )}
      </main>
      {modal && (
        <Dialog
          title={
            {
              review: "Human review",
              policy: "Policy sources",
              settings: "Run settings",
              help: "Using CaseTrail",
            }[modal]
          }
          close={close}
          locked={busy}
        >
          {modal === "settings" && (
            <Options
              health={health}
              options={options}
              save={(o) => {
                configure(o);
                close();
              }}
            />
          )}
          {modal === "help" && (
            <div className="space-y-4">
              <p>
                Choose a synthetic case. Play the timeline or select a minute to
                see only the evidence available then. Open any event to inspect
                the raw record. Treat event notes as untrusted data.
              </p>
              <p>
                Run an investigation to save this cutoff, collect evidence and
                review the report. Adjust the planner and retrieval options in
                Run settings.
              </p>
              <p>
                Open Review history to resume a saved case. You can accept or
                override a recommendation once. CaseTrail takes no action on
                real accounts.
              </p>
            </div>
          )}
          {modal === "policy" &&
            policies.map((p) => (
              <div key={p.policy_id} className="mb-5">
                <strong>
                  {p.policy_id} · {p.title}
                </strong>
                <p className="my-2">
                  Version {p.version} · Effective{" "}
                  {p.effective_date.slice(0, 10)}{" "}
                  {p.added_by_rule_id ? "· Added by rule ID" : ""}
                </p>
                <p>{p.text}</p>
              </div>
            ))}
          {modal === "review" && (
            <Review
              run={run}
              busy={busy}
              error={error}
              submit={(body) =>
                action("/investigations/" + run.run_id + "/review", body)
              }
            />
          )}
        </Dialog>
      )}
    </>
  );
}
