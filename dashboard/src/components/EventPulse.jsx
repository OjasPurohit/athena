import { Activity } from "lucide-react";

const kinds = [
  { label: "Failed", color: "#f09a88" },
  { label: "Signed in", color: "#8ed9b3" },
  { label: "Command", color: "#dfbc81" },
  { label: "Other", color: "#8098bc" },
];

function category(id = "") {
  if (id.endsWith(".failed")) return 0;
  if (id === "cowrie.login.success") return 1;
  if (id.startsWith("cowrie.command.")) return 2;
  return 3;
}

export function EventPulse({ events = [] }) {
  const recent = events.slice(0, 40).reverse();
  const counts = kinds.map(() => 0);
  const cells = recent.map(event => {
    const index = category(event.eventid);
    counts[index]++;
    return { event, color: kinds[index].color };
  });

  return (
    <section aria-label="Recent feed activity" className="soc-pulse flex flex-1 flex-col justify-center gap-2 border border-border-subtle bg-gradient-to-r from-surface-elevated to-surface px-4 py-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-medium text-ivory">
          <Activity size={16} className="text-brass-light" /> Event pulse
        </h3>
        <span className="text-[11px] font-mono text-ivory-dim">
          {recent.length ? `Last ${recent.length} · newest →` : "Awaiting events"}
        </span>
      </div>
      <div className="grid h-5 grid-cols-[repeat(40,minmax(0,1fr))] gap-[3px]" aria-hidden="true">
        {Array.from({ length: 40 }, (_, i) => {
          const cell = cells[i + cells.length - 40];
          return <span key={i}
            title={cell && `${cell.event.eventid} · ${cell.event.timestamp || ""}`}
            className="rounded-[2px] bg-border-subtle hover:brightness-125"
            style={cell && {
              background: `linear-gradient(${cell.color}, ${cell.color}66)`,
              boxShadow: i === 39 ? `0 0 9px ${cell.color}66` : undefined,
            }}
          />;
        })}
      </div>
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-[11px] text-ivory-dim">
        {kinds.map(({ label, color }, i) => (
          <span key={label} className="inline-flex items-center gap-1.5">
            <span className="size-1.5 rounded-full" style={{ background: color }} />
            {label} <b className="font-mono font-medium" style={{ color }}>{counts[i]}</b>
          </span>
        ))}
      </div>
    </section>
  );
}
