import { Zap, Database, FileText, Bot } from 'lucide-react';
import type { SourceType } from '../types';

const SOURCE_CONFIG: Record<
  string,
  { label: string; bg: string; text: string; Icon: typeof Zap }
> = {
  cache: { label: 'Cached', bg: 'bg-amber-100', text: 'text-amber-700', Icon: Zap },
  genie: { label: 'Genie', bg: 'bg-blue-100', text: 'text-blue-700', Icon: Database },
  rag: { label: 'RAG', bg: 'bg-green-100', text: 'text-green-700', Icon: FileText },
  supervisor: { label: 'Supervisor', bg: 'bg-gray-100', text: 'text-gray-600', Icon: Bot },
};

export function SourceBadge({ source }: { source: SourceType }) {
  if (!source) return null;

  const config = SOURCE_CONFIG[source] || SOURCE_CONFIG.supervisor;
  const { label, bg, text, Icon } = config;

  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${bg} ${text}`}
    >
      <Icon className="w-3 h-3" />
      {label}
    </span>
  );
}
