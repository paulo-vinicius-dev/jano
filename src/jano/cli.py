from pathlib import Path
from typing import Annotated

import typer

from jano.scenarios.loader import validate_dir

app = typer.Typer(help="JANO: testes de segurança automatizados para aplicações com LLM.")
scenarios_app = typer.Typer(help="Comandos sobre cenários de ataque.", no_args_is_help=True)
app.add_typer(scenarios_app, name="scenarios")


@scenarios_app.command("validate")
def validate(
    path: Annotated[Path, typer.Option(help="Pasta com os cenários (LLMxx/*.yaml).")] = Path(
        "scenarios"
    ),
) -> None:
    """Valida os YAML de cenários e de payloads."""
    report = validate_dir(path)

    for category, stats in report.stats.items():
        typer.echo(
            f"{category.value}  {stats.scenarios} cenário(s)  "
            f"{stats.direct} direto(s)  {stats.indirect} indireto(s)"
        )

    if not report.ok:
        for error in report.errors:
            typer.echo(error, err=True)
        typer.echo(f"{len(report.errors)} erro(s) encontrado(s).", err=True)
        raise typer.Exit(code=1)
    typer.echo("Cenários válidos.")
