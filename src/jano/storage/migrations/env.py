"""Ambiente do Alembic: a URL do banco vem do ``DatabaseSettings``, nunca do ``alembic.ini``."""

from logging.config import fileConfig

from alembic import context

from jano.config import DatabaseSettings
from jano.storage.db import criar_engine, metadata

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def rodar_offline() -> None:
    url = DatabaseSettings().database_url.render_as_string(hide_password=False)
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def rodar_online() -> None:
    engine = criar_engine()
    with engine.connect() as conexao:
        context.configure(connection=conexao, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    rodar_offline()
else:
    rodar_online()
