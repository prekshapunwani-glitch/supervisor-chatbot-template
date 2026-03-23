export interface Session {
  id: string;
  user_id: string;
  title: string;
  visibility: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface Message {
  id: string;
  chat_id: string;
  role: 'user' | 'assistant';
  content: string;
  parts: string | null;
  source: string | null;
  created_at: string | null;
}

export interface Vote {
  chat_id: string;
  message_id: string;
  is_upvoted: boolean;
}

export type SourceType = 'cache' | 'genie' | 'rag' | 'supervisor' | null;
