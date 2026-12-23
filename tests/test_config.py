import pytest
from pydantic import SecretStr

from jano.config import DatabaseSettings, Settings


def test_url_do_banco_vem_das_variaveis_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_USER", "usuario")
    monkeypatch.setenv("POSTGRES_PASSWORD", "s3nh@:/x")
    monkeypatch.setenv("POSTGRES_DB", "base")
    monkeypatch.setenv("POSTGRES_HOST", "banco")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    url = DatabaseSettings(_env_file=None).database_url
    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.password, url.host, url.port, url.database) == (
        "usuario",
        "s3nh@:/x",
        "banco",
        5432,
        "base",
    )


def test_senha_nao_aparece_na_url_impressa() -> None:
    settings = DatabaseSettings(_env_file=None, postgres_password=SecretStr("segredo-123"))
    assert "segredo-123" not in str(settings.database_url)
    assert "segredo-123" not in repr(settings)


def test_sem_senha_a_url_falha_com_mensagem_clara(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    settings = DatabaseSettings(_env_file=None)
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        _ = settings.database_url


def test_settings_funciona_sem_o_banco_configurado(monkeypatch: pytest.MonkeyPatch) -> None:
    # A medição de custo (#6) usa Settings e não precisa do banco.
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-falsa")
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    settings = Settings(_env_file=None)
    assert settings.postgres_port == 5433
    assert settings.postgres_password is None


def test_url_do_openrouter_aponta_para_a_ponte_por_configuracao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-falsa")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "http://ponte-llm:8080/api/v1")
    assert Settings(_env_file=None).openrouter_base_url == "http://ponte-llm:8080/api/v1"
