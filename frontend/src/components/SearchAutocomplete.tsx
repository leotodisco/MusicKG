import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Search, Sparkles, CheckCircle2 } from 'lucide-react';
import { searchArtists } from '../api/client';
import type { ArtistSearchHit } from '../types/graph';

interface SearchAutocompleteProps {
  placeholder?: string;
  onSelectArtist: (hit: ArtistSearchHit) => void;
  onEnrichNew?: (artistName: string) => void;
  allowDiscoverAction?: boolean;
  className?: string;
}

export const SearchAutocomplete: React.FC<SearchAutocompleteProps> = ({
  placeholder = 'Search any artist (e.g. Radiohead, Drake, Miles Davis)...',
  onSelectArtist,
  onEnrichNew,
  allowDiscoverAction = true,
  className = '',
}) => {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<ArtistSearchHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const hits = await searchArtists(query.trim(), 8);
        if (active) {
          setResults(hits);
        }
      } catch {
        if (active) setResults([]);
      } finally {
        if (active) setLoading(false);
      }
    }, 180);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  const handleSelect = (hit: ArtistSearchHit) => {
    setQuery(hit.name);
    setOpen(false);
    onSelectArtist(hit);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && query.trim()) {
      if (results.length > 0) {
        handleSelect(results[0]);
      } else if (allowDiscoverAction && onEnrichNew) {
        setOpen(false);
        onEnrichNew(query.trim());
      }
    } else if (e.key === 'Escape') {
      setOpen(false);
    }
  };

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <div className="flex items-center gap-2 rounded-xl border border-slate-300/70 bg-white/85 px-3.5 py-2 shadow-sm backdrop-blur-md transition focus-within:border-amber-500 focus-within:ring-2 focus-within:ring-amber-500/20 dark:border-slate-700/80 dark:bg-slate-900/85">
        <Search className="h-4 w-4 shrink-0 text-slate-400" />
        <input
          type="text"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className="w-full bg-transparent text-sm text-slate-900 placeholder-slate-400 outline-none dark:text-slate-100"
        />
        {loading && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-amber-500" />}
      </div>

      {open && (results.length > 0 || (allowDiscoverAction && query.trim().length > 1)) && (
        <div className="absolute left-0 right-0 top-full z-50 mt-2 max-h-80 overflow-y-auto rounded-xl border border-slate-200 bg-white/95 p-1.5 shadow-xl backdrop-blur-xl dark:border-slate-700/80 dark:bg-slate-900/95">
          {results.map((hit) => (
            <button
              key={hit.canonical_id}
              type="button"
              onClick={() => handleSelect(hit)}
              className="flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left transition hover:bg-slate-100 dark:hover:bg-slate-800/80"
            >
              <div className="flex min-w-0 items-center gap-2.5">
                {hit.image_url ? (
                  <img
                    src={hit.image_url}
                    alt={hit.name}
                    className="h-9 w-9 shrink-0 rounded-full object-cover ring-1 ring-slate-300 dark:ring-slate-700"
                  />
                ) : (
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-amber-500 to-rose-500 text-xs font-bold text-white">
                    {hit.name.slice(0, 2).toUpperCase()}
                  </div>
                )}
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                    {hit.name}
                  </div>
                  <div className="truncate text-xs text-slate-500 dark:text-slate-400">
                    {hit.genres.slice(0, 3).join(' · ') || hit.country || 'Music artist'}
                  </div>
                </div>
              </div>

              {hit.enriched ? (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-3 w-3" />
                  Ready
                </span>
              ) : (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-400">
                  <Sparkles className="h-3 w-3" />
                  AI Discover
                </span>
              )}
            </button>
          ))}

          {allowDiscoverAction && onEnrichNew && query.trim().length > 1 && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onEnrichNew(query.trim());
              }}
              className="mt-1 flex w-full items-center gap-2 rounded-lg border border-dashed border-amber-500/40 bg-amber-500/10 px-3 py-2 text-left text-xs font-medium text-amber-700 transition hover:bg-amber-500/20 dark:text-amber-300"
            >
              <Sparkles className="h-3.5 w-3.5 shrink-0" />
              <span>Analyze &ldquo;{query.trim()}&rdquo; with AI (Wikidata + Wikipedia + DeepSeek)</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
};
