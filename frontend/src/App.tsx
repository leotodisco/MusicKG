import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Bot,
  Disc3,
  Maximize2,
  Moon,
  Route,
  Sparkles,
  Sun,
  XCircle,
} from 'lucide-react';
import {
  enrichArtistStream,
  getArtistGraph,
  getGraphStats,
  searchArtists,
} from './api/client';
import { ArtistDrawer } from './components/ArtistDrawer';
import { CopilotDrawer } from './components/CopilotDrawer';
import { ForceGraphCanvas } from './components/ForceGraphCanvas';
import { PathFinderModal } from './components/PathFinderModal';
import { SearchAutocomplete } from './components/SearchAutocomplete';
import type {
  ArtistNode,
  ArtistSearchHit,
  GraphEdge,
  GraphHighlightPayload,
  GraphResponse,
  GraphStats,
  PathResponse,
} from './types/graph';

type RelationFilter = 'ALL' | 'INSPIRED_BY' | 'COLLABORATED_WITH';

function mergeGraphs(
  existingNodes: ArtistNode[],
  existingEdges: GraphEdge[],
  incoming: GraphResponse,
): { nodes: ArtistNode[]; edges: GraphEdge[] } {
  const nodeMap = new Map<string, ArtistNode>();
  for (const n of existingNodes) nodeMap.set(n.canonical_id, n);
  for (const n of incoming.nodes) {
    const prev = nodeMap.get(n.canonical_id);
    nodeMap.set(n.canonical_id, prev ? { ...prev, ...n } : n);
  }

  const edgeMap = new Map<string, GraphEdge>();
  for (const e of existingEdges) edgeMap.set(e.id, e);
  for (const e of incoming.edges) edgeMap.set(e.id, e);

  return {
    nodes: Array.from(nodeMap.values()),
    edges: Array.from(edgeMap.values()),
  };
}

export function App() {
  const [isDark, setIsDark] = useState(true);
  const [stats, setStats] = useState<GraphStats | null>(null);

  const [nodes, setNodes] = useState<ArtistNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [centerId, setCenterId] = useState<string | null>(null);
  const [selectedArtist, setSelectedArtist] = useState<ArtistNode | null>(null);

  const [relationFilter, setRelationFilter] = useState<RelationFilter>('ALL');
  const [depth, setDepth] = useState<1 | 2>(2);
  const [fitTrigger, setFitTrigger] = useState(0);

  const [highlightNodeIds, setHighlightNodeIds] = useState<Set<string>>(new Set());
  const [highlightEdgeIds, setHighlightEdgeIds] = useState<Set<string>>(new Set());

  const [enriching, setEnriching] = useState(false);
  const [enrichProgress, setEnrichProgress] = useState('');
  const [toastError, setToastError] = useState('');

  const [pathModalOpen, setPathModalOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);

  // Sync dark class on html root
  useEffect(() => {
    document.documentElement.classList.toggle('dark', isDark);
  }, [isDark]);

  const refreshStats = useCallback(async () => {
    try {
      const s = await getGraphStats();
      setStats(s);
    } catch {
      // Backend might still be starting
    }
  }, []);

  const loadArtistGraph = useCallback(
    async (identifier: string, targetDepth = depth) => {
      setToastError('');
      setHighlightNodeIds(new Set());
      setHighlightEdgeIds(new Set());
      try {
        const graph = await getArtistGraph(identifier, targetDepth);
        setNodes(graph.nodes);
        setEdges(graph.edges);
        setCenterId(graph.center_id ?? null);
        const centerNode =
          graph.nodes.find((n) => n.canonical_id === graph.center_id) ?? graph.nodes[0] ?? null;
        setSelectedArtist(centerNode);
        setFitTrigger((v) => v + 1);
      } catch (err) {
        setToastError(err instanceof Error ? err.message : 'Failed to load graph');
      }
    },
    [depth],
  );

  // Initial load: stats + first enriched artist so canvas starts populated
  useEffect(() => {
    refreshStats();
    searchArtists('', 5)
      .then((hits) => {
        if (hits.length > 0) {
          loadArtistGraph(hits[0].canonical_id, 2);
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleEnrich = useCallback(
    async (payload: { canonical_id?: string; artist_name?: string; force?: boolean }) => {
      setEnriching(true);
      setEnrichProgress('Starting AI discovery pipeline...');
      setToastError('');
      try {
        await enrichArtistStream(payload, {
          onProgress: (_stage, msg) => setEnrichProgress(msg),
          onComplete: (graph) => {
            setNodes(graph.nodes);
            setEdges(graph.edges);
            setCenterId(graph.center_id ?? null);
            const center =
              graph.nodes.find((n) => n.canonical_id === graph.center_id) ?? null;
            setSelectedArtist(center);
            setFitTrigger((v) => v + 1);
            setEnriching(false);
            setEnrichProgress('');
            refreshStats();
          },
          onError: (msg) => {
            setEnriching(false);
            setEnrichProgress('');
            setToastError(msg);
          },
        });
      } catch (err) {
        setEnriching(false);
        setEnrichProgress('');
        setToastError(err instanceof Error ? err.message : 'Enrichment failed');
      }
    },
    [refreshStats],
  );

  const handleSelectSearchHit = useCallback(
    (hit: ArtistSearchHit) => {
      if (hit.enriched) {
        loadArtistGraph(hit.canonical_id);
      } else {
        // Load base node immediately and auto-trigger enrichment if it has no relations yet
        loadArtistGraph(hit.canonical_id).then(() => {
          handleEnrich({ canonical_id: hit.canonical_id, artist_name: hit.name });
        });
      }
    },
    [handleEnrich, loadArtistGraph],
  );

  const handleExpandNode = useCallback(
    async (node: ArtistNode) => {
      try {
        const sub = await getArtistGraph(node.canonical_id, 1);
        setNodes((prevNodes) => {
          const merged = mergeGraphs(prevNodes, edges, sub);
          setEdges(merged.edges);
          return merged.nodes;
        });
        setSelectedArtist(node);
      } catch (err) {
        setToastError(err instanceof Error ? err.message : 'Failed to expand node');
      }
    },
    [edges],
  );

  const handleSelectArtistById = useCallback(
    (canonicalId: string) => {
      const found = nodes.find((n) => n.canonical_id === canonicalId);
      if (found) {
        setSelectedArtist(found);
      } else {
        loadArtistGraph(canonicalId);
      }
    },
    [loadArtistGraph, nodes],
  );

  const handleApplyHighlight = useCallback((highlight: GraphHighlightPayload) => {
    setNodes((prevNodes) => {
      const merged = mergeGraphs(prevNodes, edges, {
        center_id: highlight.focus_artist_id,
        nodes: highlight.nodes,
        edges: highlight.edges,
      });
      setEdges(merged.edges);
      return merged.nodes;
    });
    setHighlightNodeIds(new Set(highlight.node_ids));
    setHighlightEdgeIds(new Set(highlight.edge_ids));
    if (highlight.focus_artist_id) {
      setCenterId(highlight.focus_artist_id);
      const focused = highlight.nodes.find((n) => n.canonical_id === highlight.focus_artist_id);
      if (focused) setSelectedArtist(focused);
    }
    setFitTrigger((v) => v + 1);
  }, [edges]);

  const handleShowPath = useCallback(
    (path: PathResponse) => {
      setNodes((prevNodes) => {
        const merged = mergeGraphs(prevNodes, edges, {
          nodes: path.nodes,
          edges: path.edges,
        });
        setEdges(merged.edges);
        return merged.nodes;
      });
      setHighlightNodeIds(new Set(path.nodes.map((n) => n.canonical_id)));
      setHighlightEdgeIds(new Set(path.edges.map((e) => e.id)));
      if (path.nodes.length > 0) {
        setCenterId(path.nodes[0].canonical_id);
        setSelectedArtist(path.nodes[0]);
      }
      setFitTrigger((v) => v + 1);
    },
    [edges],
  );

  const visibleEdges = useMemo(() => {
    if (relationFilter === 'ALL') return edges;
    return edges.filter((e) => e.type === relationFilter);
  }, [edges, relationFilter]);

  const hasHighlight = highlightNodeIds.size > 0;

  return (
    <div className="flex h-screen w-screen flex-col bg-slate-50 text-slate-900 dark:bg-[#070b14] dark:text-slate-100">
      {/* Top Bar */}
      <header className="z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 bg-white/85 px-4 py-2.5 backdrop-blur-md dark:border-slate-800/90 dark:bg-slate-950/85">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-amber-400 to-rose-500 text-slate-950 shadow-sm">
              <Disc3 className="h-4 w-4" />
            </div>
            <div>
              <h1 className="font-display text-base font-bold tracking-tight">MusicKG</h1>
              {stats && (
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {stats.enriched_artists} enriched · {stats.inspired_edges + stats.collaborated_edges} links
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Center Search */}
        <SearchAutocomplete
          className="w-full max-w-md flex-1"
          onSelectArtist={handleSelectSearchHit}
          onEnrichNew={(name) => handleEnrich({ artist_name: name })}
        />

        {/* Right Controls */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPathModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300/80 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <Route className="h-3.5 w-3.5 text-amber-500" />
            <span className="hidden sm:inline">Path Finder</span>
          </button>

          <button
            type="button"
            onClick={() => setCopilotOpen((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold transition ${
              copilotOpen
                ? 'bg-purple-600 text-white'
                : 'border border-purple-500/40 bg-purple-500/15 text-purple-600 hover:bg-purple-500/25 dark:text-purple-300'
            }`}
          >
            <Bot className="h-3.5 w-3.5" />
            <span>GraphRAG Copilot</span>
          </button>

          <button
            type="button"
            onClick={() => setIsDark((prev) => !prev)}
            aria-label="Toggle theme"
            className="rounded-xl border border-slate-300/80 bg-white p-2 text-slate-600 transition hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </header>

      {/* Main Content */}
      <div className="relative flex flex-1 overflow-hidden">
        {/* Canvas Area */}
        <main className="relative flex-1 overflow-hidden">
          {/* Floating Filter Pills */}
          <div className="pointer-events-auto absolute left-4 top-4 z-20 flex flex-wrap items-center gap-2">
            <div className="flex rounded-xl border border-slate-200/80 bg-white/85 p-1 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/85">
              {(['ALL', 'INSPIRED_BY', 'COLLABORATED_WITH'] as RelationFilter[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setRelationFilter(key)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    relationFilter === key
                      ? 'bg-amber-500 text-slate-950'
                      : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                  }`}
                >
                  {key === 'ALL' ? 'All' : key === 'INSPIRED_BY' ? 'Influences' : 'Collabs'}
                </button>
              ))}
            </div>

            <div className="flex rounded-xl border border-slate-200/80 bg-white/85 p-1 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/85">
              {([1, 2] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => {
                    setDepth(d);
                    if (centerId) loadArtistGraph(centerId, d);
                  }}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    depth === d
                      ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                      : 'text-slate-600 dark:text-slate-400'
                  }`}
                >
                  {d} Hop
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setFitTrigger((v) => v + 1)}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200/80 bg-white/85 px-2.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm backdrop-blur-md hover:bg-white dark:border-slate-800 dark:bg-slate-900/85 dark:text-slate-300"
            >
              <Maximize2 className="h-3.5 w-3.5" />
              Fit
            </button>

            {hasHighlight && (
              <button
                type="button"
                onClick={() => {
                  setHighlightNodeIds(new Set());
                  setHighlightEdgeIds(new Set());
                }}
                className="inline-flex items-center gap-1 rounded-xl bg-purple-600 px-2.5 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-purple-500"
              >
                <XCircle className="h-3.5 w-3.5" />
                Clear Highlight
              </button>
            )}
          </div>

          {/* Live Enrichment / Error Banner */}
          {(enriching || toastError) && (
            <div className="absolute left-1/2 top-16 z-30 -translate-x-1/2">
              {enriching && (
                <div className="inline-flex items-center gap-2 rounded-full border border-amber-500/40 bg-slate-900/90 px-4 py-2 text-xs font-medium text-amber-300 shadow-lg backdrop-blur-md">
                  <Sparkles className="h-3.5 w-3.5 animate-pulse" />
                  <span>{enrichProgress || 'Enriching artist...'}</span>
                </div>
              )}
              {toastError && !enriching && (
                <div className="inline-flex items-center gap-2 rounded-full border border-rose-500/40 bg-rose-950/90 px-4 py-2 text-xs font-medium text-rose-200 shadow-lg backdrop-blur-md">
                  <span>{toastError}</span>
                  <button
                    type="button"
                    onClick={() => setToastError('')}
                    className="ml-1 text-rose-300 hover:text-white"
                  >
                    ×
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Graph or Empty Hero */}
          {nodes.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center p-6 text-center">
              <div className="max-w-md space-y-3">
                <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-amber-400 to-rose-500 text-slate-950 shadow-lg">
                  <Disc3 className="h-7 w-7" />
                </div>
                <h2 className="font-display text-2xl font-bold">
                  Explore Musical Lineage
                </h2>
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  Search any artist above to map who inspired them, who they collaborated with, or ask the GraphRAG Copilot for recommendations.
                </p>
              </div>
            </div>
          ) : (
            <ForceGraphCanvas
              nodes={nodes}
              edges={visibleEdges}
              centerId={centerId}
              selectedId={selectedArtist?.canonical_id}
              highlightNodeIds={highlightNodeIds}
              highlightEdgeIds={highlightEdgeIds}
              isDark={isDark}
              onSelectNode={(n) => setSelectedArtist(n)}
              onExpandNode={handleExpandNode}
              fitTrigger={fitTrigger}
            />
          )}
        </main>

        {/* Artist Details Drawer */}
        {selectedArtist && !copilotOpen && (
          <ArtistDrawer
            artist={selectedArtist}
            nodes={nodes}
            edges={edges}
            enriching={enriching}
            enrichProgress={enrichProgress}
            onClose={() => setSelectedArtist(null)}
            onSelectArtistById={handleSelectArtistById}
            onExpandArtist={handleExpandNode}
            onEnrichArtist={(artist, force) =>
              handleEnrich({ canonical_id: artist.canonical_id, artist_name: artist.name, force })
            }
          />
        )}

        {/* GraphRAG Copilot Drawer */}
        <CopilotDrawer
          open={copilotOpen}
          activeArtistId={selectedArtist?.canonical_id ?? centerId}
          onClose={() => setCopilotOpen(false)}
          onApplyHighlight={handleApplyHighlight}
        />
      </div>

      <PathFinderModal
        open={pathModalOpen}
        onClose={() => setPathModalOpen(false)}
        onShowPathOnGraph={handleShowPath}
      />
    </div>
  );
}

export default App;
