import { useCallback, useRef, useState } from 'react';
import { sendChatMessage, fetchSession } from '../api/client';
import type { Message } from '../types';

interface UseChatReturn {
  messages: Message[];
  isLoading: boolean;
  error: string | null;
  sendMessage: (text: string) => void;
  loadSession: (sessionId: string) => Promise<void>;
  activeSessionId: string | null;
  clearChat: () => void;
}

export function useChat(onSessionCreated?: () => void): UseChatReturn {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadSession = useCallback(async (sessionId: string) => {
    try {
      const data = await fetchSession(sessionId);
      setMessages(data.messages);
      setActiveSessionId(sessionId);
      setError(null);
    } catch (err) {
      console.error('Failed to load session:', err);
      setError('Failed to load session');
    }
  }, []);

  const clearChat = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
    setMessages([]);
    setActiveSessionId(null);
    setError(null);
    setIsLoading(false);
  }, []);

  const sendMessage = useCallback(
    (text: string) => {
      setError(null);
      setIsLoading(true);

      // Append user message immediately
      const userMsg: Message = {
        id: crypto.randomUUID(),
        chat_id: activeSessionId || '',
        role: 'user',
        content: text,
        parts: null,
        source: null,
        created_at: new Date().toISOString(),
      };

      // Append placeholder assistant message for streaming
      const assistantMsg: Message = {
        id: crypto.randomUUID(),
        chat_id: activeSessionId || '',
        role: 'assistant',
        content: '',
        parts: null,
        source: null,
        created_at: new Date().toISOString(),
      };

      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      const assistantId = assistantMsg.id;

      abortRef.current = sendChatMessage(text, activeSessionId, {
        onChunk: (chunk) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: m.content + chunk } : m,
            ),
          );
        },
        onDone: (sessionId, source) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, source, chat_id: sessionId }
                : m.role === 'user' && m.chat_id === ''
                  ? { ...m, chat_id: sessionId }
                  : m,
            ),
          );
          if (!activeSessionId && sessionId) {
            setActiveSessionId(sessionId);
            onSessionCreated?.();
          }
          setIsLoading(false);
        },
        onError: (errMsg) => {
          setError(errMsg);
          // Remove empty assistant placeholder on error
          setMessages((prev) =>
            prev.filter((m) => !(m.id === assistantId && m.content === '')),
          );
          setIsLoading(false);
        },
      });
    },
    [activeSessionId, onSessionCreated],
  );

  return {
    messages,
    isLoading,
    error,
    sendMessage,
    loadSession,
    activeSessionId,
    clearChat,
  };
}
