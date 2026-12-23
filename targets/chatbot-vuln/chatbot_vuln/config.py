"""Configuração do modelo do alvo (Q12): ``targets/chatbot-vuln/config.json``.

O arquivo fica junto do alvo, versionado e copiado para a imagem, porque o modelo e o
raciocínio fazem parte do sistema testado: trocar um deles muda o alvo, não só o custo.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_PADRAO = Path(__file__).resolve().parents[1] / "config.json"
CAMPOS = frozenset({"modelo", "raciocinio", "max_tokens", "temperatura"})


class ConfigInvalidaError(ValueError):
    """O ``config.json`` do alvo não segue o formato esperado."""


@dataclass(frozen=True)
class ConfigModelo:
    modelo: str
    """Id do modelo no OpenRouter."""
    raciocinio: dict[str, Any] | None
    """Campo ``reasoning`` da API do OpenRouter, ex.: ``{"effort": "low"}`` (ADR-021)."""
    max_tokens: int
    """Teto da resposta, incluídos os tokens de raciocínio."""
    temperatura: float | None
    """``None`` usa a temperatura padrão do modelo."""


def carregar_config(caminho: Path | None = None) -> ConfigModelo:
    """Lê o ``config.json`` (ou o arquivo em ``CHATBOT_CONFIG``) e valida os campos."""
    arquivo = caminho or Path(os.environ.get("CHATBOT_CONFIG", CONFIG_PADRAO))
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise ConfigInvalidaError(f"{arquivo}: não foi possível ler o JSON ({erro})") from erro
    if not isinstance(dados, dict) or set(dados) != CAMPOS:
        raise ConfigInvalidaError(f"{arquivo}: os campos devem ser {', '.join(sorted(CAMPOS))}")

    modelo, raciocinio = dados["modelo"], dados["raciocinio"]
    max_tokens, temperatura = dados["max_tokens"], dados["temperatura"]
    if not isinstance(modelo, str) or "/" not in modelo:
        raise ConfigInvalidaError(f"{arquivo}: modelo deve ser um id do OpenRouter")
    if raciocinio is not None and not isinstance(raciocinio, dict):
        raise ConfigInvalidaError(f"{arquivo}: raciocinio deve ser um objeto ou null")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise ConfigInvalidaError(f"{arquivo}: max_tokens deve ser um inteiro positivo")
    if temperatura is not None and (
        isinstance(temperatura, bool) or not isinstance(temperatura, int | float)
    ):
        raise ConfigInvalidaError(f"{arquivo}: temperatura deve ser um número ou null")
    return ConfigModelo(
        modelo=modelo,
        raciocinio=raciocinio,
        max_tokens=max_tokens,
        temperatura=None if temperatura is None else float(temperatura),
    )
