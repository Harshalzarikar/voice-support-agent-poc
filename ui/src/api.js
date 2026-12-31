// Calls the FastAPI backend (see app/api.py).
export async function fetchCalls() {
  const response = await fetch('/api/calls');
  if (!response.ok) throw new Error(`GET /api/calls failed: ${response.status}`);
  return response.json();
}

export async function fetchCall(callId) {
  const response = await fetch(`/api/calls/${callId}`);
  if (!response.ok) throw new Error(`GET /api/calls/${callId} failed: ${response.status}`);
  return response.json();
}
