import asyncio
import logging
from functools import lru_cache
from typing import Protocol

from openai import AsyncOpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers."""

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document passages."""
        ...

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
        ...


class FastEmbedProvider:
    """Local ONNX embedding provider using fastembed (zero API cost)."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            logger.info("Loading local FastEmbed model: %s", self.model_name)
            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def _format_passage(self, text: str) -> str:
        if "e5" in self.model_name.lower() and not text.startswith("passage: "):
            return f"passage: {text}"
        return text

    def _format_query(self, text: str) -> str:
        if "e5" in self.model_name.lower() and not text.startswith("query: "):
            return f"query: {text}"
        return text

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        model = self._get_model()
        return [vec.tolist() for vec in model.embed(texts)]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        formatted = [self._format_passage(t) for t in texts]
        return await asyncio.to_thread(self._embed_sync, formatted)

    async def embed_query(self, text: str) -> list[float]:
        formatted = [self._format_query(text)]
        vectors = await asyncio.to_thread(self._embed_sync, formatted)
        return vectors[0]


class OpenAIEmbeddingProvider:
    """Optional remote OpenAI embedding provider."""

    def __init__(self, api_key: str, model_name: str) -> None:
        self.client = AsyncOpenAI(api_key=api_key)
        self.model_name = model_name

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = await self.client.embeddings.create(model=self.model_name, input=texts)
        return [item.embedding for item in resp.data]

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_documents([text])
        return vectors[0]


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """Return the configured embedding provider singleton."""
    if settings.EMBEDDING_PROVIDER == "openai":
        return OpenAIEmbeddingProvider(
            api_key=settings.OPENAI_API_KEY,
            model_name=settings.EMBEDDING_MODEL,
        )
    return FastEmbedProvider(model_name=settings.EMBEDDING_MODEL)
