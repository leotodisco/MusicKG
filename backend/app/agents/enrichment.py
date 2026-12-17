import asyncio
import logging
from dataclasses import asdict
from typing import Awaitable, Callable, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph
from neo4j import AsyncDriver

from app.core.embeddings import get_embedding_provider
from app.core.llm import generate_structured
from app.models.schemas import ExtractedRelationItem, ExtractionOutput
from app.services.catalog import (
    CatalogArtist,
    get_catalog,
    normalize_artist_name,
)
from app.services.graph_queries import get_artist_by_identifier
from app.services.knowledge_sources import gather_artist_sources
from app.services.spotify import search_spotify_artist

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, str], Awaitable[None]]


class EnrichmentState(TypedDict, total=False):
    query: str
    force: bool
    already_enriched: bool
    source_artist: Optional[dict]
    sources: Optional[dict]
    extraction: Optional[dict]
    resolved_edges: list[dict]
    bio_summary: str
    error: Optional[str]


async def _emit(config: RunnableConfig, stage: str, message: str) -> None:
    cb = (config.get("configurable") or {}).get("progress_cb")
    if cb:
        await cb(stage, message)


def _get_driver(config: RunnableConfig) -> AsyncDriver:
    return config["configurable"]["driver"]


async def resolve_source_node(state: EnrichmentState, config: RunnableConfig) -> dict:
    """Resolve the target artist to a canonical Spotify/catalog identity."""
    query = state["query"].strip()
    force = bool(state.get("force", False))
    driver = _get_driver(config)

    await _emit(config, "resolving", f"Resolving artist '{query}'...")

    existing = await get_artist_by_identifier(driver, query)
    if existing and existing.enriched and not force:
        return {
            "already_enriched": True,
            "source_artist": {
                "canonical_id": existing.canonical_id,
                "spotify_id": existing.spotify_id,
                "name": existing.name,
                "normalized_name": normalize_artist_name(existing.name),
                "genres": existing.genres,
                "image_url": existing.image_url,
                "country": existing.country,
                "spotify_url": existing.spotify_url,
            },
        }

    catalog = get_catalog()
    resolved = catalog.lookup(query)
    if not resolved and existing and existing.spotify_id:
        resolved = CatalogArtist(
            canonical_id=existing.canonical_id,
            spotify_id=existing.spotify_id,
            name=existing.name,
            normalized_name=normalize_artist_name(existing.name),
            genres=existing.genres,
            image_url=existing.image_url,
            country=existing.country,
            spotify_url=existing.spotify_url,
        )

    if not resolved:
        resolved = await search_spotify_artist(existing.name if existing else query)

    if not resolved:
        display_name = existing.name if existing else query
        norm = normalize_artist_name(display_name)
        if not norm:
            return {"error": f"Invalid artist query: {query}"}
        resolved = CatalogArtist(
            canonical_id=existing.canonical_id if existing else f"name:{norm}",
            spotify_id=existing.spotify_id or "",
            name=display_name,
            normalized_name=norm,
            genres=existing.genres if existing else [],
            image_url=existing.image_url if existing else None,
            country=existing.country if existing else None,
            spotify_url=existing.spotify_url if existing else None,
        )

    return {"already_enriched": False, "source_artist": asdict(resolved)}


async def fetch_sources_node(state: EnrichmentState, config: RunnableConfig) -> dict:
    """Fetch Wikidata structured influences and targeted Wikipedia sections."""
    if state.get("already_enriched") or state.get("error"):
        return {}

    artist = state["source_artist"]
    assert artist is not None
    await _emit(config, "fetching", f"Searching Wikidata & Wikipedia for {artist['name']}...")

    bundle = await gather_artist_sources(artist["name"])
    if not bundle.wikipedia_excerpt and not bundle.wikidata_influenced_by:
        return {"error": f"No reliable music biography found for '{artist['name']}'."}

    return {"sources": asdict(bundle)}


async def extract_relations_node(state: EnrichmentState, config: RunnableConfig) -> dict:
    """Use DeepSeek structured output to extract grounded musical influences & collaborations."""
    if state.get("already_enriched") or state.get("error"):
        return {}

    artist = state["source_artist"]
    sources = state["sources"]
    assert artist is not None and sources is not None

    await _emit(config, "extracting", f"Extracting influences & collaborations for {artist['name']}...")

    wd_list = ", ".join(sources.get("wikidata_influenced_by") or []) or "None"
    genres_list = ", ".join(artist.get("genres") or []) or "Unknown"

    system_prompt = (
        "You are a musicologist and Knowledge Graph extraction engine. "
        "Extract ONLY genuine musical influences and collaborations between musical artists, bands, singers, "
        "rappers, composers, or record producers. "
        "NEVER include politicians, actors, film directors, universities, brands, or the artist themselves. "
        "Always respond strictly as valid JSON matching the requested schema."
    )

    user_prompt = f"""
Artist: {artist['name']}
Genres: {genres_list}
Wikidata P737 (influenced by) hints: {wd_list}

Wikipedia excerpts:
{sources.get('wikipedia_excerpt') or 'No Wikipedia excerpt available.'}

Return a JSON object with exact keys:
{{
  "is_music_artist": true,
  "style_summary": "1-2 concise sentences summarizing their sound and musical lineage.",
  "inspired_by": [
    {{"target_name": "Artist Name", "evidence": "Short factual phrase (max 15 words)", "confidence": 0.9}}
  ],
  "collaborated_with": [
    {{"target_name": "Artist Name", "evidence": "Short factual phrase (max 15 words)", "confidence": 0.9}}
  ]
}}

Rules:
- Combine verified Wikidata P737 influences with facts stated in the Wikipedia excerpts.
- Cap each list to at most 18 highest-confidence musical artists.
- Keep canonical artist names clean (e.g. "The Beatles", "Jay-Z", "Miles Davis").
- Never use unescaped double quotes inside evidence or style_summary strings (use single quotes for song/album titles).
"""

    try:
        result = await generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=ExtractionOutput,
            temperature=0.0,
            max_tokens=3200,
        )
        # Retry once if the model returned empty arrays despite rich sources
        if (
            result.is_music_artist
            and not result.inspired_by
            and not result.collaborated_with
            and (sources.get("wikidata_influenced_by") or len(sources.get("wikipedia_excerpt") or "") > 400)
        ):
            logger.warning("Empty extraction for '%s' despite sources; retrying once.", artist["name"])
            result = await generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt + "\nIMPORTANT: Do NOT return empty lists when influences or collaborators are mentioned in the text or Wikidata hints.",
                schema=ExtractionOutput,
                temperature=0.2,
                max_tokens=3200,
            )
    except Exception as exc:
        logger.error("Extraction error for '%s': %s", artist["name"], exc)
        return {"error": f"LLM extraction failed for {artist['name']}: {exc}"}

    if not result.is_music_artist:
        return {"error": f"'{artist['name']}' was not recognized as a musical artist."}

    # Ensure verified Wikidata P737 influences are never silently dropped
    existing_inspired = {normalize_artist_name(item.target_name) for item in result.inspired_by}
    for wd_name in sources.get("wikidata_influenced_by") or []:
        if len(result.inspired_by) >= 20:
            break
        wd_norm = normalize_artist_name(wd_name)
        if wd_norm and wd_norm not in existing_inspired:
            existing_inspired.add(wd_norm)
            result.inspired_by.append(
                ExtractedRelationItem(
                    target_name=wd_name,
                    evidence="Documented musical influence on Wikidata (P737).",
                    confidence=0.9,
                )
            )

    return {"extraction": result.model_dump()}


async def resolve_targets_node(state: EnrichmentState, config: RunnableConfig) -> dict:
    """Resolve extracted artist names to canonical Spotify/catalog entities and deduplicate."""
    if state.get("already_enriched") or state.get("error"):
        return {}

    source_artist = state["source_artist"]
    extraction = state["extraction"]
    sources = state["sources"]
    assert source_artist is not None and extraction is not None and sources is not None

    await _emit(config, "normalizing", "Resolving canonical artist identities...")

    catalog = get_catalog()
    source_norm = source_artist["normalized_name"]
    wiki_url = sources.get("wikipedia_url")

    raw_items: list[tuple[str, dict]] = []
    for item in extraction.get("inspired_by", []):
        raw_items.append(("INSPIRED_BY", item))
    for item in extraction.get("collaborated_with", []):
        raw_items.append(("COLLABORATED_WITH", item))

    # Deduplicate by (normalized_target, rel_type) before any remote calls
    dedup: dict[tuple[str, str], dict] = {}
    for rel_type, item in raw_items:
        target_raw = (item.get("target_name") or "").strip()
        conf = float(item.get("confidence", 0.8))
        if not target_raw or conf < 0.65:
            continue
        norm = normalize_artist_name(target_raw)
        if not norm or norm == source_norm:
            continue
        key = (norm, rel_type)
        if key not in dedup or conf > float(dedup[key]["confidence"]):
            dedup[key] = {
                "target_name": target_raw,
                "norm": norm,
                "rel_type": rel_type,
                "evidence": (item.get("evidence") or "").strip(),
                "confidence": conf,
            }

    # Resolve locally first, then optionally query Spotify concurrently for unknowns (capped)
    unresolved_norms: list[str] = []
    resolved_by_norm: dict[str, CatalogArtist] = {}

    for entry in dedup.values():
        norm = entry["norm"]
        if norm in resolved_by_norm:
            continue
        hit = catalog.lookup(entry["target_name"])
        if hit:
            resolved_by_norm[norm] = hit
        elif norm not in unresolved_norms:
            unresolved_norms.append(norm)

    sem = asyncio.Semaphore(4)

    async def _spotify_lookup(raw_name: str, norm_key: str) -> None:
        async with sem:
            hit = await search_spotify_artist(raw_name)
            if hit:
                resolved_by_norm[norm_key] = hit

    # Query Spotify only for top 10 unknown targets to keep on-demand latency crisp
    unknown_samples = []
    for entry in dedup.values():
        if entry["norm"] in unresolved_norms and entry["norm"] not in {u[1] for u in unknown_samples}:
            unknown_samples.append((entry["target_name"], entry["norm"]))
        if len(unknown_samples) >= 10:
            break

    if unknown_samples:
        await asyncio.gather(*[_spotify_lookup(name, norm_k) for name, norm_k in unknown_samples])

    resolved_edges: list[dict] = []
    seen_canonical_edges: set[tuple[str, str]] = set()

    for entry in dedup.values():
        norm = entry["norm"]
        target = resolved_by_norm.get(norm)
        if not target:
            target = CatalogArtist(
                canonical_id=f"name:{norm}",
                spotify_id="",
                name=entry["target_name"],
                normalized_name=norm,
            )

        if target.canonical_id == source_artist["canonical_id"]:
            continue

        edge_key = (target.canonical_id, entry["rel_type"])
        if edge_key in seen_canonical_edges:
            continue
        seen_canonical_edges.add(edge_key)

        resolved_edges.append(
            {
                "target": asdict(target),
                "relation_type": entry["rel_type"],
                "evidence": entry["evidence"] or f"{entry['rel_type'].replace('_', ' ').lower()} documented on Wikipedia.",
                "confidence": entry["confidence"],
                "source": "Wikidata+Wikipedia" if sources.get("wikidata_id") else "Wikipedia",
                "source_url": wiki_url,
            }
        )

    return {"resolved_edges": resolved_edges}


async def persist_graph_node(state: EnrichmentState, config: RunnableConfig) -> dict:
    """Build bio summary, compute local embedding, and persist graph updates to Neo4j."""
    if state.get("already_enriched") or state.get("error"):
        return {}

    driver = _get_driver(config)
    source = state["source_artist"]
    extraction = state["extraction"]
    sources = state["sources"]
    edges = state.get("resolved_edges", [])
    assert source is not None and extraction is not None and sources is not None

    await _emit(config, "persisting", f"Generating embedding and saving {source['name']} to Neo4j...")

    inspired_names = [e["target"]["name"] for e in edges if e["relation_type"] == "INSPIRED_BY"][:8]
    collab_names = [e["target"]["name"] for e in edges if e["relation_type"] == "COLLABORATED_WITH"][:8]
    genres_str = ", ".join(source.get("genres") or []) or "various genres"
    country_str = f" from {source['country']}" if source.get("country") else ""
    style_summary = (extraction.get("style_summary") or "").strip()

    bio_parts = [f"{source['name']}{country_str} ({genres_str})."]
    if style_summary:
        bio_parts.append(style_summary)
    if inspired_names:
        bio_parts.append(f"Influenced by: {', '.join(inspired_names)}.")
    if collab_names:
        bio_parts.append(f"Collaborated with: {', '.join(collab_names)}.")
    bio_summary = " ".join(bio_parts)

    embedder = get_embedding_provider()
    embedding = (await embedder.embed_documents([bio_summary]))[0]

    upsert_source_query = """
    MERGE (a:Artist {canonical_id: $canonical_id})
    SET a.spotify_id = CASE WHEN $spotify_id <> '' THEN $spotify_id ELSE a.spotify_id END,
        a.name = $name,
        a.normalized_name = $normalized_name,
        a.aliases = CASE
            WHEN a.aliases IS NULL THEN [$name]
            WHEN NOT $name IN a.aliases THEN a.aliases + $name
            ELSE a.aliases
        END,
        a.genres = CASE WHEN size($genres) > 0 THEN $genres ELSE coalesce(a.genres, []) END,
        a.country = coalesce($country, a.country),
        a.image_url = coalesce($image_url, a.image_url),
        a.spotify_url = coalesce($spotify_url, a.spotify_url),
        a.wikipedia_url = coalesce($wikipedia_url, a.wikipedia_url),
        a.wikidata_id = coalesce($wikidata_id, a.wikidata_id),
        a.bio_summary = $bio_summary,
        a.embedding = $embedding,
        a.enriched = true,
        a.enriched_at = datetime()
    """

    inspired_rows = [
        {
            "target_id": e["target"]["canonical_id"],
            "spotify_id": e["target"].get("spotify_id") or "",
            "name": e["target"]["name"],
            "normalized_name": e["target"]["normalized_name"],
            "genres": e["target"].get("genres") or [],
            "country": e["target"].get("country"),
            "image_url": e["target"].get("image_url"),
            "spotify_url": e["target"].get("spotify_url"),
            "evidence": e["evidence"],
            "confidence": e["confidence"],
            "source": e["source"],
            "source_url": e["source_url"],
        }
        for e in edges
        if e["relation_type"] == "INSPIRED_BY"
    ]

    collab_rows = [
        {
            "target_id": e["target"]["canonical_id"],
            "spotify_id": e["target"].get("spotify_id") or "",
            "name": e["target"]["name"],
            "normalized_name": e["target"]["normalized_name"],
            "genres": e["target"].get("genres") or [],
            "country": e["target"].get("country"),
            "image_url": e["target"].get("image_url"),
            "spotify_url": e["target"].get("spotify_url"),
            "evidence": e["evidence"],
            "confidence": e["confidence"],
            "source": e["source"],
            "source_url": e["source_url"],
        }
        for e in edges
        if e["relation_type"] == "COLLABORATED_WITH"
    ]

    def _edge_upsert_query(rel_type: str) -> str:
        return f"""
        MATCH (a:Artist {{canonical_id: $source_id}})
        UNWIND $rows AS row
        MERGE (b:Artist {{canonical_id: row.target_id}})
        ON CREATE SET
            b.spotify_id = CASE WHEN row.spotify_id <> '' THEN row.spotify_id ELSE null END,
            b.name = row.name,
            b.normalized_name = row.normalized_name,
            b.aliases = [row.name],
            b.genres = row.genres,
            b.country = row.country,
            b.image_url = row.image_url,
            b.spotify_url = row.spotify_url,
            b.enriched = false
        MERGE (a)-[r:{rel_type}]->(b)
        SET r.evidence = row.evidence,
            r.confidence = row.confidence,
            r.source = row.source,
            r.source_url = row.source_url,
            r.created_at = coalesce(r.created_at, datetime())
        """

    async with driver.session() as session:
        await session.run(
            upsert_source_query,
            canonical_id=source["canonical_id"],
            spotify_id=source.get("spotify_id") or "",
            name=source["name"],
            normalized_name=source["normalized_name"],
            genres=source.get("genres") or [],
            country=source.get("country"),
            image_url=source.get("image_url"),
            spotify_url=source.get("spotify_url"),
            wikipedia_url=sources.get("wikipedia_url"),
            wikidata_id=sources.get("wikidata_id"),
            bio_summary=bio_summary,
            embedding=embedding,
        )
        if inspired_rows:
            await session.run(
                _edge_upsert_query("INSPIRED_BY"),
                source_id=source["canonical_id"],
                rows=inspired_rows,
            )
        if collab_rows:
            await session.run(
                _edge_upsert_query("COLLABORATED_WITH"),
                source_id=source["canonical_id"],
                rows=collab_rows,
            )

    await _emit(
        config,
        "done",
        f"Saved {source['name']} ({len(inspired_rows)} influences, {len(collab_rows)} collaborations).",
    )
    return {"bio_summary": bio_summary}


def _should_continue(state: EnrichmentState) -> str:
    if state.get("already_enriched") or state.get("error"):
        return END
    return "continue"


def build_enrichment_graph():
    workflow = StateGraph(EnrichmentState)
    workflow.add_node("resolve_source", resolve_source_node)
    workflow.add_node("fetch_sources", fetch_sources_node)
    workflow.add_node("extract_relations", extract_relations_node)
    workflow.add_node("resolve_targets", resolve_targets_node)
    workflow.add_node("persist_graph", persist_graph_node)

    workflow.set_entry_point("resolve_source")
    workflow.add_conditional_edges(
        "resolve_source",
        _should_continue,
        {"continue": "fetch_sources", END: END},
    )
    workflow.add_conditional_edges(
        "fetch_sources",
        _should_continue,
        {"continue": "extract_relations", END: END},
    )
    workflow.add_conditional_edges(
        "extract_relations",
        _should_continue,
        {"continue": "resolve_targets", END: END},
    )
    workflow.add_edge("resolve_targets", "persist_graph")
    workflow.add_edge("persist_graph", END)
    return workflow.compile()


enrichment_app = build_enrichment_graph()


async def run_enrichment(
    driver: AsyncDriver,
    query: str,
    force: bool = False,
    progress_cb: Optional[ProgressCallback] = None,
) -> EnrichmentState:
    """Run the LangGraph artist enrichment pipeline."""
    initial_state: EnrichmentState = {"query": query, "force": force}
    config: RunnableConfig = {
        "configurable": {
            "driver": driver,
            "progress_cb": progress_cb,
        }
    }
    return await enrichment_app.ainvoke(initial_state, config=config)
