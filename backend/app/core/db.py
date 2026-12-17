import logging
from neo4j import AsyncDriver, AsyncGraphDatabase

from app.core.config import settings

logger = logging.getLogger(__name__)


def create_neo4j_driver() -> AsyncDriver:
    """Create an asynchronous Neo4j driver instance."""
    return AsyncGraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )


async def ensure_schema(driver: AsyncDriver) -> None:
    """Ensure required Neo4j constraints, full-text indexes, and vector index exist."""
    statements = [
        "CREATE CONSTRAINT artist_canonical_id_unique IF NOT EXISTS FOR (a:Artist) REQUIRE a.canonical_id IS UNIQUE",
        "CREATE INDEX artist_spotify_id_idx IF NOT EXISTS FOR (a:Artist) ON (a.spotify_id)",
        "CREATE INDEX artist_normalized_name_idx IF NOT EXISTS FOR (a:Artist) ON (a.normalized_name)",
        "CREATE INDEX artist_enriched_idx IF NOT EXISTS FOR (a:Artist) ON (a.enriched)",
        """
        CREATE FULLTEXT INDEX artist_name_ft IF NOT EXISTS
        FOR (a:Artist) ON EACH [a.name, a.normalized_name]
        """,
        f"""
        CREATE VECTOR INDEX artist_embedding_idx IF NOT EXISTS
        FOR (a:Artist) ON (a.embedding)
        OPTIONS {{
            indexConfig: {{
                `vector.dimensions`: {settings.EMBEDDING_DIMENSIONS},
                `vector.similarity_function`: 'cosine'
            }}
        }}
        """,
    ]

    async with driver.session() as session:
        for stmt in statements:
            try:
                await session.run(stmt)
            except Exception as exc:
                logger.warning("Schema statement warning: %s (%s)", stmt.strip().splitlines()[0], exc)
