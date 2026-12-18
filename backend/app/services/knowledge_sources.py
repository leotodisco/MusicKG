import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "MusicKG/2.0 (https://github.com/leopoldotodisco/MusicKG; music-kg-bot)"

MUSIC_KEYWORDS = (
    "musician",
    "singer",
    "rapper",
    "songwriter",
    "record producer",
    "dj",
    "composer",
    "band",
    "musical group",
    "rock group",
    "pop group",
    "hip hop",
    "jazz",
    "guitarist",
    "vocalist",
    "pianist",
    "drummer",
    "duo",
)

MUSIC_QIDS = {
    "Q215380",   # musical group
    "Q2088357",  # musical ensemble
    "Q5741069",  # rock band
    "Q639669",   # musician
    "Q177220",   # singer
    "Q2252262",  # rapper
    "Q753110",   # songwriter
    "Q488205",   # singer-songwriter
    "Q183945",   # record producer
    "Q130857",   # disc jockey
    "Q36834",    # composer
    "Q855091",   # guitarist
    "Q386854",   # drummer
    "Q486748",   # pianist
}

RELEVANT_SECTION_PATTERN = re.compile(
    r"(influenc|artistry|musical\s+style|style|legacy|career|collaborat|origins|background|reception)",
    re.IGNORECASE,
)

WIKI_HEADING_PATTERN = re.compile(r"^(={2,4})\s*(.+?)\s*\1\s*$", re.MULTILINE)


@dataclass(slots=True)
class KnowledgeSourceBundle:
    """Structured + unstructured knowledge fetched for a musical artist."""

    wikipedia_title: Optional[str] = None
    wikipedia_url: Optional[str] = None
    wikidata_id: Optional[str] = None
    wikidata_influenced_by: list[str] = field(default_factory=list)
    wikipedia_excerpt: str = ""


async def _get_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    params: dict,
    retries: int = 3,
) -> dict:
    """GET JSON from Wikimedia APIs with polite 429 backoff handling."""
    delay = 1.0
    for attempt in range(retries + 1):
        resp = await client.get(url, params=params)
        if resp.status_code == 429 and attempt < retries:
            retry_after = resp.headers.get("Retry-After")
            wait_s = float(retry_after) if retry_after and retry_after.isdigit() else delay
            wait_s = min(max(wait_s, 1.0), 8.0)
            logger.warning("Wikimedia 429 rate limit on %s; retrying in %.1fs", url, wait_s)
            await asyncio.sleep(wait_s)
            delay *= 2.0
            continue
        resp.raise_for_status()
        return resp.json()
    return {}


def _extract_claim_qids(claims: dict, prop: str) -> list[str]:
    qids: list[str] = []
    for claim in claims.get(prop, []):
        mainsnak = claim.get("mainsnak", {})
        datavalue = mainsnak.get("datavalue", {})
        value = datavalue.get("value")
        if isinstance(value, dict) and "id" in value:
            qids.append(value["id"])
    return qids


async def _fetch_wikidata_labels(client: httpx.AsyncClient, qids: list[str]) -> dict[str, str]:
    if not qids:
        return {}
    data = await _get_json_with_retry(
        client,
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "ids": "|".join(qids[:40]),
            "props": "labels",
            "languages": "en",
            "format": "json",
        },
    )
    entities = data.get("entities", {})
    labels: dict[str, str] = {}
    for qid, entity in entities.items():
        label = entity.get("labels", {}).get("en", {}).get("value")
        if label:
            labels[qid] = label
    return labels


async def resolve_via_wikidata(
    client: httpx.AsyncClient,
    artist_name: str,
) -> tuple[Optional[str], Optional[str], list[str]]:
    """
    Resolve an artist via Wikidata, returning:
    (wikidata_qid, enwiki_title, influenced_by_names_from_P737).
    """
    try:
        search_data = await _get_json_with_retry(
            client,
            WIKIDATA_API,
            {
                "action": "wbsearchentities",
                "search": artist_name,
                "language": "en",
                "type": "item",
                "limit": 8,
                "format": "json",
            },
        )
        candidates = search_data.get("search", [])
    except Exception as exc:
        logger.warning("Wikidata search error for '%s': %s", artist_name, exc)
        return None, None, []

    if not candidates:
        return None, None, []

    candidate_ids = [c["id"] for c in candidates if "id" in c]
    if not candidate_ids:
        return None, None, []

    try:
        ent_data = await _get_json_with_retry(
            client,
            WIKIDATA_API,
            {
                "action": "wbgetentities",
                "ids": "|".join(candidate_ids),
                "props": "claims|sitelinks|descriptions",
                "languages": "en",
                "format": "json",
            },
        )
        entities = ent_data.get("entities", {})
    except Exception as exc:
        logger.warning("Wikidata wbgetentities error for '%s': %s", artist_name, exc)
        return None, None, []

    best_qid: Optional[str] = None
    best_score = -1
    best_enwiki: Optional[str] = None
    best_p737: list[str] = []

    for c in candidates:
        qid = c.get("id")
        entity = entities.get(qid, {})
        claims = entity.get("claims", {})
        desc = (c.get("description") or "").lower()
        enwiki = entity.get("sitelinks", {}).get("enwiki", {}).get("title")
        if not enwiki:
            continue

        instance_of = set(_extract_claim_qids(claims, "P31"))
        occupations = set(_extract_claim_qids(claims, "P106"))
        all_qids = instance_of | occupations

        score = 0
        if all_qids & MUSIC_QIDS:
            score += 5
        if any(kw in desc for kw in MUSIC_KEYWORDS):
            score += 3
        if "P1902" in claims:
            score += 10
        if "P737" in claims:
            score += 2
        if (c.get("label") or "").lower() == artist_name.lower():
            score += 2

        if score > best_score:
            best_score = score
            best_qid = qid
            best_enwiki = enwiki
            best_p737 = _extract_claim_qids(claims, "P737")

    if best_score < 2:
        return None, None, []

    influenced_names: list[str] = []
    if best_p737:
        try:
            labels = await _fetch_wikidata_labels(client, best_p737)
            influenced_names = [labels[q] for q in best_p737 if q in labels]
        except Exception as exc:
            logger.warning("Failed fetching Wikidata P737 labels: %s", exc)

    return best_qid, best_enwiki, influenced_names


def _clean_snippet(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


async def _find_wikipedia_title_fallback(
    client: httpx.AsyncClient,
    artist_name: str,
) -> Optional[str]:
    # 1. Probe exact disambiguated titles in ONE batch call first
    candidate_titles = [
        f"{artist_name} (band)",
        f"{artist_name} (musician)",
        f"{artist_name} (singer)",
        f"{artist_name} (rapper)",
        artist_name,
    ]
    try:
        probe = await _get_json_with_retry(
            client,
            WIKIPEDIA_API,
            {
                "action": "query",
                "titles": "|".join(candidate_titles),
                "prop": "extracts",
                "exintro": 1,
                "explaintext": 1,
                "redirects": 1,
                "format": "json",
            },
        )
        pages = list((probe.get("query", {}).get("pages", {}) or {}).values())
        # Preserve priority order from candidate_titles
        by_lower = {
            (p.get("title") or "").lower(): p
            for p in pages
            if "missing" not in p and (p.get("extract") or "").strip()
        }
        for title in candidate_titles:
            page = by_lower.get(title.lower())
            if page:
                intro_lower = (page.get("extract") or "").lower()[:600]
                if any(kw in intro_lower for kw in MUSIC_KEYWORDS):
                    return page["title"]
        for page in pages:
            if "missing" not in page and (page.get("extract") or "").strip():
                intro_lower = (page.get("extract") or "").lower()[:600]
                if any(kw in intro_lower for kw in MUSIC_KEYWORDS):
                    return page["title"]
    except Exception:
        pass

    # 2. Fallback to Wikipedia search
    for query in (f"{artist_name} band", f"{artist_name} musician", artist_name):
        try:
            data = await _get_json_with_retry(
                client,
                WIKIPEDIA_API,
                {
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": 5,
                    "format": "json",
                },
            )
            hits = data.get("query", {}).get("search", [])
            for hit in hits:
                snippet = _clean_snippet(hit.get("snippet", "")).lower()
                title = hit.get("title", "")
                if any(kw in snippet or kw in title.lower() for kw in MUSIC_KEYWORDS):
                    return title
        except Exception:
            continue
    return None


def parse_relevant_sections_from_extract(full_text: str, max_chars: int = 12000) -> str:
    """Split a Wikipedia plain-text extract into sections and keep only musical-lineage sections."""
    if not full_text.strip():
        return ""

    matches = list(WIKI_HEADING_PATTERN.finditer(full_text))
    if not matches:
        return full_text[:max_chars]

    chunks: list[str] = []
    intro = full_text[: matches[0].start()].strip()
    if intro:
        chunks.append(f"## Intro\n{intro}")

    for idx, match in enumerate(matches):
        heading = match.group(2).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(full_text)
        body = full_text[start:end].strip()
        if body and RELEVANT_SECTION_PATTERN.search(heading):
            chunks.append(f"## {heading}\n{body}")

    # If no headings matched (rare), include first sections up to max_chars
    if len(chunks) <= 1:
        return full_text[:max_chars]

    combined = "\n\n".join(chunks)
    return combined[:max_chars]


async def fetch_targeted_wikipedia_text(
    client: httpx.AsyncClient,
    title: str,
    max_chars: int = 12000,
) -> str:
    """Fetch full plain-text Wikipedia article in ONE HTTP call and keep only relevant sections."""
    try:
        data = await _get_json_with_retry(
            client,
            WIKIPEDIA_API,
            {
                "action": "query",
                "titles": title,
                "prop": "extracts",
                "explaintext": 1,
                "redirects": 1,
                "format": "json",
            },
        )
        pages = data.get("query", {}).get("pages", {})
        for page in pages.values():
            extract = (page.get("extract") or "").strip()
            if extract:
                return parse_relevant_sections_from_extract(extract, max_chars=max_chars)
    except Exception as exc:
        logger.warning("Failed fetching Wikipedia extract for '%s': %s", title, exc)
    return ""


async def gather_artist_sources(artist_name: str) -> KnowledgeSourceBundle:
    """Gather Wikidata P737 influences and targeted Wikipedia sections for an artist."""
    async with httpx.AsyncClient(
        timeout=15.0,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        qid, wiki_title, wd_influences = await resolve_via_wikidata(client, artist_name)
        if not wiki_title:
            wiki_title = await _find_wikipedia_title_fallback(client, artist_name)

        excerpt = ""
        wiki_url = None
        if wiki_title:
            wiki_url = f"https://en.wikipedia.org/wiki/{wiki_title.replace(' ', '_')}"
            excerpt = await fetch_targeted_wikipedia_text(client, wiki_title)

        return KnowledgeSourceBundle(
            wikipedia_title=wiki_title,
            wikipedia_url=wiki_url,
            wikidata_id=qid,
            wikidata_influenced_by=wd_influences,
            wikipedia_excerpt=excerpt,
        )
