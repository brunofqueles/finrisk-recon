# ADR-0005: Streaming por micro-lotes com Trigger.AvailableNow

- **Status:** Aceita
- **Data:** 2026-11-27
- **História no Jira:** RECON-23
- **Decisão relacionada no Charter:** nenhuma (D-NN); validação V-03 (seção 11)

## Contexto

O Charter (seção 10) coloca no escopo do R1 a ingestão em streaming do S1 (eventos do gateway) e em batch do S2, S3 e S4.

Verificado na V-03 (RECON-14, 11/11/2026, `docs/validation/v-02-v-03-catalogos-volumes-streaming.md`):

- Gravar e ler arquivos JSON em Volume funciona.
- O streaming com checkpoint em Volume e `Trigger.AvailableNow` funciona, e o checkpoint evita reprocessar o que já foi lido.
- O streaming sem trigger falha na serverless, com o erro `INFINITE_STREAMING_TRIGGER_NOT_SUPPORTED`.

O comentário da RECON-19 de 11/11/2026 acrescenta que a serverless não aceita `ProcessingTime`. O registro da V-03 só testou o streaming sem trigger.

Verificado na V-04 (`docs/validation/v-04-v-05-jobs-dashboards-limites.md`): o agendamento por cron a cada minuto é aceito e dispara a cada minuto (target `qa`, modo `production`); um job trivial leva de 20 a 50 s, incluindo a partida; o limite é de 5 tarefas concorrentes por conta, dividido com outros jobs do workspace. A cota diária de compute é desconhecida.

O SLO-01 (Charter, seção 9) pede frescor da ingestão streaming até a Bronze com p95 de até 5 minutos.

## Decisão

O S1 é ingerido em micro-lotes incrementais. Um job dispara o streaming com `Trigger.AvailableNow`, que lê o que chegou desde a execução anterior, grava na Bronze e termina. O checkpoint fica em Volume (o Volume `checkpoints`, no schema `ops`, definido em `docs/architecture/arquitetura.md`). O S2, o S3 e o S4 seguem em batch.

## Alternativas consideradas

- Streaming contínuo, sem trigger: descartado. Falha na serverless (V-03). Com `ProcessingTime`, o comentário da RECON-19 diz que também não é aceito, mas isso não está no registro da V-03.
- Batch para o S1, relendo a pasta a cada execução: não foi avaliada no projeto. Sem o checkpoint, o controle do que já foi lido teria de ser próprio (análise, não testada).

## Consequências

- Positivas: a leitura é incremental e não reprocessa o que já foi lido (V-03), funciona na serverless e o job pode ser agendado por cron.
- Negativas ou custos: o frescor passa a depender da frequência do job, e não é contínuo. O cron por minuto é aceito (V-04), mas o SLO-01 com essa frequência não foi medido: cada execução paga a partida (20 a 50 s num job trivial), e a cota diária de compute, desconhecida, e as 5 tarefas concorrentes compartilhadas limitam a frequência viável. O checkpoint é um estado a mais em cada ambiente e não sobe de ambiente (ADR-0001).
- Em aberto: a frequência do job do S1 e se ela atende o SLO-01. A idempotência do lote repetido e da reingestão está no "Em aberto" do ADR-0003. O `foreachBatch` roda no serverless do Free Edition, e o checkpoint apagado foi testado na Bronze do S1: a nova execução não gravou nada, pelo anti-join por `source_record_id` (verificado em 15/12/2026, `docs/validation/recon-38-ingestao-do-s1.md`). O checkpoint trocado não foi testado.

## Evidência

- `docs/validation/v-02-v-03-catalogos-volumes-streaming.md`: V-03, com o `Trigger.AvailableNow` e o erro do streaming sem trigger.
- `docs/validation/v-04-v-05-jobs-dashboards-limites.md`: cron por minuto, duração de um job trivial, 5 tarefas concorrentes e cota diária desconhecida.
- Charter (`docs/business/charter.md`): seção 9 (SLO-01) e seção 10 (ingestão do S1 em streaming).
- Jira RECON-19, comentário de 11/11/2026: a serverless não aceita `ProcessingTime`.
