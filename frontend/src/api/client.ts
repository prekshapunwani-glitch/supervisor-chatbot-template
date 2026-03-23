import type { Message, Session, Vote } from '../types';

const BASE = '';

export async function fetchSessions(): Promise<Session[]> {
  const res = await fetch(`${BASE}/api/sessions`);
  if (!res.ok) throw new Error('Failed to fetch sessions');
  const data = await res.json();
  return data.sessions;
}

export async function fetchSession(
  id: string,
): Promise<{ session: Session; messages: Message[]; votes: Vote[] }> {
  const res = await fetch(`${BASE}/api/sessions/${id}`);
  if (!res.ok) throw new Error('Failed to fetch session');
  return res.json();
}

export async function deleteSession(id: string): Promise<void> {
  const res = await fetch(`${BASE}/api/sessions/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete session');
}

export async function updateSession(
  id: string,
  updates: { title?: string; visibility?: string },
): Promise<void> {
  const res = await fetch(`${BASE}/api/sessions/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  if (!res.ok) throw new Error('Failed to update session');
}

export async function submitVote(
  chatId: string,
  messageId: string,
  isUpvoted: boolean,
): Promise<void> {
  const res = await fetch(`${BASE}/api/vote`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: chatId,
      message_id: messageId,
      is_upvoted: isUpvoted,
    }),
  });
  if (!res.ok) throw new Error('Failed to submit vote');
}

export interface ChatStreamCallbacks {
  onChunk: (chunk: string) => void;
  onDone: (sessionId: string, source: string) => void;
  onError: (error: string) => void;
}

export function sendChatMessage(
  message: string,
  sessionId: string | null,
  callbacks: ChatStreamCallbacks,
): AbortController {
  const controller = new AbortController();

  const body: Record<string, string> = { message };
  if (sessionId) body.session_id = sessionId;

  fetch(`${BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller.signal,
  })
    .then(async (res) => {
      if (!res.ok) {
        const text = await res.text();
        callbacks.onError(text || 'Request failed');
        return;
      }

      const contentType = res.headers.get('content-type') || '';

      // Non-streaming (cache hit) — returns JSON directly
      if (contentType.includes('application/json')) {
        const data = await res.json();
        callbacks.onChunk(data.message);
        callbacks.onDone(data.session_id, data.source || 'cache');
        return;
      }

      // Streaming (SSE)
      const reader = res.body?.getReader();
      if (!reader) return;

      const decoder = new TextDecoder();
      let buffer = '';
      let streamSessionId = sessionId || '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const data = JSON.parse(line.slice(6));
            if (data.error) {
              callbacks.onError(data.error);
              return;
            }
            if (data.chunk) {
              callbacks.onChunk(data.chunk);
              if (data.session_id) streamSessionId = data.session_id;
            }
            if (data.done) {
              callbacks.onDone(streamSessionId, data.source || 'supervisor');
              return;
            }
          } catch {
            // skip malformed lines
          }
        }
      }
    })
    .catch((err) => {
      if (err.name !== 'AbortError') {
        callbacks.onError(err.message || 'Network error');
      }
    });

  return controller;
}
