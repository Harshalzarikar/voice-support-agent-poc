import { useState } from 'react';
import { formatMs } from '../format.js';

function ownOf(turn) {
  return turn.metrics_json?.own || {};
}

function latencyValue(turn, source) {
  if (source === 'own') return ownOf(turn).e2e_latency ?? null;
  return turn.e2e_latency ?? null;
}

function formatToolMs(ms) {
  if (ms == null) return '—';
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

// Horizontal bars: one per assistant reply, length = end-to-end response latency.
// One series = one hue, no legend; the value is printed next to each bar.
// source: "sdk" = LiveKit item.metrics; "own" = our code's timestamps.
export default function LatencyBars({ turns, source = 'sdk' }) {
  const [hovered, setHovered] = useState(null);
  const replies = turns.filter((t) => t.role === 'assistant' && latencyValue(t, source) != null);

  if (replies.length === 0) {
    return (
      <p className="muted">
        {source === 'own'
          ? 'No own-code latency was recorded for this call (older call or no state events).'
          : 'No assistant reply latency was recorded for this call.'}
      </p>
    );
  }

  // Give each reply a stable label ("Reply 1", "Reply 2", ...) in conversation order.
  let replyNumber = 0;
  const rows = turns
    .map((turn) => {
      if (turn.role !== 'assistant') return null;
      replyNumber += 1;
      const value = latencyValue(turn, source);
      if (value == null) return null;
      return { ...turn, label: `Reply ${replyNumber}`, value };
    })
    .filter(Boolean);

  const max = Math.max(...rows.map((r) => r.value), 0.001);

  return (
    <div className="bars" role="list" aria-label="Response latency per assistant reply">
      {rows.map((row) => {
        const widthPct = Math.max(1.5, (row.value / max) * 100);
        const isHovered = hovered === row.turn_index;
        const own = ownOf(row);
        const sdkAria = `${row.label}: response ${formatMs(row.value)}, LLM first token ${formatMs(
          row.llm_ttft,
        )}, TTS first audio ${formatMs(row.tts_ttfb)}`;
        const ownAria = `${row.label}: our-code response ${formatMs(row.value)}, tool time ${formatToolMs(
          own.tool_latency_ms,
        )}`;
        return (
          <div
            key={row.turn_index}
            className="bar-row"
            role="listitem"
            onMouseEnter={() => setHovered(row.turn_index)}
            onMouseLeave={() => setHovered(null)}
            onFocus={() => setHovered(row.turn_index)}
            onBlur={() => setHovered(null)}
            tabIndex={0}
            aria-label={source === 'own' ? ownAria : sdkAria}
          >
            <div className="bar-label">{row.label}</div>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${widthPct}%` }} />
              <div className="bar-value">{formatMs(row.value)}</div>
              {isHovered ? (
                <div className="bar-tooltip" role="tooltip">
                  <strong>{row.label}</strong>
                  {source === 'own' ? (
                    <>
                      <div>Response (our code): {formatMs(row.value)}</div>
                      <div>Tool time (our code): {formatToolMs(own.tool_latency_ms)}</div>
                      <div>
                        Tools: {own.tools && own.tools.length ? own.tools.map((t) => `${t.name} ${formatToolMs(t.ms)}`).join(', ') : 'none'}
                      </div>
                    </>
                  ) : (
                    <>
                      <div>Response (end-to-end): {formatMs(row.value)}</div>
                      <div>LLM first token: {formatMs(row.llm_ttft)}</div>
                      <div>TTS first audio: {formatMs(row.tts_ttfb)}</div>
                    </>
                  )}
                </div>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}
