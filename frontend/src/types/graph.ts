export type RelationType = 'INSPIRED_BY' | 'COLLABORATED_WITH';

export interface ArtistNode {
  canonical_id: string;
  spotify_id?: string | null;
  name: string;
  genres: string[];
  country?: string | null;
  image_url?: string | null;
  spotify_url?: string | null;
  bio_summary?: string | null;
  enriched: boolean;
  // Optional ForceGraph2D layout fields
  x?: number;
  y?: number;
  fx?: number;
  fy?: number;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: RelationType;
  evidence?: string | null;
  confidence: number;
  source_name?: string | null;
  source_url?: string | null;
}

export interface GraphResponse {
  center_id?: string | null;
  nodes: ArtistNode[];
  edges: GraphEdge[];
}

export interface PathResponse {
  found: boolean;
  from_id: string;
  to_id: string;
  hops: number;
  nodes: ArtistNode[];
  edges: GraphEdge[];
}

export interface ArtistSearchHit {
  canonical_id: string;
  spotify_id?: string | null;
  name: string;
  genres: string[];
  country?: string | null;
  image_url?: string | null;
  enriched: boolean;
}

export interface GraphStats {
  total_artists: number;
  enriched_artists: number;
  inspired_edges: number;
  collaborated_edges: number;
}

export interface GraphHighlightPayload {
  focus_artist_id?: string | null;
  node_ids: string[];
  edge_ids: string[];
  nodes: ArtistNode[];
  edges: GraphEdge[];
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  highlight?: GraphHighlightPayload;
}
