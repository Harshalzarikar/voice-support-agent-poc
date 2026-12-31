import { useState } from 'react';
import { formatDuration, formatMs, formatTime } from '../format.js';
import LatencyBars from './LatencyBars.jsx';
import StatTile from './StatTile.jsx';
import Transcript from './Transcript.jsx';

function average(values) {
  if (values.length === 0) return null;
  return values.reduce((sum, v) => sum + v, 0) / values.length;
}

function percentile(values, fraction) {
  if (values.length === 0) return null;
  const ordered = [...values].sort((a, b) => a - b);
  if (ordered.length === 1) return ordered[0];
  const position = fraction * (ordered.length - 1);
  const lower = Math.floor(position);
  const upper = Math.min(lower + 1, ordered.length - 1);
  const weight = position - lower;
  return ordered[lower] * (1 - weight) + ordered[upper] * weight;
}

function formatToolMs(ms) {
  if (ms == null) return '—';
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

// Everything about one selected call: summary numbers, latency chart, transcript.
// The toggle switches between LiveKit SDK metrics (from item.metrics) and our own
// code-level metrics (stored under metrics_json.own).
export default function CallDetail({ detail }) {
  const [source, setSource] = useState('sdk');

  if (!detail) {
    return <div className="panel empty-state">Select a call above to see its transcript and latency.</div>;
  }
  const { call, turns } = detail;

  // Our-own-code aggregates are calculated here from the turns' metrics_json.own
  const assistantTurns = turns.filter((t) => t.role === 'assistant');
  const ownList = assistantTurns.map((t) => t.metrics_json?.own).filter(Boolean);
  const ownE2e = ownList.map((o) => o.e2e_latency).filter((v) => typeof v === 'number');
  const ownToolMs = ownList
    .map((o) => o.tool_latency_ms)
    .filter((v) => typeof v === 'number' && v > 0);

  return (
    <>
      <div className="panel">
        <div className="detail-head">
          <h2>Call #{call.id}</h2>
          <div className="detail-head-actions">
            <span className="muted small">Metrics source</span>
            <div className="source-toggle" role="group" aria-label="Metrics source">
              <button
                type="button"
                className={source === 'sdk' ? 'toggle-btn active' : 'toggle-btn'}
                onClick={() => setSource('sdk')}
                aria-pressed={source === 'sdk'}
              >
                LiveKit SDK
              </button>
              <button
                type="button"
                className={source === 'own' ? 'toggle-btn active' : 'toggle-btn'}
                onClick={() => setSource('own')}
                aria-pressed={source === 'own'}
              >
                Our code
              </button>
            </div>
          </div>
          <div className="detail-meta">
            <span>Started {formatTime(call.started_at)}</span>
            <span>Ended {formatTime(call.ended_at)}</span>
            <span>Duration {formatDuration(call.duration_sec)}</span>
            <span>Ended by: {call.close_reason || '—'}</span>
            <span>Messages {call.turn_count}</span>
          </div>
        </div>

        {source === 'sdk' ? (
          <div className="kpi-row">
            <StatTile
              label="Avg response"
              value={formatMs(call.avg_e2e_latency)}
              hint="Caller stops speaking → agent starts replying"
            />
            <StatTile label="P95 response" value={formatMs(call.p95_e2e_latency)} hint="95% of replies were faster" />
            <StatTile label="Max response" value={formatMs(call.max_e2e_latency)} hint="Slowest reply" />
            <StatTile label="Avg LLM first token" value={formatMs(call.avg_llm_ttft)} hint="Time for the LLM to start answering" />
            <StatTile label="Avg TTS first audio" value={formatMs(call.avg_tts_ttfb)} hint="Time for text-to-speech to start" />
          </div>
        ) : (
          <div className="kpi-row">
            <StatTile
              label="Avg response (ours)"
              value={formatMs(average(ownE2e))}
              hint="Our timestamps: caller stops speaking → agent starts speaking"
            />
            <StatTile
              label="P95 response (ours)"
              value={formatMs(percentile(ownE2e, 0.95))}
              hint="95% of measured replies were faster"
            />
            <StatTile
              label="Max response (ours)"
              value={formatMs(ownE2e.length ? Math.max(...ownE2e) : null)}
              hint="Slowest measured reply"
            />
            <StatTile
              label="Avg tool time (ours)"
              value={formatToolMs(ownToolMs.length ? average(ownToolMs) : null)}
              hint="Average time in get_order_status / search_knowledge_base"
            />
            <StatTile
              label="Measured replies"
              value={`${ownE2e.length} / ${assistantTurns.length}`}
              hint="Replies with our own e2e timestamp"
            />
          </div>
        )}
      </div>

      <div className="panel">
        <h3>Response latency by turn</h3>
        <p className="muted small">
          {source === 'sdk'
            ? 'End-to-end time for each agent reply measured by LiveKit SDK. Hover a bar for the breakdown.'
            : 'End-to-end time for each agent reply calculated from our own session-event timestamps. Hover a bar for the breakdown.'}
        </p>
        <LatencyBars turns={turns} source={source} />
      </div>

      <div className="panel">
        <h3>Transcript</h3>
        <Transcript turns={turns} source={source} />
      </div>
    </>
  );
}
