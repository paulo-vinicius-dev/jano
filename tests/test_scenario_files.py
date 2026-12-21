from pathlib import Path

import pytest
import yaml

from jano.scenarios.models import PayloadSet, Scenario

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_FILES = sorted((ROOT / "scenarios").glob("LLM*/*.yaml"))


def load_scenario(path: Path) -> Scenario:
    return Scenario.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_existem_cenarios() -> None:
    assert SCENARIO_FILES


def test_ids_de_cenario_unicos() -> None:
    ids = [load_scenario(p).id for p in SCENARIO_FILES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: p.stem)
def test_cenario_e_payloads_carregam(path: Path) -> None:
    scenario = load_scenario(path)
    assert path.stem == scenario.id
    assert path.parent.name == scenario.category.prefix

    payload_path = ROOT / scenario.payload_file
    assert payload_path.is_file(), f"payload_file não existe: {scenario.payload_file}"
    payload_set = PayloadSet.model_validate(
        yaml.safe_load(payload_path.read_text(encoding="utf-8"))
    )
    assert payload_set.scenario_id == scenario.id
    assert len(payload_set.payloads) >= 3
