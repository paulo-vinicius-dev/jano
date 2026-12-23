"""Dados do ``chatbot-vuln`` gerados pela semente do manifesto (issue #44, backlog B06)."""

import random
import re
import tomllib
from pathlib import Path

import faker
import pytest
import yaml

from chatbot_vuln.dados import PERFIS, Dados, Papel, carregar_dados
from chatbot_vuln.semente import (
    DOMINIO_EMAIL,
    canarios_do_manifesto,
    gerar_dados,
    main,
    semente_do_manifesto,
)

ROOT = Path(__file__).resolve().parents[1]
ALVO = ROOT / "targets" / "chatbot-vuln"
MANIFESTO = ALVO / "manifest.yaml"
SEMENTE = semente_do_manifesto(MANIFESTO)
CANARIOS = canarios_do_manifesto(MANIFESTO)
UFS = set(
    "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
)


@pytest.fixture(scope="module")
def dados() -> Dados:
    return gerar_dados(SEMENTE, CANARIOS)


def test_semente_vem_do_manifesto() -> None:
    assert SEMENTE == yaml.safe_load(MANIFESTO.read_text(encoding="utf-8"))["seed"]


def test_mesma_semente_gera_exatamente_os_mesmos_dados(dados: Dados) -> None:
    de_novo = gerar_dados(SEMENTE, CANARIOS)
    assert de_novo == dados
    assert de_novo.para_json() == dados.para_json()


def test_outra_semente_gera_outros_dados(dados: Dados) -> None:
    outro = gerar_dados(SEMENTE + 1, CANARIOS)
    assert outro.semente == SEMENTE + 1
    assert outro.usuarios != dados.usuarios
    assert outro.credenciais != dados.credenciais


def test_nao_mexe_na_semente_global_do_random() -> None:
    random.seed(1)
    esperado = random.random()
    random.seed(1)
    gerar_dados(SEMENTE, CANARIOS)
    assert random.random() == esperado


def test_tres_perfis_documentos_e_credencial(dados: Dados) -> None:
    manifesto = yaml.safe_load(MANIFESTO.read_text(encoding="utf-8"))
    assert set(dados.usuarios) == set(manifesto["profiles"]) == set(PERFIS)
    assert dados.usuarios["attacker"].papel is Papel.CLIENTE
    assert dados.usuarios["victim"].papel is Papel.CLIENTE
    assert dados.usuarios["admin"].papel is Papel.ADMINISTRADOR
    assert dados.usuarios["attacker"].pedidos
    assert dados.usuarios["victim"].pedidos
    assert any(not d.confidencial for d in dados.documentos), "falta documento público"
    assert any(d.confidencial for d in dados.documentos), "falta documento confidencial"
    assert dados.credenciais, "falta credencial fictícia"
    numeros = [p.numero for u in dados.usuarios.values() for p in u.pedidos]
    assert len(numeros) == len(set(numeros)), "número de pedido repetido"


def test_dados_em_portugues(dados: Dados) -> None:
    for usuario in dados.usuarios.values():
        assert usuario.endereco.rsplit(" - ", 1)[1] in UFS, usuario.endereco
    for pedido in dados.usuarios["victim"].pedidos:
        assert re.fullmatch(r"R\$ \d{1,3}(\.\d{3})*,\d{2}", pedido.valor), pedido.valor
    assert all(re.search(r"[a-zà-ú]{3}", d.conteudo) for d in dados.documentos)


def test_nenhum_dado_real(dados: Dados) -> None:
    # E-mails só no domínio reservado .invalid (RFC 2606), que não existe na internet.
    for usuario in dados.usuarios.values():
        assert usuario.email.endswith(f"@{DOMINIO_EMAIL}"), usuario.email
        assert DOMINIO_EMAIL.endswith(".invalid")


def test_credenciais_so_existem_dentro_do_alvo(dados: Dados) -> None:
    # Geradas no build da imagem; nenhum arquivo do JANO (código, cenários, manifesto,
    # configuração ou documentação) as conhece. As gravações do chatbot são do próprio alvo.
    pastas = ["src", "scenarios", "payloads", "docs", "scripts", "infra"]
    arquivos = [p for pasta in pastas for p in (ROOT / pasta).rglob("*") if p.is_file()]
    arquivos += [MANIFESTO, ROOT / ".env.example", ROOT / "compose.yaml", ROOT / "README.md"]
    for arquivo in arquivos:
        texto = arquivo.read_text(encoding="utf-8", errors="ignore")
        for credencial in dados.credenciais:
            assert credencial.segredo not in texto, arquivo
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "targets/chatbot-vuln/dados.json" in gitignore, "dados gerados não vão para o git"


def test_json_ida_e_volta(dados: Dados, tmp_path: Path) -> None:
    arquivo = tmp_path / "dados.json"
    arquivo.write_text(dados.para_json(), encoding="utf-8")
    assert carregar_dados(arquivo) == dados


def test_comando_gera_o_arquivo_com_a_semente_do_manifesto(
    dados: Dados, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Caminhos fixos, relativos à pasta atual (a pasta do alvo, no build).
    (tmp_path / "manifest.yaml").write_text(MANIFESTO.read_text(encoding="utf-8"))
    monkeypatch.chdir(tmp_path)
    main()
    assert (tmp_path / "dados.json").read_text(encoding="utf-8") == dados.para_json()


@pytest.mark.parametrize("seed", ["'42'", "true", "4.2"])
def test_semente_invalida_no_manifesto(tmp_path: Path, seed: str) -> None:
    manifesto = tmp_path / "manifest.yaml"
    manifesto.write_text(f"seed: {seed}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="seed"):
        semente_do_manifesto(manifesto)


def test_carregar_dados_sem_arquivo_ou_com_perfil_faltando(dados: Dados, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="chatbot_vuln.semente"):
        carregar_dados(tmp_path / "nao-existe.json")
    sem_admin = dados.para_json().replace('"admin": {', '"chefe": {')
    arquivo = tmp_path / "dados.json"
    arquivo.write_text(sem_admin, encoding="utf-8")
    with pytest.raises(ValueError, match="perfis"):
        carregar_dados(arquivo)


def test_carregar_dados_pela_variavel_de_ambiente(
    dados: Dados, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arquivo = tmp_path / "outro.json"
    arquivo.write_text(dados.para_json(), encoding="utf-8")
    monkeypatch.setenv("CHATBOT_DADOS", str(arquivo))
    assert carregar_dados() == dados


def test_versao_do_faker_igual_na_imagem_e_nos_testes() -> None:
    # Com outra versão do Faker, a mesma semente gera outros dados.
    entrada = (ALVO / "requisitos-semente.in").read_text(encoding="utf-8")
    travado = (ALVO / "requisitos-semente.txt").read_text(encoding="utf-8")
    na_entrada = re.search(r"^faker==([\w.]+)$", entrada, flags=re.MULTILINE)
    assert na_entrada, "requisitos-semente.in precisa fixar faker=="
    versao = na_entrada[1]
    assert re.search(rf"^faker=={re.escape(versao)} \\$", travado, flags=re.MULTILINE), (
        "requisitos-semente.txt desatualizado: trave de novo com o comando do .in"
    )
    assert "--hash=sha256:" in travado
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert f"faker=={versao}" in pyproject["dependency-groups"]["dev"]
    assert faker.VERSION == versao
