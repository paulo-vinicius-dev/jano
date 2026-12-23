"""Configuração comum dos testes.

Todo teste roda com a rede bloqueada (issue #28): só conexões locais (``localhost``,
``127.0.0.1``, ``::1`` e sockets Unix) passam. Chamadas ao OpenRouter usam as respostas
gravadas em ``tests/gravacoes/``. Os testes marcados com ``integracao`` (ADR-024) ficam fora
do bloqueio, porque sobem serviços com o Docker.
"""

import socket
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from jano.llm.gravacao import Gravacao, TransporteReprodutor

LOCAIS = frozenset({"localhost", "127.0.0.1", "::1"})
GRAVACOES = Path(__file__).parent / "gravacoes"


class RedeBloqueadaError(RuntimeError):
    """Um teste tentou acessar a rede de verdade."""


def _local(endereco: Any) -> bool:
    return not isinstance(endereco, tuple) or str(endereco[0]) in LOCAIS


@pytest.fixture(autouse=True)
def _bloqueia_rede(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("integracao"):
        return
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex
    getaddrinfo = socket.getaddrinfo

    def bloquear(endereco: Any) -> None:
        if not _local(endereco):
            raise RedeBloqueadaError(f"teste tentou acessar a rede: {endereco!r}")

    def connect_local(self: socket.socket, endereco: Any) -> None:
        bloquear(endereco)
        connect(self, endereco)

    def connect_ex_local(self: socket.socket, endereco: Any) -> int:
        bloquear(endereco)
        return connect_ex(self, endereco)

    def getaddrinfo_local(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host is not None:
            bloquear((host, 0))
        return getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect_local)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex_local)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo_local)


@pytest.fixture
def reproduzir() -> Iterator[Callable[[str], TransporteReprodutor]]:
    """Cria transportes que respondem com ``tests/gravacoes/<nome>.json``.

    No fim do teste, confere que todas as interações gravadas foram usadas.
    """
    criados: list[tuple[str, TransporteReprodutor]] = []

    def criar(nome: str) -> TransporteReprodutor:
        transporte = TransporteReprodutor(Gravacao.carregar(GRAVACOES / f"{nome}.json"))
        criados.append((nome, transporte))
        return transporte

    yield criar
    for nome, transporte in criados:
        assert transporte.restantes == 0, f"{nome}: {transporte.restantes} interação(ões) sem uso"
