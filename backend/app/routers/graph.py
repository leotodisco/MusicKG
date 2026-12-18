from fastapi import APIRouter, HTTPException, Query, Request

from app.models.schemas import GraphResponse, GraphStats, PathResponse
from app.services.graph_queries import (
    get_artist_graph,
    get_graph_stats,
    get_shortest_path,
)

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get("/stats", response_model=GraphStats)
async def graph_stats_endpoint(request: Request):
    """Return high-level counts of artists and relationships in Neo4j."""
    return await get_graph_stats(request.app.state.neo4j_driver)


@router.get("/path", response_model=PathResponse)
async def shortest_path_endpoint(
    request: Request,
    from_id: str = Query(..., min_length=1),
    to_id: str = Query(..., min_length=1),
):
    """Find the shortest path between two artists across influences and collaborations."""
    return await get_shortest_path(request.app.state.neo4j_driver, from_id, to_id)


@router.get("/{identifier:path}", response_model=GraphResponse)
async def artist_graph_endpoint(
    request: Request,
    identifier: str,
    depth: int = Query(default=2, ge=1, le=3),
    relations: str = Query(default="INSPIRED_BY,COLLABORATED_WITH"),
):
    """Fetch a subgraph centered on an artist by canonical_id, spotify_id, or name."""
    rel_list = [r.strip().upper() for r in relations.split(",") if r.strip()]
    result = await get_artist_graph(
        request.app.state.neo4j_driver,
        identifier=identifier,
        depth=depth,
        relations=rel_list,
    )
    if not result.center_id:
        raise HTTPException(status_code=404, detail=f"Artist '{identifier}' not found in graph.")
    return result
