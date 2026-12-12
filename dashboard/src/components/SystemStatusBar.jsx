import React, { useEffect, useState } from "react";

const API_BASE = "http://localhost:8000";

function StatusPill({ label, ok, detail, latency }) {
  return (
    <div className="flex items-center gap-2 min-w-0">
      <span
        className={`w-1.5 h-1.5 shrink-0 ${ok ? "bg-emerald-light" : "bg-carmine-light"}`}
        title={detail || label}
      />
      <span className="text-[11px] text-slate-text truncate">{label}</span>
      <span
        className={`text-[11px] font-mono tabular-nums ${ok ? "text-emerald-light" : "text-carmine-light"}`}
      >
        {ok ? "UP" : "DOWN"}
      </span>
      {latency != null && (
        <span className="text-[10px] font-mono text-slate-muted tabular-nums">
          {latency}ms
        </span>
      )}
    </div>
  );
}

export function SystemStatusBar({ connectionStatus, stats }) {
  const [infra, setInfra] = useState(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/demo/status`);
        if (res.ok && !cancelled) {
          setInfra(await res.json());
        }
      } catch {
        if (!cancelled) setInfra(null);
      }
    };
    load();
    const t = setInterval(load, 8000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  const honeypot = infra?.honeypot;
  const esOk = infra?.elasticsearch?.ok;
  const wsOk = connectionStatus === "connected";
  const demoRunner = infra?.runner;
  const runnerPhase = demoRunner?.phase || "idle";
  const runnerLabel =
    runnerPhase === "idle"
      ? "Demo idle"
      : runnerPhase === "running" || runnerPhase === "starting"
      ? "Demo running"
      : runnerPhase === "completed"
      ? "Demo complete"
      : runnerPhase === "failed"
      ? "Demo failed"
      : runnerPhase;

  return (
    <div className="border border-border-subtle bg-canvas px-4 py-2 flex flex-wrap items-center justify-between gap-3 text-xs">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
        <StatusPill
          label="WebSocket feed"
          ok={wsOk}
          detail={wsOk ? "Live snapshot stream" : "Reconnecting to API"}
        />
        <StatusPill
          label={`Cowrie ${honeypot ? `${honeypot.host}:${honeypot.port}` : ":2222"}`}
          ok={Boolean(honeypot?.ok)}
          detail={honeypot?.error}
          latency={honeypot?.latency_ms}
        />
        <StatusPill
          label="Elasticsearch"
          ok={Boolean(esOk)}
          detail={infra?.elasticsearch?.host}
        />
      </div>
      <div className="flex items-center gap-4 font-mono text-[11px] text-slate-muted">
        <span>
          Events ingested:{" "}
          <span className="text-ivory tabular-nums">
            {(stats?.total_raw_events || 0).toLocaleString()}
          </span>
        </span>
        <span className="hidden sm:inline text-border-accent">|</span>
        <span className={runnerPhase === "failed" ? "text-carmine-light" : "text-slate-text"}>
          {runnerLabel}
          {demoRunner?.current_mode ? ` · ${demoRunner.current_mode}` : ""}
        </span>
      </div>
    </div>
  );
}
