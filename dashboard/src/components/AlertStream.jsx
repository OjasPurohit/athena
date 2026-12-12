import React from "react";

export function AlertStream({ alerts = [] }) {
  if (!alerts || alerts.length === 0) {
    return (
      <div className="h-44 flex flex-col items-center justify-center text-slate-muted font-mono text-xs">
        <span>No active security incidents</span>
      </div>
    );
  }

  function formatTime(timestamp) {
    if (!timestamp) return "--:--:--";
    try {
      const d = new Date(timestamp);
      return d.toLocaleTimeString("en-GB", { hour12: false });
    } catch {
      return timestamp.slice(11, 19) || timestamp;
    }
  }

  return (
    <div className="flex-1 overflow-y-auto divide-y divide-border-subtle/60 font-mono text-xs pr-1">
      {alerts.map((alert, idx) => {
        const key = alert.session_id ? `${alert.session_id}-${idx}` : idx;
        const isPrefilter = alert.detection_method?.includes("RULE");
        const score = Number(alert.anomaly_score || 0).toFixed(2);

        const method = isPrefilter ? "Rule" : "Isolation Forest";
        const tone = isPrefilter
          ? "bg-brass-light/10 text-brass-light"
          : "bg-emerald-light/10 text-emerald-light";

        return (
          <article key={key} className="py-3 first:pt-0 last:pb-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <span className="font-medium text-carmine-light tabular-nums">{score}</span>
              <span className="text-ivory font-medium [overflow-wrap:anywhere]">
                {alert.src_ip || "Unknown IP"}
              </span>
              <span className={`rounded px-1.5 py-0.5 text-[10px] whitespace-nowrap ${tone}`}>
                {method}
              </span>
              <time className="ml-auto text-[11px] text-slate-text tabular-nums">
                {formatTime(alert.start_time || alert.evaluated_at)}
              </time>
            </div>
            <p className="text-xs font-sans text-ivory-dim leading-relaxed [overflow-wrap:anywhere]">
              {alert.flag_reason || "Anomaly threshold exceeded"}
            </p>
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-[11px] text-slate-text tabular-nums">
              <span title={alert.session_id}>Session {alert.session_id?.slice(0, 8) || "N/A"}</span>
              {alert.failed_login_count != null && (
                <span>{alert.failed_login_count} failures &middot; {Number(alert.login_attempts_per_min || 0).toFixed(0)}/min</span>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
