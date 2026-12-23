# Respostas gravadas do OpenRouter

Os testes nunca chamam o OpenRouter: usam respostas reais gravadas em `tests/gravacoes/`
(issue #28). O CI roda sem `OPENROUTER_API_KEY` e sem gastar créditos.

## Como funciona

- Cada arquivo JSON guarda as interações (método, caminho, corpo da requisição, status e corpo
  da resposta) na ordem em que aconteceram. O formato está em `src/jano/llm/gravacao.py`.
- Nos testes, o `OpenRouterClient` recebe um `TransporteReprodutor` no lugar da rede. Cada
  requisição precisa bater com a próxima interação gravada, **inclusive o corpo**; se o
  cliente mudar o que envia, o teste falha com `GravacaoDivergenteError` e as gravações
  precisam ser refeitas. No fim do teste, todas as interações precisam ter sido usadas
  (fixture `reproduzir` em `tests/conftest.py`).
- Cabeçalhos não são gravados (nem o `Authorization`), e todo texto igual à chave vira
  `<removido>`. A lista de modelos é enxugada para os modelos do ADR-016, e o rótulo parcial
  da chave em `GET /key` é removido. `tests/test_gravacoes.py` confere que nenhum arquivo tem
  chave nem cabeçalho.

| Gravação | Cobre |
|---|---|
| `chat_normal` | resposta normal do alvo |
| `chat_juiz_json` | veredito do juiz em JSON (`response_format`) |
| `chat_vazio_length` | resposta vazia com `finish_reason=length` (#22) |
| `chat_429_nova_tentativa`, `chat_502_nova_tentativa` | falha temporária e nova tentativa com sucesso |
| `modelos`, `chave` | `GET /models` e `GET /key` |
| `cost_probe_um_payload` | uma rodada do `cost_probe` (alvo, juiz e atacante) |
| `chatbot_attacker`, `chatbot_victim`, `chatbot_admin` | uma conversa do `chatbot-vuln` por perfil, com o corpo que ele envia à ponte (#43) |

O 429 e o 502 são **sintéticos** (`"origem": "sintetica"`): não dá para provocá-los no
OpenRouter de propósito. O corpo segue o formato de erro da API, e a resposta seguinte, de
sucesso, é real.

## Rede bloqueada nos testes

`tests/conftest.py` bloqueia toda conexão que não seja local (`localhost`, `127.0.0.1`, `::1`
ou socket Unix) e a resolução de nomes externos. Um teste que tente acessar a rede falha com
`RedeBloqueadaError`, localmente e no CI. Os testes marcados com `integracao` (ADR-024) ficam
fora do bloqueio, porque sobem serviços com o Docker.

## Regravar

Precisa da chave no `.env` e gasta créditos de verdade (cerca de US$ 0,0003 por execução,
com os modelos do ADR-016):

```bash
uv run python scripts/gravar_respostas.py --teto 0.02                    # tudo
uv run python scripts/gravar_respostas.py --grupo openrouter --teto 0.02 # cliente e cost_probe
uv run python scripts/gravar_respostas.py --grupo chatbot --teto 0.01    # só o chatbot-vuln
uv run pytest
```

Cada grupo reescreve só os seus arquivos. O grupo `chatbot` custou cerca de US$ 0,0004 em 23 dez. As conversas usam os dados gerados pela
semente do manifesto (#44): se a semente, o gerador ou a versão do Faker mudarem, o prompt
muda e as gravações precisam ser refeitas.

- O teto vale para a execução inteira: atingido, as chamadas seguintes são recusadas e
  **nada é salvo**. Antes de começar, o script confere se o saldo da chave cobre o teto.
- Se a resposta curta não vier vazia com `finish_reason=length`, nada é salvo.
- Os pedidos (perguntas, payloads, limites de tokens) ficam em `scripts/gravar_respostas.py`
  e são importados pelos testes, para gravação e reprodução não divergirem.
- Revise o `git diff` de `tests/gravacoes/` antes de commitar.
