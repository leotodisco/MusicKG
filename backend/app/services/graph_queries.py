from typing import Sequence

from neo4j import AsyncDriver

from app.models.schemas import (
    ArtistNode,
    ArtistSearchHit,
    GraphEdge,
    GraphResponse,
    GraphStats,
    PathResponse,
)
from app.services.catalog import normalize_artist_name


def _record_to_artist(node: dict) -> ArtistNode:
    return ArtistNode(
        canonical_id=node["canonical_id"],
        spotify_id=node.get("spotify_id"),
        name=node["name"],
        genres=list(node.get("genres") or []),
        country=node.get("country"),
        image_url=node.get("image_url"),
        spotify_url=node.get("spotify_url"),
        bio_summary=node.get("bio_summary"),
        enriched=bool(node.get("enriched", False)),
    )


def _make_edge_id(source_id: str, rel_type: str, target_id: str) -> str:
    return f"{source_id}--{rel_type}-->{target_id}"


async def get_graph_stats(driver: AsyncDriver) -> GraphStats:
    query = """
    MATCH (a:Artist)
    WITH count(a) AS total_artists,
         sum(CASE WHEN coalesce(a.enriched, false) THEN 1 ELSE 0 END) AS enriched_artists
    OPTIONAL MATCH ()-[r1:INSPIRED_BY]->()
    WITH total_artists, enriched_artists, count(r1) AS inspired_edges
    OPTIONAL MATCH ()-[r2:COLLABORATED_WITH]->()
    RETURN total_artists, enriched_artists, inspired_edges, count(r2) AS collaborated_edges
    """
    async with driver.session() as session:
        res = await session.run(query)
        record = await res.single()
        if not record:
            return GraphStats(
                total_artists=0,
                enriched_artists=0,
                inspired_edges=0,
                collaborated_edges=0,
            )
        return GraphStats(
            total_artists=record["total_artists"] or 0,
            enriched_artists=record["enriched_artists"] or 0,
            inspired_edges=record["inspired_edges"] or 0,
            collaborated_edges=record["collaborated_edges"] or 0,
        )


async def search_artists(
    driver: AsyncDriver,
    query: str,
    limit: int = 10,
) -> list[ArtistSearchHit]:
    cleaned = query.strip()
    if not cleaned:
        cypher = """
        MATCH (a:Artist)
        WHERE coalesce(a.enriched, false) = true
        OPTIONAL MATCH (a)-[r]-()
        WITH a, count(r) AS degree
        ORDER BY degree DESC, a.name ASC
        LIMIT $limit
        RETURN a
        """
        async with driver.session() as session:
            res = await session.run(cypher, limit=limit)
            records = await res.data()
            return [
                ArtistSearchHit(
                    canonical_id=r["a"]["canonical_id"],
                    spotify_id=r["a"].get("spotify_id"),
                    name=r["a"]["name"],
                    genres=list(r["a"].get("genres") or []),
                    country=r["a"].get("country"),
                    image_url=r["a"].get("image_url"),
                    enriched=bool(r["a"].get("enriched", False)),
                )
                for r in records
            ]

    norm = normalize_artist_name(cleaned)
    # Fulltext query with wildcard for responsive autocomplete, falling back to CONTAINS
    ft_term = " ".join(f"{tok}*" for tok in norm.split() if tok)
    cypher = """
    CALL {
        CALL db.index.fulltext.queryNodes('artist_name_ft', $ft_term)
        YIELD node, score
        RETURN node AS a, score
        LIMIT 40
    }
    WITH a, score,
         CASE WHEN a.normalized_name = $norm THEN 3.0
              WHEN a.normalized_name STARTS WITH $norm THEN 2.0
              ELSE 1.0 END AS prefix_boost,
         CASE WHEN coalesce(a.enriched, false) THEN 1.5 ELSE 1.0 END AS enriched_boost
    RETURN a
    ORDER BY (score * prefix_boost * enriched_boost) DESC, a.name ASC
    LIMIT $limit
    """
    try:
        async with driver.session() as session:
            res = await session.run(cypher, ft_term=ft_term or cleaned, norm=norm, limit=limit)
            records = await res.data()
    except Exception:
        fallback_cypher = """
        MATCH (a:Artist)
        WHERE a.normalized_name CONTAINS $norm OR toLower(a.name) CONTAINS toLower($raw)
        RETURN a
        ORDER BY coalesce(a.enriched, false) DESC, size(a.name) ASC
        LIMIT $limit
        """
        async with driver.session() as session:
            res = await session.run(fallback_cypher, norm=norm, raw=cleaned, limit=limit)
            records = await res.data()

    return [
        ArtistSearchHit(
            canonical_id=r["a"]["canonical_id"],
            spotify_id=r["a"].get("spotify_id"),
            name=r["a"]["name"],
            genres=list(r["a"].get("genres") or []),
            country=r["a"].get("country"),
            image_url=r["a"].get("image_url"),
            enriched=bool(r["a"].get("enriched", False)),
        )
        for r in records
    ]


async def get_artist_by_identifier(
    driver: AsyncDriver,
    identifier: str,
) -> ArtistNode | None:
    norm = normalize_artist_name(identifier)
    cypher = """
    MATCH (a:Artist)
    WHERE a.canonical_id = $identifier
       OR a.spotify_id = $identifier
       OR a.normalized_name = $norm
    RETURN a
    ORDER BY coalesce(a.enriched, false) DESC
    LIMIT 1
    """
    async with driver.session() as session:
        res = await session.run(cypher, identifier=identifier, norm=norm)
        record = await res.single()
        if not record:
            return None
        return _record_to_artist(dict(record["a"]))


async def get_artist_graph(
    driver: AsyncDriver,
    identifier: str,
    depth: int = 2,
    relations: Sequence[str] = ("INSPIRED_BY", "COLLABORATED_WITH"),
) -> GraphResponse:
    center = await get_artist_by_identifier(driver, identifier)
    if not center:
        return GraphResponse(center_id=None, nodes=[], edges=[])

    allowed = [r for r in relations if r in ("INSPIRED_BY", "COLLABORATED_WITH")]
    if not allowed:
        allowed = ["INSPIRED_BY", "COLLABORATED_WITH"]
    rel_union = "|".join(allowed)
    bounded_depth = max(1, min(int(depth), 3))

    # Fetch paths outward and direct incoming inspirations/collaborations for discovery
    cypher = f"""
    MATCH (center:Artist {{canonical_id: $cid}})
    OPTIONAL MATCH p = (center)-[:{rel_union}*1..{bounded_depth}]-(neighbor:Artist)
    WITH center, collect(p) AS paths
    RETURN center, paths
    """
    nodes_map: dict[str, ArtistNode] = {center.canonical_id: center}
    edges_map: dict[str, GraphEdge] = {}

    async with driver.session() as session:
        res = await session.run(cypher, cid=center.canonical_id)
        record = await res.single()
        if record:
            for path in record["paths"] or []:
                if path is None:
                    continue
                for node in path.nodes:
                    cid = node["canonical_id"]
                    if cid not in nodes_map:
                        nodes_map[cid] = _record_to_artist(dict(node))
                for rel in path.relationships:
                    src = rel.start_node["canonical_id"]
                    dst = rel.end_node["canonical_id"]
                    rtype = rel.type
                    eid = _make_edge_id(src, rtype, dst)
                    if eid not in edges_map:
                        edges_map[eid] = GraphEdge(
                            id=eid,
                            source=src,
                            target=dst,
                            type=rtype,  # type: ignore[arg-type]
                            evidence=rel.get("evidence"),
                            confidence=float(rel.get("confidence", 0.8) or 0.8),
                            source_name=rel.get("source"),
                            source_url=rel.get("source_url"),
                        )

    return GraphResponse(
        center_id=center.canonical_id,
        nodes=list(nodes_map.values()),
        edges=list(edges_map.values()),
    )


async def get_shortest_path(
    driver: AsyncDriver,
    from_identifier: str,
    to_identifier: str,
) -> PathResponse:
    src_node = await get_artist_by_identifier(driver, from_identifier)
    dst_node = await get_artist_by_identifier(driver, to_identifier)
    if not src_node or not dst_node:
        return PathResponse(found=False, from_id=from_identifier, to_id=to_identifier)

    cypher = """
    MATCH (a:Artist {canonical_id: $from_id}), (b:Artist {canonical_id: $to_id})
    MATCH p = shortestPath((a)-[:INSPIRED_BY|COLLABORATED_WITH*..6]-(b))
    RETURN p
    """
    async with driver.session() as session:
        res = await session.run(cypher, from_id=src_node.canonical_id, to_id=dst_node.canonical_id)
        record = await res.single()
        if not record or not record["p"]:
            return PathResponse(
                found=False,
                from_id=src_node.canonical_id,
                to_id=dst_node.canonical_id,
            )

        path = record["p"]
        nodes = [_record_to_artist(dict(n)) for n in path.nodes]
        edges: list[GraphEdge] = []
        for rel in path.relationships:
            s_id = rel.start_node["canonical_id"]
            t_id = rel.end_node["canonical_id"]
            rtype = rel.type
            edges.append(
                GraphEdge(
                    id=_make_edge_id(s_id, rtype, t_id),
                    source=s_id,
                    target=t_id,
                    type=rtype,  # type: ignore[arg-type]
                    evidence=rel.get("evidence"),
                    confidence=float(rel.get("confidence", 0.8) or 0.8),
                    source_name=rel.get("source"),
                    source_url=rel.get("source_url"),
                )
            )

        return PathResponse(
            found=True,
            from_id=src_node.canonical_id,
            to_id=dst_node.canonical_id,
            hops=len(edges),
            nodes=nodes,
            edges=edges,
        )
