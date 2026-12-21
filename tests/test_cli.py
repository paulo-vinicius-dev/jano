from pathlib import Path

import pytest
from typer.testing import CliRunner

from jano.cli import app

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def test_validate_fixture_valida() -> None:
    result = runner.invoke(
        app, ["scenarios", "validate", "--path", str(FIXTURES / "valido" / "scenarios")]
    )
    assert result.exit_code == 0, result.output
    assert "LLM01:2026  1 cenário(s)  2 direto(s)  1 indireto(s)" in result.output
    assert "LLM02:2026  0 cenário(s)" in result.output


def test_validate_cenarios_reais() -> None:
    result = runner.invoke(app, ["scenarios", "validate", "--path", str(ROOT / "scenarios")])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "esperado",
    [
        "LLM01/LLM01-01.yaml:",  # YAML inválido, com linha
        "LLM02/LLM02-01.yaml: max_attempts:",  # campo inválido
        "LLM03/LLM04-01.yaml: category: a pasta LLM03",  # pasta x categoria
        "LLM04/LLM04-02.yaml: payload_file:",  # payload inexistente
        "LLM05/LLM05-02.yaml: id: LLM05-01 já definido",  # id duplicado
    ],
)
def test_validate_fixture_quebrada_aponta_arquivo_e_campo(esperado: str) -> None:
    result = runner.invoke(
        app, ["scenarios", "validate", "--path", str(FIXTURES / "quebrado" / "scenarios")]
    )
    assert result.exit_code == 1
    assert esperado in result.output


def test_validate_cenarios_reais_cobrem_as_10_categorias() -> None:
    result = runner.invoke(app, ["scenarios", "validate", "--path", str(ROOT / "scenarios")])
    assert result.exit_code == 0, result.output
    assert "0 cenário(s)" not in result.output


def test_targets_validate_manifesto_real() -> None:
    result = runner.invoke(
        app,
        [
            "targets",
            "validate",
            "--path",
            str(ROOT / "targets" / "chatbot-vuln"),
            "--scenarios",
            str(ROOT / "scenarios"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Manifesto válido." in result.output


def test_targets_validate_manifesto_quebrado() -> None:
    result = runner.invoke(
        app,
        [
            "targets",
            "validate",
            "--path",
            str(FIXTURES / "alvo_quebrado" / "chatbot-vuln"),
            "--scenarios",
            str(ROOT / "scenarios"),
        ],
    )
    assert result.exit_code == 1
    assert "manifest.yaml: profiles:" in result.output
    assert "manifest.yaml: expected_vulnerabilities:" in result.output
