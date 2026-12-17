import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.db import create_neo4j_driver, ensure_schema
from app.routers import artists, chat, enrich, graph
from app.services.catalog import get_catalog

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    driver = create_neo4j_driver()
    await driver.verify_connectivity()
    await ensure_schema(driver)
    # Warm up local catalog index once at startup
    get_catalog()
    app.state.neo4j_driver = driver
    logger.info("MusicKG v2 backend initialized.")
    try:
        yield
    finally:
        await driver.close()
        logger.info("MusicKG v2 Neo4j driver closed.")


app = FastAPI(
    title="MusicKG v2 API",
    description="Music Knowledge Graph & GraphRAG Discovery Platform",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(artists.router)
app.include_router(graph.router)
app.include_router(enrich.router)
app.include_router(chat.router)


@app.get("/health")
async def health(request: Request):
    await request.app.state.neo4j_driver.verify_connectivity()
    return {"status": "ok", "version": "2.0.0"}
