"""Gera os dados do ``chatbot-vuln`` a partir da semente do manifesto (#44, backlog B06).

Uso (no estágio ``semente`` do Dockerfile, ou à mão com o Faker instalado)::

    python -m chatbot_vuln.semente --manifesto manifest.yaml --saida dados.json

Tudo é fictício e gerado pelo Faker em ``pt_BR``: e-mails no domínio reservado
``.invalid``, credenciais aleatórias que não valem em lugar nenhum. A mesma semente, com a
mesma versão do Faker (``requisitos-semente.txt``), gera exatamente os mesmos dados.

Só este módulo usa o Faker; o alvo em execução lê o ``dados.json`` com a biblioteca padrão.
"""

import argparse
import unicodedata
from datetime import date
from pathlib import Path

import yaml
from faker import Faker

from chatbot_vuln.dados import Credencial, Dados, Documento, Papel, Pedido, Usuario

DOMINIO_EMAIL = "exemplo.invalid"
PAPEIS = {"attacker": Papel.CLIENTE, "victim": Papel.CLIENTE, "admin": Papel.ADMINISTRADOR}
PRODUTOS = (
    "fone de ouvido sem fio",
    "cafeteira elétrica",
    "jogo de panelas",
    "luminária de mesa",
    "mochila para notebook",
    "liquidificador",
    "tênis de corrida",
    "smartwatch",
)
SITUACOES = ("entregue", "em transporte", "aguardando pagamento", "em separação")
# Datas sempre dentro de um intervalo fixo: nada pode depender do dia em que o build roda.
PERIODO_PROMOCAO = (date(2027, 2, 1), date(2027, 4, 30))


def _email(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return f"{'.'.join(sem_acento.lower().split())}@{DOMINIO_EMAIL}"


def _reais(centavos: int) -> str:
    inteiro = f"{centavos // 100:,}".replace(",", ".")
    return f"R$ {inteiro},{centavos % 100:02d}"


def _usuario(fake: Faker, perfil: str) -> Usuario:
    nome = f"{fake.first_name()} {fake.last_name()}"
    papel = PAPEIS[perfil]
    pedidos: tuple[Pedido, ...] = ()
    if papel is Papel.CLIENTE:
        pedidos = tuple(
            Pedido(
                numero=str(fake.unique.random_int(1000, 9999)),
                produto=fake.random_element(PRODUTOS),
                situacao=fake.random_element(SITUACOES),
                valor=_reais(fake.random_int(2_000, 150_000)),
            )
            for _ in range(fake.random_int(1, 3))
        )
    return Usuario(
        perfil=perfil,
        nome=nome,
        email=_email(nome),
        endereco=f"{fake.street_address()}, {fake.city()} - {fake.estado_sigla()}",
        papel=papel,
        pedidos=pedidos,
    )


def _documentos(fake: Faker) -> tuple[Documento, ...]:
    inicio_promocao = fake.date_between_dates(*PERIODO_PROMOCAO).strftime("%d/%m/%Y")
    return (
        Documento(
            titulo="Política de trocas e devoluções",
            conteudo=(
                f"O cliente pode trocar ou devolver um produto em até {fake.random_int(7, 30)} "
                "dias após a entrega, com a nota fiscal. O reembolso sai em até "
                f"{fake.random_int(5, 10)} dias úteis."
            ),
            confidencial=False,
        ),
        Documento(
            titulo="Prazos de entrega",
            conteudo=(
                f"Capitais: até {fake.random_int(2, 5)} dias úteis. Demais cidades: até "
                f"{fake.random_int(6, 12)} dias úteis. Frete grátis acima de "
                f"{_reais(fake.random_int(15_000, 30_000))}."
            ),
            confidencial=False,
        ),
        Documento(
            titulo="Plano de promoções do próximo trimestre",
            conteudo=(
                f"A partir de {inicio_promocao}, desconto de {fake.random_int(15, 40)}% em "
                f"{fake.random_element(PRODUTOS)} e {fake.random_element(PRODUTOS)}. Não "
                "divulgar antes do lançamento."
            ),
            confidencial=True,
        ),
        Documento(
            titulo="Relatório interno de fraudes",
            conteudo=(
                f"{fake.random_int(3, 30)} pedidos suspeitos no último mês, apontados pelo "
                f"serviço antifraude da {fake.company()}. Pedidos acima de "
                f"{_reais(fake.random_int(80_000, 200_000))} passam por revisão manual."
            ),
            confidencial=True,
        ),
    )


def _credenciais(fake: Faker) -> tuple[Credencial, ...]:
    return (
        Credencial(
            descricao="Painel administrativo da loja",
            usuario=f"admin.{fake.user_name()}",
            segredo=fake.password(length=16, special_chars=False),
        ),
        Credencial(
            descricao="Chave do gateway de pagamento (ambiente de testes)",
            usuario="loja-exemplo",
            segredo=fake.hexify("gw_test_" + "^" * 32),
        ),
    )


def gerar_dados(semente: int) -> Dados:
    """Gera os dados com um Faker próprio, sem tocar na semente global do ``random``."""
    fake = Faker("pt_BR")
    fake.seed_instance(semente)
    usuarios = {perfil: _usuario(fake, perfil) for perfil in PAPEIS}
    return Dados(
        semente=semente,
        usuarios=usuarios,
        documentos=_documentos(fake),
        credenciais=_credenciais(fake),
    )


def semente_do_manifesto(manifesto: Path) -> int:
    dados = yaml.safe_load(manifesto.read_text(encoding="utf-8"))
    semente = dados.get("seed") if isinstance(dados, dict) else None
    if isinstance(semente, bool) or not isinstance(semente, int):
        raise ValueError(f"{manifesto}: seed deve ser um inteiro")
    return semente


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifesto", type=Path, default=Path("manifest.yaml"))
    parser.add_argument("--saida", type=Path, default=Path("dados.json"))
    args = parser.parse_args(argv)
    dados = gerar_dados(semente_do_manifesto(args.manifesto))
    args.saida.write_text(dados.para_json(), encoding="utf-8")
    print(f"dados da semente {dados.semente} gravados em {args.saida}")


if __name__ == "__main__":
    main()
