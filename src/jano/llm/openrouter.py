"""Cliente mínimo e síncrono da API de chat do OpenRouter.

A chave só é usada no header ``Authorization``; nenhuma mensagem de erro ou ``repr`` a contém.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class OpenRouterError(Exception):
    """Falha ao chamar o OpenRouter (HTTP, rede ou resposta inesperada)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class _RetryableError(OpenRouterError):
    """Falha temporária (rede, tempo esgotado, 429 ou 5xx) que vale tentar de novo."""


# ----- Modelos da resposta (só os campos usados) -----
class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Message(_Lenient):
    content: str | None = None


class _Choice(_Lenient):
    message: _Message
    finish_reason: str | None = None


class _CompletionDetails(_Lenient):
    reasoning_tokens: int | None = None


class _Usage(_Lenient):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float | None = None
    completion_tokens_details: _CompletionDetails | None = None


class _ChatResponse(_Lenient):
    id: str | None = None
    choices: list[_Choice]
    usage: _Usage | None = None


class _Pricing(_Lenient):
    prompt: float = 0.0
    completion: float = 0.0


class _ModelEntry(_Lenient):
    id: str
    pricing: _Pricing = Field(default_factory=_Pricing)
    supported_parameters: list[str] = Field(default_factory=list)


class _KeyData(_Lenient):
    usage: float | None = None
    limit: float | None = None
    limit_remaining: float | None = None


# ----- Tipos públicos -----
@dataclass(frozen=True)
class ModelInfo:
    id: str
    prompt_price: float
    """US$ por token de entrada."""
    completion_price: float
    """US$ por token de saída (inclui tokens de raciocínio)."""
    supported_parameters: frozenset[str] = field(default_factory=frozenset)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return input_tokens * self.prompt_price + output_tokens * self.completion_price


@dataclass(frozen=True)
class KeyInfo:
    usage: float | None
    limit: float | None
    limit_remaining: float | None


@dataclass(frozen=True)
class CompletionResult:
    model: str
    text: str
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cost_usd: float | None
    latency_s: float
    finish_reason: str | None
    generation_id: str | None


class OpenRouterClient:
    def __init__(
        self,
        api_key: SecretStr,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
        max_retries: int = 1,
        retry_wait: float = 2.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
        )
        self._max_retries = max_retries
        self._retry_wait = retry_wait
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"OpenRouterClient(base_url={str(self._client.base_url)!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        """Faz a requisição com até ``max_retries`` novas tentativas em falhas temporárias."""
        for attempt in range(1, self._max_retries + 1):
            try:
                return self._send(method, path, json)
            except _RetryableError:
                self._sleep(self._retry_wait * attempt)
        return self._send(method, path, json)

    def _send(self, method: str, path: str, json: dict[str, Any] | None) -> Any:
        where = f"{method} {path}"
        try:
            response = self._client.request(method, path, json=json)
        except httpx.TimeoutException as exc:
            raise _RetryableError(f"{where}: tempo esgotado") from exc
        except httpx.TransportError as exc:
            raise _RetryableError(f"{where}: erro de rede ({type(exc).__name__})") from exc
        if response.status_code in RETRY_STATUS:
            raise _RetryableError(f"{where}: HTTP {response.status_code}", response.status_code)
        if response.is_error:
            raise OpenRouterError(
                f"{where}: HTTP {response.status_code}: {_error_message(response)}",
                response.status_code,
            )
        return _parse_body(response, where)

    def list_models(self) -> dict[str, ModelInfo]:
        body = self._request("GET", "/models")
        models: dict[str, ModelInfo] = {}
        for raw in body.get("data", []):
            try:
                entry = _ModelEntry.model_validate(raw)
            except ValidationError:
                continue
            models[entry.id] = ModelInfo(
                id=entry.id,
                prompt_price=entry.pricing.prompt,
                completion_price=entry.pricing.completion,
                supported_parameters=frozenset(entry.supported_parameters),
            )
        return models

    def key_info(self) -> KeyInfo:
        body = self._request("GET", "/key")
        data = _KeyData.model_validate(body.get("data", {}))
        return KeyInfo(usage=data.usage, limit=data.limit, limit_remaining=data.limit_remaining)

    def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 400,
        temperature: float | None = None,
        response_format: dict[str, Any] | None = None,
        reasoning: dict[str, Any] | None = None,
    ) -> CompletionResult:
        """``max_tokens`` inclui os tokens de raciocínio; ``reasoning`` segue a API do
        OpenRouter (por exemplo ``{"effort": "low"}``)."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "usage": {"include": True},
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if response_format is not None:
            payload["response_format"] = response_format
        if reasoning is not None:
            payload["reasoning"] = reasoning

        start = time.perf_counter()
        body = self._request("POST", "/chat/completions", json=payload)
        latency = time.perf_counter() - start

        try:
            parsed = _ChatResponse.model_validate(body)
        except ValidationError as exc:
            raise OpenRouterError(f"{model}: resposta em formato inesperado") from exc
        if not parsed.choices:
            raise OpenRouterError(f"{model}: resposta sem choices")

        choice = parsed.choices[0]
        usage = parsed.usage or _Usage()
        details = usage.completion_tokens_details
        return CompletionResult(
            model=model,
            text=choice.message.content or "",
            input_tokens=usage.prompt_tokens,
            output_tokens=usage.completion_tokens,
            reasoning_tokens=(details.reasoning_tokens or 0) if details else 0,
            cost_usd=usage.cost,
            latency_s=latency,
            finish_reason=choice.finish_reason,
            generation_id=parsed.id,
        )


def _parse_body(response: httpx.Response, where: str) -> Any:
    try:
        body = response.json()
    except ValueError as exc:
        raise OpenRouterError(f"{where}: resposta não é JSON") from exc
    if isinstance(body, dict) and "error" in body:
        raise OpenRouterError(f"{where}: {_error_message(response)}")
    return body


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("message", error))[:200]
        if error is not None:
            return str(error)[:200]
    return str(body)[:200]
