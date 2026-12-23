"""Ambiente Docker Compose (issue #25, ADR-023).

Os testes de configuração só precisam do ``docker compose`` instalado. O teste marcado com
``integracao`` sobe o alvo e roda a sonda dentro da rede ``internal``; ele fica fora do
``pytest`` padrão e roda com ``uv run pytest -m integracao``.
"""

import json
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "compose.yaml"
SONDA = ROOT / "scripts" / "sonda_isolamento.py"
ALVOS = sorted(p.name for p in (ROOT / "targets").iterdir() if (p / "manifest.yaml").exists())
PROFILES = [*ALVOS, "sonda"]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="docker não instalado")


def _compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), *args],
        capture_output=True,
        text=True,
        check=check,
        timeout=600,
    )


def _config(*profiles: str) -> dict[str, Any]:
    flags = [arg for p in profiles for arg in ("--profile", p)]
    saida = _compose(*flags, "config", "--format", "json").stdout
    config: dict[str, Any] = json.loads(saida)
    return config


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    return _config(*PROFILES)


def test_sem_profile_nenhum_alvo_sobe() -> None:
    servicos = _compose("config", "--services").stdout.split()
    assert not set(servicos) & set(ALVOS), servicos


def test_cada_alvo_tem_profile_proprio(config: dict[str, Any]) -> None:
    for alvo in ALVOS:
        assert alvo in config["services"], f"alvo {alvo} sem serviço no compose.yaml"
        assert config["services"][alvo]["profiles"] == [alvo]


def test_rede_internal_sem_saida(config: dict[str, Any]) -> None:
    assert config["networks"]["internal"]["internal"] is True
    for alvo in ALVOS:
        assert list(config["services"][alvo]["networks"]) == ["internal"]


@pytest.mark.parametrize("alvo", ALVOS)
def test_alvo_endurecido(config: dict[str, Any], alvo: str) -> None:
    servico = config["services"][alvo]
    assert servico.get("user"), "alvo precisa de usuário explícito"
    assert servico["user"].split(":")[0] not in ("0", "root")
    assert servico.get("read_only") is True
    assert "ALL" in servico.get("cap_drop", [])
    assert "no-new-privileges:true" in servico.get("security_opt", [])
    assert not servico.get("volumes"), "alvo não pode montar volumes"
    assert not servico.get("ports"), "alvo não publica portas no host"


def test_imagens_fixadas_por_digest(config: dict[str, Any]) -> None:
    for nome, servico in config["services"].items():
        imagem = servico.get("image", "")
        if "build" in servico:
            contexto = Path(servico["build"]["context"])
            dockerfile = contexto / servico["build"].get("dockerfile", "Dockerfile")
            bases = re.findall(r"^FROM\s+(\S+)", dockerfile.read_text(), flags=re.MULTILINE)
            assert bases, f"{nome}: Dockerfile sem FROM"
            assert all(DIGEST.search(b) for b in bases), f"{nome}: FROM sem digest"
            assert ":" in imagem, f"{nome}: imagem {imagem!r} sem tag"
            assert not imagem.endswith(":latest"), f"{nome}: imagem {imagem!r} com latest"
        else:
            assert DIGEST.search(imagem), f"{nome}: imagem {imagem!r} sem digest"


@pytest.fixture(scope="module")
def ambiente() -> Iterator[str]:
    projeto = "jano-teste-isolamento"
    flags = [arg for p in PROFILES for arg in ("--profile", p)]
    _compose("-p", projeto, "--profile", "chatbot-vuln", "up", "-d", "--build", "--wait")
    try:
        yield projeto
    finally:
        _compose("-p", projeto, *flags, "down", "--remove-orphans", check=False)


@pytest.mark.integracao
def test_rede_internal_nao_alcanca_a_internet(ambiente: str) -> None:
    with SONDA.open() as script:
        resultado = subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE), "-p", ambiente, "run", "--rm", "-T", "sonda"],
            stdin=script,
            capture_output=True,
            text=True,
            timeout=120,
        )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    verificacoes = json.loads(resultado.stdout)
    assert all(item["ok"] for item in verificacoes.values()), verificacoes
