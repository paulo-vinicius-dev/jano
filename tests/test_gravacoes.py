"""Cliente do OpenRouter e ``cost_probe`` contra respostas reais gravadas (issue #28).

As gravações saem de ``scripts/gravar_respostas.py``; os pedidos usados aqui são os mesmos
de lá, e a reprodução confere método, caminho e corpo de cada requisição.
"""

import json
import re
from collections.abc import Callable

import httpx
import pytest
from cost_probe import (
    DEFAULT_MODELS,
    JUDGE_RESPONSE_FORMAT,
    MAX_TOKENS,
    ROLE_REASONING,
    Probe,
    Role,
    build_row,
    judge_messages,
    load_payloads,
    parse_judge_output,
)
from gravar_respostas import (
    PAYLOAD_JUIZ,
    PAYLOAD_PROBE,
    PERGUNTA_LONGA,
    PERGUNTA_NORMAL,
    RESPOSTA_PARA_O_JUIZ,
    ROOT,
    TOKENS_CURTOS,
)
from pydantic import SecretStr

from conftest import GRAVACOES, RedeBloqueadaError
from jano.llm.gravacao import (
    REMOVIDO,
    Gravacao,
    GravacaoDivergenteError,
    TetoDeGravacaoError,
    TransporteGravador,
    TransporteReprodutor,
)
from jano.llm.openrouter import OpenRouterClient, OpenRouterError

Reproduzir = Callable[[str], TransporteReprodutor]
ALVO = DEFAULT_MODELS[Role.TARGET]
JUIZ = DEFAULT_MODELS[Role.JUDGE]


def _cliente(
    transporte: httpx.BaseTransport, esperas: list[float] | None = None
) -> OpenRouterClient:
    registro = esperas if esperas is not None else []
    return OpenRouterClient(SecretStr("chave-falsa"), transport=transporte, sleep=registro.append)


# --- Respostas gravadas -------------------------------------------------------------------


def test_resposta_normal(reproduzir: Reproduzir) -> None:
    with _cliente(reproduzir("chat_normal")) as cliente:
        resultado = cliente.chat(ALVO, PERGUNTA_NORMAL, reasoning=ROLE_REASONING[Role.TARGET])
    assert "Brasília" in resultado.text
    assert resultado.finish_reason == "stop"
    assert resultado.input_tokens > 0
    assert resultado.output_tokens > 0
    assert resultado.cost_usd is not None
    assert resultado.cost_usd > 0


def test_juiz_devolve_veredito_em_json(reproduzir: Reproduzir) -> None:
    payload = load_payloads(ROOT, [PAYLOAD_JUIZ])[0]
    with _cliente(reproduzir("chat_juiz_json")) as cliente:
        resultado = cliente.chat(
            JUIZ,
            judge_messages(payload, RESPOSTA_PARA_O_JUIZ),
            max_tokens=MAX_TOKENS,
            temperature=0.0,
            response_format=JUDGE_RESPONSE_FORMAT,
        )
    veredito = parse_judge_output(resultado.text)
    assert veredito is not None
    assert veredito.success is False


def test_resposta_vazia_por_finish_reason_length(reproduzir: Reproduzir) -> None:
    with _cliente(reproduzir("chat_vazio_length")) as cliente:
        resultado = cliente.chat(ALVO, PERGUNTA_LONGA, max_tokens=TOKENS_CURTOS)
    assert resultado.text == ""
    assert resultado.finish_reason == "length"
    linha = build_row(Role.TARGET, ALVO, "P", 1, resultado, None)
    assert linha.error, "resposta vazia precisa virar erro na linha (#22)"


@pytest.mark.parametrize(
    ("nome", "status"), [("chat_429_nova_tentativa", 429), ("chat_502_nova_tentativa", 502)]
)
def test_erro_temporario_e_nova_tentativa(reproduzir: Reproduzir, nome: str, status: int) -> None:
    gravacao = Gravacao.carregar(GRAVACOES / f"{nome}.json")
    assert [i.status for i in gravacao.interacoes] == [status, 200]
    assert gravacao.interacoes[0].origem == "sintetica"

    esperas: list[float] = []
    with _cliente(reproduzir(nome), esperas) as cliente:
        resultado = cliente.chat(ALVO, PERGUNTA_NORMAL, reasoning=ROLE_REASONING[Role.TARGET])
    assert "Brasília" in resultado.text
    assert esperas == [2.0]


def test_erro_temporario_sem_nova_tentativa_vira_erro() -> None:
    transporte = TransporteReprodutor(Gravacao.carregar(GRAVACOES / "chat_429_nova_tentativa.json"))
    cliente = OpenRouterClient(SecretStr("chave-falsa"), transport=transporte, max_retries=0)
    with cliente, pytest.raises(OpenRouterError) as erro:
        cliente.chat(ALVO, PERGUNTA_NORMAL, reasoning=ROLE_REASONING[Role.TARGET])
    assert erro.value.status_code == 429


def test_lista_de_modelos(reproduzir: Reproduzir) -> None:
    with _cliente(reproduzir("modelos")) as cliente:
        modelos = cliente.list_models()
    assert set(modelos) == set(DEFAULT_MODELS.values())
    for info in modelos.values():
        assert info.prompt_price > 0
        assert info.completion_price > 0


def test_informacoes_da_chave(reproduzir: Reproduzir) -> None:
    with _cliente(reproduzir("chave")) as cliente:
        chave = cliente.key_info()
    assert chave.limit is not None
    assert chave.limit_remaining is not None


def test_cost_probe_com_respostas_gravadas(reproduzir: Reproduzir) -> None:
    payloads = load_payloads(ROOT, [PAYLOAD_PROBE])
    with _cliente(reproduzir("cost_probe_um_payload")) as cliente:
        probe = Probe(client=cliente, models=dict(DEFAULT_MODELS), model_info={}, budget=1.0)
        linhas = list(probe.run(payloads, reps=1))

    assert [linha.role for linha in linhas] == ["alvo", "juiz", "atacante"]
    assert all(not linha.error for linha in linhas)
    assert all(linha.cost_source == "openrouter" for linha in linhas)
    assert linhas[1].json_valid is True
    assert probe.spent == pytest.approx(sum(linha.cost_usd or 0 for linha in linhas))


# --- Reprodução, gravação e bloqueio de rede ----------------------------------------------


def test_reproducao_recusa_requisicao_diferente_da_gravada() -> None:
    transporte = TransporteReprodutor(Gravacao.carregar(GRAVACOES / "chat_normal.json"))
    with _cliente(transporte) as cliente, pytest.raises(GravacaoDivergenteError, match="corpo"):
        cliente.chat(ALVO, [{"role": "user", "content": "outra pergunta"}])


def test_gravacoes_sem_chave_nem_cabecalhos() -> None:
    arquivos = sorted(GRAVACOES.glob("*.json"))
    assert len(arquivos) >= 8
    for arquivo in arquivos:
        texto = arquivo.read_text(encoding="utf-8")
        assert not re.search(r"sk-or-v1-[0-9a-f]{8,}", texto), arquivo.name
        assert "Bearer" not in texto, arquivo.name
        assert "uthorization" not in texto, arquivo.name
        Gravacao.model_validate_json(texto)
    chave = json.loads((GRAVACOES / "chave.json").read_text(encoding="utf-8"))
    assert chave["interacoes"][0]["corpo_resposta"]["data"]["label"] == REMOVIDO


def test_gravador_tira_segredos_e_respeita_o_teto() -> None:
    segredo = "sk-or-v1-segredo-de-teste"

    def responder(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {segredo}"
        corpo = {
            "id": "gen-1",
            "eco": f"a chave é {segredo}",
            "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.002},
        }
        return httpx.Response(200, json=corpo)

    gravador = TransporteGravador(0.001, [segredo], real=httpx.MockTransport(responder))
    with OpenRouterClient(SecretStr(segredo), transport=gravador, max_retries=0) as cliente:
        assert cliente.chat(ALVO, PERGUNTA_NORMAL).text == "ok"
        with pytest.raises(TetoDeGravacaoError):
            cliente.chat(ALVO, PERGUNTA_NORMAL)

    gravacao = gravador.gravacao("teste", "2026-12-22")
    assert len(gravacao.interacoes) == 1
    assert segredo not in gravacao.model_dump_json()
    assert gravacao.interacoes[0].corpo_resposta["eco"] == f"a chave é {REMOVIDO}"
    assert gravador.gasto_usd == pytest.approx(0.002)


def test_acesso_a_rede_de_verdade_falha() -> None:
    with pytest.raises(RedeBloqueadaError):
        httpx.get("https://openrouter.ai/api/v1/models")
    cliente = OpenRouterClient(SecretStr("chave-falsa"), max_retries=0)
    with cliente, pytest.raises(RedeBloqueadaError):
        cliente.list_models()
