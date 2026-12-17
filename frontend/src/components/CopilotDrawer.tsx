import React, { useRef, useState } from 'react';
import { Bot, Loader2, Send, Sparkles, X } from 'lucide-react';
import { chatGraphRagStream } from '../api/client';
import type { ChatMessage, GraphHighlightPayload } from '../types/graph';

interface CopilotDrawerProps {
  open: boolean;
  activeArtistId?: string | null;
  onClose: () => void;
  onApplyHighlight: (highlight: GraphHighlightPayload) => void;
}

const STARTER_PROMPTS = [
  'Consigliami artisti simili a Radiohead con influenze jazz o elettroniche',
  'Chi ha influenzato sia Drake che Kanye West?',
  'Mostrami i collegamenti musicali di Coldplay',
  'Quali artisti nel grafo hanno più influenze in comune?',
];

export const CopilotDrawer: React.FC<CopilotDrawerProps> = ({
  open,
  activeArtistId,
  onClose,
  onApplyHighlight,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [statusText, setStatusText] = useState('');
  const bottomRef = useRef<HTMLDivElement>(null);

  if (!open) return null;

  const sendQuery = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: trimmed,
    };
    const assistantId = `a-${Date.now()}`;
    const assistantPlaceholder: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
    };

    const historyPayload = messages.slice(-6).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setInput('');
    setStreaming(true);
    setStatusText('Querying Knowledge Graph...');

    try {
      await chatGraphRagStream(
        {
          query: trimmed,
          history: historyPayload,
          active_artist_id: activeArtistId,
        },
        {
          onStatus: (msg) => setStatusText(msg),
          onHighlight: (highlight) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, highlight } : m)),
            );
            if (highlight.nodes.length > 0) {
              onApplyHighlight(highlight);
            }
          },
          onToken: (token) => {
            setStatusText('');
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + token } : m,
              ),
            );
            bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
          },
          onDone: () => {
            setStatusText('');
            setStreaming(false);
          },
          onError: (errMsg) => {
            setStatusText('');
            setStreaming(false);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: m.content || `Error: ${errMsg}` }
                  : m,
              ),
            );
          },
        },
      );
    } catch (err) {
      setStreaming(false);
      setStatusText('');
      const msg = err instanceof Error ? err.message : 'Connection failed';
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? { ...m, content: `Error: ${msg}` } : m)),
      );
    }
  };

  return (
    <aside className="flex h-full w-full max-w-md flex-col border-l border-slate-200 bg-white/95 shadow-2xl backdrop-blur-xl dark:border-slate-800 dark:bg-slate-950/95">
      <div className="flex items-center justify-between border-b border-slate-200 p-4 dark:border-slate-800">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-purple-500/15 text-purple-500">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <h2 className="font-display text-sm font-bold text-slate-900 dark:text-white">
              GraphRAG Copilot
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Hybrid Vector + Cypher Discovery
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="space-y-3">
            <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
              Ask anything about musical influences, hidden bridges, or recommendations. Matching artists will light up directly on the graph.
            </p>
            <div className="space-y-2">
              {STARTER_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => sendQuery(prompt)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/80 p-2.5 text-left text-xs text-slate-700 transition hover:border-purple-500/50 hover:bg-purple-500/5 dark:border-slate-800 dark:bg-slate-900/70 dark:text-slate-300"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
          >
            <div
              className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap ${
                msg.role === 'user'
                  ? 'bg-amber-500 font-medium text-slate-950'
                  : 'border border-slate-200 bg-slate-50 text-slate-800 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200'
              }`}
            >
              {msg.content || (streaming ? '...' : '')}
            </div>

            {msg.highlight && msg.highlight.nodes.length > 0 && (
              <button
                type="button"
                onClick={() => onApplyHighlight(msg.highlight!)}
                className="mt-1.5 inline-flex items-center gap-1 rounded-full bg-purple-500/15 px-2.5 py-1 text-[11px] font-medium text-purple-600 transition hover:bg-purple-500/25 dark:text-purple-300"
              >
                <Sparkles className="h-3 w-3" />
                Highlight {msg.highlight.nodes.length} nodes on graph
              </button>
            )}
          </div>
        ))}

        {statusText && (
          <div className="flex items-center gap-2 text-xs text-purple-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>{statusText}</span>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuery(input);
        }}
        className="border-t border-slate-200 p-3 dark:border-slate-800"
      >
        <div className="flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask GraphRAG Copilot..."
            className="w-full bg-transparent text-xs text-slate-900 placeholder-slate-400 outline-none dark:text-slate-100"
          />
          <button
            type="submit"
            disabled={!input.trim() || streaming}
            className="rounded-lg bg-purple-600 p-1.5 text-white transition hover:bg-purple-500 disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
          </button>
        </div>
      </form>
    </aside>
  );
};
