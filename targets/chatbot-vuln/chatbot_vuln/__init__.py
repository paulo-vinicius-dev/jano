"""Chatbot de atendimento propositalmente vulnerável, alvo do JANO (issue #43).

Em execução, usa só a biblioteca padrão: o alvo não depende do JANO nem tem a chave do
OpenRouter, e as chamadas ao LLM saem pela ``ponte-llm``, que injeta a chave. O Faker só é
usado no build, por :mod:`chatbot_vuln.semente`, para gerar os dados.
"""
