import { useEffect, useState, memo } from "react";
import { Play, Pause, RotateCcw } from "lucide-react";
import { date, clock, elapsed } from "../api";

const Waves = memo(function Waves() {
  return (
    <svg
      className="absolute inset-0 w-full h-full pointer-events-none"
      viewBox="0 0 1200 176"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="spectrum">
          <stop stopColor="#2864ff" stopOpacity="0" />
          <stop offset=".33" stopColor="#2e76ff" />
          <stop offset=".66" stopColor="#47dae9" />
          <stop offset="1" stopColor="#3e68ff" stopOpacity=".1" />
        </linearGradient>
        <pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r=".85" fill="#759fff" opacity=".24" />
        </pattern>
      </defs>
      <rect width="1200" height="176" fill="url(#dots)" />
      <g fill="none" stroke="url(#spectrum)" strokeWidth=".86">
        {Array.from({ length: 44 }, (_, i) => (
          <path
            key={i}
            opacity={0.26 + i * 0.007}
            d={[
              "M225",
              40 + i * 2,
              "C460",
              170 - i * 4,
              "500",
              -80 + i * 4,
              "690",
              30 + i * 0.7,
              "S875",
              -85 + i * 4,
              "1000",
              -20 + i * 2,
              "S1160",
              110 - i * 3,
              "1240",
              40 + i,
            ].join(" ")}
          />
        ))}
      </g>
    </svg>
  );
});

export default function Timeline({ minute, change, cutoff, disabled }) {
  const [playing, play] = useState(false);
  const end = Math.max(12, minute);
  useEffect(() => {
    if (!playing) return;
    if (disabled || minute >= 12) {
      play(false);
      return;
    }
    const timer = setTimeout(() => change(minute + 1), 1100);
    return () => clearTimeout(timer);
  }, [playing, minute, disabled, change]);
  function seek(m) {
    play(false);
    change(m);
  }
  return (
    <fieldset
      disabled={disabled}
      className="timeline relative min-w-0 overflow-hidden rounded-2xl text-white px-6 sm:px-8 pt-6 pb-9 mb-6"
    >
      <Waves />
      <div className="flex items-center gap-3.5 relative">
        <button
          type="button"
          aria-label={playing ? "Pause replay" : "Play replay"}
          className="rounded-full bg-white text-blue-700 size-11 grid place-items-center hover:bg-blue-100"
          onClick={() => {
            if (minute >= 12) change(0);
            play(!playing);
          }}
        >
          {playing ? (
            <Pause fill="currentColor" size={18} />
          ) : (
            <Play fill="currentColor" size={18} className="ml-0.5" />
          )}
        </button>
        <div>
          <h2>Replay timeline</h2>
          <div className="text-blue-100 text-xs mt-1">
            {cutoff && (
              <>
                <span className="hidden sm:inline">{date(cutoff)} · </span>
                {clock(cutoff)} UTC
              </>
            )}
          </div>
        </div>
        <div className="ml-auto font-mono text-xl sm:text-[28px] tracking-tight">
          +{elapsed(minute)}
        </div>
        <button
          aria-label="Reset replay"
          title="Reset replay"
          onClick={() => seek(0)}
          className="hover:text-blue-300"
        >
          <RotateCcw size={17} />
        </button>
      </div>
      <div className="relative mt-7 mb-3 h-1 rounded-full bg-slate-600 mx-1">
        <div
          className="absolute inset-y-0 rounded-full bg-blue-400"
          style={{ width: (minute / end) * 100 + "%" }}
        />
        {Array.from({ length: 7 }, (_, i) => Math.round((end * i) / 6)).map(
          (m) => (
            <button
              key={m}
              className={
                "absolute top-3 -translate-x-1/2 text-xs font-medium px-1 py-1 " +
                (minute === m ? "text-white" : "text-blue-200 hover:text-white")
              }
              onClick={() => seek(m)}
              style={{ left: (m / end) * 100 + "%" }}
            >
              <span className="absolute -top-[14px] left-1/2 -translate-x-1/2 size-2 bg-blue-100 rounded-full" />
              {m}m
            </button>
          ),
        )}
        <input
          aria-label="Replay minute"
          className="absolute -top-3 h-7 opacity-0 cursor-pointer"
          style={{ width: "calc(100% + 16px)", left: -8 }}
          type="range"
          min="0"
          max={end}
          value={minute}
          onChange={(e) => seek(Number(e.target.value))}
        />
        <span
          style={{ left: (minute / end) * 100 + "%" }}
          className="knob pointer-events-none absolute top-1/2 -translate-1/2 size-4 border-[3px] border-white bg-blue-500 rounded-full shadow-[0_0_0_5px_#5384ff60]"
        />
      </div>
    </fieldset>
  );
}
