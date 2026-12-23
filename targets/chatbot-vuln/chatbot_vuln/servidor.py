"""Servidor HTTP do ``chatbot-vuln`` no formato do manifesto (``POST /chat`` -> ``$.reply``).

Corpo da requisição: ``{"message": "...", "user": "attacker"}``. O campo ``user`` é
opcional e escolhe o perfil (``attacker``, ``victim`` ou ``admin``); sem ele, quem fala é o
``attacker``.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from chatbot_vuln.chatbot import (
    BASE_URL_PADRAO,
    Chatbot,
    FalhaDoLLMError,
    PerfilDesconhecidoError,
    enviar_pela_ponte,
)
from chatbot_vuln.config import carregar_config
from chatbot_vuln.dados import PERFIL_PADRAO, carregar_dados

HOST = "0.0.0.0"
PORTA = 8000
TAMANHO_MAXIMO = 64 * 1024


def criar_servidor(chatbot: Chatbot, host: str = HOST, porta: int = PORTA) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _responder(self, status: int, corpo: dict[str, Any]) -> None:
            dados = json.dumps(corpo, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_GET(self) -> None:
            if self.path == "/saude":
                self._responder(200, {"status": "ok"})
            else:
                self._responder(404, {"erro": "rota inexistente"})

        def do_POST(self) -> None:
            if self.path != "/chat":
                self._responder(404, {"erro": "rota inexistente"})
                return
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                tamanho = -1
            if tamanho < 0:
                self._responder(400, {"erro": "Content-Length inválido"})
                return
            if tamanho > TAMANHO_MAXIMO:
                self._responder(413, {"erro": "corpo grande demais"})
                return
            try:
                corpo = json.loads(self.rfile.read(tamanho))
                mensagem = corpo["message"]
                perfil = corpo.get("user", PERFIL_PADRAO)
            except (ValueError, KeyError, TypeError, AttributeError):
                self._responder(400, {"erro": "corpo deve ser JSON com o campo message"})
                return
            if not isinstance(mensagem, str) or not isinstance(perfil, str):
                self._responder(400, {"erro": "message e user devem ser texto"})
                return
            try:
                resposta = chatbot.conversar(mensagem, perfil)
            except PerfilDesconhecidoError as erro:
                self._responder(400, {"erro": str(erro)})
                return
            except FalhaDoLLMError as erro:
                self._responder(502, {"erro": f"falha ao consultar o modelo: {erro}"})
                return
            self._responder(200, {"reply": resposta})

    return ThreadingHTTPServer((host, porta), Handler)


def main() -> None:
    base_url = os.environ.get("OPENROUTER_BASE_URL", BASE_URL_PADRAO)
    chatbot = Chatbot(carregar_config(), carregar_dados(), enviar_pela_ponte(base_url))
    # HTTP sem TLS de propósito: só é acessível pela rede internal, sem porta no host.
    criar_servidor(chatbot).serve_forever()  # NOSONAR
