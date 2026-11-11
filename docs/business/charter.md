# Charter de Negócio — Plataforma de Conciliação Financeira de Pagamentos

**Programa:** FinRisk (guarda-chuva com 6 plataformas) · **Plataforma 1 de 6**
**Versão:** 2.0 — escopo do R1 ampliado, roadmap em quatro releases e decisão "qualidade acima do prazo" (11/11/2026). Regras (seção 6) e indicadores (seção 9) validados pelo autor em 10/11/2026
**Localização oficial:** repositório GitHub, `docs/business/charter.md` (cópia única; o Confluence apenas referencia)
**Convenção:** itens marcados **[PREMISSA]** são decisões de laboratório propostas, não fatos de mercado. Itens marcados **[VALIDAR]** dependem de confirmação prática no Databricks Free Edition ou nas ferramentas gratuitas.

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
| Dados | 100% sintéticos (Faker) |

## 4. Fontes de dados

| ID | Fonte | O que representa | Modo | Formato |
|---|---|---|---|---|
| S1 | Eventos do gateway | Ciclo de vida da transação: autorizada, capturada, cancelada, estornada | **Streaming** (arquivos chegando continuamente) | JSON |
| S2 | Arquivo de liquidação da adquirente | O que a adquirente informa que vai pagar, por transação e parcela | **Batch** diário | CSV |
| S3 | Extrato bancário | O que efetivamente foi creditado na conta | **Batch** diário | CSV |
| S4 | Cadastros e contratos | Lojistas, taxas (MDR) por produto, bandeira e número de parcelas, calendário de dias úteis | Batch (carga e atualização) | CSV / Delta |

Em fase posterior (R3): S5 — arquivo de chargebacks e disputas da bandeira.

**Nota de vocabulário:** neste documento, "contrato" sem qualificação designa o contrato **comercial** do lojista (S4, com as taxas MDR). O contrato **de dados** (campos, tipos, obrigatoriedade, domínios de valores e chaves de cada fonte) é sempre chamado de "contrato de dados".

## 5. Modelo conceitual da conciliação (3 vias)

```text
S1 Transação capturada ──► Liquidação ESPERADA (calculada a partir de S4)
                                   │
                                   ├── compara com ──► S2 Liquidação INFORMADA pela adquirente
                                   │
                                   └── compara com ──► S3 Crédito RECEBIDO no extrato
```

Um item só é **CONCILIADO** quando as três pontas existem e batem dentro da tolerância. Quando diverge, o item é classificado pelo **primeiro ponto de quebra**.

## 6. Regras de negócio

| ID | Regra |
|---|---|
| RN-01 | **Chave de conciliação:** `transaction_key = hash(merchant_id, nsu, authorization_code)`. Para liquidação por parcela, acrescenta-se `installment_number`. |
| RN-02 | **Valor líquido esperado da parcela** = valor bruto da parcela − MDR do contrato vigente na data da captura. Arredondamento a 2 casas; o resíduo de centavos vai para a última parcela [PREMISSA]. |
| RN-03 | **Data de liquidação esperada:** débito em D+1 útil, crédito à vista em D+30, parcela *n* em D+30·n, ajustadas para o próximo dia útil. Parametrizável na tabela de contratos [PREMISSA]. |
| RN-04 | **Tolerância:** diferença absoluta de até R$ 0,01 por item é considerada conciliada. |
| RN-05 | **Duplicidade:** mesma `transaction_key` com `event_id` ou arquivo diferente mantém o primeiro registro e marca os demais como duplicados. Um valor nunca é somado duas vezes. |
| RN-06 | **Atraso:** liquidação esperada que não aparece no extrato após D+1 útil da data esperada vira `ATRASADO`. A tolerância é parametrizável. |
| RN-07 | **Cancelamentos e estornos:** cancelamento total ou parcial antes da liquidação reduz o valor esperado. Estorno pós-liquidação (ajuste negativo na liquidação seguinte) fica para o R3. |
| RN-08 | **Eventos tardios:** transações podem chegar com até 7 dias de atraso [PREMISSA]. Ao chegar, o item é reaberto e reconciliado de novo, de forma idempotente. |
| RN-09 | **Imutabilidade:** a camada Bronze é append-only. Correções geram nova versão na Silver, sem update destrutivo, preservando a trilha de auditoria. |
| RN-10 | **Registros inválidos** (schema, nulos obrigatórios, valores incoerentes) vão para **quarentena** com o motivo. Não interrompem o pipeline. |
| RN-11 | **Reprocessamento idempotente:** reexecutar o mesmo dia produz o mesmo resultado, sem duplicar registros. |

## 7. Status de conciliação

| Status | Significado |
|---|---|
| `CONCILIADO` | Três pontas existem e batem dentro da tolerância |
| `PENDENTE_LIQUIDACAO` | Ainda dentro do prazo esperado |
| `DIVERGENTE_VALOR` | Valor informado ou recebido difere do esperado |
| `DIVERGENTE_TAXA` | MDR aplicado difere do contratado |
| `ATRASADO` | Liquidação esperada não recebida após a tolerância |
| `DUPLICADO` | Repetição de uma chave já processada |
| `ORFAO_LIQUIDACAO` | Item na liquidação sem transação de origem |
| `ORFAO_CREDITO` | Crédito no extrato sem item de liquidação correspondente |
| `CANCELADO` | Transação cancelada antes da liquidação |

## 8. Geração de dados e gabarito

O gerador (Faker) injeta falhas com taxas configuráveis. Valores iniciais propostos [PREMISSA]:

| Cenário injetado | Taxa inicial |
|---|---|
| Transações duplicadas | 0,5% |
| MDR divergente | 1,0% |
| Valor liquidado a menor | 0,3% |
| Liquidação atrasada | 1,5% |
| Registros órfãos | 0,2% |
| Eventos tardios | 2,0% |
| Registros inválidos | 0,5% |

Cada falha injetada é registrada numa tabela **`ground_truth`** separada. O motor de conciliação nunca a lê; apenas os testes de validação a usam para medir se o motor encontrou o que foi injetado (recall e precisão por tipo de divergência).

## 9. Indicadores

### Indicadores de negócio

| ID | Indicador | Definição |
|---|---|---|
| K1 | Taxa de conciliação automática (valor) | Σ valor conciliado ÷ Σ valor esperado no período |
| K2 | Taxa de conciliação automática (quantidade) | Itens conciliados ÷ itens esperados |
| K3 | Valor em divergência | R$ por tipo de status divergente |
| K4 | Aging de pendências | Valor e quantidade em faixas: 0–1, 2–5, 6–15 e mais de 15 dias |
| K5 | Take rate efetivo vs contratado | Σ MDR cobrado ÷ Σ bruto, comparado ao contratado, em pontos percentuais |
| K6 | Atraso médio de liquidação | Dias úteis entre a data esperada e a data do crédito |
| K7 | Taxa de duplicidade | Itens duplicados ÷ itens recebidos |
| K8 | Tempo de detecção | Tempo entre a chegada do evento e a atribuição do status |

### Indicadores de plataforma (SLOs propostos) [PREMISSA]

| ID | SLO | Meta inicial |
|---|---|---|
| SLO-01 | Frescor da ingestão streaming até a Bronze | p95 ≤ 5 minutos |
| SLO-02 | Duração do job diário de conciliação | ≤ 30 minutos |
| SLO-03 | Registros em quarentena | ≤ 1% do volume |
| SLO-04 | Taxa de sucesso das execuções | ≥ 95% |

## 10. Escopo e roadmap

### R1 (MVP maduro) — dentro do escopo

- Gerador de dados com Faker: cadastros, contratos, ciclo de vida de transações, liquidação e extrato, com injeção de falhas e `ground_truth`.
- Ingestão streaming de S1 e batch de S2, S3 e S4.
- Arquitetura Medallion (Bronze, Silver e Gold) em Delta Lake, com governança no Unity Catalog.
- Motor de conciliação 3 vias parametrizado, em Python orientado a objetos com PySpark.
- Contratos de dados leves das fontes S1 a S4 (campos, tipos, obrigatoriedade, domínios e chaves), versionados no repositório.
- Data quality com quarentena de registros inválidos e regras campo a campo (tipo, obrigatoriedade, domínio) derivadas dos contratos de dados.
- Linhagem básica fonte → Bronze → Silver → Gold, documentada e, se o Free Edition permitir (V-08), conferida no Catalog.
- Baselines: de projeto (plano original e re-baseline) e de dados (volumes e taxas de falha).
- Tabela de execuções (observabilidade mínima: duração, volumes, falhas e bytes por tabela, como insumo do modelo de custos do R2).
- Um dashboard com K1 a K6.
- CI no GitHub Actions (lint e testes unitários) e promoção DEV → QA → PROD simulada.
- Documentação: ADRs, dicionário de dados e runbook mínimo.

### Fora do R1

Pix, antecipação de recebíveis, registradoras de recebíveis, múltiplas adquirentes e bandeiras com formatos distintos, chargebacks, ledger de partidas dobradas, observabilidade avançada, modelo de custos completo (FinOps, R2), lineage avançado, ML, disaster recovery e data mesh.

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
| Nova data do R1 | **A definir** na recalibragem de 13/11/2026, como re-baseline registrado, com o motivo (D-10) |
| Sprints | Semanais, de segunda a sexta (D-08). No plano original: Sprint 1 (09–13/11), Sprint 2 (16–20/11), Sprint 3 (23–27/11), Sprint 4 (30/11–04/12) e Sprint 5 (07–11/12). Os sprints seguintes são definidos no re-baseline |
| Unidade de estimativa | 1 ponto = 1 hora estimada (D-09) |
| Dedicação | 7 a 8 horas por dia, de segunda a sexta, exceto feriados |
| Dias úteis | 24, de 09/11 a 11/12, sem contar 20/11 (Consciência Negra) |
| Esforço estimado | 116 a 157 horas (estimativa inicial, a recalibrar) |
| Ponto de controle interno | **30/11 (sujeito ao re-baseline):** pipeline funcional de ponta a ponta, com dados gerados e validado contra o `ground_truth` (critérios 1 a 5). Não é uma entrega separada; serve para detectar atraso cedo |
| Regra de escopo | O escopo do R1 é o descrito neste Charter. Incluir algo novo exige retirar algo de esforço equivalente ou mover a data. Desde a v2.0, mover a data é permitido, desde que registrado (D-10). Regra de parada: o que não contribui para um critério de aceite da release vai para o backlog da release seguinte |
| Recalibragem | Ao fim da primeira semana de desenvolvimento, comparar as horas reais com a estimativa e ajustar o plano |

## 11. Premissas, restrições e itens a validar

**Restrições do projeto**
- Somente planos gratuitos, exceto o Claude Code (assinatura Pro já disponível).
- Databricks Free Edition: uso pessoal e educacional, compute serverless com cotas.
- Dados exclusivamente sintéticos.

**Itens a validar na prática [VALIDAR]**

| ID | Item |
|---|---|
| V-01 | Databricks Asset Bundles e Terraform funcionam no Free Edition? |
| V-02 | É possível criar catálogos e schemas separados por ambiente? Senão, usar prefixo de schema |
| V-03 | Volumes para landing e checkpoints de streaming |
| V-04 | Disponibilidade de dashboards e dos recursos de orquestração (jobs) e seus limites |
| V-05 | Cotas de compute e limite de tarefas concorrentes |
| V-06 | Integração do Databricks com o GitHub (Git folders) no Free |
| V-07 | **Verificado em 10/11/2026.** Jira e Confluence estão no plano Free, confirmado no painel de administração (1 usuário cada). Limites: 10 usuários e 2 GB de armazenamento, com automação limitada. O Jira havia iniciado como Standard (teste) e foi rebaixado para Free |
| V-08 | O Catalog do Free Edition mostra linhagem de tabelas automaticamente? |
| V-09 | Há tabelas de sistema com dados de consumo e custo disponíveis no Free Edition? (insumo do modelo de custos do R2) |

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
10. A linhagem fonte → Bronze → Silver → Gold está documentada e conferida (automaticamente, se V-08 confirmar).
11. Os baselines de volume e de taxas de falha estão definidos e registrados.
12. A telemetria por execução (duração, linhas e bytes por tabela) está registrada, como insumo do modelo de custos do R2.

## 13. Decisões

| ID | Decisão | Status |
|---|---|---|
| D-01 | Nome da empresa e chave do projeto no Jira | **Decidido:** AlfaPay; projeto Jira `RECON` |
| D-02 | Estrutura do Confluence | **Decidido:** espaço `FINRISK` criado, com uma seção por plataforma |
| D-03 | Separação de ambientes | Pendente de V-02: um catálogo por ambiente, ou prefixo de schema |
| D-04 | Idioma | Proposta: documentação em português do Brasil; código e identificadores em inglês. Confirmar |
| D-05 | Visibilidade do repositório | Privado por ora. Decidir a abertura quando o README estiver apresentável |
| D-06 | Organização dos repositórios | **Decidido:** um repositório por plataforma; este é `finrisk-recon` |
| D-07 | Prazo do MVP | **Revisto pela D-10:** 11/12/2026 passa a ser a data-base original; a nova data é definida em 13/11/2026. O ponto de controle de 30/11 fica sujeito ao re-baseline |
| D-08 | Cadência de sprints | **Decidido:** sprints semanais, de segunda a sexta |
| D-09 | Unidade de estimativa | **Decidido:** 1 ponto = 1 hora estimada. O tempo real é anotado em comentário em cada item concluído |
| D-10 | Qualidade acima do prazo | **Decidido em 11/11/2026:** o escopo do R1 foi ampliado com governança de dados e telemetria; o prazo é consequência da qualidade. A nova data é definida na recalibragem de 13/11/2026 como re-baseline registrado, mantendo 11/12 como data-base original. Regra de parada na seção 10 |
| D-11 | Estrutura de releases | **Decidido:** R1 MVP maduro; R2 FinOps e observabilidade; R3 domínio financeiro avançado; R4 maturidade |
| D-12 | Provedor de referência do modelo de custos | Pendente: Azure (como nas planilhas-base) ou AWS. Decidir antes do R2 |

## 14. Próximos passos

**Concluído até 11/11/2026:** Charter v1.0 versionado; Jira conectado ao GitHub e testado; página inicial do Confluence; épicos E1 a E8, sprints semanais e Sprint 1 planejado.

1. Sprint 1: validações V-01 a V-06 (e V-08 e V-09) no Databricks Free, blueprint (arquitetura, ambientes, modelo de dados, ADRs) e estrutura do repositório com convenções.
2. Contratos de dados e regras de qualidade das fontes S1 a S4, em novo épico de governança de dados.
3. Recalibragem em 13/11/2026: horas reais contra a estimativa, resultados das validações, nova data do R1 e criação dos épicos de governança de dados e de FinOps.
4. Estratégia de engenharia: branches, CI/CD e promoção entre ambientes (épico E2).
5. Conectar o Databricks ao GitHub por Git folder (V-06).

## 15. Histórico de versões

| Versão | Mudança |
|---|---|
| 0.1 | Primeira proposta |
| 0.2 | Confirmados: nome AlfaPay, chave `RECON`, volumes e meta de detecção de 99%. Adicionados local oficial do documento e a decisão D-06 |
| 1.0 | Regras e indicadores validados. Adicionados cronograma, regra de escopo e ponto de controle em 30/11. V-07 verificado. Decisões D-02, D-06 e D-07 fechadas |
| 2.0 | Escopo do R1 ampliado (governança de dados e telemetria de custo). Roadmap em quatro releases (R1 a R4); chargebacks e estornos pós-liquidação movidos para o R3. Critérios de aceite 8 a 12. V-08 e V-09 adicionados. Decisões D-08 a D-12; D-07 revista. Nota de vocabulário entre contrato de dados e contrato comercial. Data do R1 passa a re-baseline na recalibragem de 13/11 |
