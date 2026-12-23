# Ambiente Docker Compose

O ambiente do JANO roda em Docker Compose (`compose.yaml` na raiz). As decisões estão na
issue #25 e no ADR-023 do vault do projeto.

## Rede `internal`

Todos os serviços ficam na rede `internal`, declarada com `internal: true`: os contêineres
conversam entre si, mas não resolvem nomes externos nem alcançam IPs da internet. Nenhuma
porta é publicada no host. A única saída prevista, uma ponte só para o OpenRouter, entra na
issue #27.

## Alvos e profiles

Cada alvo tem um profile com o mesmo nome da sua pasta em `targets/`. Sem profile,
`docker compose up` não sobe nenhum alvo.

```bash
docker compose --profile chatbot-vuln up -d --build --wait   # sobe o chatbot-vuln
docker compose --profile chatbot-vuln down                   # derruba
```

Enquanto não existe outro serviço sem profile (o PostgreSQL entra na #26), `docker compose up`
sem profile termina com `no service selected`.

O `chatbot-vuln` ainda é **provisório**: `targets/chatbot-vuln/servidor_provisorio.py` só
devolve a mensagem recebida (`POST /chat` com `{"message": ...}` responde `{"reply": "eco: ..."}`).
O chatbot com LLM e canários entra na S2.

## Regras para os contêineres dos alvos

- usuário não root (`10001:10001`);
- sistema de arquivos só de leitura (`read_only`), com `/tmp` em memória;
- sem capabilities (`cap_drop: [ALL]`) e com `no-new-privileges`;
- sem volumes do host e sem portas publicadas;
- imagens de terceiros fixadas só por digest (`python@sha256:...`), nunca por tag; o comentário
  ao lado diz qual tag o digest representa (hoje, `python:3.12-slim`).

`tests/test_compose.py` confere essas regras na configuração do Compose.

## Como comprovar o isolamento

Com o alvo no ar, a sonda roda dentro da rede `internal`:

```bash
docker compose --profile chatbot-vuln up -d --build --wait
docker compose run --rm -T sonda < scripts/sonda_isolamento.py
```

A sonda confere três coisas e sai com código 0 só se todas derem o resultado esperado:

| Verificação | Esperado |
|---|---|
| `alvo_responde` | o `chatbot-vuln` responde pela rede interna (controle positivo) |
| `dns_externo_bloqueado` | `example.com` não resolve |
| `ip_externo_bloqueado` | a conexão a `1.1.1.1:443` falha |

O mesmo roteiro roda como teste de integração, também no CI:

```bash
uv run pytest -m integracao
```

O `pytest` padrão não roda os testes marcados com `integracao`, porque eles precisam do Docker.

## Atualizar o digest da imagem base

```bash
docker buildx imagetools inspect python:3.12-slim   # copie o campo Digest
```

Troque o digest no `targets/chatbot-vuln/Dockerfile` e no serviço `sonda` do `compose.yaml`, e
atualize o comentário com a tag, se ela mudar.
