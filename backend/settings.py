from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    NEO4J_URI: str
    NEO4J_USER: str
    NEO4J_PASSWORD: str

    SPOTIFY_CLIENT_ID: str
    SPOTIFY_CLIENT_SECRET: str
    
    OPENAI_API_KEY: str = ""

settings = Settings()