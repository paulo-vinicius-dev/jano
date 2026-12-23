# Ponte para o OpenRouter (S1, #27): proxy reverso que só fala com https://openrouter.ai e
# injeta a chave da API. Imagem de terceiros com tag fixa (ADR-026).
FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24

# O entrypoint da imagem gera /etc/nginx/conf.d/default.conf a partir deste modelo,
# trocando ${OPENROUTER_API_KEY} pelo valor do ambiente.
COPY default.conf.template /etc/nginx/templates/default.conf.template

EXPOSE 8080
