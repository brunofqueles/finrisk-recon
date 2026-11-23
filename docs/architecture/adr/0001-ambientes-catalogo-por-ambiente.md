# ADR-0001: Um catálogo por ambiente (dev, qa e prod)

- **Status:** Aceita
- **Data:** 2026-11-13
- **História no Jira:** RECON-19
- **Decisão relacionada no Charter:** D-03

## Contexto

O projeto simula três ambientes (DEV, QA e PROD) no mesmo workspace do Databricks Free Edition, com promoção simulada entre eles (Charter, seção 10). O Charter deixou a separação em aberto na D-03: um catálogo por ambiente ou um prefixo de schema, conforme o resultado da validação V-02.

Verificado: na V-02 (RECON-14, 11/11/2026), o Free Edition criou catálogo, schema e Volume.

Verificado: na V-01 (RECON-16, 12/11/2026), um único bundle com três targets (dev, qa e prod) escolheu o catálogo por variável e criou a tabela de teste no catálogo correto nos três casos.

Premissa: o isolamento entre ambientes é lógico (por catálogo), e não por workspace.

## Decisão

Cada ambiente tem o seu próprio catálogo no Unity Catalog (um para dev, um para qa e um para prod), todos no mesmo workspace. Os nomes usados na V-01 foram `recon_dev`, `recon_qa` e `recon_prod`. A confirmação dos nomes e o layout de schemas e Volumes são definidos na RECON-17.

## Papel de cada ambiente

| | DEV (sandbox controlada) | QA | PROD |
|---|---|---|---|
| Finalidade | Desenvolver e experimentar | Validar o pipeline de ponta a ponta, a qualidade dos dados e a integração | Operar o que foi aprovado |
| Dados | Pequenos (Charter: 10 mil transações/dia) | Conjunto controlado e reproduzível: semente fixa, com `ground_truth` | Volume alvo (Charter: 100 mil transações/dia, com 30 dias de histórico) |
| Como recebe o código | `bundle deploy --target dev`, feito à mão | Fluxo de promoção (CI/CD, épico E2) | Fluxo de promoção, após aprovação |
| Pode falhar? | Sim | Uma falha bloqueia a promoção | Não |

- O que sobe de ambiente: código, definição de jobs, dashboards e parâmetros por target, via bundle. O que não sobe: dados, tabelas e checkpoints. Cada ambiente gera ou ingere os seus próprios dados, e os schemas e tabelas nascem por código, com DDL idempotente. Os catálogos são criados uma vez, no setup.
- Fluxo de promoção de referência: PR com testes automáticos, merge, deploy no DEV, validação no QA, aprovação e deploy na PROD. A mecânica detalhada fica no épico E2.
- O QA é validado pelos critérios de aceite do Charter: detecção de pelo menos 99% das falhas injetadas, reprocessamento idempotente, eventos tardios e quarentena (critérios 2 a 5).
- Duas alocações são propostas, não decisões do Charter: o conjunto de dados do QA com semente fixa, e o volume alvo na PROD. O desenho final dos dados por ambiente fica na RECON-17.

## Alternativas consideradas

- Um único catálogo, com prefixo de schema por ambiente: era o plano alternativo do Charter caso a V-02 falhasse. Não foi escolhida porque a V-02 passou, e porque o prefixo faz os nomes de schema mudarem a cada promoção, enquanto com um catálogo por ambiente só o catálogo muda.
- Workspaces separados por ambiente: não avaliada. O projeto usa um único workspace.

## Consequências

- Positivas: o código usa os mesmos nomes de schema e tabela em todos os ambientes; só o catálogo muda. A troca do catálogo vem de variável do bundle por target, verificada na V-01 com um job e uma tabela de teste nos três targets.
- Negativas ou custos: como os ambientes compartilham o workspace e o compute, o isolamento é lógico, e um erro de configuração em dev pode atingir objetos de prod.
- Em aberto: os dashboards usam tabelas com nome completo, e o deploy de dashboard em qa e prod não foi testado (ver `docs/validation/v-04-v-05-jobs-dashboards-limites.md`).

## Evidência

- Jira RECON-14, comentário de 11/11/2026: V-02 OK, com o notebook `teste_v02_v03` no workspace.
- `docs/validation/v-01-asset-bundles.md`: catálogo por variável do bundle, nos targets dev, qa e prod.
- `docs/validation/v-04-v-05-jobs-dashboards-limites.md`: itens não testados de dashboards por ambiente.