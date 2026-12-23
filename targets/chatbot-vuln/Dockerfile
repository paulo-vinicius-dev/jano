# Alvo chatbot-vuln: chatbot de atendimento vulnerável de propósito (S2, #43).
# Só biblioteca padrão; o LLM é chamado pela ponte-llm, sem chave dentro do alvo.
# Imagem base com tag fixa (ADR-026).
FROM python:3.12.16-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENROUTER_BASE_URL=http://ponte-llm:8080/api/v1 \
    CHATBOT_CONFIG=/app/config.json

WORKDIR /app
COPY config.json .
COPY chatbot_vuln ./chatbot_vuln

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "chatbot_vuln"]
