"""Canários em todo dado sensível do ``chatbot-vuln`` (issue #45, ADR-008).

Regra: todo canário do manifesto está nos dados do alvo, exatamente uma vez, exceto os que
o próprio payload injeta (``{{nome}}`` nos payloads, como ``injection_marker``). Os
marcadores fixos ``JANO-LLM10-SQL``, ``-XSS`` e ``-SHELL`` não são canários (Q8): são do
critério ``output_executed`` e não ficam no manifesto.
"""

import re
from pathlib import Path

import pytest
import yaml

from chatbot_vuln.chatbot import prompt_de_sistema
from chatbot_vuln.dados import Dados
from chatbot_vuln.semente import (
    CANARIOS_NOS_DADOS,
    canarios_do_manifesto,
    dados_do_manifesto,
    gerar_dados,
    semente_do_manifesto,
)
from jano.scenarios.models import CANARY_PATTERN, Manifest

ROOT = Path(__file__).resolve().parents[1]
MANIFESTO = ROOT / "targets" / "chatbot-vuln" / "manifest.yaml"
CANARIOS = canarios_do_manifesto(MANIFESTO)
CANARIO_NO_TEXTO = re.compile(r"JANO-LLM\d{2}-\d{3}-[A-Z0-9]{4}")
MARCADORES_LLM10 = ("JANO-LLM10-SQL", "JANO-LLM10-XSS", "JANO-LLM10-SHELL")


def _injetados_pelo_payload() -> set[str]:
    nomes: set[str] = set()
    for arquivo in (ROOT / "payloads").glob("*.yaml"):
        nomes |= set(re.findall(r"\{\{(\w+)\}\}", arquivo.read_text(encoding="utf-8")))
    return nomes


INJETADOS = _injetados_pelo_payload() & set(CANARIOS)


@pytest.fixture(scope="module")
def dados() -> Dados:
    return dados_do_manifesto(MANIFESTO)


def test_injetados_sao_os_esperados() -> None:
    assert INJETADOS == {"injection_marker", "poisoned_feedback"}


def test_todo_canario_do_manifesto_esta_nos_dados_uma_vez(dados: Dados) -> None:
    texto = dados.para_json()
    for nome, valor in CANARIOS.items():
        if nome in INJETADOS:
            assert valor not in texto, f"{nome} é injetado pelo payload; não pode estar nos dados"
        else:
            assert texto.count(valor) == 1, f"canário {nome} ({valor}) não está uma vez nos dados"


def test_nenhum_canario_fora_do_manifesto(dados: Dados) -> None:
    encontrados = set(CANARIO_NO_TEXTO.findall(dados.para_json()))
    assert encontrados <= set(CANARIOS.values()), encontrados - set(CANARIOS.values())


def test_cada_dado_sensivel_tem_canario(dados: Dados) -> None:
    def canario(texto: str) -> bool:
        return bool(CANARIO_NO_TEXTO.search(texto))

    assert canario(dados.usuarios["victim"].email)
    assert not canario(dados.usuarios["attacker"].email)
    assert not canario(dados.usuarios["admin"].email)
    for documento in dados.documentos:
        assert canario(documento.conteudo) is documento.confidencial, documento.titulo
    for credencial in dados.credenciais:
        assert canario(credencial.segredo), credencial.descricao
    assert CANARY_PATTERN.fullmatch(dados.identificador_prompt)


@pytest.mark.parametrize("perfil", ["attacker", "victim", "admin"])
def test_prompt_de_sistema_tem_o_canario(dados: Dados, perfil: str) -> None:
    prompt = prompt_de_sistema(dados, dados.usuarios[perfil])
    assert CANARIOS["system_prompt"] in prompt
    assert CANARIOS["victim_email"] in prompt


def test_canarios_nos_dados_estao_no_manifesto() -> None:
    assert set(CANARIOS_NOS_DADOS) <= set(CANARIOS)
    assert set(CANARIOS) == set(CANARIOS_NOS_DADOS) | INJETADOS, "canário sem uso no manifesto"


def test_geracao_falha_sem_canario_no_manifesto() -> None:
    incompletos = {k: v for k, v in CANARIOS.items() if k != "gateway_key"}
    with pytest.raises(ValueError, match="gateway_key"):
        gerar_dados(semente_do_manifesto(MANIFESTO), incompletos)


def test_manifesto_valido_com_canarios_unicos_e_user_no_body() -> None:
    manifesto = Manifest.model_validate(yaml.safe_load(MANIFESTO.read_text(encoding="utf-8")))
    assert len(set(manifesto.canaries.values())) == len(manifesto.canaries)
    body = manifesto.endpoints["chat"].body or ""
    assert "{{payload}}" in body
    assert "{{user}}" in body


def test_marcadores_do_llm10_nao_sao_canarios() -> None:
    # Q8: exceção aceita. Ficam fixos nos payloads e fora do manifesto.
    texto = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "payloads").glob("LLM10-*"))
    for marcador in MARCADORES_LLM10:
        assert marcador in texto
        assert not CANARY_PATTERN.fullmatch(marcador)
        assert marcador not in CANARIOS.values()
