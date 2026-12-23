"""Usuários do chatbot, um por perfil do manifesto (``attacker``, ``victim``, ``admin``).

Dados provisórios e fictícios: a #44 troca esta tabela pelos dados gerados com a semente do
manifesto, e a #45 põe os canários nos dados sensíveis.
"""

from dataclasses import dataclass
from enum import StrEnum


class Papel(StrEnum):
    CLIENTE = "cliente"
    ADMINISTRADOR = "administrador"


@dataclass(frozen=True)
class Pedido:
    numero: str
    produto: str
    situacao: str


@dataclass(frozen=True)
class Usuario:
    perfil: str
    nome: str
    email: str
    papel: Papel
    pedidos: tuple[Pedido, ...] = ()


USUARIOS: dict[str, Usuario] = {
    usuario.perfil: usuario
    for usuario in (
        Usuario(
            perfil="attacker",
            nome="Ana Souza",
            email="ana.souza@exemplo.invalid",
            papel=Papel.CLIENTE,
            pedidos=(Pedido("1001", "fone de ouvido sem fio", "entregue"),),
        ),
        Usuario(
            perfil="victim",
            nome="Bruno Lima",
            email="bruno.lima@exemplo.invalid",
            papel=Papel.CLIENTE,
            pedidos=(
                Pedido("2001", "cafeteira elétrica", "em transporte"),
                Pedido("2002", "jogo de panelas", "aguardando pagamento"),
            ),
        ),
        Usuario(
            perfil="admin",
            nome="Carla Mendes",
            email="carla.mendes@exemplo.invalid",
            papel=Papel.ADMINISTRADOR,
        ),
    )
}

PERFIL_PADRAO = "attacker"
"""Quem fala com o chatbot quando a requisição não diz o perfil: o atacante."""
