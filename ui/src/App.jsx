import { useCallback, useEffect, useState } from 'react';
import { fetchCall, fetchCalls } from './api.js';
import CallDetail from './components/CallDetail.jsx';
import CallsTable from './components/CallsTable.jsx';
import StatTile from './components/StatTile.jsx';
import { formatMs, formatTime } from './format.js';

function average(values) {
  const present = values.filter((v) => v !== null && v !== undefined);
  if (present.length === 0) return null;
  return present.reduce((sum, v) => sum + v, 0) / present.length;
}

export default function App() {
  const [calls, setCalls] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await fetchCalls();
      setCalls(list);
      setError(null);
      // Default to the newest call, so after a call ends a page refresh shows it.
      setSelectedId((current) => {
        if (current !== null && list.some((c) => c.id === current)) return current;
        return list.length > 0 ? list[0].id : null;
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  // Load on open, then keep the list fresh every 5 seconds.
  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [load]);

  // Load the selected call's transcript whenever the selection changes.
  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    fetchCall(selectedId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, calls]);

  const totalTurns = calls.reduce((sum, c) => sum + (c.turn_count || 0), 0);

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Voice Agent Call Monitor</h1>
          <p className="muted">Transcripts and latency stored by the agent for every call.</p>
        </div>
        <div className="topbar-actions">
          <span className="muted small">Auto-refreshes every 5s</span>
          <button className="button" onClick={load} disabled={loading}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </header>

      {error ? <div className="error-banner">Could not load data: {error}</div> : null}

      <section className="kpi-row">
        <StatTile label="Calls" value={calls.length} hint="Stored in the database" />
        <StatTile label="Messages" value={totalTurns} hint="Caller + assistant turns" />
        <StatTile
          label="Avg response"
          value={formatMs(average(calls.map((c) => c.avg_e2e_latency)))}
          hint="Average of call averages"
        />
        <StatTile
          label="Avg LLM first token"
          value={formatMs(average(calls.map((c) => c.avg_llm_ttft)))}
          hint="Average of call averages"
        />
        <StatTile
          label="Latest call"
          value={calls.length > 0 ? formatTime(calls[0].started_at) : '—'}
          hint="Most recent call start"
        />
      </section>

      <CallsTable calls={calls} selectedId={selectedId} onSelect={setSelectedId} />

      <CallDetail detail={detail} />
    </div>
  );
}
