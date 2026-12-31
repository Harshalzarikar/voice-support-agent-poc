import { formatDuration, formatMs, formatTime, shortenRoom } from '../format.js';

// One row per call. Clicking a row opens its transcript and latency below.
export default function CallsTable({ calls, selectedId, onSelect }) {
  if (calls.length === 0) {
    return (
      <div className="panel empty-state">
        No calls yet. Make a call to the agent, end it, then come back and refresh.
      </div>
    );
  }

  return (
    <div className="panel table-wrap">
      <table className="calls-table">
        <thead>
          <tr>
            <th>Call</th>
            <th>Started</th>
            <th>Duration</th>
            <th>Turns</th>
            <th className="num">Avg response</th>
            <th className="num">P95 response</th>
            <th className="num">Max response</th>
            <th className="num">Avg LLM first token</th>
          </tr>
        </thead>
        <tbody>
          {calls.map((call) => {
            const active = call.id === selectedId;
            return (
              <tr
                key={call.id}
                className={active ? 'clickable selected' : 'clickable'}
                onClick={() => onSelect(call.id)}
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') onSelect(call.id);
                }}
                aria-selected={active}
              >
                <td>
                  <span className="call-id">#{call.id}</span>
                  <span className="room" title={call.room_name}>
                    {shortenRoom(call.room_name)}
                  </span>
                </td>
                <td>{formatTime(call.started_at)}</td>
                <td>{formatDuration(call.duration_sec)}</td>
                <td>{call.turn_count}</td>
                <td className="num">{formatMs(call.avg_e2e_latency)}</td>
                <td className="num">{formatMs(call.p95_e2e_latency)}</td>
                <td className="num">{formatMs(call.max_e2e_latency)}</td>
                <td className="num">{formatMs(call.avg_llm_ttft)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
