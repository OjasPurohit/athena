import React from "react";

const labels = {
  "cowrie.session.connect": "Connected",
  "cowrie.login.failed": "Login failed",
  "cowrie.login.success": "Signed in",
  "cowrie.command.input": "Command entered",
  "cowrie.command.failed": "Command failed",
  "cowrie.session.closed": "Disconnected",
};

export function AttackSequence({ events, session, replay }) {
  const steps = [];
  // Both feeds arrive newest first. Group consecutive repeats from the same source and session.
  for (const event of [...events].reverse()) {
    if (!replay && (!session || event.session !== session.session_id)) continue;
    if (!labels[event.eventid]) continue;
    const last = steps.at(-1);
    if (last && last.eventid === event.eventid && last.session === event.session && last.src_ip === event.src_ip) {
      last.count += 1;
    } else {
      steps.push({ ...event, count: 1 });
    }
  }
  const visible = steps.slice(-3);
  return (
    <section aria-label="Attack sequence" className="soc-sequence mt-auto border border-border-subtle bg-surface px-4 py-3">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-serif text-lg text-ivory">Attack sequence</h3>
        <span className="text-xs text-slate-text">{replay ? "Synthetic replay" : "Latest session"}</span>
      </div>
      {visible.length ? (
        <ol className="mt-2 grid grid-cols-3 gap-2">
          {visible.map((step, i) => (
            <li key={`${step.session}-${step.timestamp}-${step.eventid}-${i}`} className="min-w-0 border-t border-border-accent pt-2">
              <p className={`font-mono text-xs ${step.eventid.endsWith(".failed") ? "text-[#f09a88]" : "text-ivory-dim"}`}>
                {labels[step.eventid]}{step.count > 1 && ` ×${step.count}`}
              </p>
              <p className="mt-1 font-mono text-[11px] text-slate-text">{replay ? step.src_ip : step.timestamp?.slice(11, 19)}</p>
            </li>
          ))}
        </ol>
      ) : <p className="mt-1 text-xs text-slate-text">Waiting for matching events in the feed.</p>}
    </section>
  );
}
