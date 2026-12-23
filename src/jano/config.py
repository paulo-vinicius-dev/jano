from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class DatabaseSettings(BaseSettings):
    """Conexão com o PostgreSQL do JANO (ADR-025).

    Lê as mesmas variáveis ``POSTGRES_*`` que o ``compose.yaml`` usa, do ambiente ou do
    ``.env``. Fica separada de :class:`Settings` para a migração rodar sem a chave do
    OpenRouter.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    postgres_user: str = "jano"
    postgres_password: SecretStr | None = None
    postgres_db: str = "jano"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433

    @property
    def database_url(self) -> URL:
        if self.postgres_password is None:
            raise ValueError("defina POSTGRES_PASSWORD no ambiente ou no .env")
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


class Settings(DatabaseSettings):
    """Configuração lida do ambiente e do arquivo ``.env`` (fora do git)."""

    openrouter_api_key: SecretStr
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
