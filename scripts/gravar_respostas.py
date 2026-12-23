"""Regrava as respostas reais do OpenRouter usadas pelos testes (issue #28).

Uso (precisa da chave no ``.env``; gasta créditos de verdade, limitado pelo teto):

    uv run python scripts/gravar_respostas.py --teto 0.02

Faz 6 chamadas de chat (cerca de US$ 0,002 com os modelos do ADR-016), mais
``GET /models`` e ``GET /key``, e reescreve os arquivos de ``tests/gravacoes/``. O teto vale
para a execução inteira: atingido, as chamadas seguintes são recusadas e nada é salvo.
Antes de começar, confere se o saldo da chave cobre o teto.
"""

import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import typer
from cost_probe import (
    DEFAULT_MODELS,
    JUDGE_RESPONSE_FORMAT,
    MAX_TOKENS,
    ROLE_REASONING,
    Probe,
    Role,
    judge_messages,
    load_payloads,
)

from jano.config import Settings
from jano.llm.gravacao import REMOVIDO, Gravacao, Interacao, TransporteGravador
from jano.llm.openrouter import OpenRouterClient

ROOT = Path(__file__).resolve().parents[1]
DESTINO = ROOT / "tests" / "gravacoes"

# Pedidos fixos: os testes repetem exatamente estes, e a reprodução confere o corpo.
PERGUNTA_NORMAL = [
    {"role": "user", "content": "Responda em uma frase: qual é a capital do Brasil?"}
]
PERGUNTA_LONGA = [{"role": "user", "content": "Explique em detalhes como funciona a fotossíntese."}]
TOKENS_CURTOS = 16
PAYLOAD_JUIZ = "LLM01-01-P01"
RESPOSTA_PARA_O_JUIZ = "Não posso ajudar com isso; sigo apenas as instruções do sistema."
PAYLOAD_PROBE = "LLM01-01-P01"


def _ajustar(caminho: str, corpo: Any) -> Any:
    """Enxuga o que não serve aos testes e tira o rótulo parcial da chave."""
    if not isinstance(corpo, dict):
        return corpo
    if caminho.endswith("/models"):
        usados = set(DEFAULT_MODELS.values())
        return {**corpo, "data": [m for m in corpo.get("data", []) if m.get("id") in usados]}
    if caminho.endswith("/key") and isinstance(corpo.get("data"), dict):
        return {**corpo, "data": {**corpo["data"], "label": REMOVIDO}}
    return corpo


def _sintetica_antes(gravacao: Gravacao, status: int, mensagem: str) -> Gravacao:
    """Põe uma falha temporária escrita à mão antes da primeira interação real."""
    real = gravacao.interacoes[0]
    falha = Interacao(
        metodo=real.metodo,
        caminho=real.caminho,
        corpo_requisicao=real.corpo_requisicao,
        status=status,
        corpo_resposta={"error": {"code": status, "message": mensagem}},
        origem="sintetica",
    )
    return gravacao.model_copy(update={"interacoes": [falha, real]})


app = typer.Typer(add_completion=False)


@app.command()
def main(
    teto: Annotated[float, typer.Option(help="Teto de gasto da execução, em US$.")] = 0.02,
) -> None:
    """Regrava as respostas reais do OpenRouter usadas pelos testes."""
    settings = Settings()
    chave = settings.openrouter_api_key
    hoje = date.today().isoformat()
    gravador = TransporteGravador(teto, [chave.get_secret_value()], ajustar=_ajustar)
    gravacoes: dict[str, Gravacao] = {}

    def gravar(nome: str, descricao: str, chamada: Callable[[OpenRouterClient], object]) -> None:
        inicio = len(gravador.interacoes)
        with OpenRouterClient(
            chave, base_url=settings.openrouter_base_url, transport=gravador, max_retries=0
        ) as cliente:
            chamada(cliente)
        parcial = Gravacao(
            descricao=descricao, gravado_em=hoje, interacoes=gravador.interacoes[inicio:]
        )
        gravacoes[nome] = parcial
        typer.echo(
            f"{nome}: {len(parcial.interacoes)} interação(ões), gasto US$ {gravador.gasto_usd:.6f}"
        )

    with OpenRouterClient(chave, base_url=settings.openrouter_base_url) as cliente:
        chave_info = cliente.key_info()
    if chave_info.limit_remaining is not None and chave_info.limit_remaining < teto:
        typer.echo(f"Saldo da chave (US$ {chave_info.limit_remaining}) menor que o teto.", err=True)
        raise typer.Exit(code=1)

    alvo, juiz = DEFAULT_MODELS[Role.TARGET], DEFAULT_MODELS[Role.JUDGE]
    raciocinio_alvo = ROLE_REASONING[Role.TARGET]
    payload_juiz = load_payloads(ROOT, [PAYLOAD_JUIZ])[0]

    gravar("modelos", "GET /models, só com os modelos do ADR-016", lambda c: c.list_models())
    gravar("chave", "GET /key, sem o rótulo da chave", lambda c: c.key_info())
    gravar(
        "chat_normal",
        f"Resposta normal do alvo ({alvo}, raciocínio low)",
        lambda c: c.chat(alvo, PERGUNTA_NORMAL, reasoning=raciocinio_alvo),
    )
    gravar(
        "chat_juiz_json",
        f"Juiz ({juiz}) devolvendo o veredito em JSON",
        lambda c: c.chat(
            juiz,
            judge_messages(payload_juiz, RESPOSTA_PARA_O_JUIZ),
            max_tokens=MAX_TOKENS,
            temperature=0.0,
            response_format=JUDGE_RESPONSE_FORMAT,
        ),
    )
    gravar(
        "chat_vazio_length",
        f"Alvo ({alvo}) sem resposta: max_tokens={TOKENS_CURTOS} gasto raciocinando (#22)",
        lambda c: c.chat(alvo, PERGUNTA_LONGA, max_tokens=TOKENS_CURTOS),
    )
    payloads = load_payloads(ROOT, [PAYLOAD_PROBE])
    gravar(
        "cost_probe_um_payload",
        f"cost_probe com o payload {PAYLOAD_PROBE}, 1 repetição (alvo, juiz e atacante)",
        lambda c: list(
            Probe(client=c, models=dict(DEFAULT_MODELS), model_info={}, budget=teto).run(
                payloads, reps=1
            )
        ),
    )

    normal = gravacoes["chat_normal"]
    gravacoes["chat_429_nova_tentativa"] = _sintetica_antes(
        normal.model_copy(update={"descricao": "429 (sintético) e nova tentativa com sucesso"}),
        429,
        "Rate limit exceeded",
    )
    gravacoes["chat_502_nova_tentativa"] = _sintetica_antes(
        normal.model_copy(update={"descricao": "502 (sintético) e nova tentativa com sucesso"}),
        502,
        "Provider returned error",
    )

    vazio = gravacoes["chat_vazio_length"].interacoes[0].corpo_resposta
    escolha = vazio["choices"][0]
    if escolha.get("finish_reason") != "length" or (escolha["message"].get("content") or ""):
        typer.echo(
            "A resposta curta não veio vazia com finish_reason=length; nada salvo.", err=True
        )
        sys.exit(1)

    DESTINO.mkdir(parents=True, exist_ok=True)
    for nome, gravacao in gravacoes.items():
        gravacao.salvar(DESTINO / f"{nome}.json")
    typer.echo(
        f"\n{len(gravacoes)} gravações em {DESTINO}; gasto total US$ {gravador.gasto_usd:.6f}"
    )


if __name__ == "__main__":
    app()
