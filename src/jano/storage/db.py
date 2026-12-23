"""Acesso ao PostgreSQL do JANO (SQLAlchemy 2 + psycopg 3; ADR-025)."""

from sqlalchemy import Engine, MetaData, create_engine

from jano.config import DatabaseSettings

# Metadados das tabelas do JANO. As tabelas de execução entram na S6 (B19); o Alembic
# usa estes metadados para gerar as migrações.
metadata = MetaData()


def criar_engine(settings: DatabaseSettings | None = None) -> Engine:
    """Cria o engine do banco a partir das variáveis ``POSTGRES_*``."""
    settings = settings or DatabaseSettings()
    return create_engine(settings.database_url, pool_pre_ping=True)
