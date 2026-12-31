import { formatClock, formatMs } from '../format.js';

function formatToolMs(ms) {
  if (ms == null) return '—';
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

function LatencyChips({ turn, source }) {
  const chips = [];

  if (source === 'own') {
    if (turn.role !== 'assistant') return null;
    const own = turn.metrics_json?.own;
    if (!own) return null;
    if (own.e2e_latency != null) chips.push(['Response (ours)', formatMs(own.e2e_latency)]);
    if (own.tool_latency_ms != null && own.tool_latency_ms > 0) {
      chips.push(['Tool time (ours)', formatToolMs(own.tool_latency_ms)]);
    }
  } else if (turn.role === 'assistant') {
    if (turn.e2e_latency != null) chips.push(['Response', formatMs(turn.e2e_latency)]);
    if (turn.llm_ttft != null) chips.push(['LLM first token', formatMs(turn.llm_ttft)]);
    if (turn.tts_ttfb != null) chips.push(['TTS first audio', formatMs(turn.tts_ttfb)]);
  } else {
    if (turn.stt_delay != null) chips.push(['Transcript', formatMs(turn.stt_delay)]);
    if (turn.eou_delay != null) chips.push(['End of turn', formatMs(turn.eou_delay)]);
  }
  if (chips.length === 0) return null;

  return (
    <div className="chips">
      {chips.map(([name, value]) => (
        <span className="chip" key={name}>
          <span className="chip-name">{name}</span>
          <span className="chip-value">{value}</span>
        </span>
      ))}
    </div>
  );
}

// The conversation, one bubble per user / assistant message.
export default function Transcript({ turns, source = 'sdk' }) {
  if (turns.length === 0) {
    return <p className="muted">No transcript was recorded for this call.</p>;
  }

  return (
    <ol className="transcript">
      {turns.map((turn) => (
        <li key={turn.turn_index} className={`turn turn-${turn.role}`}>
          <div className="turn-meta">
            <span className={`role-badge role-${turn.role}`}>
              {turn.role === 'assistant' ? 'Assistant' : 'Caller'}
            </span>
            <span className="turn-time">{formatClock(turn.created_at)}</span>
          </div>
          <div className="turn-text">{turn.text || <em>(empty)</em>}</div>
          <LatencyChips turn={turn} source={source} />
        </li>
      ))}
    </ol>
  );
}
