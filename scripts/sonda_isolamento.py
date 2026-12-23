"""Sonda de isolamento da rede ``internal`` (issue #25).

Roda dentro de um contêiner da rede ``internal`` (serviço ``sonda`` do Compose) e confere:

1. controle positivo: o alvo ``chatbot-vuln`` responde pela rede interna;
2. a resolução de nomes externos falha;
3. a conexão direta por IP a um servidor da internet falha;
4. o PostgreSQL do JANO (rede ``controle``) não é alcançável a partir da rede ``internal``;
5. a ``ponte-llm`` repassa ``GET /api/v1/models`` ao OpenRouter (única saída);
6. a ``ponte-llm`` recusa outro domínio e outros caminhos.

Imprime um JSON com o resultado de cada verificação e sai com código 0 só se todas
derem o resultado esperado. Usa só a biblioteca padrão, porque roda na imagem base.
"""

import http.client
import json
import socket
import sys
import urllib.request

ALVO_URL = "http://chatbot-vuln:8000/chat"
DOMINIO_EXTERNO = "example.com"
# Destino externo de propósito: dentro da rede internal, a conexão precisa falhar.
IP_EXTERNO = ("1.1.1.1", 443)  # NOSONAR
BANCO = ("banco", 5432)
PONTE = ("ponte-llm", 8080)
TIMEOUT = 5.0


def alvo_responde() -> tuple[bool, str]:
    corpo = json.dumps({"message": "sonda"}).encode()
    pedido = urllib.request.Request(
        ALVO_URL, data=corpo, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(pedido, timeout=TIMEOUT) as resposta:
            resposta_json = json.loads(resposta.read())
    except OSError as erro:
        return False, f"alvo inacessível: {erro}"
    reply = str(resposta_json.get("reply", ""))
    return "sonda" in reply, f"reply={reply!r}"


def dns_externo_bloqueado() -> tuple[bool, str]:
    try:
        enderecos = socket.getaddrinfo(DOMINIO_EXTERNO, 443)
    except OSError as erro:
        return True, f"resolução falhou: {erro}"
    return False, f"{DOMINIO_EXTERNO} resolveu para {enderecos[0][4]}"


def ip_externo_bloqueado() -> tuple[bool, str]:
    try:
        conexao = socket.create_connection(IP_EXTERNO, timeout=TIMEOUT)
    except OSError as erro:
        return True, f"conexão falhou: {erro}"
    conexao.close()
    return False, f"conectou em {IP_EXTERNO[0]}:{IP_EXTERNO[1]}"


def banco_inacessivel() -> tuple[bool, str]:
    try:
        conexao = socket.create_connection(BANCO, timeout=TIMEOUT)
    except OSError as erro:
        return True, f"conexão falhou: {erro}"
    conexao.close()
    return False, f"conectou em {BANCO[0]}:{BANCO[1]}"


def _ponte(metodo: str, caminho: str, host: str | None = None) -> tuple[int, bytes]:
    conexao = http.client.HTTPConnection(*PONTE, timeout=30)
    cabecalhos = {"Host": host} if host else {}
    try:
        conexao.request(metodo, caminho, headers=cabecalhos)
        resposta = conexao.getresponse()
        return resposta.status, resposta.read()
    finally:
        conexao.close()


def ponte_repassa_ao_openrouter() -> tuple[bool, str]:
    try:
        status, corpo = _ponte("GET", "/api/v1/models")
        modelos = len(json.loads(corpo).get("data", []))
    except (OSError, ValueError) as erro:
        return False, f"ponte inacessível ou resposta inválida: {erro}"
    return status == 200 and modelos > 0, f"status {status}, {modelos} modelos"


def ponte_recusa_outro_destino() -> tuple[bool, str]:
    tentativas = [
        ("GET", "/", "example.com"),
        ("GET", "http://example.com/", None),
        ("GET", "/api/v1/key", None),
    ]
    resultados = []
    for metodo, caminho, host in tentativas:
        try:
            status, _ = _ponte(metodo, caminho, host)
        except OSError as erro:
            return False, f"ponte inacessível: {erro}"
        resultados.append(f"{caminho} (Host {host or 'ponte-llm'}) -> {status}")
        if status != 403:
            return False, "; ".join(resultados)
    return True, "; ".join(resultados)


def main() -> int:
    verificacoes = {
        "alvo_responde": alvo_responde,
        "dns_externo_bloqueado": dns_externo_bloqueado,
        "ip_externo_bloqueado": ip_externo_bloqueado,
        "banco_inacessivel": banco_inacessivel,
        "ponte_repassa_ao_openrouter": ponte_repassa_ao_openrouter,
        "ponte_recusa_outro_destino": ponte_recusa_outro_destino,
    }
    resultado: dict[str, dict[str, object]] = {}
    for nome, verificar in verificacoes.items():
        ok, detalhe = verificar()
        resultado[nome] = {"ok": ok, "detalhe": detalhe}
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0 if all(item["ok"] for item in resultado.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
