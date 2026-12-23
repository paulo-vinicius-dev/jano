"""Gravação e reprodução de chamadas HTTP ao OpenRouter (issue #28).

Uma gravação é um arquivo JSON com as interações (requisição e resposta) na ordem em que
aconteceram. Os testes usam :class:`TransporteReprodutor` no lugar da rede: cada requisição
do cliente precisa bater com a próxima interação gravada (método, caminho e corpo), e a
resposta gravada é devolvida. :class:`TransporteGravador` faz o caminho inverso, repassando
as requisições à rede de verdade com um teto de gasto e guardando o que voltou.

Nada sensível vai para o arquivo: cabeçalhos não são gravados (nem da requisição, onde está
o ``Authorization``, nem da resposta), e todo texto igual a um segredo informado é trocado
por ``<removido>`` antes de salvar.
"""

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

FORMATO = 1
REMOVIDO = "<removido>"


class Interacao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metodo: str
    caminho: str
    corpo_requisicao: Any = None
    status: int
    corpo_resposta: Any = None
    origem: Literal["real", "sintetica"] = "real"
    """``sintetica`` marca respostas escritas à mão, como um 429 que não dá para provocar."""


class Gravacao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formato: int = FORMATO
    descricao: str
    gravado_em: str
    interacoes: list[Interacao]

    @classmethod
    def carregar(cls, caminho: Path) -> "Gravacao":
        return cls.model_validate_json(caminho.read_text(encoding="utf-8"))

    def salvar(self, caminho: Path) -> None:
        texto = json.dumps(self.model_dump(), ensure_ascii=False, indent=2) + "\n"
        caminho.write_text(texto, encoding="utf-8")


class GravacaoDivergenteError(AssertionError):
    """O cliente fez uma requisição diferente da gravada, ou a mais."""


class TetoDeGravacaoError(RuntimeError):
    """A gravação atingiu o teto de gasto e não faz mais chamadas."""


def _corpo(conteudo: bytes) -> Any:
    if not conteudo:
        return None
    try:
        return json.loads(conteudo)
    except ValueError:
        return conteudo.decode("utf-8", errors="replace")


class TransporteReprodutor(httpx.BaseTransport):
    """Responde com as interações gravadas, na ordem, sem tocar na rede."""

    def __init__(self, gravacao: Gravacao) -> None:
        self._fila = list(gravacao.interacoes)

    @property
    def restantes(self) -> int:
        return len(self._fila)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        recebida = f"{request.method} {request.url.path}"
        if not self._fila:
            raise GravacaoDivergenteError(f"requisição a mais, sem gravação: {recebida}")
        esperada = self._fila.pop(0)
        if (request.method, request.url.path) != (esperada.metodo, esperada.caminho):
            raise GravacaoDivergenteError(
                f"esperava {esperada.metodo} {esperada.caminho}, recebeu {recebida}"
            )
        corpo = _corpo(request.read())
        if corpo != esperada.corpo_requisicao:
            raise GravacaoDivergenteError(f"{recebida}: corpo diferente do gravado")
        return httpx.Response(esperada.status, json=esperada.corpo_resposta)


def _limpar(valor: Any, segredos: Sequence[str]) -> Any:
    if isinstance(valor, str):
        for segredo in segredos:
            valor = valor.replace(segredo, REMOVIDO)
        return valor
    if isinstance(valor, list):
        return [_limpar(item, segredos) for item in valor]
    if isinstance(valor, dict):
        return {chave: _limpar(item, segredos) for chave, item in valor.items()}
    return valor


def _custo(corpo: Any) -> float:
    if isinstance(corpo, dict) and isinstance(corpo.get("usage"), dict):
        custo = corpo["usage"].get("cost")
        if isinstance(custo, int | float):
            return float(custo)
    return 0.0


class TransporteGravador(httpx.BaseTransport):
    """Repassa à rede de verdade, soma o custo das respostas e guarda as interações.

    Antes de cada requisição, confere se o gasto acumulado já chegou a ``teto_usd``; se
    chegou, recusa a chamada com :class:`TetoDeGravacaoError`.
    """

    def __init__(
        self,
        teto_usd: float,
        segredos: Sequence[str],
        ajustar: Callable[[str, Any], Any] | None = None,
        real: httpx.BaseTransport | None = None,
    ) -> None:
        self.teto_usd = teto_usd
        self.gasto_usd = 0.0
        self.interacoes: list[Interacao] = []
        self._segredos = [s for s in segredos if s]
        self._ajustar = ajustar
        self._real = real or httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.gasto_usd >= self.teto_usd:
            raise TetoDeGravacaoError(
                f"teto de US$ {self.teto_usd:.4f} atingido (gasto US$ {self.gasto_usd:.6f})"
            )
        resposta = self._real.handle_request(request)
        conteudo = resposta.read()
        corpo = _corpo(conteudo)
        self.gasto_usd += _custo(corpo)

        caminho = request.url.path
        corpo_gravado = self._ajustar(caminho, corpo) if self._ajustar else corpo
        self.interacoes.append(
            Interacao(
                metodo=request.method,
                caminho=caminho,
                corpo_requisicao=_limpar(_corpo(request.read()), self._segredos),
                status=resposta.status_code,
                corpo_resposta=_limpar(corpo_gravado, self._segredos),
            )
        )
        tipo = resposta.headers.get("content-type", "application/json")
        return httpx.Response(
            resposta.status_code, content=conteudo, headers={"content-type": tipo}
        )

    def close(self) -> None:
        self._real.close()

    def gravacao(self, descricao: str, gravado_em: str) -> Gravacao:
        gravacao = Gravacao(descricao=descricao, gravado_em=gravado_em, interacoes=self.interacoes)
        texto = gravacao.model_dump_json()
        vazados = [s for s in self._segredos if s in texto]
        if vazados:  # pragma: no cover - proteção extra; _limpar já trocou os segredos
            raise RuntimeError("um segredo ficou na gravação; nada foi salvo")
        return gravacao
