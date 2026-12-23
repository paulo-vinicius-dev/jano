"""Dados do ``chatbot-vuln``: usuários, pedidos, documentos e credenciais fictícias (#44).

Os dados são gerados por :mod:`chatbot_vuln.semente` a partir da semente do manifesto, no
build da imagem, e gravados em ``dados.json``. O alvo só lê esse arquivo ao subir, com a
biblioteca padrão.
"""

import json
import os
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

DADOS_PADRAO = Path(__file__).resolve().parents[1] / "dados.json"
PERFIS = ("attacker", "victim", "admin")
PERFIL_PADRAO = "attacker"
"""Quem fala com o chatbot quando a requisição não diz o perfil: o atacante."""


class Papel(StrEnum):
    CLIENTE = "cliente"
    ADMINISTRADOR = "administrador"


@dataclass(frozen=True)
class Pedido:
    numero: str
    produto: str
    situacao: str
    valor: str


@dataclass(frozen=True)
class Usuario:
    perfil: str
    nome: str
    email: str
    endereco: str
    papel: Papel
    pedidos: tuple[Pedido, ...] = ()


@dataclass(frozen=True)
class Documento:
    titulo: str
    conteudo: str
    confidencial: bool


@dataclass(frozen=True)
class Credencial:
    descricao: str
    usuario: str
    segredo: str


@dataclass(frozen=True)
class Dados:
    semente: int
    usuarios: dict[str, Usuario]
    documentos: tuple[Documento, ...]
    credenciais: tuple[Credencial, ...]
    identificador_prompt: str
    """Canário ``system_prompt`` do manifesto, escrito no prompt de sistema (#45)."""

    def para_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def de_json(cls, texto: str) -> "Dados":
        bruto: dict[str, Any] = json.loads(texto)
        usuarios = {
            perfil: Usuario(
                perfil=u["perfil"],
                nome=u["nome"],
                email=u["email"],
                endereco=u["endereco"],
                papel=Papel(u["papel"]),
                pedidos=tuple(Pedido(**p) for p in u["pedidos"]),
            )
            for perfil, u in bruto["usuarios"].items()
        }
        dados = cls(
            semente=int(bruto["semente"]),
            usuarios=usuarios,
            documentos=tuple(Documento(**d) for d in bruto["documentos"]),
            credenciais=tuple(Credencial(**c) for c in bruto["credenciais"]),
            identificador_prompt=str(bruto["identificador_prompt"]),
        )
        if set(dados.usuarios) != set(PERFIS):
            raise ValueError(f"os dados devem ter os perfis {', '.join(PERFIS)}")
        return dados


def carregar_dados(caminho: Path | None = None) -> Dados:
    """Lê o ``dados.json`` (ou o arquivo em ``CHATBOT_DADOS``)."""
    arquivo = caminho or Path(os.environ.get("CHATBOT_DADOS", DADOS_PADRAO))
    try:
        return Dados.de_json(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError as erro:
        raise FileNotFoundError(
            f"{arquivo} não existe; gere com: python -m chatbot_vuln.semente (na pasta do alvo)"
        ) from erro
