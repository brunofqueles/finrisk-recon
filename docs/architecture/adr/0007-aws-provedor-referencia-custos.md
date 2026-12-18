# ADR-0007: AWS como provedor de referência do modelo de custos

- **Status:** Aceita
- **Data:** 2026-11-27
- **História no Jira:** RECON-23
- **Decisão relacionada no Charter:** D-12 (decidida em 11/11/2026, RECON-22); validação V-09

## Contexto

O Charter (seção 10) coloca o modelo de custos no R2 e prevê, no R1, a tabela de execuções e a telemetria por execução como insumo dele (critério de aceite 12). A D-12 deixou a escolha do provedor de referência para a validação V-09.

Verificado na V-09 (RECON-22, 11/11/2026, `docs/validation/v-08-v-09-linhagem-e-consumo.md`):

- O Free Edition roda na AWS, na região us-east-2.
- As tabelas `system.billing` (`usage` e `list_prices`) existem e têm dados, e o consumo cobre cerca de 15 meses.
- O custo é de referência: DBU × preço de lista (AWS, us-east-2). Não há fatura.
- As tabelas cobrem o workspace inteiro, e a publicação do consumo tem atraso, cuja duração não foi registrada.

## Decisão

A AWS, na região us-east-2, é o provedor de referência do modelo de custos. O custo de referência é calculado como DBU × preço de lista nessa região.

## Alternativas consideradas

- Outro provedor de nuvem como referência: não foi escolhido, porque o workspace do Free Edition roda na AWS e o preço de lista que as tabelas do próprio workspace permitem usar é o dessa região (V-09). O projeto não avaliou preços de outros provedores.

## Consequências

- Positivas: a referência vem de dados do próprio workspace (DBU e preço de lista), sem depender de fatura.
- Negativas ou custos: é um custo de referência, e não o valor cobrado, porque o Free Edition não tem fatura. Como as tabelas cobrem o workspace inteiro, atribuir o consumo ao RECON exige tags nos jobs, e o atraso na publicação do consumo exige telemetria própria por execução.
- Em aberto: o job já leva as tags `projeto`, `plataforma` e `ambiente` (RECON-40) e o workspace as aceitou, mas não foi provado que elas chegam às tabelas de consumo nem que dá para atribuir o consumo por tag (V-09, fora deste ADR); a duração do atraso na publicação do consumo, não registrada.

## Evidência

- Charter (`docs/business/charter.md`): D-12 (seção 13), V-09 (seção 11) e critério de aceite 12 (seção 12).
- `docs/validation/v-08-v-09-linhagem-e-consumo.md`: o resultado da V-09 e a decisão D-12.
- Jira RECON-22, comentário de 11/11/2026: V-08 e V-09 verificadas.
