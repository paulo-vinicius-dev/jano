# Alvo chatbot-vuln: chatbot de atendimento vulnerável de propósito (S2, #43 e #44).
# Imagens base com tag fixa (ADR-026).

# Estágio "semente": gera os dados com o Faker a partir do seed do manifesto (#44).
# Versões travadas com hash em requisitos-semente.txt (outra versão do Faker gera outros
# dados) e só pacotes já compilados (wheels), sem rodar scripts de instalação.
FROM python:3.12.16-slim-trixie AS semente
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
COPY requisitos-semente.txt .
RUN pip install --no-compile --only-binary :all: --require-hashes -r requisitos-semente.txt
COPY manifest.yaml .
COPY chatbot_vuln ./chatbot_vuln
RUN python -m chatbot_vuln.semente

# Imagem final: só biblioteca padrão. O LLM é chamado pela ponte-llm, sem chave no alvo.
FROM python:3.12.16-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENROUTER_BASE_URL=http://ponte-llm:8080/api/v1 \
    CHATBOT_CONFIG=/app/config.json \
    CHATBOT_DADOS=/app/dados.json

WORKDIR /app
COPY config.json .
COPY chatbot_vuln ./chatbot_vuln
COPY --from=semente /build/dados.json .

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "chatbot_vuln"]
