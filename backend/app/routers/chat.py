import json
from typing import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.agents.graphrag import run_graphrag_retrieval, stream_graphrag_answer
from app.models.schemas import ChatRequest

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("")
async def graphrag_chat_sse(request: Request, payload: ChatRequest):
    """Stream Hybrid GraphRAG retrieval highlight + DeepSeek answer via SSE."""
    driver = request.app.state.neo4j_driver

    async def event_stream() -> AsyncIterator[str]:
        try:
            yield _sse("status", {"message": "Analyzing query & searching Knowledge Graph..."})
            retrieval = await run_graphrag_retrieval(
                driver=driver,
                query=payload.query,
                active_artist_id=payload.active_artist_id,
            )

            highlight = retrieval.get("highlight")
            if highlight:
                yield _sse("highlight", highlight)

            yield _sse("status", {"message": "Synthesizing answer..."})
            context_text = retrieval.get("context_text", "")
            async for token in stream_graphrag_answer(
                query=payload.query,
                context_text=context_text,
                history=payload.history,
            ):
                yield _sse("token", {"text": token})

            yield _sse("done", {})
        except Exception as exc:
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(event_stream(), media_type="text/event-stream")
