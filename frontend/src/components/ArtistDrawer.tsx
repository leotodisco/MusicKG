import React, { useMemo, useState } from 'react';
import {
  ExternalLink,
  GitBranchPlus,
  Loader2,
  MapPin,
  Music2,
  Sparkles,
  X,
} from 'lucide-react';
import type { ArtistNode, GraphEdge } from '../types/graph';

interface ArtistDrawerProps {
  artist: ArtistNode | null;
  nodes: ArtistNode[];
  edges: GraphEdge[];
  enriching: boolean;
  enrichProgress: string;
  onClose: () => void;
  onSelectArtistById: (canonicalId: string) => void;
  onExpandArtist: (artist: ArtistNode) => void;
  onEnrichArtist: (artist: ArtistNode, force: boolean) => void;
}

type TabKey = 'inspired_by' | 'influenced' | 'collaborations';

export const ArtistDrawer: React.FC<ArtistDrawerProps> = ({
  artist,
  nodes,
  edges,
  enriching,
  enrichProgress,
  onClose,
  onSelectArtistById,
  onExpandArtist,
  onEnrichArtist,
}) => {
  const [tab, setTab] = useState<TabKey>('inspired_by');

  const nodeMap = useMemo(() => {
    const map = new Map<string, ArtistNode>();
    for (const n of nodes) map.set(n.canonical_id, n);
    return map;
  }, [nodes]);

  const grouped = useMemo(() => {
    if (!artist) return { inspiredBy: [], influenced: [], collabs: [] };
    const inspiredBy: Array<{ other: ArtistNode; edge: GraphEdge }> = [];
    const influenced: Array<{ other: ArtistNode; edge: GraphEdge }> = [];
    const collabs: Array<{ other: ArtistNode; edge: GraphEdge }> = [];

    for (const edge of edges) {
      if (edge.type === 'INSPIRED_BY') {
        if (edge.source === artist.canonical_id) {
          const other = nodeMap.get(edge.target);
          if (other) inspiredBy.push({ other, edge });
        } else if (edge.target === artist.canonical_id) {
          const other = nodeMap.get(edge.source);
          if (other) influenced.push({ other, edge });
        }
      } else if (edge.type === 'COLLABORATED_WITH') {
        const otherId =
          edge.source === artist.canonical_id
            ? edge.target
            : edge.target === artist.canonical_id
              ? edge.source
              : null;
        if (otherId) {
          const other = nodeMap.get(otherId);
          if (other) collabs.push({ other, edge });
        }
      }
    }
    return { inspiredBy, influenced, collabs };
  }, [artist, edges, nodeMap]);

  if (!artist) return null;

  const activeItems =
    tab === 'inspired_by'
      ? grouped.inspiredBy
      : tab === 'influenced'
        ? grouped.influenced
        : grouped.collabs;

  return (
    <aside className="flex h-full w-full max-w-md flex-col border-l border-slate-200 bg-white/95 shadow-2xl backdrop-blur-xl dark:border-slate-800 dark:bg-slate-950/95">
      {/* Header */}
      <div className="flex items-start justify-between gap-3 border-b border-slate-200 p-4 dark:border-slate-800">
        <div className="flex min-w-0 items-center gap-3">
          {artist.image_url ? (
            <img
              src={artist.image_url}
              alt={artist.name}
              className="h-14 w-14 shrink-0 rounded-full object-cover ring-2 ring-amber-400/70"
            />
          ) : (
            <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-amber-500 to-rose-600 text-lg font-bold text-white">
              {artist.name.slice(0, 2).toUpperCase()}
            </div>
          )}
          <div className="min-w-0">
            <h2 className="truncate font-display text-lg font-bold text-slate-900 dark:text-white">
              {artist.name}
            </h2>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              {artist.country && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3 w-3" />
                  {artist.country}
                </span>
              )}
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                  artist.enriched
                    ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                    : 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                }`}
              >
                {artist.enriched ? 'AI Enriched' : 'Base Node'}
              </span>
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {/* Genres */}
        {artist.genres.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {artist.genres.slice(0, 6).map((genre) => (
              <span
                key={genre}
                className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700 dark:bg-slate-800 dark:text-slate-300"
              >
                {genre}
              </span>
            ))}
          </div>
        )}

        {/* Bio Summary */}
        {artist.bio_summary && (
          <p className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs leading-relaxed text-slate-700 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-300">
            {artist.bio_summary}
          </p>
        )}

        {/* Action Buttons */}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => onExpandArtist(artist)}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 transition hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <GitBranchPlus className="h-3.5 w-3.5 text-cyan-500" />
            Expand Graph
          </button>

          <button
            type="button"
            disabled={enriching}
            onClick={() => onEnrichArtist(artist, artist.enriched)}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-amber-500 px-3 py-2 text-xs font-semibold text-slate-950 transition hover:bg-amber-400 disabled:opacity-60"
          >
            {enriching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {artist.enriched ? 'Refresh AI' : 'Discover with AI'}
          </button>
        </div>

        {enriching && enrichProgress && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
            {enrichProgress}
          </div>
        )}

        {/* Spotify Mini Player */}
        {artist.spotify_id && (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                <Music2 className="h-3.5 w-3.5 text-emerald-500" />
                Listen on Spotify
              </span>
              {artist.spotify_url && (
                <a
                  href={artist.spotify_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600 hover:underline dark:text-emerald-400"
                >
                  Open App <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
            <iframe
              title={`Spotify player for ${artist.name}`}
              src={`https://open.spotify.com/embed/artist/${artist.spotify_id}?utm_source=generator&theme=0`}
              width="100%"
              height="152"
              allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture"
              loading="lazy"
              className="rounded-xl border border-slate-200 dark:border-slate-800"
            />
          </div>
        )}

        {/* Connections Tabs */}
        <div>
          <div className="mb-2 flex gap-1 rounded-lg bg-slate-100 p-1 dark:bg-slate-900">
            <button
              type="button"
              onClick={() => setTab('inspired_by')}
              className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition ${
                tab === 'inspired_by'
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white'
                  : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'
              }`}
            >
              Inspired By ({grouped.inspiredBy.length})
            </button>
            <button
              type="button"
              onClick={() => setTab('influenced')}
              className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition ${
                tab === 'influenced'
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white'
                  : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'
              }`}
            >
              Influenced ({grouped.influenced.length})
            </button>
            <button
              type="button"
              onClick={() => setTab('collaborations')}
              className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition ${
                tab === 'collaborations'
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white'
                  : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'
              }`}
            >
              Collabs ({grouped.collabs.length})
            </button>
          </div>

          {activeItems.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-500 dark:text-slate-400">
              No connections in the current view. Try clicking &ldquo;Expand Graph&rdquo; or &ldquo;Discover with AI&rdquo;.
            </p>
          ) : (
            <div className="space-y-2">
              {activeItems.map(({ other, edge }) => (
                <button
                  key={edge.id}
                  type="button"
                  onClick={() => onSelectArtistById(other.canonical_id)}
                  className="w-full rounded-xl border border-slate-200/80 bg-white p-2.5 text-left transition hover:border-amber-500/50 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60 dark:hover:bg-slate-900"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-slate-900 dark:text-slate-100">
                      {other.name}
                    </span>
                    <span className="text-[11px] text-slate-400">
                      {Math.round((edge.confidence ?? 0.8) * 100)}%
                    </span>
                  </div>
                  {edge.evidence && (
                    <p className="mt-1 text-xs leading-snug text-slate-600 dark:text-slate-400">
                      {edge.evidence}
                    </p>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
};
