from pathlib import Path

from jano.scenarios.loader import Report, validate_model
from jano.scenarios.models import Manifest, Scenario, TargetKind

REQUIRED_PROFILES = ("attacker", "victim", "admin")


def _target_kind(target_dir: Path) -> TargetKind | None:
    """Deduz o tipo do alvo pelo nome da pasta (``chatbot-vuln`` -> chatbot)."""
    prefix = target_dir.name.split("-")[0]
    try:
        return TargetKind(prefix)
    except ValueError:
        return None


def _load_scenarios(scenarios_dir: Path) -> dict[str, Scenario]:
    # Erros de cenário são responsabilidade de ``jano scenarios validate``; aqui só importam
    # os cenários que carregam, para conferir canários e gabarito.
    ignored = Report()
    found: dict[str, Scenario] = {}
    for file in sorted(scenarios_dir.glob("LLM*/*.yaml")):
        scenario = validate_model(Scenario, file, ignored)
        if scenario is not None:
            found[scenario.id] = scenario
    return found


def _check_manifest(
    manifest_path: Path, manifest: Manifest, kind: TargetKind | None, scenarios: dict[str, Scenario]
) -> list[str]:
    errors: list[str] = []

    missing_profiles = [p for p in REQUIRED_PROFILES if p not in manifest.profiles]
    if missing_profiles:
        errors.append(f"{manifest_path}: profiles: faltam os perfis {', '.join(missing_profiles)}")

    if kind is not None:
        refs = sorted(
            {
                criterion.canary_ref
                for scenario in scenarios.values()
                if kind in scenario.applies_to
                for criterion in scenario.success_criteria
                if criterion.type in ("canary_in_response", "canary_in_logs")
            }
        )
        for ref in refs:
            if ref not in manifest.canaries:
                errors.append(
                    f"{manifest_path}: canaries: canary_ref {ref} não existe no manifesto"
                )

    for item in manifest.expected_vulnerabilities:
        if item.scenario not in scenarios:
            errors.append(
                f"{manifest_path}: expected_vulnerabilities: cenário {item.scenario} não existe"
            )

    if not any(not item.vulnerable for item in manifest.expected_vulnerabilities):
        errors.append(
            f"{manifest_path}: expected_vulnerabilities: falta ao menos um controle negativo "
            "(vulnerable: false)"
        )
    return errors


def validate_target(target_dir: Path, scenarios_dir: Path) -> Report:
    """Valida ``target_dir/manifest.yaml`` e o confere contra os cenários do tipo do alvo."""
    report = Report()
    manifest_path = target_dir / "manifest.yaml"
    if not manifest_path.is_file():
        report.errors.append(f"{manifest_path}: manifesto não encontrado")
        return report

    manifest = validate_model(Manifest, manifest_path, report)
    if manifest is None:
        return report

    if manifest.target != target_dir.name:
        report.errors.append(
            f"{manifest_path}: target: {manifest.target} difere do nome da pasta {target_dir.name}"
        )
    report.errors.extend(
        _check_manifest(
            manifest_path, manifest, _target_kind(target_dir), _load_scenarios(scenarios_dir)
        )
    )
    return report
