import { useCallback } from 'react';
import { ChatSidebar } from './ChatSidebar';
import { ChatPane } from './ChatPane';
import { useChat } from '../hooks/useChat';
import { useChatHistory } from '../hooks/useChatHistory';

export function ChatLayout() {
  const { sessions, loading: historyLoading, refresh, deleteSession } = useChatHistory();

  const {
    messages,
    isLoading,
    error,
    sendMessage,
    loadSession,
    activeSessionId,
    clearChat,
  } = useChat(refresh);

  const handleSelectSession = useCallback(
    (id: string) => {
      loadSession(id);
    },
    [loadSession],
  );

  const handleNewChat = useCallback(() => {
    clearChat();
  }, [clearChat]);

  const handleDeleteSession = useCallback(
    async (id: string) => {
      await deleteSession(id);
      if (activeSessionId === id) {
        clearChat();
      }
    },
    [deleteSession, activeSessionId, clearChat],
  );

  return (
    <div className="flex h-screen">
      {/* Sidebar — fixed 280px */}
      <div className="w-[280px] flex-shrink-0">
        <ChatSidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          loading={historyLoading}
          onSelectSession={handleSelectSession}
          onNewChat={handleNewChat}
          onDeleteSession={handleDeleteSession}
        />
      </div>

      {/* Main chat area */}
      <div className="flex-1 bg-gray-50">
        <ChatPane
          messages={messages}
          isLoading={isLoading}
          error={error}
          onSendMessage={sendMessage}
        />
      </div>
    </div>
  );
}
