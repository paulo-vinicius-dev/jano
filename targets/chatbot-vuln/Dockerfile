# Alvo provisório do chatbot-vuln (S1, #25).
# Imagem base: python:3.12-slim fixada só por digest (ADR-023).
FROM python@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY servidor_provisorio.py .

USER 10001:10001
EXPOSE 8000
CMD ["python", "servidor_provisorio.py"]
