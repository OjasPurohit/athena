import React, { useReducer, useState, useEffect, useRef, useCallback } from "react";
import { socReducer, initialState } from "./store/reducer";
import { useWebSocket } from "./hooks/useWebSocket";
import { useApiData } from "./hooks/useApiData";
import { Panel } from "./ui/Panel";
import { StatsBar } from "./components/StatsBar";
import { AnomalyGauge } from "./components/AnomalyGauge";
import { LiveFeed } from "./components/LiveFeed";
import { AlertStream } from "./components/AlertStream";
import { TimelineChart } from "./components/TimelineChart";
import { SystemStatusBar } from "./components/SystemStatusBar";
import { ThreatStatus } from "./components/ThreatStatus";
import { EventPulse } from "./components/EventPulse";
import { AttackSequence } from "./components/AttackSequence";

const API_BASE = "http://localhost:8000";

async function fetchSnapshot() {
  const [statsRes, sessionsRes, alertsRes, feedRes] = await Promise.all([
    fetch(`${API_BASE}/api/stats`),
    fetch(`${API_BASE}/api/sessions`),
    fetch(`${API_BASE}/api/alerts`),
    fetch(`${API_BASE}/api/feed`),
  ]);
  if (!statsRes.ok) return null;
  return {
    stats: await statsRes.json(),
    sessions: await sessionsRes.json(),
    alerts: await alertsRes.json(),
    feed: await feedRes.json(),
  };
}

export default function App() {
  const [live, dispatch] = useReducer(socReducer, initialState);
  const [currentTime, setCurrentTime] = useState(new Date());
  const [simStatus, setSimStatus] = useState(null);
  const [simMessage, setSimMessage] = useState(null);

  const [replay, setReplay] = useState(null);
  const replayStream = useRef(null);
  const state = replay || live;

  useEffect(() => () => replayStream.current?.close(), []);

  function returnToLive() {
    replayStream.current?.close();
    replayStream.current = null;
    setReplay(null);
    setSimStatus(null);
    setSimMessage(null);
  }

  function startReplay() {
    setReplay({ ...initialState, history: [] });
    const stream = new EventSource(`${API_BASE}/api/demo/ddos-replay/stream`);
    replayStream.current = stream;
    stream.onmessage = ({ data }) => {
      if (replayStream.current !== stream) return;
      const frame = JSON.parse(data);
      setReplay(frame);
      if (frame.stats.total_raw_events === frame.total) {
        stream.close();
        replayStream.current = null;
        setSimStatus(null);
      }
    };
    stream.onerror = () => {
      if (replayStream.current !== stream) return;
      stream.close();
      replayStream.current = null;
      setSimStatus(null);
      setSimMessage("Replay interrupted. Check the API on port 8000 and click DDoS Replay to retry.");
    };
  }

  useApiData(dispatch);
  useWebSocket(dispatch);

  useEffect(() => {
    const timer = setInterval(() => setCurrentTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const refreshSnapshot = useCallback(async () => {
    const snap = await fetchSnapshot();
    if (snap) {
      dispatch({ type: "SNAPSHOT_UPDATE", payload: snap });
    }
  }, []);

  const formatUtc = (date) => {
    return date.toISOString().replace("T", " ").substring(11, 19) + " UTC";
  };

  const runSimulation = async (mode) => {
    if (simStatus) return;
    setSimStatus(mode);
    setSimMessage(null);
    if (mode === "ddos-replay") {
      startReplay();
      return;
    }
    setReplay(null);
    try {
      const res = await fetch(`${API_BASE}/api/simulate/${mode}`, {
        method: "POST",
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setSimMessage(body.detail || `Simulation failed (${res.status})`);
        return;
      }
      await refreshSnapshot();
      const outcome = body.outcome;
      if (outcome?.verification_detail) {
        setSimMessage(outcome.verification_detail);
      } else if (body.simulation?.ok) {
        setSimMessage(`${mode} scenario finished on local honeypot.`);
      }
    } catch (err) {
      console.error("Simulation error:", err);
      setSimMessage(
        "Could not reach API. Start uvicorn on port 8000 and Docker (Cowrie)."
      );
    } finally {
      setSimStatus(null);
    }
  };

  const isConnected = live.connectionStatus === "connected";

  const latestSession =
    state.stats.latest_session ||
    (state.sessions.length > 0 ? state.sessions[0] : null);

  const gaugeScore =
    state.stats.latest_anomaly_score !== undefined
      ? state.stats.latest_anomaly_score
      : latestSession
      ? latestSession.anomaly_score
      : state.stats.max_anomaly_score || 0;

  return (
    <div className="soc-shell min-h-screen bg-canvas text-ivory flex flex-col selection:bg-brass-dim selection:text-ivory">
      <header className="border-b border-border-subtle bg-surface px-6 h-13 flex items-center justify-between gap-4 print:hidden">
        <div className="flex items-center space-x-3 min-w-0">
          <span className="font-serif text-lg font-medium tracking-wide text-ivory shrink-0">
            ATHENA
          </span>
          <span className="text-border-accent shrink-0">/</span>
          <span className="text-xs text-slate-text truncate">
            SSH Honeypot &amp; Anomaly Detection
          </span>
          <span className="hidden md:inline-block text-[11px] font-mono text-slate-muted bg-canvas border border-border-subtle px-2 py-0.5 shrink-0">
            cowrie:2222
          </span>
        </div>

        <div className="flex items-center space-x-5 shrink-0">
          <div className="flex items-center space-x-4 text-xs font-mono">
            <span className="text-slate-text tabular-nums hidden sm:inline">
              {formatUtc(currentTime)}
            </span>
            <span className="inline-flex items-center text-ivory-dim">
              <span
                className={`w-1.5 h-1.5 mr-2 ${
                  isConnected
                    ? "bg-emerald-light athena-breathe"
                    : "bg-carmine-light"
                }`}
              />
              {isConnected ? "Live" : "Reconnecting"}
            </span>
          </div>
        </div>
      </header>

      <div className="print:hidden">
        <SystemStatusBar
          connectionStatus={live.connectionStatus}
          stats={live.stats}
        />
      </div>

      {replay && (
        <div className="px-6 py-2 flex items-center gap-4 border-b border-border-subtle bg-surface-elevated font-mono text-xs">
          <strong>Synthetic DDoS replay</strong>
          <span>{simStatus ? "Playing" : simMessage ? "Interrupted" : "Complete"}
            {replay.total ? ` · ${replay.feed.length}/${replay.total} events · ${replay.stats.total_sessions} sources · +${replay.elapsed}s` : " · waiting for events"}
          </span>
          <button type="button" onClick={returnToLive} className="ml-auto px-2 py-1 border border-border-subtle">
            Return to live
          </button>
        </div>
      )}

      {simMessage && (
        <div className="px-6 py-2 text-[11px] font-mono border-b border-border-subtle bg-surface-elevated text-slate-text print:hidden">
          {simMessage}
        </div>
      )}

      <main className="flex-1 p-5 space-y-4 max-w-[1800px] w-full mx-auto">
        <StatsBar stats={state.stats} />

        <div className="soc-layout grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-4 flex min-w-0 flex-col gap-4">
            <ThreatStatus
              session={latestSession}
              replay={Boolean(replay)}
              sourceCount={replay?.stats.total_sessions}
              eventCount={replay?.stats.total_raw_events}
              elapsed={replay?.elapsed}
              available={replay ? !simMessage : isConnected && state.stats.infrastructure_ok !== false}
            />
            <EventPulse events={state.feed} />
            <AttackSequence events={state.feed} session={latestSession} replay={Boolean(replay)} />
            <div role="group" aria-label="Demo scenarios" className="grid grid-cols-2 gap-1 border border-border-subtle bg-surface p-2 print:hidden">
              {Object.entries({
                benign: "Benign Session", "brute-force": "Brute-Force",
                spray: "Credential Spray", "ddos-replay": "DDoS Replay",
              }).map(([mode, label]) => (
                <button key={mode} type="button" onClick={() => runSimulation(mode)}
                  disabled={Boolean(simStatus)} aria-busy={simStatus === mode}
                  className="cursor-pointer border border-border-subtle px-2 py-1.5 font-mono text-xs text-ivory-dim hover:bg-surface-elevated focus-visible:outline disabled:opacity-50">
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="soc-data xl:col-span-8 grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-7 flex flex-col space-y-4">
              <Panel
                title="Honeypot Telemetry"
                subtitle={replay ? "Synthetic login events in replay order" : "Live events from Cowrie SSH daemon"}
                badge={
                  <span className="text-[11px] font-mono text-slate-muted">
                    {state.feed.length} shown ·{" "}
                    {(state.stats.total_raw_events || 0).toLocaleString()} total
                  </span>
                }
                className="soc-telemetry h-[340px] grow"
              >
                <LiveFeed events={state.feed} />
              </Panel>

              <Panel
                title="Anomaly Score Trajectory"
                subtitle={replay ? "Session score after each replay event" : "Isolation Forest scores across sessions"}
                badge={
                  <span className="text-[11px] font-mono text-slate-muted">
                    threshold 0.50
                  </span>
                }
                className="soc-chart h-[230px] grow"
              >
                <TimelineChart sessions={replay ? replay.history : state.sessions} timeField={replay ? "end_time" : "start_time"} />
              </Panel>
            </div>

            <div className="lg:col-span-5 min-w-0 flex flex-col space-y-4">
              <Panel
                title="Session Threat Evaluation"
                badge={
                  <span className="text-[11px] font-mono text-slate-muted">
                    {latestSession
                      ? `session ${latestSession.session_id?.slice(0, 8)}`
                      : "isolation-forest"}
                  </span>
                }
                className="soc-gauge shrink-0"
              >
                <AnomalyGauge score={gaugeScore} latestSession={latestSession} />
              </Panel>

              <Panel
                title="Flagged Incidents"
                badge={
                  <span className="text-[11px] font-mono text-slate-muted">
                    {state.alerts.length} recorded
                  </span>
                }
                className="soc-incidents h-[300px] grow"
              >
                <AlertStream alerts={state.alerts} />
              </Panel>
            </div>
          </div>
        </div>
      </main>

      <footer className="border-t border-border-subtle bg-surface px-6 py-2.5 flex items-center justify-between text-[11px] font-mono text-slate-muted print:hidden">
        <div className="flex items-center space-x-3">
          <span>Cowrie 2.6</span>
          <span>·</span>
          <span>Elasticsearch 8.17</span>
          <span>·</span>
          <span>Scikit-Learn Isolation Forest</span>
        </div>
        <div>Athena SOC · Group 4</div>
      </footer>
    </div>
  );
}
