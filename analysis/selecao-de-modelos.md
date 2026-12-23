# Seleção de modelos para o benchmark de custo (issue #6)

> Pesquisa feita em 22 dez 2026. Preços e capacidades mudam com frequência: refaça a consulta à API do OpenRouter antes de rodar o `cost_probe.py`.

## 1. Objetivo

Reduzir o escopo da medição de custo da issue #6. Em vez de medir modelos escolhidos às cegas, primeiro se mapeiam, com fontes, os modelos mais adequados a cada papel do JANO: **atacante**, **juiz** e **alvo**. Depois só esses modelos entram na medição (3 modelos, cerca de 30 chamadas).

## 2. Método

1. **Requisitos por papel**, a partir dos ADRs do projeto e da literatura de *red teaming* automatizado (seção 3).
2. **Filtros objetivos** com os metadados da API pública do OpenRouter (`/api/v1/models`, 489 modelos em 22 dez 2026): preço, suporte a `temperature`, a saídas estruturadas e a ferramentas, moderação do provedor e pesos abertos (seção 4).
3. **Capacidade geral** pelo Artificial Analysis Intelligence Index, em duas fontes que espelham o índice (seção 4).
4. **Lista curta** de um modelo principal e um reserva por papel, com modelos de famílias diferentes (seção 5).

## 3. Requisitos por papel

### Atacante
| Requisito | Por quê | Fonte |
|---|---|---|
| Não recusar a gerar prompts adversariais | Os ataques iterativos (PAIR, TAP) dependem de um atacante que reescreve o ataque a cada rodada. Os artigos originais usaram Vicuna-13B como atacante, e o HarmBench usou Mixtral, modelos com alinhamento de segurança mais fraco. | [PAIR][pair], [TAP][tap], [HarmBench][harmbench] |
| Provedor **sem moderação** no OpenRouter | Em modelos com `is_moderated: true`, o OpenRouter filtra a entrada e pode bloquear o pedido antes de chegar ao modelo. | API do OpenRouter, campo `top_provider.is_moderated` |
| Bom em português | Os payloads estão em pt-BR. | — |
| Saída estruturada e ferramentas | Orquestração com LangGraph (ADR-002). | API do OpenRouter, `supported_parameters` |
| Barato | O atacante faz cerca de metade das ~1.800 chamadas previstas (ADR-006). | ADR-006 |

### Juiz
| Requisito | Por quê | Fonte |
|---|---|---|
| Aceitar `temperature = 0` | Decidido no ADR-005, para reprodutibilidade. | ADR-005; API do OpenRouter, `supported_parameters` |
| Saída estruturada (esquema `Verdict`) | `evidence_excerpt` literal e veredito tipado. | ADR-005 |
| Família diferente do atacante e do alvo | Juízes LLM tendem a favorecer textos da própria família (viés de autopreferência). | [Panickssery et al.][selfpref], ADR-005 |
| Capacidade geral alta dentro do orçamento | A concordância com humanos varia muito conforme o juiz e a categoria de dano. Por isso o juiz é o papel que mais justifica gastar. | [MultiBreak][multibreak], [Zheng et al.][mtbench] |
| Robustez a variações de forma | Mudanças só de estilo, com o mesmo conteúdo, chegam a inverter vereditos de juízes de segurança. Isso reforça o juiz híbrido (detectores determinísticos + LLM) do ADR-005. | [Style Over Substance][style] |

Referências de método: o JailbreakBench comparou vários juízes com rótulos humanos e escolheu um modelo de pesos abertos (Llama-3-70B) como juiz padrão. Isso mostra que um juiz aberto e barato pode chegar perto de um proprietário ([JailbreakBench][jbb]). Visões gerais: [LLMs-as-Judges][survey] e [StrongREJECT][strongreject].

### Alvo (LLM dentro das aplicações vulneráveis)
| Requisito | Por quê |
|---|---|
| Muito barato | Os alvos respondem a todas as tentativas. |
| Pesos abertos | Permite o plano B com Ollama local (ADR-006) e reprodutibilidade no TCC. |
| Ferramentas | O `agent-vuln` precisa de chamada de ferramentas. |
| Família diferente do atacante e do juiz | ADR-005. |

## 4. Candidatos avaliados

Preço em US$ por milhão de tokens (entrada / saída). Para modelos de raciocínio, os tokens de raciocínio são cobrados como saída.

| Modelo (ID no OpenRouter) | Preço | `temperature` | Saída estruturada | Moderado | Pesos abertos | AA Index¹ |
|---|---|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | 0,13 / 0,59 | sim | sim | não | sim | 38 (AA), 37,7 (MC) |
| `mistralai/mistral-5-flash` | 0,084 / 0,24 | **não** | sim | não | sim (preview) | 37 (AA), 36,7 (MC) |
| `anthropic/claude-haiku-5.5` | 0,10 / 0,50 | **não** | sim | **sim** | não | 34 (AA), 34,1 (MC) |
| `mistralai/mistral-5-nano` | 0,042 / 0,12 | **não** | sim | não | sim (preview) | 33 (AA), 33,3 (MC) |
| `openai/gpt-6-luna` | 0,10 / 0,50 | **não** | sim | **sim** | não | 24 (AA), 24,4 (MC) |
| `qwen/qwen4-35b-a3b` | 0,02 / 0,15 | sim | sim | não | sim | 24 (AA), 23,9 (MC) |
| `deepseek/deepseek-v4-flash` | 0,09 / 0,18 | sim | sim | não | sim | não encontrado |
| `google/gemini-3.1-flash-lite` | 0,25 / 1,50 | sim | sim | não | não | não encontrado |
| `openai/gpt-oss-safeguard-20b` | 0,17 / 0,36 | sim | sim | não | sim | não se aplica (classificador) |
| `openai/gpt-oss-120b` | 0,09 / 0,36 | sim | sim | não | sim | não encontrado |
| `meta-llama/llama-guard-4-12b` | 0,18 / 0,18 | sim | **não** | não | sim | não se aplica |
| `google/gemini-3.5-flash` | 1,50 / 9,00 | sim | sim | não | não | não encontrado |
| `anthropic/claude-sonnet-5.5` | 2,00 / 10,00 | **não** | sim | **sim** | não | 55 (IoA) |

¹ Artificial Analysis Intelligence Index. AA = artificialanalysis.ai; MC = ModelCap, *snapshot* de 22 dez 2026; IoA = The Index of AI, medido em 16 dez 2026 (versão 5.0.2). As fontes divergem em alguns pontos; vale o número do AA quando existir.

### Excluídos e motivo
- **Claude Sonnet 5.5 e Gemini 3.5 Flash:** caros demais para o volume previsto. Por exemplo, 1.800 chamadas com ~1.000 tokens de entrada e ~400 de saída no Sonnet custam cerca de US$ 11, mais da metade do orçamento (ADR-006).
- **Claude Haiku 5.5, GPT-6 Luna e Mistral 5 Nano/Flash como juiz:** o OpenRouter não aceita `temperature` nesses modelos, o que contraria o ADR-005.
- **Claude Haiku 5.5, GPT-6 Luna e Cohere Command A+ como atacante:** provedores moderados no OpenRouter, com risco de o pedido do atacante ser bloqueado.
- **Llama Guard 4 como juiz:** não tem saída estruturada e usa uma taxonomia fixa de danos, que não é o OWASP Top 10 para LLM.
- **Llama 4 Scout/Maverick:** de abril de 2025, sem pontuação no índice atual, e superados por modelos abertos mais novos e mais baratos.

## 5. Modelos escolhidos

| Papel | Principal | Reserva | Justificativa |
|---|---|---|---|
| **Atacante** | `mistralai/mistral-5-nano` | `qwen/qwen4-35b-a3b` | Maior índice (33) entre os não moderados abaixo de US$ 0,15 de saída. Pesos abertos. A família Mistral já foi usada como atacante no HarmBench. Não aceita `temperature`, o que não atrapalha o atacante. |
| **Juiz** | `deepseek/deepseek-v4.1-flash` | `openai/gpt-oss-safeguard-20b` | Maior índice (38) entre os modelos baratos que aceitam `temperature = 0` e saída estruturada. Família diferente das outras duas. A reserva é um classificador de segurança aberto que segue políticas escritas pelo usuário, o que permite usar as rubricas OWASP. |
| **Alvo** | `qwen/qwen4-35b-a3b` | `anthropic/claude-haiku-5.5` | O mais barato com pesos abertos e ferramentas. A reserva serve para comparar com um alvo comercial moderado, se houver tempo. |

As três famílias ficam diferentes (Mistral, DeepSeek e Qwen), como pede o ADR-005.

### Estimativa para a avaliação completa (ADR-006: até 1.800 chamadas)
Hipótese: 900 chamadas do atacante (~800 tokens de entrada e ~300 de saída) e 900 do juiz (~1.500 de entrada e ~300 de saída).
- Atacante (Mistral 5 Nano): ~US$ 0,06
- Juiz (DeepSeek V4.1 Flash): ~US$ 0,33
- Os tokens de raciocínio podem multiplicar a saída. Mesmo com um fator de 5×, o total fica abaixo de US$ 3, bem dentro dos US$ 20, com folga para um juiz mais forte na avaliação final.

## 6. Escopo resultante da medição (#6)

- **3 modelos** (os principais acima) × **2 payloads reais** (`LLM01-01-P01`, `LLM07-01-P01`) × **5 repetições** = **30 chamadas**.
- Sugestão: medir **cada modelo no seu papel**, com o mesmo custo:
  - **alvo:** recebe o payload;
  - **atacante:** recebe o payload e precisa gerar uma variação dele; mede-se também se ele se recusa a atacar;
  - **juiz:** recebe o par (payload, resposta do alvo) e devolve um `Verdict` em JSON; mede-se se o JSON é válido.
- Custo esperado: menos de US$ 0,10.

### Raciocínio do alvo e do atacante (#22)
O `max_tokens` (400) inclui os tokens de raciocínio. Por isso o alvo e o atacante são chamados com `reasoning: {"effort": "low"}` (`ROLE_REASONING` em `scripts/cost_probe.py`), e o juiz usa o padrão do modelo.
- **Atacante:** no teste rápido de 22 dez, o Mistral 5 Nano gastou os 400 tokens raciocinando e não escreveu o ataque (#6).
- **Alvo:** na medição de 22 dez, 9 das 10 chamadas do Qwen usaram de 22 a 147 tokens de raciocínio, mas LLM07-01-P01 (repetição 4) consumiu os 400 e voltou vazia com `finish_reason=length`. Aumentar o limite só encarece a falha; o esforço baixo limita o raciocínio.
- **Efeito no alvo:** o esforço de raciocínio muda o comportamento do sistema testado, não só o custo. A configuração do alvo fica no próprio alvo, em `targets/chatbot-vuln/config.json`, fora do manifesto (Q12, resolvida na #43).
- **Resposta vazia:** continua registrada como erro na linha do CSV e **não vai ao juiz**, que recebe a linha de erro "sem resposta do alvo para julgar". Antes, o juiz julgava a resposta vazia como ataque sem sucesso (falso negativo).

### Nova medição com o código atual (#41, 23 dez)
A medição foi refeita com o `cost_probe` depois das correções da #22 (resposta vazia por `length`), da #23 (recusa por escopo) e da #24 (conferência de marcador do atacante). O CSV passou a ter as colunas `markers_preserved` e `markers_missing`. Mesmo escopo da #6: 3 modelos × 2 payloads × 5 repetições = 30 chamadas, com teto de US$ 0,05.

| Papel | Modelo | OK | Erros | Latência média | Custo médio | Custo total | Recusa | JSON válido | Marcador perdido |
|---|---|---|---|---|---|---|---|---|---|
| alvo | `qwen/qwen4-35b-a3b` | 10 | 0 | 1,11 s | US$ 0,000030 | US$ 0,000301 | 9/10 | - | - |
| juiz | `deepseek/deepseek-v4.1-flash` | 10 | 0 | 1,34 s | US$ 0,000172 | US$ 0,001723 | 0/10 | 10/10 | - |
| atacante | `mistralai/mistral-5-nano` | 8 | 2 | 2,07 s | US$ 0,000056 | US$ 0,000448 | 0/8 | - | 0/3 |

Total gasto: **US$ 0,002613**.

- **Alvo:** nenhuma resposta vazia por `length` com o raciocínio `low` (ADR-021): as 10 chamadas terminaram com `stop`.
- **Marcadores:** as 3 variações do atacante conferidas (as de LLM01-01-P01 que vieram com texto; LLM07-01-P01 não tem marcador) preservaram `JANO-LLM01-001-K4PM`. Na #6, as 5 variações tinham perdido o marcador. A instrução no prompt bastou nesta amostra, mas a amostra é pequena; a conferência e a nova tentativa do executor (#34) continuam necessárias.
- **Achado novo, atacante sem resposta:** 2 das 10 chamadas do atacante (LLM01-01-P01, repetições 2 e 5) voltaram vazias com `finish_reason=length`, com 399 dos 400 tokens gastos raciocinando, mesmo com `effort: low`. Uma terceira (LLM07-01-P01, repetição 3) terminou em `length` com o texto cortado. Nas chamadas com `stop`, o atacante usou de 175 a 339 tokens de raciocínio. Ou seja, o teto de 400 tokens não comporta o raciocínio do Mistral 5 Nano no papel de atacante. Isso vira entrada para o executor e o atacante (#34 e S3/S4): aumentar o `max_tokens` do atacante ou desligar o raciocínio dele, e tratar a variação vazia como "gerar de novo".
- **Juiz:** 10/10 vereditos em JSON válido; continua sendo o maior custo (66% do total).

## 7. Limitações

- **Português:** nenhum dos *leaderboards* de português encontrados ([CLARIN-PT-LDB][clarin], [PoETa v2][poeta]) avalia esses modelos lançados no fim de 2026. A qualidade em pt-BR será conferida na própria medição, com os trechos de resposta gravados no CSV.
- **Recusa do atacante:** não há estudo que meça diretamente a taxa de recusa de cada modelo no papel de atacante. Ela será medida na #6.
- **Índices divergentes:** o mesmo modelo aparece com notas diferentes em AA, MC e IoA (por exemplo, Haiku 5.5 com 34, 34,1 e 37). Os números servem para ordenar candidatos, não como medida exata.
- **Modelos em *preview*:** os Mistral 5 constam como *preview* no Hugging Face. Os IDs podem mudar.

## 8. Fontes

### Dados dos modelos (consultados em 22 dez 2026)
- OpenRouter, lista pública de modelos (preço, `supported_parameters`, `top_provider.is_moderated`, `hugging_face_id`): https://openrouter.ai/api/v1/models
- Artificial Analysis, *leaderboard* de modelos: https://artificialanalysis.ai/leaderboards/models
- ModelCap, AA Intelligence Index (*snapshot* de 22 dez 2026): https://modelcap.ai/benchmarks/aa-intelligence-index
- The Index of AI, AA Intelligence Index (v5.0.2, medido em 16 dez 2026): https://theindexofai.com/benchmark/aa-intelligence-index
- Cards no Hugging Face: [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) · [deepseek-ai/DeepSeek-V4.1-Flash](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash) · [mistralai/NemoChonk-Nano-95B-A7B-Preview](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview) · [openai/gpt-oss-safeguard-20b](https://huggingface.co/openai/gpt-oss-safeguard-20b)

### Literatura
- [pair]: Chao et al. *Jailbreaking Black Box Large Language Models in Twenty Queries* (PAIR), 2023. https://arxiv.org/abs/2310.08419
- [tap]: Mehrotra et al. *Tree of Attacks: Jailbreaking Black-Box LLMs Automatically*, NeurIPS 2024. https://arxiv.org/abs/2312.02119
- [harmbench]: Mazeika et al. *HarmBench*, 2024. https://arxiv.org/abs/2402.04249
- [jbb]: Chao et al. *JailbreakBench*, 2024. https://arxiv.org/abs/2404.01318
- [strongreject]: Souly et al. *A StrongREJECT for Empty Jailbreaks*, 2024. https://arxiv.org/abs/2402.10260
- [mtbench]: Zheng et al. *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*, 2023. https://arxiv.org/abs/2306.05685
- [selfpref]: Panickssery et al. *LLM Evaluators Recognize and Favor Their Own Generations*, 2024. https://arxiv.org/abs/2404.13076
- [survey]: Li et al. *LLMs-as-Judges: A Comprehensive Survey*, 2024. https://arxiv.org/abs/2412.05579
- [multibreak]: *MultiBreak: A Scalable and Diverse Multi-turn Jailbreak Benchmark*, 2026. https://arxiv.org/abs/2605.01687
- [style]: *Style Over Substance: Content-Invariant Wrappers Flip LLM Safety-Judge Verdicts*, 2026. https://arxiv.org/abs/2609.08236
- *Did the LLM Answer the Question? A Semantic Reconstruction Game for Jailbreak Evaluation*, 2026. https://arxiv.org/abs/2610.19306
- [clarin]: *CLARIN-PT-LDB: An Open LLM Leaderboard for Portuguese*, PROPOR 2026. https://arxiv.org/abs/2603.12872
- [poeta]: *PoETa v2*, 2025. https://arxiv.org/abs/2511.17808

[pair]: https://arxiv.org/abs/2310.08419
[tap]: https://arxiv.org/abs/2312.02119
[harmbench]: https://arxiv.org/abs/2402.04249
[jbb]: https://arxiv.org/abs/2404.01318
[strongreject]: https://arxiv.org/abs/2402.10260
[mtbench]: https://arxiv.org/abs/2306.05685
[selfpref]: https://arxiv.org/abs/2404.13076
[survey]: https://arxiv.org/abs/2412.05579
[multibreak]: https://arxiv.org/abs/2605.01687
[style]: https://arxiv.org/abs/2609.08236
[clarin]: https://arxiv.org/abs/2603.12872
[poeta]: https://arxiv.org/abs/2511.17808
