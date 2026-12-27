from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Branding
    app_name: str = "NelKural"
    app_caption: str = "The voice of Paddy"

    # OpenAI-only backend (no Ollama)
    openai_api_key: str = ""
    openai_chat_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"

    # Target TNAU source
    tnau_schemes_url: str = (
        "https://agritech.tnau.ac.in/expert_system/paddy/Schemes.html#cs"
    )

    # Neo4j
    neo4j_uri: str = ""
    neo4j_username: str = "neo4j"
    neo4j_password: str = ""

    # Storage paths
    raw_html_path: str = "data/raw/tnau_paddy_schemes.html"
    faiss_index_dir: str = "data/faiss_index"

    # Tracing
    langsmith_tracing: bool = False
    langsmith_project: str = "nelkural-tn-paddy-rag"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
