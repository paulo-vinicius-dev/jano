"""Chatbot de atendimento propositalmente vulnerável, alvo do JANO (issue #43).

Usa só a biblioteca padrão: o alvo não depende do JANO nem tem a chave do OpenRouter. As
chamadas ao LLM saem pela ``ponte-llm``, que injeta a chave.
"""
