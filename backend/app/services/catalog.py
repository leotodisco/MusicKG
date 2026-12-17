import csv
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

from neo4j import AsyncDriver

from app.core.config import settings

logger = logging.getLogger(__name__)


def normalize_artist_name(name: str) -> str:
    """Normalize an artist name for deterministic deduplication (e.g. 'Jay-Z' == 'Jay Z')."""
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().strip()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_leading_the(normalized: str) -> str:
    """Strip a leading 'the ' article for secondary alias lookup."""
    if normalized.startswith("the ") and len(normalized) > 4:
        return normalized[4:].strip()
    return normalized


def build_spotify_url(spotify_id: Optional[str]) -> Optional[str]:
    if not spotify_id:
        return None
    return f"https://open.spotify.com/artist/{spotify_id}"


@dataclass(slots=True)
class CatalogArtist:
    canonical_id: str
    spotify_id: str
    name: str
    normalized_name: str
    genres: list[str] = field(default_factory=list)
    image_url: Optional[str] = None
    country: Optional[str] = None
    spotify_url: Optional[str] = None


class ArtistCatalog:
    """In-memory lookup index built from backend/artists.csv (101k+ Spotify artists)."""

    def __init__(self, csv_path: Path) -> None:
        self.csv_path = csv_path
        self.ordered: list[CatalogArtist] = []
        self.by_spotify_id: dict[str, CatalogArtist] = {}
        self.by_normalized: dict[str, CatalogArtist] = {}
        self.by_no_the: dict[str, CatalogArtist] = {}
        self._loaded = False

    def load(self) -> None:
        if self._loaded:
            return
        if not self.csv_path.exists():
            logger.warning("Catalog CSV not found at %s; starting with empty catalog.", self.csv_path)
            self._loaded = True
            return

        with self.csv_path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                name = (row.get("artist_name") or "").strip()
                spotify_id = (row.get("artist_id") or "").strip()
                if not name or not spotify_id:
                    continue

                if spotify_id in self.by_spotify_id:
                    continue

                norm = normalize_artist_name(name)
                if not norm:
                    continue

                raw_genres = (row.get("artist_genre") or "").strip()
                genres = [g.strip() for g in raw_genres.split(",") if g.strip()]
                image_url = (row.get("artist_img") or "").strip() or None
                country = (row.get("country") or "").strip() or None

                record = CatalogArtist(
                    canonical_id=f"sp:{spotify_id}",
                    spotify_id=spotify_id,
                    name=name,
                    normalized_name=norm,
                    genres=genres,
                    image_url=image_url,
                    country=country,
                    spotify_url=build_spotify_url(spotify_id),
                )
                self.ordered.append(record)
                self.by_spotify_id[spotify_id] = record
                self.by_normalized.setdefault(norm, record)
                self.by_no_the.setdefault(strip_leading_the(norm), record)

        self._loaded = True
        logger.info("Loaded %d artists from local catalog %s", len(self.ordered), self.csv_path.name)

    def lookup(self, name_or_id: str) -> Optional[CatalogArtist]:
        """Resolve an artist by canonical_id, spotify_id, or normalized name."""
        self.load()
        if not name_or_id:
            return None

        cleaned = name_or_id.strip()
        if cleaned.startswith("sp:"):
            cleaned_id = cleaned[3:]
            if cleaned_id in self.by_spotify_id:
                return self.by_spotify_id[cleaned_id]
        if cleaned in self.by_spotify_id:
            return self.by_spotify_id[cleaned]

        norm = normalize_artist_name(cleaned)
        if norm in self.by_normalized:
            return self.by_normalized[norm]

        no_the = strip_leading_the(norm)
        if no_the in self.by_no_the:
            return self.by_no_the[no_the]

        return None

    def top_artists(self, limit: int) -> list[CatalogArtist]:
        self.load()
        return self.ordered[:limit]


@lru_cache
def get_catalog() -> ArtistCatalog:
    catalog = ArtistCatalog(settings.catalog_path)
    catalog.load()
    return catalog


async def seed_catalog_to_neo4j(
    driver: AsyncDriver,
    limit: int = 15000,
    batch_size: int = 1000,
) -> int:
    """Bulk-upsert base catalog artists into Neo4j for instant autocomplete."""
    catalog = get_catalog()
    artists = catalog.top_artists(limit)
    if not artists:
        return 0

    query = """
    UNWIND $rows AS row
    MERGE (a:Artist {canonical_id: row.canonical_id})
    ON CREATE SET
        a.spotify_id = row.spotify_id,
        a.name = row.name,
        a.normalized_name = row.normalized_name,
        a.aliases = [row.name],
        a.genres = row.genres,
        a.country = row.country,
        a.image_url = row.image_url,
        a.spotify_url = row.spotify_url,
        a.enriched = false
    ON MATCH SET
        a.spotify_id = coalesce(a.spotify_id, row.spotify_id),
        a.genres = CASE WHEN size(coalesce(a.genres, [])) = 0 THEN row.genres ELSE a.genres END,
        a.country = coalesce(a.country, row.country),
        a.image_url = coalesce(a.image_url, row.image_url),
        a.spotify_url = coalesce(a.spotify_url, row.spotify_url)
    """

    inserted = 0
    async with driver.session() as session:
        for idx in range(0, len(artists), batch_size):
            chunk = artists[idx : idx + batch_size]
            rows = [
                {
                    "canonical_id": item.canonical_id,
                    "spotify_id": item.spotify_id,
                    "name": item.name,
                    "normalized_name": item.normalized_name,
                    "genres": item.genres,
                    "country": item.country,
                    "image_url": item.image_url,
                    "spotify_url": item.spotify_url,
                }
                for item in chunk
            ]
            await session.run(query, rows=rows)
            inserted += len(rows)

    logger.info("Seeded %d catalog artists into Neo4j.", inserted)
    return inserted
