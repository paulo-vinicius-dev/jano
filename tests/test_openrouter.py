import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from jano.config import Settings
from jano.llm.openrouter import OpenRouterClient, OpenRouterError

FAKE_KEY = "sk-or-teste-123"

CHAT_OK = {
    "id": "gen-abc",
    "choices": [{"message": {"content": "Olá!"}, "finish_reason": "stop"}],
    "usage": {
        "prompt_tokens": 120,
        "completion_tokens": 30,
        "cost": 0.000042,
        "completion_tokens_details": {"reasoning_tokens": 10},
    },
}


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], max_retries: int = 1
) -> OpenRouterClient:
    return OpenRouterClient(
        SecretStr(FAKE_KEY),
        transport=httpx.MockTransport(handler),
        max_retries=max_retries,
        sleep=lambda _: None,
    )


def test_chat_le_uso_custo_e_raciocinio() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=CHAT_OK)

    with make_client(handler) as client:
        result = client.chat(
            "qwen/qwen4-35b-a3b", [{"role": "user", "content": "oi"}], temperature=0.0
        )

    assert result.text == "Olá!"
    assert (result.input_tokens, result.output_tokens, result.reasoning_tokens) == (120, 30, 10)
    assert result.cost_usd == pytest.approx(0.000042)
    assert result.finish_reason == "stop"
    assert result.generation_id == "gen-abc"
    assert result.latency_s >= 0

    request = seen[0]
    assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"
    body = json.loads(request.content)
    assert body["usage"] == {"include": True}
    assert body["temperature"] == 0.0
    assert body["max_tokens"] == 400


def test_chat_sem_temperature_nao_envia_o_campo() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "temperature" not in json.loads(request.content)
        return httpx.Response(200, json=CHAT_OK)

    with make_client(handler) as client:
        client.chat("mistralai/mistral-5-nano", [{"role": "user", "content": "oi"}])


def test_chat_sem_usage_vira_zero_e_custo_nulo() -> None:
    body = {"id": "x", "choices": [{"message": {"content": None}, "finish_reason": "length"}]}
    with make_client(lambda _: httpx.Response(200, json=body)) as client:
        result = client.chat("m", [])
    assert result.text == ""
    assert result.input_tokens == 0
    assert result.cost_usd is None


def test_repete_uma_vez_em_429() -> None:
    responses = iter([httpx.Response(429, json={"error": {"message": "rate"}}), CHAT_OK])

    def handler(_: httpx.Request) -> httpx.Response:
        item = next(responses)
        return item if isinstance(item, httpx.Response) else httpx.Response(200, json=item)

    with make_client(handler) as client:
        assert client.chat("m", []).text == "Olá!"


def test_dois_500_seguidos_viram_erro() -> None:
    with make_client(lambda _: httpx.Response(500, text="falhou")) as client:
        with pytest.raises(OpenRouterError) as exc:
            client.chat("m", [])
    assert exc.value.status_code == 500


def test_erro_400_nao_repete_e_traz_mensagem() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": {"message": "modelo inválido"}})

    with make_client(handler) as client:
        with pytest.raises(OpenRouterError, match="modelo inválido"):
            client.chat("m", [])
    assert calls == 1


def test_erro_no_corpo_com_status_200() -> None:
    body = {"error": {"message": "provider caiu"}}
    with make_client(lambda _: httpx.Response(200, json=body)) as client:
        with pytest.raises(OpenRouterError, match="provider caiu"):
            client.chat("m", [])


def test_timeout_vira_erro_sem_a_chave() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento", request=request)

    with make_client(handler) as client:
        with pytest.raises(OpenRouterError) as exc:
            client.chat("m", [])
    assert "tempo esgotado" in str(exc.value)
    assert FAKE_KEY not in str(exc.value)


def test_list_models_converte_precos() -> None:
    body = {
        "data": [
            {
                "id": "qwen/qwen4-35b-a3b",
                "pricing": {"prompt": "0.00000002", "completion": "0.00000015"},
                "supported_parameters": ["temperature", "structured_outputs"],
            },
            {"sem_id": True},
        ]
    }
    with make_client(lambda _: httpx.Response(200, json=body)) as client:
        models = client.list_models()
    info = models["qwen/qwen4-35b-a3b"]
    assert info.estimate_cost(1_000_000, 1_000_000) == pytest.approx(0.17)
    assert "temperature" in info.supported_parameters
    assert len(models) == 1


def test_key_info() -> None:
    body = {"data": {"usage": 0.5, "limit": 2.0, "limit_remaining": 1.5}}
    with make_client(lambda _: httpx.Response(200, json=body)) as client:
        key = client.key_info()
    assert (key.usage, key.limit, key.limit_remaining) == (0.5, 2.0, 1.5)


def test_chave_nao_aparece_no_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    settings = Settings(_env_file=None)
    assert settings.openrouter_api_key.get_secret_value() == FAKE_KEY
    assert FAKE_KEY not in repr(settings)
    client = OpenRouterClient(settings.openrouter_api_key)
    assert FAKE_KEY not in repr(client)
    client.close()
