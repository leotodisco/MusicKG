from fastapi import APIRouter, Query, Request

from app.models.schemas import ArtistSearchHit
from app.services.graph_queries import search_artists

router = APIRouter(prefix="/artists", tags=["artists"])


@router.get("/search", response_model=list[ArtistSearchHit])
async def search_artists_endpoint(
    request: Request,
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=10, ge=1, le=30),
):
    """Autocomplete artists from Neo4j, prioritizing enriched nodes."""
    return await search_artists(request.app.state.neo4j_driver, q, limit=limit)
