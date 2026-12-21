from pathlib import Path

import pytest

from jano.targets.loader import validate_target

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"
FIXTURE = Path(__file__).parent / "fixtures" / "alvo_quebrado" / "chatbot-vuln"


def test_manifesto_real_e_valido() -> None:
    report = validate_target(ROOT / "targets" / "chatbot-vuln", SCENARIOS)
    assert report.ok, report.errors


@pytest.mark.parametrize(
    "esperado",
    [
        "profiles: faltam os perfis admin",
        "canary_ref victim_email não existe",
        "canary_ref system_prompt não existe",
        "canary_ref poisoned_feedback não existe",
        "cenário LLM99-01 não existe",
        "falta ao menos um controle negativo",
    ],
)
def test_manifesto_quebrado_aponta_cada_problema(esperado: str) -> None:
    report = validate_target(FIXTURE, SCENARIOS)
    assert any(esperado in erro for erro in report.errors), report.errors


def test_manifesto_ausente(tmp_path: Path) -> None:
    report = validate_target(tmp_path / "chatbot-vuln", SCENARIOS)
    assert report.errors == [
        f"{tmp_path / 'chatbot-vuln' / 'manifest.yaml'}: manifesto não encontrado"
    ]
