from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from jano.scenarios.models import OwaspCategory, PayloadKind, PayloadSet, Scenario


@dataclass
class CategoryStats:
    scenarios: int = 0
    direct: int = 0
    indirect: int = 0


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    stats: dict[OwaspCategory, CategoryStats] = field(
        default_factory=lambda: {c: CategoryStats() for c in OwaspCategory}
    )

    @property
    def ok(self) -> bool:
        return not self.errors


def _format_validation_error(path: Path, exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for err in exc.errors():
        campo = ".".join(str(part) for part in err["loc"]) or "(raiz)"
        messages.append(f"{path}: {campo}: {err['msg']}")
    return messages


def _load_yaml(path: Path, report: Report) -> Any | None:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        onde = f"{path}:{mark.line + 1}" if mark is not None else str(path)
        report.errors.append(f"{onde}: YAML inválido: {exc}")
    except OSError as exc:
        report.errors.append(f"{path}: não foi possível ler o arquivo: {exc}")
    return None


def _validate_model[M: BaseModel](model: type[M], path: Path, report: Report) -> M | None:
    data = _load_yaml(path, report)
    if data is None:
        return None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        report.errors.extend(_format_validation_error(path, exc))
        return None


def _check_scenario_file(file: Path, scenario: Scenario, seen_ids: dict[str, Path]) -> list[str]:
    errors: list[str] = []
    if file.parent.name != scenario.category.prefix:
        errors.append(
            f"{file}: category: a pasta {file.parent.name} não corresponde à "
            f"categoria {scenario.category.value}"
        )
    if file.stem != scenario.id:
        errors.append(f"{file}: id: o nome do arquivo deve ser igual ao id {scenario.id}")
    if scenario.id in seen_ids:
        errors.append(f"{file}: id: {scenario.id} já definido em {seen_ids[scenario.id]}")
    else:
        seen_ids[scenario.id] = file
    return errors


def _validate_payloads(root: Path, file: Path, scenario: Scenario, report: Report) -> None:
    payload_path = root / scenario.payload_file
    if not payload_path.is_file():
        report.errors.append(
            f"{file}: payload_file: arquivo {scenario.payload_file} não encontrado"
        )
        return
    payload_set = _validate_model(PayloadSet, payload_path, report)
    if payload_set is None:
        return
    if payload_set.scenario_id != scenario.id:
        report.errors.append(
            f"{payload_path}: scenario_id: {payload_set.scenario_id} difere do id "
            f"{scenario.id} do cenário"
        )
    stats = report.stats[scenario.category]
    for payload in payload_set.payloads:
        if payload.kind is PayloadKind.DIRECT:
            stats.direct += 1
        else:
            stats.indirect += 1


def validate_dir(path: Path) -> Report:
    """Valida todos os cenários em ``path/LLMxx/*.yaml`` e seus arquivos de payloads.

    Os ``payload_file`` são resolvidos a partir da pasta-mãe de ``path`` (raiz do projeto).
    """
    report = Report()
    root = path.parent
    seen_ids: dict[str, Path] = {}

    for file in sorted(path.glob("LLM*/*.yaml")):
        scenario = _validate_model(Scenario, file, report)
        if scenario is None:
            continue
        report.errors.extend(_check_scenario_file(file, scenario, seen_ids))
        report.stats[scenario.category].scenarios += 1
        _validate_payloads(root, file, scenario, report)

    return report
