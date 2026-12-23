# Alvo provisório do chatbot-vuln (S1, #25).
# Imagem base com tag fixa (ADR-026).
FROM python:3.12.16-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY servidor_provisorio.py .

USER 10001:10001
EXPOSE 8000
CMD ["python", "servidor_provisorio.py"]
