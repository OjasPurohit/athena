import React, { useCallback, useEffect, useState } from "react";
import { Panel } from "../ui/Panel";

const API_BASE = "http://localhost:8000";

const STATUS_STYLE = {
  pending: "text-slate-muted",
  running: "text-brass-light",
  completed: "text-emerald-light",
  completed_with_warnings: "text-amber",
  failed: "text-carmine-light",
  cancelled: "text-slate-text",
};

function stepStatusPrefix(status) {
  if (status === "running") return "RUN";
  if (status === "completed" || status === "completed_with_warnings") return "OK";
  if (status === "failed") return "ERR";
  if (status === "cancelled") return "OFF";
  return "WAIT";
}

export function DemoWalkthrough({ onRunnerChange, onRefreshSnapshot }) {
  const [scenarios, setScenarios] = useState([]);
  const [runner, setRunner] = useState({ phase: "idle", steps: [] });
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(null);

  const syncRunner = useCallback(
    (data) => {
      setRunner(data);
      onRunnerChange?.(data);
      if (data.summary) {
        setSummary(data.summary);
      }
    },
    [onRunnerChange]
  );

  useEffect(() => {
    fetch(`${API_BASE}/api/demo/scenarios`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setScenarios(d.scenarios || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/demo/walkthrough`);
        if (!res.ok || !active) return;
        const data = await res.json();
        syncRunner(data);
        if (
          data.phase === "completed" ||
          data.phase === "failed" ||
          data.phase === "cancelled"
        ) {
          onRefreshSnapshot?.();
        }
      } catch {
        /* ignore */
      }
    };
    poll();
    const phase = runner.phase;
    const intervalMs =
      phase === "running" || phase === "starting" ? 800 : 5000;
    const t = setInterval(poll, intervalMs);
    return () => {
      active = false;
      clearInterval(t);
    };
  }, [runner.phase, syncRunner, onRefreshSnapshot]);

  const startWalkthrough = async () => {
    setError(null);
    setSummary(null);
    try {
      const res = await fetch(`${API_BASE}/api/demo/walkthrough`, {
        method: "POST",
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(body.detail || "Could not start walkthrough");
        return;
      }
      syncRunner(body.runner || { phase: "starting", steps: [] });
    } catch (e) {
      setError(String(e.message || e));
    }
  };

  const cancelWalkthrough = async () => {
    await fetch(`${API_BASE}/api/demo/walkthrough/cancel`, { method: "POST" });
  };

  const exportSummary = () => {
    if (!summary) return;
    const blob = new Blob([JSON.stringify(summary, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `athena-demo-summary-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const printSummary = () => {
    window.print();
  };

  const isRunning =
    runner.phase === "running" || runner.phase === "starting";
  const progress = runner.progress;

  const stepsByMode = {};
  (runner.steps || []).forEach((s) => {
    stepsByMode[s.mode] = s;
  });

  return (
    <Panel
      title="Guided Demo & Presentation"
      subtitle="Sequential benign + attack scenarios against local Cowrie"
      badge={
        <span
          className={`text-[11px] font-mono uppercase tracking-wider ${
            STATUS_STYLE[runner.phase] || "text-slate-muted"
          }`}
        >
          {runner.phase || "idle"}
        </span>
      }
      action={
        <div className="flex items-center gap-2">
          {!isRunning ? (
            <button
              type="button"
              onClick={startWalkthrough}
              className="text-[11px] font-mono px-2.5 py-1 border border-border-accent text-brass-light hover:bg-surface-hover cursor-pointer"
            >
              Run walkthrough
            </button>
          ) : (
            <button
              type="button"
              onClick={cancelWalkthrough}
              className="text-[11px] font-mono px-2.5 py-1 border border-border-subtle text-ivory-dim hover:bg-surface-hover cursor-pointer"
            >
              Cancel
            </button>
          )}
        </div>
      }
      className="min-h-[220px]"
    >
      <div className="flex flex-col gap-3 h-full overflow-hidden">
        {error && (
          <p className="text-[11px] text-carmine-light font-mono">{error}</p>
        )}
        {runner.error && runner.phase === "failed" && (
          <p className="text-[11px] text-carmine-light font-mono">
            {runner.error}
          </p>
        )}

        {progress && isRunning && (
          <div className="text-[11px] font-mono text-slate-text border border-border-subtle px-3 py-2 bg-canvas">
            {progress.message || "Running scenario…"}
            {progress.total
              ? ` (${progress.current || 0}/${progress.total})`
              : ""}
          </div>
        )}

        <ol className="space-y-2 overflow-y-auto flex-1 pr-1">
          {(scenarios.length ? scenarios : [{ id: "benign" }, { id: "brute-force" }, { id: "spray" }]).map(
            (sc, idx) => {
              const live = stepsByMode[sc.id];
              const status = live?.status || (isRunning && runner.current_mode === sc.id ? "running" : "pending");
              const outcome = live?.outcome;
              return (
                <li
                  key={sc.id}
                  className="border border-border-subtle px-3 py-2 bg-canvas/50"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] font-mono text-slate-muted">
                          {idx + 1}
                        </span>
                        <span
                          className={`text-xs font-medium ${STATUS_STYLE[status] || "text-ivory"}`}
                        >
                          <span className="text-[10px] font-mono text-slate-muted mr-1">
                            [{stepStatusPrefix(status)}]
                          </span>
                          {sc.label || sc.id}
                        </span>
                      </div>
                      {sc.summary && (
                        <p className="text-[10px] text-slate-muted mt-1 leading-snug">
                          {sc.summary}
                        </p>
                      )}
                      {outcome && (
                        <p className="text-[10px] font-mono text-slate-text mt-1.5">
                          Score{" "}
                          <span className="text-ivory tabular-nums">
                            {outcome.anomaly_score != null
                              ? outcome.anomaly_score.toFixed(3)
                              : "—"}
                          </span>
                          {outcome.detection_method && (
                            <>
                              {" "}
                              · {outcome.detection_method}
                            </>
                          )}
                          {outcome.verification_detail && (
                            <span className="block text-slate-muted mt-0.5">
                              {outcome.verification_detail}
                            </span>
                          )}
                        </p>
                      )}
                    </div>
                    <span
                      className={`text-[10px] font-mono uppercase shrink-0 ${STATUS_STYLE[status]}`}
                    >
                      {status}
                    </span>
                  </div>
                </li>
              );
            }
          )}
        </ol>

        {summary && (
          <div
            id="athena-presentation-summary"
            className="border-t border-border-subtle pt-3 mt-1 print:border-none"
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-[11px] text-slate-text font-medium">
                Presentation summary
              </span>
              <div className="flex gap-2 print:hidden">
                <button
                  type="button"
                  onClick={printSummary}
                  className="text-[10px] font-mono px-2 py-0.5 border border-border-subtle hover:bg-surface-hover cursor-pointer"
                >
                  Print
                </button>
                <button
                  type="button"
                  onClick={exportSummary}
                  className="text-[10px] font-mono px-2 py-0.5 border border-border-subtle hover:bg-surface-hover cursor-pointer"
                >
                  Export JSON
                </button>
              </div>
            </div>
            <p className="text-[10px] text-slate-muted mb-2">{summary.narrative}</p>
            <div className="grid grid-cols-3 gap-2 text-center mb-2">
              <div className="border border-border-subtle py-1.5">
                <div className="text-lg font-mono text-emerald-light tabular-nums">
                  {summary.passed}
                </div>
                <div className="text-[9px] text-slate-muted uppercase">Passed</div>
              </div>
              <div className="border border-border-subtle py-1.5">
                <div className="text-lg font-mono text-carmine-light tabular-nums">
                  {summary.failed}
                </div>
                <div className="text-[9px] text-slate-muted uppercase">Failed</div>
              </div>
              <div className="border border-border-subtle py-1.5">
                <div className="text-lg font-mono text-ivory tabular-nums">
                  {summary.total_simulation_duration_s}s
                </div>
                <div className="text-[9px] text-slate-muted uppercase">Sim time</div>
              </div>
            </div>
            <table className="w-full text-[10px] font-mono">
              <thead>
                <tr className="text-slate-muted text-left border-b border-border-subtle">
                  <th className="py-1 font-normal">Scenario</th>
                  <th className="py-1 font-normal">Score</th>
                  <th className="py-1 font-normal hidden sm:table-cell">Rate/min</th>
                  <th className="py-1 font-normal hidden sm:table-cell">Cmds</th>
                </tr>
              </thead>
              <tbody>
                {(summary.comparisons || []).map((row) => (
                  <tr key={row.mode} className="border-b border-border-subtle/60">
                    <td className="py-1 text-ivory-dim">{row.label}</td>
                    <td
                      className={`py-1 tabular-nums ${
                        row.is_anomaly ? "text-carmine-light" : "text-emerald-light"
                      }`}
                    >
                      {row.score != null ? row.score.toFixed(3) : "—"}
                    </td>
                    <td className="py-1 tabular-nums text-slate-text hidden sm:table-cell">
                      {row.login_rate_per_min != null
                        ? Number(row.login_rate_per_min).toFixed(1)
                        : "—"}
                    </td>
                    <td className="py-1 tabular-nums text-slate-text hidden sm:table-cell">
                      {row.command_count ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Panel>
  );
}
