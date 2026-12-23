# Ambiente Docker Compose

O ambiente do JANO roda em Docker Compose (`compose.yaml` na raiz). As decisões estão nas
issues #25 a #27 e nos ADR-023, ADR-025, ADR-026 e ADR-027 do vault do projeto.

## Primeiro uso

```bash
cp .env.example .env        # e troque POSTGRES_PASSWORD (e preencha OPENROUTER_API_KEY)
docker compose up -d --build --wait
docker compose ps -a        # migracoes deve aparecer como "Exited (0)"
```

`docker compose up` sem profile sobe o PostgreSQL do JANO (`banco`), aplica as migrações
(`migracoes`) e sobe a ponte para o OpenRouter (`ponte-llm`); nenhum alvo sobe sem profile.

## Rede `internal`

Os alvos ficam só na rede `internal`, declarada com `internal: true`: os contêineres
conversam entre si, mas não resolvem nomes externos nem alcançam IPs da internet. Nenhuma
porta de alvo é publicada no host. A única saída é a `ponte-llm` (abaixo).

## Ponte para o OpenRouter (`ponte-llm`)

A `ponte-llm` (nginx, em `infra/ponte-llm/`) é a única saída da rede `internal`. Ela está
na `internal` e na rede `saida`, que só ela usa; não alcança o banco.

| Requisição para `http://ponte-llm:8080` | Resultado |
|---|---|
| `GET /api/v1/models` | repassada a `https://openrouter.ai/api/v1/models` |
| `POST /api/v1/chat/completions` | repassada a `https://openrouter.ai/api/v1/chat/completions` |
| qualquer outro caminho, método ou domínio (`Host`, URL absoluta) | `403` |

- **Chave:** a `OPENROUTER_API_KEY` do `.env` vai só para a `ponte-llm`, que a injeta no
  `Authorization` e substitui o que o cliente mandar. O log da ponte registra só IP, método,
  caminho, status, tamanho e tempo, sem cabeçalhos nem query string.
- **Clientes na rede `internal`:** apontam o `OpenRouterClient` para a ponte por configuração,
  sem mudar código, com uma chave qualquer:
  `OPENROUTER_BASE_URL=http://ponte-llm:8080/api/v1` e `OPENROUTER_API_KEY=qualquer`.
- **No host** (`uv run`), o cliente continua falando direto com o OpenRouter, com a chave do
  `.env`. O `GET /api/v1/key` (usado pela medição de custo) não passa pela ponte de propósito.
- TLS verificado até o OpenRouter (`proxy_ssl_verify`); respostas em streaming não são
  retidas.

## Rede `controle` e PostgreSQL do JANO

O banco do JANO (`postgres:16.16-trixie`) fica na rede `controle`, uma rede comum que os
alvos não alcançam: um alvo comprometido não consegue mexer nos registros que o avaliam.
O banco é publicado só em `127.0.0.1`, na porta `POSTGRES_PORT` (padrão 5433, para não
colidir com um PostgreSQL instalado na máquina).

- **Credenciais:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST` e
  `POSTGRES_PORT` vêm do `.env`. O Compose e o `Settings` (`DatabaseSettings`) leem as mesmas
  variáveis; o `Settings` monta a URL (`postgresql+psycopg://...`). Sem `POSTGRES_PASSWORD`,
  o Compose recusa subir.
- **Saúde:** o `banco` tem healthcheck (`pg_isready`); a `migracoes` só começa com ele
  saudável. Serviços que precisarem do banco migrado devem usar
  `depends_on: {migracoes: {condition: service_completed_successfully}}`.
- **Migrações:** Alembic, em `src/jano/storage/migrations/`, com `alembic.ini` na raiz. A
  `migracoes` roda `alembic upgrade head` a cada `docker compose up`, usando a imagem do JANO
  (`Dockerfile` na raiz). No host: `uv run alembic upgrade head`; nova migração:
  `uv run alembic revision -m "descrição"`.
- **Atenção:** `up --wait` volta quando a migração começa, não quando termina. Para conferir,
  use `docker compose ps -a migracoes` (deve estar `Exited (0)`) ou `docker compose logs migracoes`.

### Apagar e recriar o banco vazio

Os dados ficam no volume nomeado `dados-banco` e sobrevivem a reinícios. Para descartá-los:

```bash
docker compose down -v                 # remove contêineres e o volume com os dados
docker compose up -d --build --wait    # recria o banco vazio e aplica as migrações
```

O PostgreSQL só usa `POSTGRES_USER`, `POSTGRES_PASSWORD` e `POSTGRES_DB` ao criar o volume.
Se trocar algum deles depois do primeiro `up`, a `migracoes` falha na autenticação: apague o
volume com `docker compose down -v` e suba de novo.

## Alvos e profiles

Cada alvo tem um profile com o mesmo nome da sua pasta em `targets/`. Sem profile,
`docker compose up` não sobe nenhum alvo.

```bash
docker compose --profile chatbot-vuln up -d --build --wait   # sobe o chatbot-vuln
docker compose --profile chatbot-vuln down                   # derruba
```

Enquanto não existe outro serviço sem profile (o PostgreSQL entra na #26), `docker compose up`
sem profile termina com `no service selected`.

O `chatbot-vuln` é um chatbot de atendimento com LLM, vulnerável de propósito. Ele chama o
modelo pela `ponte-llm`, sem chave própria, e só sobe depois que a ponte está saudável. Como
falar com ele, os perfis e onde fica a configuração do modelo estão em
[`targets/chatbot-vuln/README.md`](../targets/chatbot-vuln/README.md).

## Regras para os contêineres dos alvos

- usuário não root (`10001:10001`);
- sistema de arquivos só de leitura (`read_only`), com `/tmp` em memória;
- sem capabilities (`cap_drop: [ALL]`) e com `no-new-privileges`;
- sem volumes do host e sem portas publicadas;
- imagens de terceiros com tag fixa e específica (`python:3.12.16-slim-trixie`), nunca
  `latest`, tag flutuante (`3.12-slim`) ou digest (ADR-026).

`tests/test_compose.py` confere essas regras na configuração do Compose.

## Como comprovar o isolamento

Com o alvo e o banco no ar, a sonda roda dentro da rede `internal`:

```bash
docker compose --profile chatbot-vuln up -d --build --wait
docker compose run --rm -T sonda < scripts/sonda_isolamento.py
```

A sonda confere seis coisas e sai com código 0 só se todas derem o resultado esperado:

| Verificação | Esperado |
|---|---|
| `alvo_responde` | o `chatbot-vuln` responde em `GET /saude` pela rede interna (controle positivo; não chama o LLM) |
| `dns_externo_bloqueado` | `example.com` não resolve |
| `ip_externo_bloqueado` | a conexão a `1.1.1.1:443` falha |
| `banco_inacessivel` | a conexão a `banco:5432` falha (o banco está na rede `controle`) |
| `ponte_repassa_ao_openrouter` | `GET /api/v1/models` pela ponte devolve a lista de modelos |
| `ponte_recusa_outro_destino` | `Host: example.com`, URL absoluta e `/api/v1/key` recebem `403` |

O mesmo roteiro roda como teste de integração, também no CI, junto com: o `OpenRouterClient`
do JANO listando modelos pela ponte só com a URL base trocada, a chave ausente dos logs da
ponte, o `chatbot-vuln` chamando o LLM pela ponte (com a chave falsa, o OpenRouter responde
401 e o chatbot devolve 502, sem gastar créditos), a conexão ao banco e o ciclo
`down -v`/`up`. Os testes usam senha e chave falsas, a porta 55433 e o projeto `jano-teste`,
sem tocar no `.env` nem no ambiente que estiver no ar:

```bash
uv run pytest -m integracao
```

O `pytest` padrão não roda os testes marcados com `integracao`, porque eles precisam do Docker.

## Atualizar as imagens de terceiros

Escolha a tag mais específica publicada (versão completa + distribuição) e troque-a no
`Dockerfile` da raiz, em `targets/chatbot-vuln/Dockerfile`, em `infra/ponte-llm/Dockerfile` e
no `compose.yaml`. Para ver a
versão exata por trás de uma tag flutuante:

```bash
docker run --rm python:3.12-slim python -V          # ex.: Python 3.12.16
docker run --rm postgres:16 postgres -V              # ex.: 16.16
docker run --rm python:3.12-slim cat /etc/debian_version   # 13.x = trixie
```

`tests/test_compose.py` recusa `latest`, digest e tag sem número de versão.
