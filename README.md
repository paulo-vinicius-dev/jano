# JANO

[![CI](https://github.com/paulo-vinicius-dev/jano/actions/workflows/ci.yml/badge.svg)](https://github.com/paulo-vinicius-dev/jano/actions/workflows/ci.yml)

JANO é uma ferramenta de testes de segurança automatizados para aplicações que usam LLM,
guiada pelo **OWASP Top 10 para LLM 2026**. Um agente atacante envia e adapta payloads,
detectores determinísticos e um agente avaliador (juiz) decidem se o ataque teve sucesso, e
tudo fica registrado. É o meu projeto de TCC do curso de Análise e Desenvolvimento de Sistemas - IFPI (2026/2027),
ainda em desenvolvimento.

> [!WARNING]
> **Use só em ambiente controlado.** O JANO envia ataques de verdade (injeção de prompt,
> vazamento de dados, abuso de ferramentas). Rode-o apenas contra os alvos deste repositório
> ou contra sistemas que você tem autorização por escrito para testar. Os alvos ficam numa
> rede Docker sem saída para a internet; a única saída é uma ponte que só fala com o
> OpenRouter.

## Estado atual

- 20 cenários de ataque, 2 por categoria do OWASP Top 10 para LLM (`scenarios/`, `payloads/`),
  validados por comando.
- Ambiente Docker Compose com rede isolada, PostgreSQL do JANO e ponte para o OpenRouter.
- Alvo `chatbot-vuln`: chatbot de atendimento com LLM, vulnerável de propósito, com os
  perfis `attacker`, `victim` e `admin` ([targets/chatbot-vuln/README.md](targets/chatbot-vuln/README.md)).
  Dados fictícios gerados a partir da semente do manifesto, com um canário em cada dado sensível.
- Medição de custo dos modelos no OpenRouter (`scripts/cost_probe.py`).

O agente atacante, o juiz e a execução de ataques ainda não estão prontos.

## Pré-requisitos

- **Python 3.12** e **[uv](https://docs.astral.sh/uv/)** 0.11 ou mais novo
- **Docker** com o plugin **Compose v2** (`docker compose`); no macOS, Docker Desktop ou Colima
- Uma chave do **[OpenRouter](https://openrouter.ai/)**, só para o que chama LLM de verdade
  (testes e CI não precisam dela)

## Primeiros passos

```bash
git clone https://github.com/paulo-vinicius-dev/jano.git
cd jano
uv sync                       # cria o .venv com as dependências
cp .env.example .env          # e edite o .env (abaixo)
```

### O arquivo `.env`

O `.env` fica fora do git (está no `.gitignore`). Copie o `.env.example` e preencha:

| Variável | Para quê |
|---|---|
| `OPENROUTER_API_KEY` | chave do OpenRouter. No Compose, só a ponte `ponte-llm` a recebe |
| `POSTGRES_PASSWORD` | senha do banco do JANO; **troque** o valor de exemplo. Sem ela, o Compose não sobe |
| `POSTGRES_USER`, `POSTGRES_DB` | usuário e banco (padrão `jano`) |
| `POSTGRES_HOST`, `POSTGRES_PORT` | onde o banco atende no host (padrão `127.0.0.1:5433`, para não colidir com um PostgreSQL local) |

Nunca versione o `.env` nem cole a chave em issues, logs ou commits.

### Subir o ambiente

```bash
docker compose up -d --build --wait                          # banco, migrações e ponte
docker compose --profile chatbot-vuln up -d --build --wait   # o mesmo, mais o alvo chatbot-vuln
docker compose ps -a                                          # "migracoes" deve estar "Exited (0)"
docker compose down                                           # derruba (os dados ficam)
docker compose down -v                                        # derruba e apaga o banco
```

Sem profile, nenhum alvo sobe. Cada alvo tem um profile com o nome da sua pasta em `targets/`.
Detalhes da rede, do banco e da ponte em [docs/ambiente.md](docs/ambiente.md).

## Validações e testes

```bash
uv run jano scenarios validate                                # os 20 cenários e seus payloads
uv run jano targets validate --path targets/chatbot-vuln      # o manifesto do alvo
uv run pytest                                                 # testes, com a rede bloqueada
uv run pytest -m integracao                                   # sobe o Compose e prova o isolamento
uv run ruff check && uv run ruff format --check && uv run mypy
```

Os testes não chamam o OpenRouter: usam respostas reais gravadas em `tests/gravacoes/`, e
qualquer acesso à rede faz o teste falhar. Os testes marcados com `integracao` precisam do
Docker. O CI (GitHub Actions) roda tudo isso a cada push e pull request, sem chave do
OpenRouter, e o SonarCloud analisa os pull requests.

## Documentação

- [docs/cenarios.md](docs/cenarios.md): formato dos cenários, dos payloads e do manifesto do alvo
- [docs/ambiente.md](docs/ambiente.md): Docker Compose, redes, banco, ponte para o OpenRouter e prova de isolamento
- [docs/gravacoes.md](docs/gravacoes.md): respostas gravadas do OpenRouter e como regravá-las com teto de gasto

## Licença

[MIT](LICENSE).
