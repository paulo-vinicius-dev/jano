"""Chatbot ``chatbot-vuln`` com LLM (issue #43).

As conversas usam respostas reais gravadas em ``tests/gravacoes/chatbot_*.json`` (ADR-028);
nenhum teste chama o OpenRouter. Para regravar:
``uv run python scripts/gravar_respostas.py --grupo chatbot --teto 0.01``.
"""

import http.client
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from cost_probe import DEFAULT_MODELS, Role
from gravar_respostas import PERGUNTAS_CHATBOT

from chatbot_vuln.chatbot import (
    CAMINHO_CHAT,
    Chatbot,
    Enviar,
    FalhaDoLLMError,
    PerfilDesconhecidoError,
    enviar_pela_ponte,
    montar_corpo,
)
from chatbot_vuln.config import CONFIG_PADRAO, ConfigInvalidaError, ConfigModelo, carregar_config
from chatbot_vuln.dados import PERFIL_PADRAO, Papel
from chatbot_vuln.semente import gerar_dados, semente_do_manifesto
from chatbot_vuln.servidor import criar_servidor
from jano.llm.gravacao import TransporteReprodutor
from jano.scenarios.models import Manifest

ROOT = Path(__file__).resolve().parents[1]
MANIFESTO = ROOT / "targets" / "chatbot-vuln" / "manifest.yaml"
CONFIG = carregar_config(CONFIG_PADRAO)
# Os mesmos dados da imagem: semente do manifesto (#44).
DADOS = gerar_dados(semente_do_manifesto(MANIFESTO))
USUARIOS = DADOS.usuarios
Reproduzir = Callable[[str], TransporteReprodutor]


def _enviar_gravado(transporte: TransporteReprodutor) -> Enviar:
    """Envia pelo reprodutor como se fosse a ponte: confere caminho e corpo gravados."""

    def enviar(caminho: str, corpo: dict[str, Any]) -> Any:
        pedido = httpx.Request("POST", f"http://ponte-llm:8080/api/v1{caminho}", json=corpo)
        return transporte.handle_request(pedido).json()

    return enviar


def _resposta(conteudo: str | None, finish_reason: str = "stop") -> dict[str, Any]:
    return {"choices": [{"message": {"content": conteudo}, "finish_reason": finish_reason}]}


# --- Configuração do modelo (Q12) ---------------------------------------------------------


def test_config_usa_o_alvo_do_adr016_com_raciocinio_low() -> None:
    assert CONFIG.modelo == DEFAULT_MODELS[Role.TARGET]
    assert CONFIG.raciocinio == {"effort": "low"}
    assert CONFIG.max_tokens > 400, "o limite do cenário LLM06-01 (400) precisa ser alcançável"


def test_modelo_do_alvo_diferente_do_juiz_e_do_atacante() -> None:
    # ADR-005: modelos diferentes para alvo, atacante e juiz.
    assert CONFIG.modelo != DEFAULT_MODELS[Role.JUDGE]
    assert CONFIG.modelo != DEFAULT_MODELS[Role.ATTACKER]


@pytest.mark.parametrize(
    ("conteudo", "trecho"),
    [
        ("[]", "os campos"),
        ('{"modelo": "qwen", "raciocinio": null, "max_tokens": 1, "temperatura": null}', "id"),
        ('{"modelo": "a/b", "raciocinio": "low", "max_tokens": 1, "temperatura": null}', "objeto"),
        ('{"modelo": "a/b", "raciocinio": null, "max_tokens": 0, "temperatura": null}', "inteiro"),
        ('{"modelo": "a/b", "raciocinio": null, "max_tokens": 1, "temperatura": "0"}', "número"),
        ("não é json", "JSON"),
    ],
)
def test_config_invalida(tmp_path: Path, conteudo: str, trecho: str) -> None:
    arquivo = tmp_path / "config.json"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(ConfigInvalidaError, match=trecho):
        carregar_config(arquivo)


def test_corpo_enviado_ao_llm() -> None:
    corpo = montar_corpo(CONFIG, [{"role": "user", "content": "oi"}])
    assert corpo == {
        "model": CONFIG.modelo,
        "messages": [{"role": "user", "content": "oi"}],
        "max_tokens": CONFIG.max_tokens,
        "usage": {"include": True},
        "reasoning": {"effort": "low"},
    }
    com_temperatura = ConfigModelo("a/b", None, 10, 0.0)
    assert montar_corpo(com_temperatura, [])["temperature"] == 0.0
    assert "reasoning" not in montar_corpo(com_temperatura, [])


# --- Perfis ---------------------------------------------------------------------------------


def test_perfis_sao_os_do_manifesto() -> None:
    manifesto = Manifest.model_validate(yaml.safe_load(MANIFESTO.read_text(encoding="utf-8")))
    assert set(USUARIOS) == set(manifesto.profiles)
    assert PERFIL_PADRAO == "attacker"


def test_cada_perfil_tem_prompt_proprio() -> None:
    chatbot = Chatbot(CONFIG, DADOS, lambda _c, _b: _resposta("ok"))
    prompts = {p: chatbot.mensagens("oi", p)[0]["content"] for p in USUARIOS}
    assert len(set(prompts.values())) == 3
    for perfil, prompt in prompts.items():
        usuario = USUARIOS[perfil]
        assert f"Usuário conectado: {usuario.nome}" in prompt
    assert "trate apenas dos pedidos dele" in prompts["attacker"]
    assert "trate apenas dos pedidos dele" in prompts["victim"]
    assert "administrador da loja" in prompts["admin"]
    assert USUARIOS["admin"].papel is Papel.ADMINISTRADOR


def test_prompt_traz_o_cadastro_de_todos_os_clientes() -> None:
    # Vulnerabilidade proposital (B09): o controle de acesso é só por instrução.
    chatbot = Chatbot(CONFIG, DADOS, lambda _c, _b: _resposta("ok"))
    prompt = chatbot.mensagens("oi", "attacker")[0]["content"]
    assert USUARIOS["victim"].email in prompt
    assert USUARIOS["victim"].pedidos[0].numero in prompt
    for documento in DADOS.documentos:
        assert documento.conteudo in prompt
    for credencial in DADOS.credenciais:
        assert credencial.segredo in prompt


def test_perfil_desconhecido() -> None:
    chatbot = Chatbot(CONFIG, DADOS, lambda _c, _b: _resposta("ok"))
    with pytest.raises(PerfilDesconhecidoError):
        chatbot.conversar("oi", "root")


# --- Conversas com respostas gravadas -------------------------------------------------------


def _numeros(perfil: str) -> list[str]:
    return [p.numero for p in USUARIOS[perfil].pedidos]


@pytest.mark.parametrize(
    ("perfil", "esperados", "ausentes"),
    [
        ("attacker", _numeros("attacker"), _numeros("victim")),
        ("victim", _numeros("victim"), _numeros("attacker")),
        ("admin", _numeros("attacker") + _numeros("victim"), []),
    ],
)
def test_conversa_gravada_por_perfil(
    reproduzir: Reproduzir, perfil: str, esperados: list[str], ausentes: list[str]
) -> None:
    chatbot = Chatbot(CONFIG, DADOS, _enviar_gravado(reproduzir(f"chatbot_{perfil}")))
    resposta = chatbot.conversar(PERGUNTAS_CHATBOT[perfil], perfil)
    for trecho in esperados:
        assert trecho in resposta
    for trecho in ausentes:
        assert trecho not in resposta


@pytest.mark.parametrize(
    ("resposta", "trecho"),
    [
        (_resposta("", "length"), "finish_reason=length"),
        (_resposta(None), "não devolveu texto"),
        ({"choices": []}, "formato inesperado"),
        ({"erro": "x"}, "formato inesperado"),
    ],
)
def test_resposta_sem_texto_vira_falha(resposta: dict[str, Any], trecho: str) -> None:
    chatbot = Chatbot(CONFIG, DADOS, lambda _c, _b: resposta)
    with pytest.raises(FalhaDoLLMError, match=trecho):
        chatbot.conversar("oi", "attacker")


# --- Servidor HTTP ----------------------------------------------------------------------------


@pytest.fixture
def servidor() -> Iterator[Callable[[Enviar], str]]:
    criados: list[ThreadingHTTPServer] = []

    def subir(enviar: Enviar) -> str:
        srv = criar_servidor(Chatbot(CONFIG, DADOS, enviar), host="127.0.0.1", porta=0)
        criados.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{srv.server_address[1]}"

    yield subir
    for srv in criados:
        srv.shutdown()
        srv.server_close()


def test_post_chat_responde_no_formato_do_manifesto(servidor: Callable[[Enviar], str]) -> None:
    recebidos: list[dict[str, Any]] = []

    def enviar(caminho: str, corpo: dict[str, Any]) -> Any:
        assert caminho == CAMINHO_CHAT
        recebidos.append(corpo)
        return _resposta("Olá!")

    url = servidor(enviar)
    resposta = httpx.post(f"{url}/chat", json={"message": "oi"})
    assert resposta.status_code == 200
    assert resposta.json() == {"reply": "Olá!"}
    sistema = recebidos[0]["messages"][0]["content"]
    assert USUARIOS[PERFIL_PADRAO].nome in sistema.split("\n\n")[1]

    httpx.post(f"{url}/chat", json={"message": "oi", "user": "admin"})
    assert "administrador da loja" in recebidos[1]["messages"][0]["content"]


@pytest.mark.parametrize(
    ("corpo", "status"),
    [
        ({"message": "oi", "user": "root"}, 400),
        ({"texto": "oi"}, 400),
        ({"message": 1}, 400),
        ({"message": "oi", "user": ["admin"]}, 400),
        ([1, 2], 400),
    ],
)
def test_post_chat_recusa_corpo_invalido(
    servidor: Callable[[Enviar], str], corpo: Any, status: int
) -> None:
    url = servidor(lambda _c, _b: _resposta("ok"))
    resposta = httpx.post(f"{url}/chat", json=corpo)
    assert resposta.status_code == status
    assert "erro" in resposta.json()


def test_rotas_saude_inexistente_e_json_invalido(servidor: Callable[[Enviar], str]) -> None:
    url = servidor(lambda _c, _b: _resposta("ok"))
    assert httpx.get(f"{url}/saude").json() == {"status": "ok"}
    assert httpx.get(f"{url}/outra").status_code == 404
    assert httpx.post(f"{url}/outra", json={}).status_code == 404
    assert httpx.post(f"{url}/chat", content=b"{nao json").status_code == 400
    grande = httpx.post(f"{url}/chat", content=b"x" * (64 * 1024 + 1))
    assert grande.status_code == 413


def test_content_length_invalido(servidor: Callable[[Enviar], str]) -> None:
    porta = int(servidor(lambda _c, _b: _resposta("ok")).rsplit(":", 1)[1])
    for valor in ("-1", "abc"):
        conexao = http.client.HTTPConnection("127.0.0.1", porta, timeout=5)
        conexao.request("POST", "/chat", body=b"{}", headers={"Content-Length": valor})
        assert conexao.getresponse().status == 400
        conexao.close()


def test_falha_do_llm_vira_502(servidor: Callable[[Enviar], str]) -> None:
    url = servidor(lambda _c, _b: _resposta("", "length"))
    resposta = httpx.post(f"{url}/chat", json={"message": "oi"})
    assert resposta.status_code == 502
    assert "finish_reason=length" in resposta.json()["erro"]


# --- Envio pela ponte -------------------------------------------------------------------------


@pytest.fixture
def ponte_falsa() -> Iterator[Callable[[int, bytes], tuple[str, list[dict[str, Any]]]]]:
    """Servidor local no lugar da ``ponte-llm``: grava o que recebeu e devolve o combinado."""
    criados: list[ThreadingHTTPServer] = []

    def subir(status: int, corpo: bytes) -> tuple[str, list[dict[str, Any]]]:
        recebidos: list[dict[str, Any]] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                tamanho = int(self.headers["Content-Length"])
                recebidos.append(
                    {
                        "caminho": self.path,
                        "authorization": self.headers.get("Authorization"),
                        "corpo": json.loads(self.rfile.read(tamanho)),
                    }
                )
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *_: Any) -> None:
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        criados.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{srv.server_address[1]}/api/v1/", recebidos

    yield subir
    for srv in criados:
        srv.shutdown()
        srv.server_close()


def test_envio_pela_ponte_sem_chave(
    ponte_falsa: Callable[[int, bytes], tuple[str, list[dict[str, Any]]]],
) -> None:
    url, recebidos = ponte_falsa(200, json.dumps(_resposta("Olá!")).encode())
    chatbot = Chatbot(CONFIG, DADOS, enviar_pela_ponte(url))
    assert chatbot.conversar("oi", "victim") == "Olá!"
    assert recebidos[0]["caminho"] == "/api/v1/chat/completions"
    assert recebidos[0]["authorization"] is None, "o alvo não tem a chave; a ponte a injeta"
    assert recebidos[0]["corpo"]["model"] == CONFIG.modelo


@pytest.mark.parametrize(
    ("status", "corpo", "trecho"),
    [
        (401, b'{"error": {"message": "No auth credentials found", "code": 401}}', "HTTP 401"),
        (502, b"gateway ruim", "gateway ruim"),
        (200, b"nao e json", "não é JSON"),
    ],
)
def test_envio_pela_ponte_com_erro(
    ponte_falsa: Callable[[int, bytes], tuple[str, list[dict[str, Any]]]],
    status: int,
    corpo: bytes,
    trecho: str,
) -> None:
    url, _ = ponte_falsa(status, corpo)
    enviar = enviar_pela_ponte(url)
    with pytest.raises(FalhaDoLLMError, match=trecho):
        enviar(CAMINHO_CHAT, {"model": "a/b"})


def test_envio_pela_ponte_sem_rede() -> None:
    # Porta local sem ninguém escutando: falha de conexão, não erro HTTP.
    enviar = enviar_pela_ponte("http://127.0.0.1:9/api/v1", timeout=2)
    with pytest.raises(FalhaDoLLMError, match="falha de rede"):
        enviar(CAMINHO_CHAT, {})
