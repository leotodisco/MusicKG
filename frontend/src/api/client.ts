import type {
  ArtistSearchHit,
  GraphHighlightPayload,
  GraphResponse,
  GraphStats,
  PathResponse,
} from '../types/graph';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export async function getGraphStats(): Promise<GraphStats> {
  return fetchJson<GraphStats>(`${API_BASE}/graph/stats`);
}

export async function searchArtists(q: string, limit = 10): Promise<ArtistSearchHit[]> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return fetchJson<ArtistSearchHit[]>(`${API_BASE}/artists/search?${params.toString()}`);
}

export async function getArtistGraph(
  identifier: string,
  depth = 2,
  relations: string[] = ['INSPIRED_BY', 'COLLABORATED_WITH'],
): Promise<GraphResponse> {
  const params = new URLSearchParams({
    depth: String(depth),
    relations: relations.join(','),
  });
  return fetchJson<GraphResponse>(
    `${API_BASE}/graph/${encodeURIComponent(identifier)}?${params.toString()}`,
  );
}

export async function getShortestPath(fromId: string, toId: string): Promise<PathResponse> {
  const params = new URLSearchParams({ from_id: fromId, to_id: toId });
  return fetchJson<PathResponse>(`${API_BASE}/graph/path?${params.toString()}`);
}

async function consumeSSE(
  response: Response,
  onEvent: (event: string, data: Record<string, unknown>) => void,
): Promise<void> {
  if (!response.body) {
    throw new Error('Streaming response body not available.');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() ?? '';

    for (const block of blocks) {
      let eventName = 'message';
      const dataLines: string[] = [];
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
        onEvent(eventName, parsed);
      }
    }
  }
}

export async function enrichArtistStream(
  payload: { canonical_id?: string; artist_name?: string; force?: boolean },
  handlers: {
    onProgress?: (stage: string, message: string) => void;
    onComplete: (graph: GraphResponse) => void;
    onError: (message: string) => void;
  },
): Promise<void> {
  const response = await fetch(`${API_BASE}/enrich`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    handlers.onError(`HTTP ${response.status}`);
    return;
  }

  await consumeSSE(response, (event, data) => {
    if (event === 'progress') {
      handlers.onProgress?.(String(data.stage ?? ''), String(data.message ?? ''));
    } else if (event === 'complete') {
      handlers.onComplete(data.graph as GraphResponse);
    } else if (event === 'error') {
      handlers.onError(String(data.message ?? 'Enrichment failed'));
    }
  });
}

export async function chatGraphRagStream(
  payload: {
    query: string;
    history: Array<{ role: 'user' | 'assistant'; content: string }>;
    active_artist_id?: string | null;
  },
  handlers: {
    onStatus?: (message: string) => void;
    onHighlight?: (highlight: GraphHighlightPayload) => void;
    onToken: (text: string) => void;
    onDone: () => void;
    onError: (message: string) => void;
  },
): Promise<void> {
  const response = await fetch(`${API_BASE}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    handlers.onError(`HTTP ${response.status}`);
    return;
  }

  await consumeSSE(response, (event, data) => {
    if (event === 'status') {
      handlers.onStatus?.(String(data.message ?? ''));
    } else if (event === 'highlight') {
      handlers.onHighlight?.(data as unknown as GraphHighlightPayload);
    } else if (event === 'token') {
      handlers.onToken(String(data.text ?? ''));
    } else if (event === 'done') {
      handlers.onDone();
    } else if (event === 'error') {
      handlers.onError(String(data.message ?? 'Chat failed'));
    }
  });
}
