import React, { useState } from 'react';
import { ArrowRight, Loader2, Route, X } from 'lucide-react';
import { getShortestPath } from '../api/client';
import type { ArtistSearchHit, PathResponse } from '../types/graph';
import { SearchAutocomplete } from './SearchAutocomplete';

interface PathFinderModalProps {
  open: boolean;
  onClose: () => void;
  onShowPathOnGraph: (path: PathResponse) => void;
}

export const PathFinderModal: React.FC<PathFinderModalProps> = ({
  open,
  onClose,
  onShowPathOnGraph,
}) => {
  const [fromArtist, setFromArtist] = useState<ArtistSearchHit | null>(null);
  const [toArtist, setToArtist] = useState<ArtistSearchHit | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<PathResponse | null>(null);
  const [error, setError] = useState('');

  if (!open) return null;

  const handleFindPath = async () => {
    if (!fromArtist || !toArtist) return;
    setLoading(true);
    setError('');
    setResult(null);
    try {
      const path = await getShortestPath(fromArtist.canonical_id, toArtist.canonical_id);
      setResult(path);
      if (path.found) {
        onShowPathOnGraph(path);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to compute path');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Route className="h-5 w-5 text-amber-500" />
            <h2 className="font-display text-lg font-bold text-slate-900 dark:text-white">
              6 Degrees of Music
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
          Find the shortest musical bridge across influences and collaborations between two artists.
        </p>

        <div className="mt-4 space-y-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              From Artist
            </label>
            <SearchAutocomplete
              placeholder="Pick starting artist..."
              allowDiscoverAction={false}
              onSelectArtist={(hit) => setFromArtist(hit)}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              To Artist
            </label>
            <SearchAutocomplete
              placeholder="Pick destination artist..."
              allowDiscoverAction={false}
              onSelectArtist={(hit) => setToArtist(hit)}
            />
          </div>

          <button
            type="button"
            disabled={!fromArtist || !toArtist || loading}
            onClick={handleFindPath}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-amber-400 disabled:opacity-50"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Route className="h-4 w-4" />}
            Find Musical Connection
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-600 dark:text-rose-400">
            {error}
          </div>
        )}

        {result && (
          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3.5 dark:border-slate-800 dark:bg-slate-950/60">
            {!result.found ? (
              <p className="text-xs text-slate-600 dark:text-slate-400">
                No path found within 6 hops yet. Try enriching both artists with AI first!
              </p>
            ) : (
              <div className="space-y-2.5">
                <div className="text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                  Connected in {result.hops} {result.hops === 1 ? 'hop' : 'hops'} — highlighted on canvas
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-slate-800 dark:text-slate-100">
                  {result.nodes.map((node, idx) => (
                    <React.Fragment key={node.canonical_id}>
                      <span className="rounded-lg bg-white px-2 py-1 shadow-xs ring-1 ring-slate-200 dark:bg-slate-800 dark:ring-slate-700">
                        {node.name}
                      </span>
                      {idx < result.nodes.length - 1 && (
                        <ArrowRight className="h-3.5 w-3.5 text-amber-500" />
                      )}
                    </React.Fragment>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
