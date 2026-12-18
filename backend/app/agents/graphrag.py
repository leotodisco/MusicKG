import logging
import re
from typing import Literal, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph
from neo4j import AsyncDriver
from pydantic import BaseModel, Field

from app.core.embeddings import get_embedding_provider
from app.core.llm import generate_structured, stream_chat_completion
from app.models.schemas import (
    ArtistNode,
    ChatHistoryMessage,
    GraphEdge,
    GraphHighlightPayload,
)
from app.services.graph_queries import (
    _make_edge_id,
    _record_to_artist,
    get_artist_by_identifier,
    get_artist_graph,
    get_shortest_path,
)

logger = logging.getLogger(__name__)

FORBIDDEN_CYPHER_PATTERN = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|ALTER|GRANT|DENY|REVOKE|LOAD\s+CSV|FOREACH|APOC\.PERIODIC|DBMS\.)\b",
    re.IGNORECASE,
)


class RoutePlan(BaseModel):
    """Intent classification and entity extraction for GraphRAG queries."""

    route: Literal["vibe_discovery", "path_or_overlap", "cypher_qa"] = "vibe_discovery"
    artist_names: list[str] = Field(default_factory=list)
    semantic_query: str = ""


class CypherPlan(BaseModel):
    """Read-only Cypher query generated for analytical graph questions."""

    cypher: str


class GraphRAGState(TypedDict, total=False):
    query: str
    active_artist_id: Optional[str]
    route: str
    artist_names: list[str]
    semantic_query: str
    context_text: str
    highlight: dict


def is_safe_readonly_cypher(cypher: str) -> bool:
    """Ensure LLM-generated Cypher is strictly read-only and single-statement."""
    if not cypher or not cypher.strip():
        return False
    stripped = cypher.strip().rstrip(";")
    if ";" in stripped:
        return False
    if FORBIDDEN_CYPHER_PATTERN.search(stripped):
        return False
    upper = stripped.upper()
    return ("MATCH" in upper or "CALL DB.INDEX" in upper) and "RETURN" in upper


async def route_intent_node(state: GraphRAGState, config: RunnableConfig) -> dict:
    query = state["query"]
    active_id = state.get("active_artist_id")
    driver: AsyncDriver = config["configurable"]["driver"]

    active_name = None
    if active_id:
        active_node = await get_artist_by_identifier(driver, active_id)
        if active_node:
            active_name = active_node.name

    system_prompt = (
        "You route user questions for a Music Knowledge Graph (Neo4j) with :Artist nodes "
        "and :INSPIRED_BY / :COLLABORATED_WITH relationships.\n"
        "Choose one route:\n"
        "- 'path_or_overlap': connections between 2 artists, shared influences/collaborators, or what inspired a specific artist.\n"
        "- 'vibe_discovery': music recommendations, genres/vibes, 'artists similar to X with Y influences'.\n"
        "- 'cypher_qa': global counts, rankings, filtering by country/genre across the whole graph.\n"
        "Extract any artist names mentioned. If the user refers to 'this artist'/'questo artista' and an active artist is provided, include it."
    )
    user_prompt = f"Active artist on screen: {active_name or 'None'}\nUser query: {query}\nReturn JSON with keys: route, artist_names, semantic_query."

    try:
        plan = await generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=RoutePlan,
            temperature=0.0,
            max_tokens=300,
        )
        names = [n.strip() for n in plan.artist_names if n.strip()]
        if active_name and not names and any(
            kw in query.lower() for kw in ("this artist", "questo artista", "lui", "lei", "loro")
        ):
            names = [active_name]
        return {
            "route": plan.route,
            "artist_names": names,
            "semantic_query": plan.semantic_query or query,
        }
    except Exception as exc:
        logger.warning("Intent routing fallback (%s)", exc)
        return {
            "route": "vibe_discovery",
            "artist_names": [active_name] if active_name else [],
            "semantic_query": query,
        }


async def _vector_and_expand(
    driver: AsyncDriver,
    search_text: str,
    seed_artists: list[ArtistNode],
) -> tuple[dict[str, ArtistNode], dict[str, GraphEdge], list[str]]:
    nodes_map: dict[str, ArtistNode] = {a.canonical_id: a for a in seed_artists}
    edges_map: dict[str, GraphEdge] = {}
    notes: list[str] = []

    embedder = get_embedding_provider()
    query_vec = await embedder.embed_query(search_text)

    vec_cypher = """
    CALL db.index.vector.queryNodes('artist_embedding_idx', 6, $vec)
    YIELD node, score
    OPTIONAL MATCH (node)-[r:INSPIRED_BY|COLLABORATED_WITH]-(neighbor:Artist)
    RETURN node, score, collect(r)[..6] AS rels, collect(neighbor)[..6] AS neighbors
    """
    try:
        async with driver.session() as session:
            res = await session.run(vec_cypher, vec=query_vec)
            rows = await res.data()
    except Exception as exc:
        logger.warning("Vector index query failed (%s); falling back to keyword match.", exc)
        rows = []

    for row in rows:
        node = _record_to_artist(dict(row["node"]))
        score = float(row.get("score") or 0.0)
        nodes_map.setdefault(node.canonical_id, node)
        notes.append(
            f"- {node.name} (similarity={score:.2f}, genres={', '.join(node.genres[:4]) or 'n/a'}): "
            f"{node.bio_summary or 'No bio summary'}"
        )

    # Also fetch 1-hop graph context around top matched & seed artists
    focus_ids = list(nodes_map.keys())[:4]
    for cid in focus_ids:
        sub = await get_artist_graph(driver, cid, depth=1)
        for n in sub.nodes:
            nodes_map.setdefault(n.canonical_id, n)
        for e in sub.edges:
            edges_map.setdefault(e.id, e)

    return nodes_map, edges_map, notes


async def _path_or_overlap_retrieve(
    driver: AsyncDriver,
    artist_names: list[str],
    semantic_query: str,
) -> tuple[dict[str, ArtistNode], dict[str, GraphEdge], list[str], Optional[str]]:
    resolved: list[ArtistNode] = []
    for name in artist_names:
        hit = await get_artist_by_identifier(driver, name)
        if hit and hit.canonical_id not in {r.canonical_id for r in resolved}:
            resolved.append(hit)

    if not resolved:
        nodes_map, edges_map, notes = await _vector_and_expand(driver, semantic_query, [])
        return nodes_map, edges_map, notes, None

    nodes_map: dict[str, ArtistNode] = {a.canonical_id: a for a in resolved}
    edges_map: dict[str, GraphEdge] = {}
    notes: list[str] = []
    focus_id = resolved[0].canonical_id

    if len(resolved) >= 2:
        a, b = resolved[0], resolved[1]
        path_res = await get_shortest_path(driver, a.canonical_id, b.canonical_id)
        if path_res.found:
            for n in path_res.nodes:
                nodes_map.setdefault(n.canonical_id, n)
            for e in path_res.edges:
                edges_map.setdefault(e.id, e)
            chain = " -> ".join(n.name for n in path_res.nodes)
            notes.append(f"Shortest path ({path_res.hops} hops): {chain}")
        else:
            notes.append(f"No direct graph path within 6 hops between {a.name} and {b.name}.")

        overlap_cypher = """
        MATCH (a:Artist {canonical_id: $a_id})-[r1:INSPIRED_BY|COLLABORATED_WITH]-(shared:Artist)-[r2:INSPIRED_BY|COLLABORATED_WITH]-(b:Artist {canonical_id: $b_id})
        RETURN shared, r1, r2
        LIMIT 12
        """
        async with driver.session() as session:
            res = await session.run(overlap_cypher, a_id=a.canonical_id, b_id=b.canonical_id)
            rows = await res.data()
            for row in rows:
                shared = _record_to_artist(dict(row["shared"]))
                nodes_map.setdefault(shared.canonical_id, shared)
                for rel_key in ("r1", "r2"):
                    rel = row[rel_key]
                    src = rel.start_node["canonical_id"]
                    dst = rel.end_node["canonical_id"]
                    rtype = rel.type
                    eid = _make_edge_id(src, rtype, dst)
                    edges_map.setdefault(
                        eid,
                        GraphEdge(
                            id=eid,
                            source=src,
                            target=dst,
                            type=rtype,  # type: ignore[arg-type]
                            evidence=rel.get("evidence"),
                            confidence=float(rel.get("confidence", 0.8) or 0.8),
                            source_name=rel.get("source"),
                            source_url=rel.get("source_url"),
                        ),
                    )
                notes.append(f"Shared connection between {a.name} and {b.name}: {shared.name}")
    else:
        sub = await get_artist_graph(driver, resolved[0].canonical_id, depth=2)
        for n in sub.nodes[:35]:
            nodes_map.setdefault(n.canonical_id, n)
        allowed_ids = set(nodes_map.keys())
        for e in sub.edges:
            if e.source in allowed_ids and e.target in allowed_ids:
                edges_map.setdefault(e.id, e)
        notes.append(
            f"Neighborhood for {resolved[0].name}: {len(nodes_map)} artists, {len(edges_map)} relationships."
        )

    return nodes_map, edges_map, notes, focus_id


async def _cypher_qa_retrieve(
    driver: AsyncDriver,
    query: str,
) -> tuple[dict[str, ArtistNode], dict[str, GraphEdge], list[str]]:
    system_prompt = (
        "Generate ONE safe read-only Neo4j Cypher query.\n"
        "Schema:\n"
        "(:Artist {canonical_id, name, genres, country, enriched, bio_summary})\n"
        "(:Artist)-[:INSPIRED_BY {evidence, confidence}]->(:Artist)\n"
        "(:Artist)-[:COLLABORATED_WITH {evidence, confidence}]->(:Artist)\n"
        "Always include LIMIT 20. Return node variables or scalar values."
    )
    nodes_map: dict[str, ArtistNode] = {}
    edges_map: dict[str, GraphEdge] = {}
    notes: list[str] = []

    try:
        plan = await generate_structured(
            system_prompt=system_prompt,
            user_prompt=f"Question: {query}\nReturn JSON: {{\"cypher\": \"...\"}}",
            schema=CypherPlan,
            temperature=0.0,
            max_tokens=300,
        )
        if not is_safe_readonly_cypher(plan.cypher):
            raise ValueError("Unsafe or invalid Cypher generated")

        async with driver.session() as session:
            res = await session.run(plan.cypher)
            records = [dict(r) async for r in res]

        notes.append(f"Executed Cypher: {plan.cypher}")
        for rec in records[:20]:
            summary_parts = []
            for key, val in rec.items():
                if hasattr(val, "labels") and "canonical_id" in val:
                    node = _record_to_artist(dict(val))
                    nodes_map.setdefault(node.canonical_id, node)
                    summary_parts.append(f"{key}={node.name}")
                else:
                    summary_parts.append(f"{key}={val}")
            notes.append("- " + ", ".join(summary_parts))
    except Exception as exc:
        logger.warning("Cypher QA fallback to vector search (%s)", exc)

    if not notes:
        return await _vector_and_expand(driver, query, [])
    return nodes_map, edges_map, notes


async def retrieve_graph_node(state: GraphRAGState, config: RunnableConfig) -> dict:
    driver: AsyncDriver = config["configurable"]["driver"]
    route = state.get("route", "vibe_discovery")
    artist_names = state.get("artist_names", [])
    semantic_query = state.get("semantic_query", state["query"])

    focus_id: Optional[str] = None
    if route == "path_or_overlap":
        nodes_map, edges_map, notes, focus_id = await _path_or_overlap_retrieve(
            driver, artist_names, semantic_query
        )
    elif route == "cypher_qa":
        nodes_map, edges_map, notes = await _cypher_qa_retrieve(driver, state["query"])
    else:
        seed_nodes: list[ArtistNode] = []
        for name in artist_names:
            hit = await get_artist_by_identifier(driver, name)
            if hit:
                seed_nodes.append(hit)
                focus_id = focus_id or hit.canonical_id
        nodes_map, edges_map, notes = await _vector_and_expand(driver, semantic_query, seed_nodes)

    # Cap canvas highlight payload for crisp visualization
    nodes_list = list(nodes_map.values())[:40]
    allowed_ids = {n.canonical_id for n in nodes_list}
    edges_list = [e for e in edges_map.values() if e.source in allowed_ids and e.target in allowed_ids][:80]

    edge_lines = []
    for e in edges_list[:35]:
        src_name = nodes_map[e.source].name if e.source in nodes_map else e.source
        dst_name = nodes_map[e.target].name if e.target in nodes_map else e.target
        ev = f" — {e.evidence}" if e.evidence else ""
        edge_lines.append(f"  * {src_name} -[{e.type}]-> {dst_name}{ev}")

    context_sections = []
    if notes:
        context_sections.append("Retrieved Graph Context:\n" + "\n".join(notes))
    if edge_lines:
        context_sections.append("Grounded Relationships & Evidence:\n" + "\n".join(edge_lines))
    context_text = "\n\n".join(context_sections) or "No matching artists found in the current Neo4j graph."

    highlight = GraphHighlightPayload(
        focus_artist_id=focus_id or (nodes_list[0].canonical_id if nodes_list else None),
        node_ids=[n.canonical_id for n in nodes_list],
        edge_ids=[e.id for e in edges_list],
        nodes=nodes_list,
        edges=edges_list,
    )

    return {
        "context_text": context_text,
        "highlight": highlight.model_dump(),
    }


def build_graphrag_retriever():
    workflow = StateGraph(GraphRAGState)
    workflow.add_node("route_intent", route_intent_node)
    workflow.add_node("retrieve_graph", retrieve_graph_node)
    workflow.set_entry_point("route_intent")
    workflow.add_edge("route_intent", "retrieve_graph")
    workflow.add_edge("retrieve_graph", END)
    return workflow.compile()


graphrag_retriever = build_graphrag_retriever()


async def run_graphrag_retrieval(
    driver: AsyncDriver,
    query: str,
    active_artist_id: Optional[str] = None,
) -> GraphRAGState:
    """Execute routing + Hybrid Neo4j GraphRAG retrieval."""
    return await graphrag_retriever.ainvoke(
        {"query": query, "active_artist_id": active_artist_id},
        config={"configurable": {"driver": driver}},
    )


async def stream_graphrag_answer(
    query: str,
    context_text: str,
    history: list[ChatHistoryMessage],
):
    """Stream a grounded music discovery answer from DeepSeek."""
    system_prompt = (
        "You are MusicKG Copilot, an expert musical discovery assistant backed by a Neo4j Knowledge Graph.\n"
        "Answer using ONLY the provided Knowledge Graph context and evidence when describing connections in the database. "
        "If an artist or link is missing from the context, clearly say so and suggest searching/enriching that artist in the app.\n"
        "Reply in the same language as the user (Italian or English), keep it engaging, concise, and highlight concrete artists to listen to."
    )
    messages = [{"role": m.role, "content": m.content} for m in history[-6:]]
    messages.append(
        {
            "role": "user",
            "content": f"Context from Knowledge Graph:\n{context_text}\n\nUser question: {query}",
        }
    )
    async for chunk in stream_chat_completion(system_prompt=system_prompt, messages=messages):
        yield chunk
