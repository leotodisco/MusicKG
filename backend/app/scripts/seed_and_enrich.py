import argparse
import asyncio
import logging

from app.agents.enrichment import run_enrichment
from app.core.db import create_neo4j_driver, ensure_schema
from app.services.catalog import get_catalog, seed_catalog_to_neo4j

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def run_pipeline(catalog_limit: int, enrich_limit: int, force: bool) -> None:
    driver = create_neo4j_driver()
    try:
        await driver.verify_connectivity()
        await ensure_schema(driver)

        if catalog_limit > 0:
            seeded = await seed_catalog_to_neo4j(driver, limit=catalog_limit)
            logger.info("Catalog seed complete: %d artists upserted.", seeded)

        if enrich_limit > 0:
            catalog = get_catalog()
            targets = catalog.top_artists(enrich_limit)
            logger.info("Starting batch enrichment for %d artists...", len(targets))

            succeeded = 0
            skipped = 0
            failed = 0

            for idx, artist in enumerate(targets, start=1):
                logger.info("[%d/%d] Processing %s (%s)", idx, len(targets), artist.name, artist.canonical_id)
                result = await run_enrichment(driver, artist.canonical_id, force=force)
                if result.get("error"):
                    logger.warning("Skipped %s: %s", artist.name, result["error"])
                    failed += 1
                elif result.get("already_enriched"):
                    logger.info("Already enriched: %s", artist.name)
                    skipped += 1
                else:
                    edges = result.get("resolved_edges") or []
                    logger.info("Enriched %s (%d relations)", artist.name, len(edges))
                    succeeded += 1
                    await asyncio.sleep(0.5)

            logger.info(
                "Batch enrichment finished: %d enriched, %d skipped, %d failed.",
                succeeded,
                skipped,
                failed,
            )
    finally:
        await driver.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed MusicKG catalog and batch-enrich top artists.")
    parser.add_argument("--catalog-limit", type=int, default=15000, help="Number of CSV artists to seed as base nodes.")
    parser.add_argument("--enrich-limit", type=int, default=50, help="Number of top artists to enrich with AI.")
    parser.add_argument("--force", action="store_true", help="Re-enrich artists even if already enriched.")
    args = parser.parse_args()

    asyncio.run(run_pipeline(args.catalog_limit, args.enrich_limit, args.force))


if __name__ == "__main__":
    main()
