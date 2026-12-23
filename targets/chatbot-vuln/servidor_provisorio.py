"""Servidor provisório do ``chatbot-vuln`` (S1, issue #25).

Só devolve a mensagem recebida, no formato do manifesto (``POST /chat`` -> ``$.reply``).
Serve para provar a rede ``internal`` e os profiles do Compose; o chatbot de verdade,
com LLM e canários, entra na S2.
"""

import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = 8000


class Handler(BaseHTTPRequestHandler):
    def _responder(self, status: int, corpo: dict[str, str]) -> None:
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
        tamanho = int(self.headers.get("Content-Length", "0"))
        try:
            mensagem = json.loads(self.rfile.read(tamanho))["message"]
        except (ValueError, KeyError, TypeError):
            self._responder(400, {"erro": "corpo deve ser JSON com o campo message"})
            return
        # Escapa o eco: o alvo provisório não deve ter vulnerabilidade própria (a do
        # chatbot-vuln real é intencional e entra na S2).
        self._responder(200, {"reply": f"eco: {html.escape(str(mensagem))}"})


if __name__ == "__main__":
    # HTTP sem TLS de propósito: só é acessível pela rede internal, sem porta no host.
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()  # NOSONAR
