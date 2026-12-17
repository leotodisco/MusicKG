from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator


RelationType = Literal["INSPIRED_BY", "COLLABORATED_WITH"]


class ArtistNode(BaseModel):
    """Canonical artist representation returned to the frontend."""

    canonical_id: str
    spotify_id: Optional[str] = None
    name: str
    genres: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    image_url: Optional[str] = None
    spotify_url: Optional[str] = None
    bio_summary: Optional[str] = None
    enriched: bool = False


class GraphEdge(BaseModel):
    """Directed relationship between two artists with grounded evidence."""

    id: str
    source: str
    target: str
    type: RelationType
    evidence: Optional[str] = None
    confidence: float = 0.8
    source_name: Optional[str] = None
    source_url: Optional[str] = None


class GraphResponse(BaseModel):
    """Subgraph payload consumed by the ForceGraph2D frontend."""

    center_id: Optional[str] = None
    nodes: list[ArtistNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class PathResponse(BaseModel):
    """Shortest path result between two artists."""

    found: bool
    from_id: str
    to_id: str
    hops: int = 0
    nodes: list[ArtistNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class ArtistSearchHit(BaseModel):
    """Autocomplete search suggestion."""

    canonical_id: str
    spotify_id: Optional[str] = None
    name: str
    genres: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    image_url: Optional[str] = None
    enriched: bool = False


class GraphStats(BaseModel):
    """Summary counts displayed in the header."""

    total_artists: int
    enriched_artists: int
    inspired_edges: int
    collaborated_edges: int


class ExtractedRelationItem(BaseModel):
    """Single relation extracted from Wikipedia/Wikidata."""

    target_name: str = Field(min_length=1)
    evidence: str = Field(
        default="",
        description="Brief factual phrase explaining the musical influence or collaboration.",
    )
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)

    @model_validator(mode="before")
    @classmethod
    def coerce_string_item(cls, value: Any) -> Any:
        if isinstance(value, str):
            return {"target_name": value.strip(), "evidence": "", "confidence": 0.8}
        return value


class ExtractionOutput(BaseModel):
    """Structured LLM extraction payload for a musician/band."""

    is_music_artist: bool = True
    style_summary: str = Field(
        default="",
        description="1-2 sentence summary of the artist's sound and musical roots.",
    )
    inspired_by: list[ExtractedRelationItem] = Field(default_factory=list)
    collaborated_with: list[ExtractedRelationItem] = Field(default_factory=list)


class EnrichRequest(BaseModel):
    """Request to resolve and enrich an artist on demand."""

    canonical_id: Optional[str] = None
    artist_name: Optional[str] = None
    force: bool = False


class ChatHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """GraphRAG Copilot query request."""

    query: str = Field(min_length=1, max_length=1000)
    history: list[ChatHistoryMessage] = Field(default_factory=list)
    active_artist_id: Optional[str] = None


class GraphHighlightPayload(BaseModel):
    """Subgraph returned alongside GraphRAG answer for live canvas highlighting."""

    focus_artist_id: Optional[str] = None
    node_ids: list[str] = Field(default_factory=list)
    edge_ids: list[str] = Field(default_factory=list)
    nodes: list[ArtistNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
