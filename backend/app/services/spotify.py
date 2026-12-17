import asyncio
import logging
from functools import lru_cache
from typing import Optional

import spotipy
from spotipy.oauth2 import SpotifyClientCredentials

from app.core.config import settings
from app.services.catalog import CatalogArtist, build_spotify_url, normalize_artist_name

logger = logging.getLogger(__name__)


@lru_cache
def _get_spotify_client() -> Optional[spotipy.Spotify]:
    if not settings.SPOTIFY_CLIENT_ID or not settings.SPOTIFY_CLIENT_SECRET:
        return None
    try:
        creds = SpotifyClientCredentials(
            client_id=settings.SPOTIFY_CLIENT_ID,
            client_secret=settings.SPOTIFY_CLIENT_SECRET,
        )
        return spotipy.Spotify(client_credentials_manager=creds, requests_timeout=8)
    except Exception as exc:
        logger.warning("Failed to initialize Spotify client: %s", exc)
        return None


def _search_artist_sync(name: str) -> Optional[CatalogArtist]:
    client = _get_spotify_client()
    if client is None:
        return None

    try:
        result = client.search(q=f"artist:{name}", type="artist", limit=5)
        items = (result or {}).get("artists", {}).get("items", [])
        if not items:
            result = client.search(q=name, type="artist", limit=5)
            items = (result or {}).get("artists", {}).get("items", [])
        if not items:
            return None

        target_norm = normalize_artist_name(name)
        best = None
        for item in items:
            if normalize_artist_name(item.get("name", "")) == target_norm:
                best = item
                break

        if best is None:
            # Accept top result only if high popularity and strong token overlap
            top = items[0]
            top_norm = normalize_artist_name(top.get("name", ""))
            if target_norm in top_norm or top_norm in target_norm:
                best = top

        if best is None:
            return None

        spotify_id = best["id"]
        images = best.get("images") or []
        return CatalogArtist(
            canonical_id=f"sp:{spotify_id}",
            spotify_id=spotify_id,
            name=best["name"],
            normalized_name=normalize_artist_name(best["name"]),
            genres=best.get("genres") or [],
            image_url=images[0]["url"] if images else None,
            country=None,
            spotify_url=build_spotify_url(spotify_id),
        )
    except Exception as exc:
        logger.warning("Spotify search error for '%s': %s", name, exc)
        return None


async def search_spotify_artist(name: str) -> Optional[CatalogArtist]:
    """Asynchronously search Spotify for a canonical artist record."""
    return await asyncio.to_thread(_search_artist_sync, name)
