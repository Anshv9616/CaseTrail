import {
  Fingerprint,
  Laptop,
  Headset,
  FolderDown,
  ChevronDown,
  ListTree,
} from "lucide-react";
import { clock } from "../api";

function describe({ source, details: d }) {
  switch (source) {
    case "identity":
      return [
        Fingerprint,
        "bg-blue-50 text-blue-600",
        d.new_location
          ? "Sign-in from new location"
          : "Sign-in from familiar location",
        d.failed_attempts + " failed attempts",
      ];
    case "endpoint":
      return [
        Laptop,
        "bg-emerald-50 text-emerald-600",
        d.managed_device
          ? "Managed device confirmed"
          : "Unmanaged device detected",
        d.device_label,
      ];
    case "helpdesk":
      return [
        Headset,
        "bg-violet-50 text-violet-600",
        d.approved ? "Transfer approved" : "Transfer approval denied",
        "Ticket " + d.ticket_id,
      ];
    case "storage":
      return [
        FolderDown,
        "bg-orange-50 text-orange-600",
        "File download activity",
        d.downloaded_files + " files downloaded",
      ];
  }
}

export function reveal(id) {
  const row = document.getElementById(id);
  if (row) {
    row.open = true;
    row.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
}

export default function Evidence({ events }) {
  return (
    <section className="card">
      <header className="section-title">
        <ListTree />
        Evidence timeline <span className="count">{events.length}</span>
        <span className="ml-auto text-xs font-medium text-slate-500">UTC</span>
      </header>
      <div className="px-5 sm:px-6 py-1">
        {events.map((event, i) => {
          const [Icon, style, title, detail] = describe(event);
          return (
            <details
              key={event.event_id}
              id={event.event_id}
              className="group relative"
            >
              {i < events.length - 1 && (
                <span className="absolute top-10 -bottom-10 left-[19px] sm:left-[100px] border-l border-dashed border-slate-300" />
              )}
              <summary className="relative flex gap-3 sm:gap-4 items-center py-5 cursor-pointer hover:text-blue-700">
                <time className="hidden sm:block w-[65px] text-[13px] text-slate-500 font-mono">
                  {clock(event.observed_at)}
                </time>
                <span
                  className={
                    "grid place-items-center size-10 rounded-xl shrink-0 " +
                    style
                  }
                >
                  <Icon size={21} />
                </span>
                <div className="flex-1 min-w-0">
                  <div className="font-semibold text-[15px]">{title}</div>
                  <div className="text-[13px] text-slate-500 mt-1">
                    <span className="sm:hidden">
                      {clock(event.observed_at)} ·{" "}
                    </span>
                    <span className="capitalize">{event.source}</span> ·{" "}
                    {detail}
                  </div>
                </div>
                <span className="hidden md:inline-block text-xs text-slate-500 font-mono">
                  {event.event_id.split("-").pop()}
                </span>
                <ChevronDown
                  size={16}
                  className="text-slate-400 group-open:rotate-180"
                />
              </summary>
              <div className="ml-12 sm:ml-32 mb-4 bg-slate-50 rounded-lg p-3">
                <strong className="font-mono text-xs">{event.event_id}</strong>
                <pre className="mt-2 text-xs text-slate-600 whitespace-pre-wrap">
                  {JSON.stringify(event.details, null, 2)}
                </pre>
              </div>
            </details>
          );
        })}
        {!events.length && (
          <p className="py-6">No evidence observed by this cutoff.</p>
        )}
      </div>
    </section>
  );
}
