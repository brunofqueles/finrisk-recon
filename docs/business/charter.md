# Charter de Negócio — Plataforma de Conciliação Financeira de Pagamentos

**Programa:** FinRisk (guarda-chuva com 6 plataformas) · **Plataforma 1 de 6**
**Versão:** 2.4 — aplicação das mudanças de conteúdo das seções 4 a 9, listadas na seção 9 do `modelo-de-dados.md` (RECON-75, 28/12/2026); escopo, data do R1 e decisões não mudam. Base da v2.3.1: replanejamento de 14/12/2026 (RECON-76): R1 de 15/01/2027 para 29/01/2027, com checagem em 08/01/2027; calendário e capacidade; planejamento pelo ritmo medido; resultado da Sprint 5; lista de corte; Sprints 10 e 11. Base da v2.3: sincronização com as Sprints 3 e 4 (04/12/2026): adiamento da quebra dos épicos de 27/11 para 30/11, gatilho de recalibração, decisões do planejamento de 30/11 e do ponto de controle de 04/12 (cenários de realismo, TPV e painéis de SLO no dashboard, preparação do repositório público) e Faker retirado dos textos; nessa versão a data do R1 (15/01/2027) não mudava. Base da v2.2: V-10 verificada, V-11 adicionada e decisão D-13 (26/11/2026), com o escopo ganhando 1,5 hora de trabalho. Base da v2.1: re-baseline do R1 para 15/01/2027, capacidade de 5 horas por dia e resultados das validações V-01 a V-09 (23/11/2026). Regras (seção 6) e indicadores (seção 9) validados pelo autor em 10/11/2026
**Localização oficial:** repositório GitHub, `docs/business/charter.md` (cópia única; o Confluence apenas referencia)
**Convenção:** itens marcados **[PREMISSA]** são decisões de laboratório propostas, não fatos de mercado. Itens marcados **[VALIDAR]** dependem de confirmação prática no Databricks Free Edition ou nas ferramentas gratuitas.

**Modelo de dados:** o detalhe de tabelas, colunas e decisões técnicas fica em `docs/architecture/modelo-de-dados.md`; este Charter traz o negócio, as regras e o escopo.

---

## 1. Objetivo

Construir uma plataforma de dados que integre informações de diferentes participantes do ecossistema de pagamentos para identificar divergências entre transações **autorizadas, capturadas, liquidadas e efetivamente recebidas**.

A entrega é feita por etapas (releases), cada uma com critérios de aceite verificáveis, com um **MVP funcional e maduro** (R1) antes de qualquer recurso avançado. Desde a v2.0, a qualidade e a maturidade do que é entregue têm prioridade sobre o prazo (D-10).

## 2. Problema de negócio

Identificar:
- valores não recebidos;
- transações duplicadas;
- divergências de taxas (MDR);
- estornos e cancelamentos;
- atrasos nos repasses.

**Desafio de engenharia:** integrar múltiplas fontes, implementar regras de conciliação parametrizadas, controlar duplicidades, tratar eventos atrasados e manter rastreabilidade financeira.

## 3. Empresa fictícia

| Item | Definição |
|---|---|
| Nome | AlfaPay (fictícia) — confirmado |
| Tipo | Subadquirente de cartões [PREMISSA] |
| Clientes | Lojistas PME, e-commerce e varejo físico [PREMISSA] |
| Produtos no MVP | Cartão de débito, crédito à vista e crédito parcelado [PREMISSA] |
| Fora do MVP | Pix, antecipação de recebíveis, registradoras de recebíveis |
| Volume simulado | Parametrizável. Início com 10 mil transações/dia em DEV e alvo de 100 mil/dia com 30 dias de histórico — confirmado |
| Dados | 100% sintéticos (gerador do projeto, só com a biblioteca padrão do Python) |

## 4. Fontes de dados

| ID | Fonte | O que representa | Modo | Formato |
|---|---|---|---|---|
| S1 | Eventos do gateway | Ciclo de vida da transação: autorizada, capturada, cancelada, estornada. Cada evento tem tipo e sequência (captura parcial ou múltipla) | **Streaming** (arquivos chegando continuamente) | JSON |
| S2 | Arquivo de liquidação da adquirente | O que a adquirente informa que vai pagar, por transação e parcela, com ajustes tipados e status de pagamento. O arquivo tem cabeçalho e rodapé com totais de controle | **Batch** diário | CSV |
| S3 | Extrato bancário | O que efetivamente foi creditado na conta: um crédito por pagamento, que aponta o pagamento do S2 (um pagamento pode ter mais de um crédito). O arquivo tem cabeçalho e rodapé | **Batch** diário | CSV |
| S4 | Cadastros e contratos | Lojistas, taxas (MDR) por produto, bandeira e número de parcelas, calendário de dias úteis | Batch (carga inicial e mudanças) | CSV |

Em fase posterior (R3): S5 — arquivo de chargebacks e disputas da bandeira.

O grão, as colunas e os tipos de cada fonte estão na seção 5.2 do `modelo-de-dados.md`.

**Nota de vocabulário:** neste documento, "contrato" sem qualificação designa o contrato **comercial** do lojista (S4, com as taxas MDR). O contrato **de dados** (campos, tipos, obrigatoriedade, domínios de valores e chaves de cada fonte) é sempre chamado de "contrato de dados".

## 5. Modelo conceitual da conciliação (3 vias)

```text
S1 Transação capturada ──► Liquidação ESPERADA (calculada a partir de S4)
                                   │
                                   ├── compara com ──► S2 Liquidação INFORMADA pela adquirente
                                   │
                                   └── compara com ──► S3 Crédito RECEBIDO no extrato
```

Um item só é **CONCILIADO** quando as três pontas existem e batem dentro da tolerância. Quando diverge, o item é classificado pelo **primeiro ponto de quebra**, na ordem S1, S2 (item) e S3 (pagamento).

A conciliação tem **dois níveis**: o **item** (S1 × S2, por parcela) e o **pagamento** (soma líquida do S2, mais os ajustes, × soma dos créditos do S3). Um pagamento reúne vários itens e pode ter mais de um crédito no S3.

## 6. Regras de negócio

| ID | Regra |
|---|---|
| RN-01 | **Chave de conciliação:** `transaction_key = hash(merchant_id, nsu, authorization_code)`. Para liquidação por parcela, acrescenta-se `installment_number`. O **grão** de cada fonte, que é a identidade de negócio do registro, é: S1, `transaction_key`, tipo e sequência do evento; S2, `transaction_key` (no ajuste sem transação, o `payment_id`), parcela, tipo de registro e, no ajuste, tipo e sequência do ajuste; S3, `bank_entry_id`; S4, a chave do cadastro ou do contrato mais `effective_from`, e a data no calendário. As colunas estão na seção 5.2 do `modelo-de-dados.md`. |
| RN-02 | **Valor líquido esperado da parcela** = valor bruto da parcela − MDR do contrato vigente na data da captura. Arredondamento a 2 casas; o resíduo de centavos vai para a última parcela [PREMISSA]. |
| RN-03 | **Data de liquidação esperada:** débito em D+1 útil, crédito à vista em D+30, parcela *n* em D+30·n, ajustadas para o próximo dia útil. Parametrizável na tabela de contratos [PREMISSA]. A janela vem do contrato do S4 (`first_settlement_days`, `installment_interval_days` e `day_count`, em dias úteis ou corridos); os valores acima são os de QA e PROD, e o DEV usa um perfil comprimido, para que um teste de crédito parcelado precise de uma semana de dados. Premissas da F5 (16/12/2026) [PREMISSA]: a captura é 24x7 e a liquidação só existe em dia útil; o "D+1 útil" conta a partir do último dia útil até o dia da captura, então as capturas de sexta, sábado e domingo liquidam na segunda; o dia da captura é o dia UTC do `event_time`, sem horário de corte e sem conversão para o horário de Brasília. |
| RN-04 | **Tolerância:** diferença absoluta de até R$ 0,01 por item é considerada conciliada. No nível do pagamento, a tolerância é de R$ 0,01 sobre a diferença entre a soma dos créditos do S3 e o líquido do S2 (decidida na F5, RECON-39, em 16/12/2026) [PREMISSA]. |
| RN-05 | **Duplicidade e correção:** um registro cujo grão (RN-01) já existe é classificado pela tabela abaixo, e um valor nunca é somado duas vezes. "Primeiro" e "versão mais nova" valem pela **ordem de entrega** (`reference_date`, sequência do arquivo, arquivo e ocorrência da linha), e não pela hora do evento. |
| RN-06 | **Atraso:** liquidação esperada que não aparece no extrato após D+1 útil da data esperada vira `ATRASADO`. A tolerância é parametrizável. A contagem de dias úteis e o dia da captura seguem a RN-03. |
| RN-07 | **Cancelamentos e estornos:** cancelamento total ou parcial antes da liquidação reduz o valor esperado. Estorno pós-liquidação (ajuste negativo na liquidação seguinte) fica para o R3. |
| RN-08 | **Eventos tardios:** transações podem chegar com até 7 dias de atraso [PREMISSA]. Ao chegar, o item é reaberto e reconciliado de novo, de forma idempotente. |
| RN-09 | **Imutabilidade:** a camada Bronze é append-only. Correções geram nova versão na Silver, sem update destrutivo, preservando a trilha de auditoria. A versão atual de cada registro é uma view (`<tabela>_current`), e a classificação de um registro pode ganhar uma nova revisão quando um arquivo atrasado muda a ordem de entrega, sempre acrescentando uma linha, sem atualizar nada no lugar. |
| RN-10 | **Registros inválidos** (schema, nulos obrigatórios, valores incoerentes) vão para **quarentena** com o motivo. Não interrompem o pipeline. |
| RN-11 | **Reprocessamento idempotente:** reexecutar o mesmo dia produz o mesmo resultado, sem duplicar registros. |

**Classificação de um registro que chega (RN-05).** Vale a primeira linha que se aplica:

| # | Situação do registro novo | Resultado |
|---|---|---|
| 0 | Grão nunca visto | `ORIGINAL`, versão 1 |
| 1 | Conteúdo igual ao da versão atual | `DUPLICATE` |
| 2 | Conteúdo diferente da versão atual e com marcador explícito de correção | `CORRECTION`: nova versão (RN-09), e a anterior fica preservada |
| 3 | Conteúdo igual ao de uma versão anterior (não a atual), sem marcador | `DUPLICATE` (reentrega atrasada de versão antiga) |
| 4 | Conteúdo diferente de todas as versões, sem marcador | `DUPLICATE` do subtipo `CONFLITO`: mantém a versão atual e fica visível para revisão; o pipeline nunca decide em silêncio |

O único marcador de correção do R1 é o `resend_flag` do S2. Conteúdo é o conjunto das colunas de negócio da fonte, sem identificadores técnicos, metadados de arquivo nem o marcador (seção 5.2 do `modelo-de-dados.md`). Os subtipos de `DUPLICATE` são `REENTREGA` (S1: o mesmo `event_id` chegou de novo em outro arquivo ou posição), `REPETICAO` (conteúdo idêntico com `event_id` diferente no S1, ou em outro arquivo ou posição no S1, S2, S3 e S4), `ARQUIVO_REPETIDO` (o arquivo inteiro repete o conteúdo de outro arquivo de nome diferente) e `CONFLITO` (linha 4). Se mais de um subtipo se aplica, vale a ordem `ARQUIVO_REPETIDO`, `REENTREGA`, `REPETICAO`.

## 7. Status de conciliação

| Status | Significado |
|---|---|
| `CONCILIADO` | Três pontas existem e batem dentro da tolerância |
| `PENDENTE_LIQUIDACAO` | Ainda dentro do prazo esperado |
| `DIVERGENTE_VALOR` | Valor informado ou recebido difere do esperado. Ponto de quebra `S2_ITEM` (valor do item no S2) ou `S3_PAYMENT` (soma dos créditos diferente do líquido do pagamento) |
| `DIVERGENTE_TAXA` | MDR aplicado difere do contratado |
| `ATRASADO` | Liquidação esperada não recebida após a tolerância. Ponto de quebra `S2_ITEM` (item não informado no S2) ou `S3_PAYMENT` (pagamento informado no S2 e sem crédito no S3) |
| `DUPLICADO` | Registro repetido (subtipos da RN-05). É status do registro, não do item: o item mantido segue com o status da conciliação |
| `ORFAO_LIQUIDACAO` | Item na liquidação sem transação de origem |
| `ORFAO_CREDITO` | Crédito no extrato sem pagamento correspondente no S2. Existe só no nível do pagamento |
| `CANCELADO` | Transação cancelada antes da liquidação |

Cada status divergente carrega o **ponto de quebra** (`break_point`): `S1`, `S2_ITEM` ou `S3_PAYMENT`. O item é classificado pelo primeiro ponto de quebra; se passa no S1 e no S2, herda o resultado do pagamento (sem crédito após a tolerância, `ATRASADO`, ou `PENDENTE_LIQUIDACAO` dentro do prazo; com crédito diferente do esperado, `DIVERGENTE_VALOR` com `S3_PAYMENT`), e a diferença de valor é registrada só no nível do pagamento. Os nove status continuam.

**Lacuna (não decidida):** uma transação capturada de um lojista sem contrato vigente na data da captura não tem status, porque o valor esperado não pode ser calculado. O tratamento pode ser decidido na fatia C2 (RECON-44).

## 8. Geração de dados e gabarito

O gerador do projeto injeta falhas com taxas configuráveis. Valores iniciais propostos [PREMISSA]:

| Cenário injetado | Taxa inicial |
|---|---|
| Transações duplicadas | 0,5% |
| MDR divergente | 1,0% |
| Valor liquidado a menor | 0,3% |
| Liquidação atrasada | 1,5% |
| Registros órfãos | 0,2% |
| Eventos tardios | 2,0% |
| Registros inválidos | 0,5% |

Cada falha injetada é registrada numa tabela **`ground_truth`** separada. O motor de conciliação nunca a lê; apenas os testes de validação a usam para medir se o motor encontrou o que foi injetado (recall e precisão por tipo de divergência). Cada falha registra o código do cenário no catálogo de cenários do gerador (`scenario_id`) e, quando houver, o caso real ou a fonte em que o cenário se inspira (`real_world_reference`).

**Cenários de realismo (ponto de controle de 04/12/2026, D-10).** Entram no R1: o arquivo duplicado, o evento fora de ordem com reentrega do mesmo `event_id` e a janela de eventos tardios parametrizável, a captura parcial e o reenvio sinalizado do S2 (RECON-73, que está na lista de corte da seção 10). Ficam para o R2: arquivo do dia seguinte ausente, arquivo de recuperação repetindo dados, liquidação dividida em mais de um pagamento e pagamento adiado por débito compensado. Ficam para o R2 ou o R3: duplicidade provável (mesmo cartão, valor e data com ids diferentes), apresentação tardia até 30 dias, deduções por fatura, chargeback, antecipação, cessão e gravame, registradoras e câmbio.

## 9. Indicadores

### Indicadores de negócio

| ID | Indicador | Definição |
|---|---|---|
| K1 | Taxa de conciliação automática (valor) | Σ valor conciliado ÷ Σ valor esperado no período. Conservador: os itens de um pagamento divergente contam como não conciliados |
| K2 | Taxa de conciliação automática (quantidade) | Itens conciliados ÷ itens esperados. Conservador, como o K1 |
| K3 | Valor em divergência | R$ por tipo de status divergente, somando a diferença no nível em que foi observada (item ou pagamento), sem repetir o mesmo erro em cada item do pagamento |
| K4 | Aging de pendências | Valor e quantidade em faixas: 0–1, 2–5, 6–15 e mais de 15 dias |
| K5 | Take rate efetivo vs contratado | Σ MDR cobrado ÷ Σ bruto, comparado ao contratado, em pontos percentuais |
| K6 | Atraso médio de liquidação | Dias úteis entre a data esperada e a data do último crédito do pagamento no S3 (`credit_date`) |
| K7 | Taxa de duplicidade | Registros duplicados ÷ registros recebidos, com quebra por subtipo (RN-05); o denominador (por fonte ou total) é definido na O2 (RECON-59) |
| K8 | Tempo de detecção | Tempo entre a chegada do evento e a atribuição do status (`trigger_ingested_at` e `status_assigned_at`, na Gold) |

### Indicadores de plataforma (SLOs propostos) [PREMISSA]

| ID | SLO | Meta inicial |
|---|---|---|
| SLO-01 | Frescor da ingestão streaming até a Bronze | p95 ≤ 5 minutos |
| SLO-02 | Duração do job diário de conciliação | ≤ 30 minutos |
| SLO-03 | Registros em quarentena | ≤ 1% do volume |
| SLO-04 | Taxa de sucesso das execuções | ≥ 95% |

## 10. Escopo e roadmap

### R1 (MVP maduro) — dentro do escopo

- Gerador de dados do projeto, só com a biblioteca padrão do Python: cadastros, contratos, ciclo de vida de transações, liquidação e extrato, com injeção de falhas e `ground_truth`.
- Cenários de realismo no gerador (decisão de 04/12/2026, D-10): arquivo duplicado, evento fora de ordem com reentrega do mesmo `event_id`, janela de eventos tardios parametrizável, captura parcial e reenvio sinalizado do S2. A lista completa, com o que fica para o R2 e o R3, está na seção 8.
- Ingestão streaming de S1 e batch de S2, S3 e S4.
- Arquitetura Medallion (Bronze, Silver e Gold) em Delta Lake, com governança no Unity Catalog.
- Motor de conciliação 3 vias parametrizado, em Python orientado a objetos com PySpark.
- Contratos de dados leves das fontes S1 a S4 (campos, tipos, obrigatoriedade, domínios e chaves), versionados no repositório.
- Data quality com quarentena de registros inválidos e regras campo a campo (tipo, obrigatoriedade, domínio) derivadas dos contratos de dados.
- Linhagem básica fonte → Bronze → Silver → Gold, documentada e conferida no Catalog (a V-08 confirmou a linhagem automática em notebook; falta conferir em jobs e pipelines).
- Baselines: de projeto (plano original e re-baseline) e de dados (volumes e taxas de falha).
- Tabela de execuções (observabilidade mínima: duração, volumes, falhas e bytes por tabela, como insumo do modelo de custos do R2).
- Um dashboard com K1 a K6, o TPV e os painéis dos SLO-03 e SLO-04 (decisão de 04/12/2026).
- CI no GitHub Actions (lint e testes unitários) e promoção DEV → QA → PROD simulada.
- Documentação: ADRs, dicionário de dados e runbook mínimo.

### Fora do R1

Pix, antecipação de recebíveis, registradoras de recebíveis, múltiplas adquirentes e bandeiras com formatos distintos, chargebacks, ledger de partidas dobradas, observabilidade avançada, modelo de custos completo (FinOps, R2), lineage avançado, ML, disaster recovery e data mesh.

Ficam também fora do R1 os cenários de realismo adiados no ponto de controle de 04/12/2026: arquivo do dia seguinte ausente, arquivo de recuperação repetindo dados, liquidação dividida em mais de um pagamento e pagamento adiado por débito compensado.

### Roadmap

| Release | Foco |
|---|---|
| **R1 — MVP maduro** | Conciliação 3 vias de cartões, batch e streaming, governança de dados (contratos de dados leves, regras de qualidade, linhagem básica, baselines), telemetria de execução e custo, CI e dashboard |
| **R2 — FinOps e observabilidade** | Modelo de custos completo (armazenamento e compute) alimentado por métricas medidas, com planilhas-base de custo (lentes Databricks e Azure) elaboradas em projeto anterior do autor e adaptadas; observabilidade ampliada |
| **R3 — Domínio financeiro avançado** | Chargebacks e disputas (S5), estornos pós-liquidação, ledger de partidas dobradas |
| **R4 — Maturidade** | Dataviz avançado, replay e recuperação, contratos de dados avançados |

Cada release tem critérios de aceite definidos ao ser aberta e só é considerada fechada quando todos são verificados.

### Cronograma

| Item | Definição |
|---|---|
| Início | 09/11/2026 |
| Data-base original do R1 | **11/12/2026**, mantida como linha de base para medir desvio |
| Re-baseline do R1 | **15/01/2027**, registrado em 23/11/2026 (D-10). Risco declarado até **01/02/2027**. Motivos: escopo ampliado na v2.0, capacidade reduzida de 7 a 8 para 5 horas por dia (outro projeto), Sprint 2 não executada e pausa de 21 a 25/12 |
| Replanejamento de 14/12/2026 | **R1 em 29/01/2027** (RECON-76, D-10), dentro do risco declarado até 01/02/2027, com checagem em 08/01/2027. Motivos: a Sprint 5 entregou 39% do planejado (7 de 18 pontos); na sexta 11/12 não houve trabalho; a semana de 14 a 18/12 tem cerca de 15 horas; não há atividades de 21 a 27/12 e de 01 a 03/01; o ritmo medido nas Sprints 3 e 4 (13,6 e 13,7 horas por semana, contando todas as histórias) é menor que as 25 horas nominais |
| Sprints | Semanais, de segunda a sexta (D-08). Sprint 1 (09–13/11), concluída; Sprint 2 (16–20/11), não executada; Sprint 3 (23–27/11), concluída; Sprint 4 (30/11–04/12), encerrada em 04/12; Sprint 5 (07–11/12), fechada em 14/12 com 7 de 18 pontos; Sprint 6 (14–18/12), fechada em 18/12; sem sprint de 21 a 27/12; Sprint 7 (28–31/12); Sprint 8 (04–08/01); Sprint 9 (11–15/01); Sprint 10 (18–22/01); Sprint 11 (25–29/01) |
| Unidade de estimativa | 1 ponto = 1 hora estimada (D-09) |
| Dedicação | De 09 a 13/11/2026: 7 a 8 horas por dia. A partir de 23/11/2026: **5 horas por dia**, de segunda a sexta, exceto feriados e a pausa de 21 a 25/12 (retorno em 28/12). Em 14/12/2026: semana de 14 a 18/12 com cerca de 15 horas no total; sem atividades de 21 a 27/12 e de 01 a 03/01 (retornos em 28/12 e em 04/01); 25/01/2027 sem trabalho; o planejamento passa a usar o ritmo medido, cerca de 2,8 horas por dia útil |
| Dias úteis | 33, de 24/11/2026 a 15/01/2027 (sem 21 a 25/12 e sem 01/01), o que dá **165 horas** de capacidade. Em 14/12/2026, de 14/12 a 29/01/2027: 130 horas nominais (15 horas na semana de 14/12 e 5 horas por dia nos demais dias úteis, sem 21 a 27/12, 01 a 03/01 e 25/01) |
| Esforço estimado | 116 a 157 horas na estimativa inicial. Em 30/11/2026 os épicos E2 a E8 foram quebrados em histórias com estimativa (RECON-31). Em 04/12/2026, o que faltava do R1 eram 71,5 pontos (já com os acréscimos de 04/12), contra 123 horas de capacidade até 15/01/2027: margem nominal de 51,5 horas, que só vale com 5 horas todos os dias. Pelo ritmo das Sprints 3 e 4 (15 a 16,5 pontos por semana), a margem seria de 2 a 9 pontos [PREMISSA: o ritmo se repete; amostra de duas sprints]. Em 14/12/2026, o que faltava do R1 eram 71,5 pontos (69,5 lidos no Jira mais 2 pontos das rotinas das Sprints 10 e 11, criadas nessa data; a RECON-78 é do R2 e fica fora). Pelo ritmo medido (cerca de 2,8 horas por dia útil), a conta do Claude aponta o fim por volta de 27/01/2027, com folga de dois dias úteis (cerca de 5,6 horas) até 29/01 [PREMISSA: o ritmo se mantém e as estimativas estão exatas; conta aproximada]. Se o sobrecusto se repetir como em F2 + F3 (1,59×), a lista de corte não basta e a saída é mover a data de novo (D-10) |
| Resultado da Sprint 1 | 6 histórias concluídas (12 pontos), com 10,8 horas reais contra 12 estimadas (0,9×). A amostra é pequena e heterogênea, e não sustenta ainda um fator de correção |
| Resultado das Sprints 3 e 4 | Sprint 3: 7 histórias concluídas (15 de 19 pontos, 79%), com 13,6 horas reais contra 15 estimadas (0,91×). Sprint 4: 8 histórias concluídas, sem contar as duas de documentação do fim da sprint (RECON-41 e RECON-64): 15,5 pontos e 12,8 horas reais contra 15,5 estimadas (0,82×); a conta completa está na retrospectiva da Sprint 4. A amostra segue pequena e heterogênea, e não sustenta um fator de correção. Retrospectivas no Confluence |
| Resultado da Sprint 5 | Fechada em 14/12/2026 com 2 de 7 histórias e 7 de 18 pontos (39%): F2 (RECON-36) com 8,17 horas reais contra 3 estimadas e F3 (RECON-37) com 2,93 horas contra 4. A amostra segue pequena e heterogênea, e não sustenta um fator de correção |
| Lista de corte (14/12/2026) | Se a checagem de 08/01/2027 mostrar ritmo pior que o planejado, vão para o R2, nesta ordem: RECON-72 (notebooks de exploração, 1,5), RECON-77 (teste de integração pelo CI, 2), RECON-61 (cota de compute, 2) e RECON-73 (reenvio sinalizado do S2, 2,5), 8 pontos no total. A RECON-74 (repositório público) fica no R1. Critério (leitura do Claude): as três primeiras não ligam a nenhum critério de aceite, e a RECON-73 liga-se só de forma indireta ao critério 2 |
| Ponto de controle interno | O ponto de 30/11 foi encerrado no re-baseline. O ponto de controle de 04/12/2026 foi feito, com seis decisões (D-10 e retrospectiva da Sprint 4). A revalidação da data do R1, marcada para 18/12/2026, foi antecipada para 14/12/2026 (RECON-76) e levou a data para 29/01/2027. A próxima checagem é em 08/01/2027 |
| Regra de escopo | O escopo do R1 é o descrito neste Charter. Incluir algo novo exige retirar algo de esforço equivalente ou mover a data. Desde a v2.0, mover a data é permitido, desde que registrado (D-10). Regra de parada: o que não contribui para um critério de aceite da release vai para o backlog da release seguinte |
| Recalibragem | A primeira recalibragem estava prevista para 13/11/2026 e foi feita em 23/11/2026, depois da Sprint 2 não executada: horas reais contra a estimativa, resultados das validações e nova data do R1 |
| Gatilho de recalibração | Recalibrar o plano quando a capacidade diária mudar ou quando uma sprint entregar menos de 50% do planejado (regra da retrospectiva da Sprint 1). Não disparou na Sprint 3 (79%) nem na Sprint 4 (acima de 50%); disparou na Sprint 5 (39%), e a recalibração foi o replanejamento de 14/12/2026 |

## 11. Premissas, restrições e itens a validar

**Restrições do projeto**
- Somente planos gratuitos, exceto o Claude Code (assinatura Pro já disponível).
- Databricks Free Edition: uso pessoal e educacional, compute serverless com cotas.
- Dados exclusivamente sintéticos.

**Itens a validar na prática [VALIDAR]**

Os registros ficam em `docs/validation/`.

| ID | Item | Situação em 04/12/2026 |
|---|---|---|
| V-01 | Databricks Asset Bundles e Terraform funcionam no Free Edition? | **Verificado em 12/11/2026 (RECON-16).** Um bundle com três targets (dev, qa e prod) roda no mesmo workspace, com o catálogo escolhido por variável. O provedor Terraform direto e a autenticação sem navegador não foram testados. Registro: `docs/validation/v-01-asset-bundles.md` |
| V-02 | É possível criar catálogos e schemas separados por ambiente? Senão, usar prefixo de schema | **Verificado em 11/11/2026 (RECON-14).** O Free cria catálogo, schema e Volume, o que sustenta a D-03. Registro: `docs/validation/v-02-v-03-catalogos-volumes-streaming.md` |
| V-03 | Volumes para landing e checkpoints de streaming | **Verificado em 11/11/2026 (RECON-14).** JSON em Volume e streaming com checkpoint em Volume funcionam com `Trigger.AvailableNow`; streaming sem trigger falha na serverless, então o streaming é incremental por micro-lotes. Registro: `docs/validation/v-02-v-03-catalogos-volumes-streaming.md` |
| V-04 | Disponibilidade de dashboards e dos recursos de orquestração (jobs) e seus limites | **Verificado em 12 e 13/11/2026 (RECON-15).** Jobs com dependências, agendamento por cron e dashboard como código no bundle funcionam. Jobs de bundle ficam bloqueados na interface; o dashboard fica editável. Registro: `docs/validation/v-04-v-05-jobs-dashboards-limites.md` |
| V-05 | Cotas de compute e limite de tarefas concorrentes | **Verificado em 12 e 13/11/2026 (RECON-15).** Limite de 5 tarefas concorrentes por conta e um SQL warehouse 2X-Small. A cota diária de compute não foi testada. Registro: `docs/validation/v-04-v-05-jobs-dashboards-limites.md` |
| V-06 | Integração do Databricks com o GitHub (Git folders) no Free | **Verificado em 11/11/2026.** Clone, commit, push e pull funcionam no Git folder, com o token fine-grained escolhido em Git settings. Registro: `docs/validation/v-06-git-folder.md` |
| V-07 | Plano do Jira e do Confluence | **Verificado em 10/11/2026.** Jira e Confluence estão no plano Free, confirmado no painel de administração (1 usuário cada). Limites: 10 usuários e 2 GB de armazenamento, com automação limitada. O Jira havia iniciado como Standard (teste) e foi rebaixado para Free |
| V-08 | O Catalog do Free Edition mostra linhagem de tabelas automaticamente? | **Verificado em 11/11/2026 (RECON-22).** Há linhagem automática por tabela e por coluna, do Volume até a tabela de destino. Testada só com notebook; jobs e pipelines ainda não. Registro: `docs/validation/v-08-v-09-linhagem-e-consumo.md` |
| V-09 | Há tabelas de sistema com dados de consumo e custo disponíveis no Free Edition? (insumo do modelo de custos do R2) | **Verificado em 11/11/2026 (RECON-22).** As tabelas `system.billing` (consumo e preço de lista), `lakeflow`, `query` e `access` existem e têm cerca de 15 meses de dados. Cobrem o workspace inteiro (exige tags nos jobs) e a publicação do consumo tem atraso (exige telemetria própria). Registro: `docs/validation/v-08-v-09-linhagem-e-consumo.md` |
| V-10 | O CLI e o bundle autenticam sem navegador (token ou service principal), e o GitHub Actions executa `validate` e `deploy` do bundle no Free? | **Verificado em 25/11/2026 (RECON-24).** Um service principal com secret OAuth (M2M) autentica a CLI sem navegador, na máquina local e no GitHub Actions, que executou `validate`, `deploy` e `destroy` do spike no target `dev`; o gatilho manual (`workflow_dispatch`) na `main` foi confirmado em 26/11/2026. A CLI exige o secret sem escopos (`all-apis`); secrets com escopos restritos são rejeitados. Não testados: `bundle run`, targets `qa` e `prod`, recursos do Unity Catalog, dashboards e a federação OIDC. Registro: `docs/validation/v-10-autenticacao-e-github-actions.md` |
| V-11 | O Claude Code consegue se conectar ao Databricks Free (servidor MCP do Databricks) para acelerar o desenvolvimento? | **Verificado em 2 e 3/12/2026 (RECON-27).** Sim: o servidor MCP gerenciado de SQL do workspace responde no Free, e o Claude Code (2.1.231, Windows) conectou a ele como um service principal somente leitura, separado do da CI. Listou 3 ferramentas, rodou um `SELECT` e teve uma escrita negada, tudo conferido em `system.access.audit` e `system.query.history`. A escrita é barrada em duas camadas (sessão somente leitura e privilégios do Unity Catalog). O servidor devolve falhas com `isError: false` (o erro vem em `status.state`), e o token OAuth do SP dura 1 hora, sem renovação automática no teste. Não testados: renovação automática do token, `INSERT`, `UPDATE` e `DROP` pela ferramenta somente leitura e leitura de uma tabela de dados real (o `recon_dev` ainda não tem). Registro: `docs/validation/v-11-claude-code-e-mcp-do-databricks.md` |

## 12. Critérios de aceite do R1 (MVP maduro)

1. O fluxo completo roda de ponta a ponta (geração, ingestão, Bronze, Silver, Gold, dashboard) por job, sem intervenção manual.
2. O motor detecta ao menos 99% das falhas injetadas de cada tipo, medido contra o `ground_truth` (meta confirmada).
3. Reprocessar o mesmo dia não gera duplicidade nem altera resultados (RN-11).
4. Eventos tardios reabrem e atualizam a conciliação corretamente (RN-08).
5. Registros inválidos ficam em quarentena com motivo (RN-10).
6. O pipeline de CI passa e bloqueia a promoção quando os testes falham.
7. Documentação mínima publicada: arquitetura, ADRs, dicionário de dados e runbook.
8. Os contratos de dados das fontes S1 a S4 estão versionados no repositório e a ingestão valida os dados contra eles.
9. As regras de qualidade campo a campo (tipo, obrigatoriedade, domínio) rodam na Silver, e o resultado por regra fica registrado.
10. A linhagem fonte → Bronze → Silver → Gold está documentada e conferida no Catalog (a V-08 confirmou a linhagem automática em notebook; falta conferir em jobs e pipelines).
11. Os baselines de volume e de taxas de falha estão definidos e registrados.
12. A telemetria por execução (duração, linhas e bytes por tabela) está registrada, como insumo do modelo de custos do R2.

## 13. Decisões

| ID | Decisão | Status |
|---|---|---|
| D-01 | Nome da empresa e chave do projeto no Jira | **Decidido:** AlfaPay; projeto Jira `RECON` |
| D-02 | Estrutura do Confluence | **Decidido:** espaço `FINRISK` criado, com uma seção por plataforma |
| D-03 | Separação de ambientes | **Decidido (ADR-0001):** um catálogo por ambiente (dev, qa e prod) no mesmo workspace, após a V-01 e a V-02. Ver `docs/architecture/adr/0001-ambientes-catalogo-por-ambiente.md` |
| D-04 | Idioma | **Decidido:** documentação em português do Brasil; código e identificadores em inglês. Registrado em `CONTRIBUTING.md` (RECON-20) |
| D-05 | Visibilidade do repositório | Privado por ora. Decidir a abertura quando o README estiver apresentável. Em 04/12/2026: nada fica público antes da história de preparação (RECON-74, que em 14/12/2026 passou da Sprint 5 para a Sprint 7): varredura completa do histórico, decisão sobre o e-mail dos autores dos commits, licença e README público |
| D-06 | Organização dos repositórios | **Decidido:** um repositório por plataforma; este é `finrisk-recon` |
| D-07 | Prazo do MVP | **Revisto pela D-10:** 11/12/2026 é a data-base original. O re-baseline do R1 é 15/01/2027, registrado em 23/11/2026, com risco declarado até 01/02/2027. O ponto de controle de 30/11 foi encerrado. Em 14/12/2026, pela D-10, o R1 passou para 29/01/2027, ainda dentro do risco declarado |
| D-08 | Cadência de sprints | **Decidido:** sprints semanais, de segunda a sexta |
| D-09 | Unidade de estimativa | **Decidido:** 1 ponto = 1 hora estimada. O tempo real é anotado em comentário em cada item concluído |
| D-10 | Qualidade acima do prazo | **Decidido em 11/11/2026:** o escopo do R1 foi ampliado com governança de dados e telemetria; o prazo é consequência da qualidade. A recalibragem prevista para 13/11/2026 foi feita em 23/11/2026 e fixou o re-baseline do R1 em 15/01/2027, mantendo 11/12/2026 como data-base original. Regra de parada na seção 10. Em 30/11/2026, a quebra dos épicos E2 a E8 e a revalidação da data do R1, previstas para 27/11/2026, foram feitas (RECON-31); a data de 15/01/2027 não mudou. Em 04/12/2026, no ponto de controle, entraram pela mesma regra: cenários de realismo no R1 (arquivo duplicado, evento fora de ordem com janela de eventos tardios parametrizável, captura parcial e reenvio sinalizado do S2), o TPV e os painéis dos SLO-03 e SLO-04 no dashboard, os notebooks de exploração (RECON-72) e a história de preparação do repositório público (RECON-74). Efeito: +8 pontos sobre o backlog (RECON-72 com 1,5; RECON-73 com 2,5; RECON-74 com 3; RECON-49 e RECON-59 com +0,5 cada), já contados nos 71,5 pontos pendentes. A data do R1 não mudava, com revalidação em 18/12/2026. Em 14/12/2026, o replanejamento (RECON-76) moveu a data do R1 para 29/01/2027, ainda dentro do risco declarado até 01/02/2027, com checagem em 08/01/2027 e lista de corte (seção 10). A mudança de data também é a compensação do escopo novo da RECON-77, e as rotinas das Sprints 10 e 11 (RECON-79 e RECON-80, 2 pontos) entram como escopo novo pela mesma regra |
| D-11 | Estrutura de releases | **Decidido:** R1 MVP maduro; R2 FinOps e observabilidade; R3 domínio financeiro avançado; R4 maturidade |
| D-12 | Provedor de referência do modelo de custos | **Decidido em 11/11/2026 (RECON-22):** AWS. O Free Edition roda na AWS (região us-east-2), e a V-09 mostra que o custo de referência vem de DBU × preço de lista nessa região. O ADR fica na RECON-23 |
| D-13 | V-11 e pasta de lições aprendidas dentro do R1 | **Decidido em 26/11/2026:** a V-11 (conectar o Claude Code ao Databricks Free, RECON-27, Sprint 4, 1 h) e a pasta `docs/lessons-learned/` (RECON-26, Sprint 3, 0,5 h) entram no R1. É uma exceção consciente à regra de parada da seção 10: as lições alimentam o runbook (critério 7), e a V-11 não contribui diretamente para nenhum critério de aceite, sendo uma aposta de produtividade. Efeito: +1,5 h sobre o esforço estimado de 116 a 157 h, contra 165 h de capacidade. A data de 15/01/2027 não muda; a margem é revisada na revisão de segunda-feira (30/11/2026), e a data só se move se a recalibração indicar, com registro (D-10) |

## 14. Próximos passos

**Concluído até 14/12/2026:** Jira conectado ao GitHub; épicos E1 a E10; Sprints 1 e 3 concluídas (6 histórias e 12 pontos; 7 histórias e 15 pontos) e Sprint 4 encerrada em 04/12; Sprint 5 fechada em 14/12 (2 de 7 histórias e 7 de 18 pontos); validações V-01 a V-11 (seção 11); ADR-0000 a ADR-0008; arquitetura e ambientes (`arquitetura.md`); modelo de dados com nove decisões (`modelo-de-dados.md`); três catálogos e privilégios do service principal da CI; CI mínimo; primeiro bundle com um job de três tarefas e o gerador de débito das quatro fontes (RECON-35); ingestão do S4, do S2 e do S3 até a Silver, no job com cinco tarefas (RECON-36 e RECON-37).

1. Sprint 6 (14–18/12): ingerir o S1 até a Silver, a Gold mínima e o esqueleto fim a fim por job (RECON-38 a RECON-40), a rotina da Sprint 5 (RECON-66), a rotina da Sprint 6 (RECON-67) e o replanejamento do R1 (RECON-76). A preparação do repositório público (RECON-74) fica na Sprint 7.
2. Em 08/01/2027: checar o ritmo real contra o plano e, se estiver pior, aplicar a lista de corte da seção 10 ou mover a data, com registro pela D-10.
3. Depois: fatias por cenário (C0 a C10, com os cenários de realismo da D-10), contratos de dados e qualidade (G1 a G5), observabilidade e dashboard com TPV e SLOs (O1 e O2), notebooks de exploração (RECON-72), promoção DEV → QA → PROD (P1, RECON-60) e cota diária de compute (M1, RECON-61).
4. Verificar cedo o que ainda está em aberto: a cota diária de compute (V-05), as tags de custo nos jobs (V-09), o catálogo parametrizado no dashboard do bundle (V-04) e os targets `qa` e `prod` do bundle, que nunca foram testados.
5. Decidir: teste de integração automatizado no Databricks, simulação de custos antes do R2 e a execução diária agendada do job, que fica no R2 (RECON-81). A aplicação ao Charter das mudanças listadas na seção 9 do `modelo-de-dados.md` (RECON-75) está feita nesta versão (2.4).

## 15. Histórico de versões

| Versão | Mudança |
|---|---|
| 0.1 | Primeira proposta |
| 0.2 | Confirmados: nome AlfaPay, chave `RECON`, volumes e meta de detecção de 99%. Adicionados local oficial do documento e a decisão D-06 |
| 1.0 | Regras e indicadores validados. Adicionados cronograma, regra de escopo e ponto de controle em 30/11. V-07 verificado. Decisões D-02, D-06 e D-07 fechadas |
| 2.0 | Escopo do R1 ampliado (governança de dados e telemetria de custo). Roadmap em quatro releases (R1 a R4); chargebacks e estornos pós-liquidação movidos para o R3. Critérios de aceite 8 a 12. V-08 e V-09 adicionados. Decisões D-08 a D-12; D-07 revista. Nota de vocabulário entre contrato de dados e contrato comercial. Data do R1 passa a re-baseline na recalibragem de 13/11 |
| 2.1 | Re-baseline do R1 para 15/01/2027, mantida a data-base original de 11/12/2026, com risco declarado até 01/02/2027. Capacidade de 5 horas por dia e pausa de 21 a 25/12; sprints 6 a 9. Resultados das validações V-01 a V-09 e inclusão da V-10. Decisões D-03, D-04 e D-12 fechadas; D-07 e D-10 atualizadas. Ponto de controle de 30/11 encerrado |
| 2.2 | V-10 verificada (RECON-24) e V-11 adicionada. Decisão D-13: a V-11 e a pasta de lições aprendidas entram no R1, com +1,5 h de esforço; a data de 15/01/2027 não muda e a margem é revisada em 30/11/2026. Próximos passos atualizados |
| 2.3 | Sincronização com as Sprints 3 e 4 (RECON-64, 04/12/2026): coluna de situação das validações atualizada para 04/12 (a V-11 já estava verificada na tabela); adiamento da quebra dos épicos e da revalidação da data do R1, de 27/11 para 30/11 (D-10); linha do gatilho de recalibração e resultados das Sprints 3 e 4 no cronograma; decisões do ponto de controle de 04/12 (cenários de realismo, TPV e painéis dos SLO-03 e SLO-04, preparação do repositório público; D-05 e D-10); Faker retirado dos textos, porque o gerador usa só a biblioteca padrão (registro da RECON-35); nota de precedência do modelo de dados. As seções 4 a 9 seguem como na v2.2; as mudanças delas estão na seção 9 de `modelo-de-dados.md` |
| 2.3.1 | Replanejamento de 14/12/2026 (RECON-76): R1 de 15/01/2027 para 29/01/2027, com checagem em 08/01/2027; calendário e capacidade (semana de 14/12 com cerca de 15 horas, sem atividades de 21 a 27/12 e de 01 a 03/01, sem 25/01); planejamento pelo ritmo medido; resultado da Sprint 5 e gatilho de recalibração disparado; Sprints 10 e 11; lista de corte; execução diária agendada do job fica no R2 (RECON-81). As seções 4 a 9 seguem como na v2.3; a aplicação das mudanças do modelo de dados continua na RECON-75 (v2.4) |
| 2.4 | Aplicação ao Charter das mudanças de conteúdo das seções 4 a 9 listadas na seção 9 de `modelo-de-dados.md` (RECON-75, 28/12/2026): fontes S1 a S4 (S2 com totais de controle e ajustes, S3 por pagamento, S4 só CSV), dois níveis da conciliação, grão (RN-01), janela de liquidação do contrato e premissas da F5 (RN-03 e RN-06), tolerância do pagamento (RN-04), classificação de duplicidade e correção (RN-05), versão atual e revisão (RN-09), pontos de quebra e `DUPLICADO` como status do registro (seção 7), `scenario_id` e `real_world_reference` (seção 8), K1 a K3 e K6 a K8, lacuna do contrato vigente e cenários de realismo da D-10. Nota de precedência removida. A linha de sprints do cronograma foi corrigida (Sprint 6 fechada; Sprint 7 de 28 a 31/12). Escopo, data do R1 (29/01/2027) e decisões não mudam |
