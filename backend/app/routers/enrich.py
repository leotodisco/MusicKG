import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.agents.enrichment import run_enrichment
from app.models.schemas import EnrichRequest
from app.services.graph_queries import get_artist_graph

router = APIRouter(prefix="/enrich", tags=["enrich"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("")
async def enrich_artist_sse(request: Request, payload: EnrichRequest):
    """Run LangGraph artist enrichment on demand and stream live progress via SSE."""
    target = (payload.canonical_id or payload.artist_name or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Provide either canonical_id or artist_name.")

    driver = request.app.state.neo4j_driver
    queue: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

    async def progress_cb(stage: str, message: str) -> None:
        await queue.put(("progress", {"stage": stage, "message": message}))

    async def _worker() -> None:
        try:
            result = await run_enrichment(
                driver=driver,
                query=target,
                force=payload.force,
                progress_cb=progress_cb,
            )
            if result.get("error"):
                await queue.put(("error", {"message": result["error"]}))
                return

            source_artist = result.get("source_artist") or {}
            cid = source_artist.get("canonical_id") or target
            graph = await get_artist_graph(driver, cid, depth=2)
            await queue.put(
                (
                    "complete",
                    {
                        "already_enriched": bool(result.get("already_enriched", False)),
                        "graph": graph.model_dump(),
                    },
                )
            )
        except Exception as exc:
            await queue.put(("error", {"message": str(exc)}))
        finally:
            await queue.put(None)

    async def event_stream() -> AsyncIterator[str]:
        task = asyncio.create_task(_worker())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield _sse(event_name, data)
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream")
