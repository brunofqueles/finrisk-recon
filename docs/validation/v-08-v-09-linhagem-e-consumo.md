# V-08 e V-09: linhagem e tabelas de consumo

**Jira:** RECON-22 · **Registrado em:** 11/11/2026

## Resultado

**Linhagem (V-08)**
- O Catalog do Free Edition mostra linhagem automática por tabela e por coluna.
- A linhagem vai do Volume (landing, entrada) até a tabela de destino, com o notebook como ativo intermediário.
- Foi testada só com notebook. Jobs e pipelines ainda não foram testados.

**Consumo e custo (V-09)**
- As tabelas `system.billing` (`usage` e `list_prices`), `lakeflow`, `query` e `access` existem e têm dados. O consumo cobre cerca de 15 meses.
- O custo é de referência: DBU × preço de lista (AWS, região us-east-2). Não há fatura.
- As tabelas cobrem o workspace inteiro, então o RECON precisa de tags nos jobs para isolar o seu consumo.
- Há atraso na publicação do consumo, então a telemetria própria é necessária.
- A tabela `system.access.audit` registra eventos do Unity Catalog, como criação e remoção de catálogos, com usuário, origem (`user_agent`) e parâmetros. Em 24/11/2026 ela permitiu reconstituir a remoção dos catálogos de teste de 12/11/2026.
- Decisão D-12: AWS como provedor de referência do modelo de custos.

## Implicações para o projeto

- A linhagem automática atende ao critério 10 do Charter, a conferir também em jobs e pipelines.
- A telemetria por execução (critério 12 do Charter) se justifica pelo atraso na publicação do consumo.
- O modelo de custos do R2 parte de DBU × preço de lista na AWS.
- Os jobs do RECON devem ser etiquetados (tags), porque as tabelas de consumo são do workspace inteiro.
- A trilha de auditoria (`system.access.audit`) é insumo para o épico de governança de dados.

## Não testado

- Linhagem gerada por jobs e por pipelines.
- Tags nos jobs para atribuir custo.
- A duração do atraso de publicação do consumo: o registro de origem não traz o valor.

## Evidência

- Jira RECON-22, comentário de 11/11/2026: V-08 OK e V-09 OK.
- `docs/validation/v-04-v-05-jobs-dashboards-limites.md`: histórico de `system.billing.usage` desde 08/08/2025 e consumo diário medido.
- `system.access.audit`, consulta de 24/11/2026 (ver V-01 e V-02).
