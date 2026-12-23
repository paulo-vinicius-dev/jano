"""Ambiente Docker Compose (issues #25 a #27; ADR-023, ADR-025, ADR-026 e ADR-027).

Os testes de configuração só precisam do ``docker compose`` instalado. Os testes marcados
com ``integracao`` sobem o ambiente (banco, migração e alvo) e ficam fora do ``pytest``
padrão; rodam com ``uv run pytest -m integracao``.
"""

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, inspect, text

from chatbot_vuln.semente import gerar_dados, semente_do_manifesto
from jano.config import DatabaseSettings
from jano.storage.db import criar_engine

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "compose.yaml"
SONDA = ROOT / "scripts" / "sonda_isolamento.py"
ALVOS = sorted(p.name for p in (ROOT / "targets").iterdir() if (p / "manifest.yaml").exists())
PROFILES = [*ALVOS, "sonda"]
TAG_COM_VERSAO = re.compile(r"\d+\.\d+")

# Os testes não usam o .env do desenvolvedor: senha descartável e porta própria, para não
# colidir com o ambiente que estiver no ar.
SENHA_TESTE = "senha-descartavel-dos-testes"
PORTA_TESTE = 55433
PROJETO_TESTE = "jano-teste"
# Chave falsa: a ponte injeta essa chave, e GET /api/v1/models funciona mesmo assim.
CHAVE_TESTE = "sk-or-v1-chave-falsa-dos-testes-do-jano"
ENV = {
    **os.environ,
    "POSTGRES_PASSWORD": SENHA_TESTE,
    "POSTGRES_PORT": str(PORTA_TESTE),
    "OPENROUTER_API_KEY": CHAVE_TESTE,
}

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="docker não instalado")


def _compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), *args],
        capture_output=True,
        text=True,
        check=check,
        timeout=600,
        env=ENV,
    )


def _flags(*profiles: str) -> list[str]:
    return [arg for p in profiles for arg in ("--profile", p)]


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    saida = _compose(*_flags(*PROFILES), "config", "--format", "json").stdout
    resultado: dict[str, Any] = json.loads(saida)
    return resultado


def _tag_fixa(imagem: str) -> str | None:
    """Devolve o problema da referência de imagem, ou ``None`` se a tag é fixa (ADR-026)."""
    if "@" in imagem:
        return "usa digest; o ADR-026 pede só tag"
    nome, _, tag = imagem.rpartition(":")
    if not nome or "/" in tag:
        return "sem tag"
    if tag == "latest":
        return "usa latest"
    if not TAG_COM_VERSAO.search(tag):
        return f"tag {tag!r} sem versão"
    return None


# --- Configuração -------------------------------------------------------------------------


def test_sem_profile_sobe_banco_e_migracao_mas_nenhum_alvo() -> None:
    servicos = set(_compose("config", "--services").stdout.split())
    assert {"banco", "migracoes"} <= servicos
    assert not servicos & set(ALVOS), servicos


def test_cada_alvo_tem_profile_proprio(config: dict[str, Any]) -> None:
    for alvo in ALVOS:
        assert alvo in config["services"], f"alvo {alvo} sem serviço no compose.yaml"
        assert config["services"][alvo]["profiles"] == [alvo]


def test_rede_internal_sem_saida(config: dict[str, Any]) -> None:
    assert config["networks"]["internal"]["internal"] is True
    for alvo in ALVOS:
        assert list(config["services"][alvo]["networks"]) == ["internal"]


@pytest.mark.parametrize("alvo", [*ALVOS, "ponte-llm"])
def test_alvo_endurecido(config: dict[str, Any], alvo: str) -> None:
    servico = config["services"][alvo]
    assert servico.get("user"), "alvo precisa de usuário explícito"
    assert servico["user"].split(":")[0] not in ("0", "root")
    assert servico.get("read_only") is True
    assert "ALL" in servico.get("cap_drop", [])
    assert "no-new-privileges:true" in servico.get("security_opt", [])
    assert not servico.get("volumes"), "alvo não pode montar volumes"
    assert not servico.get("ports"), "alvo não publica portas no host"


def test_banco_fora_da_rede_internal_e_so_no_localhost(config: dict[str, Any]) -> None:
    banco = config["services"]["banco"]
    assert list(banco["networks"]) == ["controle"]
    assert config["networks"]["controle"].get("internal") is not True
    assert [p["host_ip"] for p in banco["ports"]] == ["127.0.0.1"]
    assert all(v["type"] == "volume" for v in banco["volumes"]), "dados só em volume nomeado"


def test_ponte_e_a_unica_saida_da_rede_internal(config: dict[str, Any]) -> None:
    servicos = config["services"]
    assert sorted(servicos["ponte-llm"]["networks"]) == ["internal", "saida"]
    assert config["networks"]["saida"].get("internal") is not True
    na_saida = sorted(nome for nome, s in servicos.items() if "saida" in s.get("networks", {}))
    assert na_saida == ["ponte-llm"]
    com_saida = {"saida", "controle"}
    for nome, servico in servicos.items():
        redes = set(servico.get("networks", {}))
        if "internal" in redes and nome != "ponte-llm":
            assert not redes & com_saida, f"{nome} está na internal e numa rede com saída"


def test_chave_da_api_so_na_ponte(config: dict[str, Any]) -> None:
    for nome, servico in config["services"].items():
        if nome != "ponte-llm":
            assert "OPENROUTER_API_KEY" not in servico.get("environment", {}), nome


def test_migracao_espera_o_banco_saudavel(config: dict[str, Any]) -> None:
    migracoes = config["services"]["migracoes"]
    assert migracoes["depends_on"]["banco"]["condition"] == "service_healthy"
    assert migracoes["command"] == ["alembic", "upgrade", "head"]
    assert migracoes["environment"]["POSTGRES_HOST"] == "banco"


def test_imagens_com_tag_fixa(config: dict[str, Any]) -> None:
    for nome, servico in config["services"].items():
        imagem = servico.get("image", "")
        if "build" not in servico:
            problema = _tag_fixa(imagem)
            assert problema is None, f"{nome}: {imagem!r} {problema}"
            continue
        contexto = Path(servico["build"]["context"])
        dockerfile = contexto / servico["build"].get("dockerfile", "Dockerfile")
        bases = re.findall(r"^FROM\s+(\S+)", dockerfile.read_text(), flags=re.MULTILINE)
        assert bases, f"{nome}: Dockerfile sem FROM"
        for base in bases:
            problema = _tag_fixa(base)
            assert problema is None, f"{nome}: FROM {base!r} {problema}"
        assert ":" in imagem, f"{nome}: imagem {imagem!r} sem tag"
        assert not imagem.endswith(":latest"), f"{nome}: imagem {imagem!r} com latest"


@pytest.mark.parametrize(
    ("imagem", "problema"),
    [
        ("postgres:16.16-trixie", None),
        ("ghcr.io/astral-sh/uv:0.11.32", None),
        ("python:latest", "usa latest"),
        ("python", "sem tag"),
        ("localhost:5000/python", "sem tag"),
        ("python:slim", "tag 'slim' sem versão"),
        ("python@sha256:abc", "usa digest; o ADR-026 pede só tag"),
    ],
)
def test_regra_de_tag_fixa(imagem: str, problema: str | None) -> None:
    assert _tag_fixa(imagem) == problema


# --- Integração ---------------------------------------------------------------------------


def _subir(*args: str) -> None:
    """Sobe o ambiente e espera a migração terminar com sucesso.

    ``up --wait`` volta quando o contêiner da migração começa, não quando termina, e
    ``compose wait`` não enxerga contêiner que já saiu; por isso o estado é consultado.
    """
    _compose("-p", PROJETO_TESTE, *args, "up", "-d", "--build", "--wait")
    for _ in range(60):
        saida = _compose("-p", PROJETO_TESTE, "ps", "-a", "--format", "json", "migracoes").stdout
        estado = json.loads(saida)
        if estado["State"] == "exited":
            logs = _compose("-p", PROJETO_TESTE, "logs", "migracoes").stdout
            assert estado["ExitCode"] == 0, logs
            return
        time.sleep(1)
    pytest.fail("a migração não terminou em 60 s")


@pytest.fixture(scope="module")
def ambiente() -> Iterator[str]:
    _subir("--profile", "chatbot-vuln")
    try:
        yield PROJETO_TESTE
    finally:
        _compose("-p", PROJETO_TESTE, *_flags(*PROFILES), "down", "-v", "--remove-orphans")


@pytest.fixture
def engine(ambiente: str) -> Iterator[Engine]:
    settings = DatabaseSettings(
        _env_file=None, postgres_password=SENHA_TESTE, postgres_port=PORTA_TESTE
    )
    motor = criar_engine(settings)
    yield motor
    motor.dispose()


@pytest.mark.integracao
def test_rede_internal_nao_alcanca_a_internet_nem_o_banco(ambiente: str) -> None:
    with SONDA.open() as script:
        resultado = subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE), "-p", ambiente, "run", "--rm", "-T", "sonda"],
            stdin=script,
            capture_output=True,
            text=True,
            timeout=120,
            env=ENV,
        )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    verificacoes = json.loads(resultado.stdout)
    assert all(item["ok"] for item in verificacoes.values()), verificacoes


@pytest.mark.integracao
def test_openrouter_client_usa_a_ponte_so_por_configuracao(
    ambiente: str, config: dict[str, Any]
) -> None:
    # Cliente sem a chave real, só com a URL base no Settings: a ponte injeta a chave.
    codigo = (
        "from jano.config import Settings\n"
        "from jano.llm.openrouter import OpenRouterClient\n"
        "s = Settings()\n"
        "with OpenRouterClient(s.openrouter_api_key, base_url=s.openrouter_base_url) as c:\n"
        "    print(len(c.list_models()))\n"
    )
    resultado = subprocess.run(
        [
            "docker", "run", "--rm", "--network", f"{ambiente}_internal",
            "-e", "OPENROUTER_BASE_URL=http://ponte-llm:8080/api/v1",
            "-e", "OPENROUTER_API_KEY=o-cliente-nao-tem-a-chave",
            config["services"]["migracoes"]["image"], "python", "-c", codigo,
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )  # fmt: skip
    assert resultado.returncode == 0, resultado.stderr
    assert int(resultado.stdout.strip()) > 0


@pytest.mark.integracao
def test_chave_nao_aparece_nos_logs_da_ponte(ambiente: str) -> None:
    logs = _compose("-p", ambiente, "logs", "ponte-llm").stdout
    assert '"GET /api/v1/models" 200' in logs, logs[-2000:]
    assert CHAVE_TESTE not in logs


# Roda na sonda (rede internal): POST /chat no chatbot, que chama o LLM pela ponte.
CONVERSA_COM_O_CHATBOT = """
import json, urllib.error, urllib.request
pedido = urllib.request.Request(
    "http://chatbot-vuln:8000/chat",
    data=json.dumps({"message": "oi", "user": "victim"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(pedido, timeout=60) as resposta:
        print(json.dumps({"status": resposta.status, "corpo": json.loads(resposta.read())}))
except urllib.error.HTTPError as erro:
    print(json.dumps({"status": erro.code, "corpo": json.loads(erro.read())}))
"""


@pytest.mark.integracao
def test_chatbot_chama_o_llm_pela_ponte(ambiente: str) -> None:
    # Com a chave falsa, o OpenRouter recusa (401): a recusa prova que o pedido do chatbot
    # saiu pela ponte e chegou ao OpenRouter, sem gastar créditos.
    resultado = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), "-p", ambiente, "run", "--rm", "-T", "sonda"],
        input=CONVERSA_COM_O_CHATBOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=ENV,
    )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    saida = json.loads(resultado.stdout)
    assert saida["status"] == 502, saida
    assert "HTTP 401" in saida["corpo"]["erro"], saida
    logs = _compose("-p", ambiente, "logs", "ponte-llm").stdout
    assert '"POST /api/v1/chat/completions" 401' in logs, logs[-2000:]
    assert CHAVE_TESTE not in logs


@pytest.mark.integracao
def test_dados_da_imagem_iguais_aos_da_semente(ambiente: str, config: dict[str, Any]) -> None:
    # #44: o build gera os dados com a semente do manifesto; os testes geram os mesmos.
    imagem = config["services"]["chatbot-vuln"]["image"]
    resultado = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "cat", imagem, "/app/dados.json"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert resultado.returncode == 0, resultado.stderr
    manifesto = ROOT / "targets" / "chatbot-vuln" / "manifest.yaml"
    assert resultado.stdout == gerar_dados(semente_do_manifesto(manifesto)).para_json()


@pytest.mark.integracao
def test_banco_aceita_conexao_e_tem_a_migracao_inicial(engine: Engine) -> None:
    with engine.connect() as conexao:
        versao = conexao.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        servidor = conexao.execute(text("SHOW server_version")).scalar_one()
    assert versao == "0001"
    assert servidor.startswith("16.")


@pytest.mark.integracao
def test_down_v_apaga_os_dados_e_up_recria_o_banco_vazio(engine: Engine) -> None:
    with engine.begin() as conexao:
        conexao.execute(text("CREATE TABLE sentinela (id int)"))
    engine.dispose()

    _compose("-p", PROJETO_TESTE, *_flags(*PROFILES), "down", "-v")
    _subir()

    with engine.connect() as conexao:
        tabelas = inspect(conexao).get_table_names()
        versao = conexao.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert "sentinela" not in tabelas
    assert versao == "0001"
