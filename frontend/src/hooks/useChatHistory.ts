import { useCallback, useEffect, useState } from 'react';
import { fetchSessions, deleteSession as apiDeleteSession } from '../api/client';
import type { Session } from '../types';

export function useChatHistory() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await fetchSessions();
      setSessions(data);
    } catch (err) {
      console.error('Failed to fetch sessions:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const deleteSession = useCallback(
    async (id: string) => {
      await apiDeleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
    },
    [],
  );

  return { sessions, loading, refresh, deleteSession };
}
