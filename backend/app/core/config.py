from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Neo4j
    NEO4J_URI: str = "neo4j://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = ""

    # Spotify
    SPOTIFY_CLIENT_ID: str = ""
    SPOTIFY_CLIENT_SECRET: str = ""

    # LLM (DeepSeek via OpenAI-compatible interface)
    OPENAI_API_KEY: str = ""
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-flash"

    # Embeddings
    EMBEDDING_PROVIDER: Literal["local", "openai"] = "local"
    EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_DIMENSIONS: int = 384

    # Data & API
    CATALOG_CSV_PATH: str = str(BACKEND_DIR / "artists.csv")
    CORS_ORIGINS: list[str] = ["*"]

    @property
    def llm_api_key(self) -> str:
        """Return the configured DeepSeek/OpenAI API key."""
        return self.DEEPSEEK_API_KEY or self.OPENAI_API_KEY

    @property
    def catalog_path(self) -> Path:
        """Resolve the artists CSV path relative to backend directory if needed."""
        path = Path(self.CATALOG_CSV_PATH)
        if not path.is_absolute():
            return BACKEND_DIR / path
        return path


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
