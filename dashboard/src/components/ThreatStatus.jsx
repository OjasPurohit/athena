import React from "react";
import { ShieldAlert, ShieldCheck, Shield } from "lucide-react";

function verdictEvidence(session, replay, sourceCount, eventCount, elapsed) {
  const score = session.anomaly_score?.toFixed(3) ?? "unavailable";
  if (!session.is_anomaly) return ["No anomaly detected", `The session scored ${score}, below Athena’s 0.50 alert threshold. Neither login rule triggered.`];
  if (replay) return ["Distributed login spike · DDoS replay", `The synthetic replay has recorded ${eventCount} failed logins from ${sourceCount} ${sourceCount === 1 ? "source" : "sources"} in ${elapsed}s. Athena flagged this source’s session at ${score}. The replay demonstrates a login spike; service availability is not measured.`];
  if (/^credential spray detected/i.test(session.flag_reason)) return ["Credential spray", `Failed logins targeted ${session.unique_usernames} distinct usernames. The spray rule triggers at four usernames and three failures within one session.`];
  if (/^brute-force attack detected/i.test(session.flag_reason)) return ["Brute-force login attempts", `This session reached ${session.failed_login_count} failed logins at ${session.login_attempts_per_min} attempts per minute. The brute-force rule triggers at five failures and eight attempts per minute.`];
  return ["Anomalous session", `The adjusted session score reached ${score}, crossing the 0.50 alert threshold. The precise attack type is unconfirmed.`];
}

export function ThreatStatus({ session, replay, available, sourceCount, eventCount, elapsed }) {
  const scored = available && typeof session?.is_anomaly === "boolean";
  const hazard = scored && session.is_anomaly;
  const title = scored ? (hazard ? "HAZARD" : "SYSTEM SAFE") : "AWAITING DATA";
  const Icon = scored ? (hazard ? ShieldAlert : ShieldCheck) : Shield;
  const accent = scored ? (hazard ? "#f09a88" : "#8ed9b3") : "#acb3c1";
  const [label, reason] = scored ? verdictEvidence(session, replay, sourceCount, eventCount, elapsed)
    : [available ? "Waiting for a scored session" : "Telemetry unavailable", null];
  return (
    <section aria-label="Threat status" className="soc-verdict overflow-hidden border border-border-subtle bg-surface" style={{ "--verdict": accent }}>
      <div className="border-t-2 border-t-[var(--verdict)] px-5 py-6 sm:px-6"
        style={{ background: "linear-gradient(115deg, color-mix(in srgb, var(--verdict) 12%, transparent), transparent 80%)" }}>
        <div className="flex items-center gap-3">
          <Icon size={32} strokeWidth={1.55} color={accent} aria-hidden="true" />
          <span className="font-mono text-xs uppercase tracking-widest text-ivory-dim">{replay ? "Synthetic replay" : "Latest monitored session"}</span>
        </div>
        <h2 role="status" className="mt-5 text-[clamp(2.1rem,3.7vw,4rem)] font-semibold leading-none tracking-tight text-[var(--verdict)]">{title}</h2>
        <p className="mt-3 text-base text-ivory">{label}</p>
      </div>
      {scored && <div className="border-t border-border-subtle px-5 py-5 sm:px-6">
        <h3 className="font-serif text-xl text-ivory">Why this verdict?</h3>
        <p className="mt-2 text-sm leading-relaxed text-ivory-dim">{reason}</p>
        <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-border-subtle pt-3 font-mono text-xs">
          {[["Failures", session.failed_login_count], ["Usernames", session.unique_usernames], ["Commands", session.command_count]].map(([key, value]) => (
            <div key={key}><dt className="text-slate-text">{key}</dt><dd className="mt-1 text-base text-ivory">{value ?? "—"}</dd></div>
          ))}
        </dl>
        {session.src_ip && <p className="mt-3 font-mono text-xs text-slate-text">Source {session.src_ip}</p>}
      </div>}
    </section>
  );
}
