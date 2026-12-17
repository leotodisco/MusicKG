import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import ForceGraph2D, { type ForceGraphMethods } from 'react-force-graph-2d';
import type { ArtistNode, GraphEdge } from '../types/graph';

interface ForceGraphCanvasProps {
  nodes: ArtistNode[];
  edges: GraphEdge[];
  centerId?: string | null;
  selectedId?: string | null;
  highlightNodeIds?: Set<string>;
  highlightEdgeIds?: Set<string>;
  isDark: boolean;
  onSelectNode: (node: ArtistNode) => void;
  onExpandNode: (node: ArtistNode) => void;
  fitTrigger: number;
}

type CanvasNode = ArtistNode & {
  id: string;
  x?: number;
  y?: number;
  fx?: number;
  fy?: number;
};

type CanvasLink = {
  id: string;
  source: string | CanvasNode;
  target: string | CanvasNode;
  type: GraphEdge['type'];
  evidence?: string | null;
};

export const ForceGraphCanvas: React.FC<ForceGraphCanvasProps> = ({
  nodes,
  edges,
  centerId,
  selectedId,
  highlightNodeIds,
  highlightEdgeIds,
  isDark,
  onSelectNode,
  onExpandNode,
  fitTrigger,
}) => {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const fgRef = useRef<ForceGraphMethods<CanvasNode, CanvasLink> | undefined>(undefined);
  const imageCacheRef = useRef<Map<string, HTMLImageElement | 'error'>>(new Map());
  const positionCacheRef = useRef<Map<string, { x: number; y: number }>>(new Map());
  const lastClickRef = useRef<{ id: string; ts: number }>({ id: '', ts: 0 });
  const [size, setSize] = useState({ width: 900, height: 650 });
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  // Track container dimensions cleanly
  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    const updateSize = () => {
      setSize({
        width: el.clientWidth || 900,
        height: el.clientHeight || 650,
      });
    };
    updateSize();
    const observer = new ResizeObserver(updateSize);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Preload node avatar images
  useEffect(() => {
    for (const n of nodes) {
      if (!n.image_url || imageCacheRef.current.has(n.image_url)) continue;
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => {
        imageCacheRef.current.set(n.image_url!, img);
      };
      img.onerror = () => {
        imageCacheRef.current.set(n.image_url!, 'error');
      };
      img.src = n.image_url;
    }
  }, [nodes]);

  const hasHighlight = Boolean(highlightNodeIds && highlightNodeIds.size > 0);

  // Preserve known node positions so incremental expansion never shakes existing layout
  const graphData = useMemo(() => {
    const mappedNodes: CanvasNode[] = nodes.map((n) => {
      const saved = positionCacheRef.current.get(n.canonical_id);
      return {
        ...n,
        id: n.canonical_id,
        ...(saved ? { x: saved.x, y: saved.y, fx: saved.x, fy: saved.y } : {}),
      };
    });

    const nodeIdSet = new Set(mappedNodes.map((n) => n.id));
    const mappedLinks: CanvasLink[] = edges
      .filter((e) => nodeIdSet.has(e.source) && nodeIdSet.has(e.target))
      .map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: e.type,
        evidence: e.evidence,
      }));

    return { nodes: mappedNodes, links: mappedLinks };
  }, [nodes, edges]);

  // Adjust force spacing once graph ref is ready
  useEffect(() => {
    const fg = fgRef.current;
    if (!fg) return;
    fg.d3Force('charge')?.strength(-260);
    fg.d3Force('link')?.distance(115);
  }, [graphData]);

  // Zoom to fit only when center/fitTrigger explicitly changes
  useEffect(() => {
    if (!fgRef.current || graphData.nodes.length === 0) return;
    const timer = window.setTimeout(() => {
      fgRef.current?.zoomToFit(450, 70);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [centerId, fitTrigger]);

  const handleNodeClick = useCallback(
    (node: CanvasNode) => {
      const now = Date.now();
      const prev = lastClickRef.current;
      if (prev.id === node.id && now - prev.ts < 320) {
        onExpandNode(node);
      } else {
        onSelectNode(node);
      }
      lastClickRef.current = { id: node.id, ts: now };
    },
    [onExpandNode, onSelectNode],
  );

  const handleNodeDragEnd = useCallback((node: CanvasNode) => {
    if (typeof node.x === 'number' && typeof node.y === 'number') {
      node.fx = node.x;
      node.fy = node.y;
      positionCacheRef.current.set(node.id, { x: node.x, y: node.y });
    }
  }, []);

  const handleEngineStop = useCallback(() => {
    for (const n of graphData.nodes) {
      if (typeof n.x === 'number' && typeof n.y === 'number') {
        positionCacheRef.current.set(n.id, { x: n.x, y: n.y });
      }
    }
  }, [graphData.nodes]);

  const paintNode = useCallback(
    (node: CanvasNode, ctx: CanvasRenderingContext2D, globalScale: number) => {
      const x = node.x ?? 0;
      const y = node.y ?? 0;
      const isCenter = node.id === centerId;
      const isSelected = node.id === selectedId;
      const isHovered = node.id === hoveredId;
      const isHighlighted = highlightNodeIds?.has(node.id) ?? false;
      const dimmed = hasHighlight && !isHighlighted && !isSelected && !isHovered;

      const radius = isCenter ? 18 : isSelected || isHighlighted ? 14 : 11;

      ctx.save();
      ctx.globalAlpha = dimmed ? 0.22 : 1;

      // Outer glow ring for center, selected, or GraphRAG highlighted nodes
      if (isCenter || isSelected || isHighlighted || isHovered) {
        ctx.beginPath();
        ctx.arc(x, y, radius + 4.5, 0, Math.PI * 2);
        ctx.fillStyle = isHighlighted
          ? 'rgba(168, 85, 247, 0.35)'
          : isCenter
            ? 'rgba(245, 158, 11, 0.35)'
            : 'rgba(56, 189, 248, 0.35)';
        ctx.fill();
      }

      // Draw circular artist avatar or fallback badge
      const cachedImg = node.image_url ? imageCacheRef.current.get(node.image_url) : undefined;
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.closePath();

      if (cachedImg && cachedImg !== 'error') {
        ctx.save();
        ctx.clip();
        ctx.drawImage(cachedImg, x - radius, y - radius, radius * 2, radius * 2);
        ctx.restore();
      } else {
        ctx.fillStyle = isCenter ? '#f59e0b' : node.enriched ? '#0ea5e9' : '#64748b';
        ctx.fill();
        ctx.fillStyle = '#ffffff';
        ctx.font = `600 ${Math.max(8, radius * 0.72)}px Inter, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(node.name.slice(0, 2).toUpperCase(), x, y);
      }

      // Crisp border
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.lineWidth = isSelected || isCenter ? 2.5 : 1.5;
      ctx.strokeStyle = isHighlighted
        ? '#c084fc'
        : isSelected
          ? '#ffffff'
          : isCenter
            ? '#fbbf24'
            : node.enriched
              ? '#38bdf8'
              : '#94a3b8';
      ctx.stroke();

      // Label pill when zoomed in or focused
      const showLabel =
        globalScale >= 0.85 || isCenter || isSelected || isHovered || isHighlighted;
      if (showLabel) {
        const fontSize = Math.max(10, Math.min(13, 12 / Math.sqrt(globalScale)));
        ctx.font = `500 ${fontSize}px Inter, sans-serif`;
        const label = node.name;
        const textWidth = ctx.measureText(label).width;
        const padX = 5;
        const boxH = fontSize + 6;
        const boxY = y + radius + 5;

        ctx.fillStyle = isDark ? 'rgba(15, 23, 42, 0.84)' : 'rgba(255, 255, 255, 0.9)';
        ctx.beginPath();
        ctx.roundRect(x - textWidth / 2 - padX, boxY, textWidth + padX * 2, boxH, 5);
        ctx.fill();

        ctx.fillStyle = isDark ? '#f1f5f9' : '#0f172a';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, x, boxY + boxH / 2);
      }

      ctx.restore();
    },
    [centerId, selectedId, hoveredId, highlightNodeIds, hasHighlight, isDark],
  );

  return (
    <div ref={wrapperRef} className="relative h-full w-full">
      <ForceGraph2D
        ref={fgRef}
        width={size.width}
        height={size.height}
        graphData={graphData}
        backgroundColor={isDark ? '#070b14' : '#f8fafc'}
        nodeId="id"
        nodeLabel={(n) => `${(n as CanvasNode).name}${n.genres?.length ? ` · ${n.genres.slice(0, 2).join(', ')}` : ''}`}
        nodeCanvasObject={(node, ctx, scale) => paintNode(node as CanvasNode, ctx, scale)}
        nodePointerAreaPaint={(node, color, ctx) => {
          const n = node as CanvasNode;
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(n.x ?? 0, n.y ?? 0, 18, 0, Math.PI * 2);
          ctx.fill();
        }}
        linkColor={(link) => {
          const l = link as CanvasLink;
          const highlighted = highlightEdgeIds?.has(l.id) ?? false;
          if (hasHighlight && !highlighted) {
            return isDark ? 'rgba(148, 163, 184, 0.12)' : 'rgba(100, 116, 139, 0.14)';
          }
          if (highlighted) return '#c084fc';
          return l.type === 'INSPIRED_BY'
            ? 'rgba(245, 158, 11, 0.65)'
            : 'rgba(6, 182, 212, 0.65)';
        }}
        linkWidth={(link) => {
          const l = link as CanvasLink;
          return highlightEdgeIds?.has(l.id) ? 2.6 : 1.4;
        }}
        linkDirectionalArrowLength={(link) => ((link as CanvasLink).type === 'INSPIRED_BY' ? 5 : 0)}
        linkDirectionalArrowRelPos={0.88}
        linkDirectionalParticles={(link) => {
          const l = link as CanvasLink;
          if (highlightEdgeIds?.has(l.id)) return 3;
          return l.type === 'INSPIRED_BY' ? 1 : 0;
        }}
        linkDirectionalParticleWidth={2}
        linkDirectionalParticleSpeed={0.004}
        linkLineDash={(link) => ((link as CanvasLink).type === 'COLLABORATED_WITH' ? [4, 3] : null)}
        cooldownTicks={90}
        onNodeHover={(node) => setHoveredId(node ? (node as CanvasNode).id : null)}
        onNodeClick={(node) => handleNodeClick(node as CanvasNode)}
        onNodeDragEnd={(node) => handleNodeDragEnd(node as CanvasNode)}
        onEngineStop={handleEngineStop}
      />

      {/* Legend overlay */}
      <div className="pointer-events-none absolute bottom-4 left-4 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200/70 bg-white/80 px-3 py-2 text-xs text-slate-700 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/80 dark:text-slate-300">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
          Inspired By (arrow)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" />
          Collaborated With
        </span>
        <span className="hidden text-slate-400 sm:inline">
          Click: details · Double-click: expand
        </span>
      </div>
    </div>
  );
};
