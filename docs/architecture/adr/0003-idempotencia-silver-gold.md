# ADR-0003: Idempotência na regravação da Silver e da Gold

- **Status:** Aceita
- **Data:** 2026-11-27
- **História no Jira:** RECON-19
- **Decisão relacionada no Charter:** nenhuma (D-NN); regras de negócio RN-05, RN-06, RN-08, RN-09 e RN-11

## Contexto

O ADR-0002 deixou em aberto como a Silver e a Gold são regravadas sem duplicar. Duas regras do Charter (seção 6) e dois critérios de aceite (seção 12) exigem isso:

- RN-11: reexecutar o mesmo dia produz o mesmo resultado, sem duplicar registros (critério 3).
- RN-08: um evento tardio (até 7 dias [PREMISSA]) reabre o item, que é reconciliado de novo, de forma idempotente (critério 4).

Pela RN-09 e pelo ADR-0002, a Silver só acrescenta versões. Daí vem a restrição que esta decisão precisa cumprir: reprocessar uma janela cujo conteúdo não mudou não pode criar versão nova nem trocar a versão atual por uma anterior.

Verificado: streaming incremental com checkpoint em Volume funciona no Free Edition (V-03, `docs/validation/v-02-v-03-catalogos-volumes-streaming.md`). Nenhuma técnica de idempotência foi testada no projeto.

Segundo a documentação do Databricks (não testado no projeto):

- `MERGE`: uma cláusula `WHEN MATCHED` pode ter condição extra, e, se nenhuma condição for verdadeira, a linha de destino fica como está. Se uma linha de destino casa com mais de uma linha da origem, o merge pode falhar. O merge só-insere é o padrão documentado para deduplicar, e uma repetição dentro do lote novo entra duas vezes.
- `REPLACE WHERE`: sobrescreve de forma atômica só as linhas que casam com o predicado, falha por padrão se vier linha fora do predicado e, com origem vazia, pode apagar linhas. É aceito em todos os tipos de compute, serverless incluído.
- Auto Loader: a página diz que o processamento é exactly-once, com o estado dos arquivos guardado no checkpoint, e lista CSV e JSON entre os formatos aceitos. Ela não diz o que acontece se o checkpoint for apagado. O `COPY INTO` é descrito como idempotente (arquivos já carregados são pulados), sem explicar como controla isso.

Premissa: uma execução por vez em cada ambiente. A concorrência entre duas execuções do mesmo dia não foi analisada.

## Decisão

Duas regras valem para as duas camadas:

1. A data de referência é parâmetro da execução, nunca `current_date()`. O status depende dela (RN-06: o `ATRASADO` aparece depois de D+1 útil da data esperada), e sem o parâmetro o mesmo dia reprocessado em outra data daria outro resultado.
2. Cada registro da Bronze tem um identificador de registro de origem estável, que não muda se o mesmo registro for ingerido de novo. Ele não pode usar a hora da ingestão nem o identificador da execução, que mudam a cada ingestão. A definição (por exemplo, `event_id` no S1, e arquivo mais posição nos CSV) fica para a RECON-18.

| Camada | Técnica |
|---|---|
| Silver | `INSERT` que só acrescenta, com anti-join por (chave, identificador do registro de origem): só entra o registro que ainda não está na Silver. A versão e a data de vigência são atribuídas na entrada, na ordem de chegada dentro da chave (o critério de "primeiro" registro fica para a RECON-18). O lote novo não pode repetir (chave, identificador). |
| Gold | `MERGE` pela chave do item: atualiza só se o resultado mudou (comparação de hash das colunas do resultado, sem metadados da execução) e insere o item novo. Cada execução relê os itens tocados e os itens abertos, porque o status muda com o tempo mesmo sem evento novo (RN-06). A origem precisa ter uma linha por chave de item. |

Reprocessar um dia antigo só é válido junto com os dias seguintes, em ordem (ver Consequências).

## Alternativas consideradas

Silver:

- Anti-join contra a versão atual, por (chave, hash do conteúdo): descartada. Se a Bronze tem o conteúdo A no dia 1 e B no dia 2, reprocessar a janela compara o A com a versão atual (B), vê diferença e insere o A de novo como versão 3, e a versão atual passa a ser a errada. Quebra a RN-11 em toda chave com correção dentro da janela. É análise lógica, não testada.
- `MERGE` só-insere por (chave, hash do conteúdo): não foi escolhida. Reprocessar fica correto, mas, se o conteúdo volta a um valor antigo (A, B, A), o hash já existe, a versão não entra e a atual fica errada. A causa é a identidade por conteúdo.
- `REPLACE WHERE` pelo dia: não cabe no ADR-0002, porque regrava as linhas do dia e as versões já acrescentadas deixam de existir, contra a RN-09.
- Acrescentar sempre e deduplicar na leitura: criaria versão a cada reexecução, contra a restrição descrita no Contexto.

Gold:

- `REPLACE WHERE` por janela de datas: atômico e simples, mas a janela pode não cobrir itens ainda abertos (a parcela *n* liquida em D+30·*n*, RN-03, e a janela de liquidação segue em aberto em `docs/architecture/arquitetura.md`), e com origem vazia pode apagar a janela (documentação).
- Regravar a Gold inteira a cada execução: o resultado seria função pura da Silver e da data de referência, mas o custo cresce com o histórico, que não foi medido, e a cota diária de compute do Free Edition é desconhecida (V-05, `docs/validation/v-04-v-05-jobs-dashboards-limites.md`).

## Consequências

- Positivas: reprocessar a mesma janela não insere nada na Silver e não altera a Gold quando nada mudou, inclusive em chaves com correções, porque a identidade da versão vem do registro de origem e não do estado da tabela. Um evento tardio entra como registro novo na Silver e atualiza só o item afetado na Gold (RN-08). A Bronze segue como fonte para reconstruir as duas camadas.
- Negativas ou custos: a Bronze precisa de um identificador de registro estável. O anti-join relê a Silver (ou a janela dela) a cada execução, e o custo não foi medido. A Gold relê os itens abertos em toda execução. Reprocessar um dia antigo sozinho faria a Gold voltar ao status daquela data de referência, por isso só vale junto com os dias seguintes, em ordem; a regra vale para qualquer Gold calculada por estado, não só para o `MERGE`. O `MERGE` como escrito não remove item que deixe de aparecer no resultado.
- Em aberto:
  - Como distinguir duplicidade (RN-05) de correção (RN-09) quando chega um registro de origem novo para uma chave que já existe: o Charter não define (RECON-18).
  - O identificador de registro de origem e o critério de "primeiro" registro (RECON-18).
  - O escopo exato da releitura da Gold depende da janela de liquidação, em aberto desde a RECON-17.
  - Se um item pode sair do resultado da Gold.
  - Como a Bronze evita ingerir de novo o mesmo arquivo: Auto Loader e `COPY INTO` não foram testados com CSV, e a documentação do Auto Loader não cobre o checkpoint apagado.
  - A concorrência entre duas execuções do mesmo dia.
  - A idempotência do lote repetido do `foreachBatch` por `txnAppId` e `txnVersion` não foi verificada, e o código não usa essas opções: o streaming do S1 evita regravar com um anti-join por `source_record_id`. O `foreachBatch` em si roda no serverless do Free Edition (verificado em 15/12/2026, `docs/validation/recon-38-ingestao-do-s1.md`).

## Evidência

- Charter (`docs/business/charter.md`): seção 6 (RN-03, RN-05, RN-06, RN-08, RN-09 e RN-11) e seção 12 (critérios 3 e 4).
- ADR-0002, que deixou esta decisão em aberto.
- `docs/architecture/arquitetura.md`: janela de liquidação em aberto.
- `docs/validation/v-02-v-03-catalogos-volumes-streaming.md` e `docs/validation/v-04-v-05-jobs-dashboards-limites.md`.
- Documentação do Databricks, páginas lidas em 27/11/2026 (nenhuma afirmação foi testada no projeto):
  - MERGE e merge só-insere: https://docs.databricks.com/aws/en/delta/merge
  - Sobrescrita seletiva com `REPLACE WHERE`: https://docs.databricks.com/aws/en/delta/selective-overwrite
  - Auto Loader: https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/
  - `COPY INTO`: https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/copy-into/
- O cenário que descarta o anti-join por hash contra a versão atual é raciocínio do ADR, e deve virar teste automatizado quando a Silver existir.
