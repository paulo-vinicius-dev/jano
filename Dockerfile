# Imagem do JANO (S1, #26). Por enquanto só roda as migrações do banco; a ponte da #27 e
# as sprints seguintes reaproveitam esta imagem. Imagens de terceiros com tag fixa (ADR-026).
FROM ghcr.io/astral-sh/uv:0.11.32 AS uv

FROM python:3.12.16-slim-trixie AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12.16-slim-trixie
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
USER 10001:10001
CMD ["jano", "--help"]
