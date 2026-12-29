# RECON-42: validação da detecção contra a `ground_truth`, com recall e precisão por tipo

Registro do trabalho de 29/12/2026 (RECON-42). A história entrega o **instrumento** que mede o critério de aceite 2 do Charter (o motor detecta ao menos 99% das falhas injetadas de cada tipo, medido contra a `ground_truth`): uma função em Python (`src/recon/validation/detection.py`) que lê o gabarito e as duas tabelas da Gold e calcula recall e precisão por tipo de falha, com o limite de recall como parâmetro (99% por padrão), e um notebook (`notebooks/validation/detection_vs_ground_truth.ipynb`) que a roda sobre o `dev`. Ficam fora: rodar a medição no CI com dados do `dev` (o CI não tem dados), injetar falhas no gerador (cada fatia de cenário injeta as suas) e novos status na Gold.

## Resultado

- **O instrumento funciona nos dois lugares em que foi provado.** No CI (e numa execução minha fora dele), com falhas de mentira; e no `dev`, sobre a Gold real, com Spark serverless.
- **A medição de verdade ainda não existe.** O gerador não injeta falha nenhuma: no `dev`, a `ground_truth.injected_failures` tem 0 linhas, e a Gold tem 90.000 itens e 1.200 pagamentos. A execução real do notebook deu `SEM_DADOS` (e não `APROVADO`): sem falha injetada não há o que medir. O critério 2 só passa a ser medido quando as fatias de cenário injetarem falhas.
- **Prova no `dev`, com falhas de mentira só na memória do notebook (nada gravado):** 20 itens reais da Gold foram usados como alvo de três tipos inventados.

| Tipo inventado | O que espera | Resultado |
|---|---|---|
| `TESTE_ACERTO` | o status e o ponto de quebra que a Gold tem | 20 de 20 detectadas, recall 100%, `APROVADO` |
| `TESTE_ERRO` | `ATRASADO` em `S2_ITEM`, que a Gold não marcou | 0 de 20, 20 classificações erradas, `REPROVADO` |
| `TESTE_SEM_LINHA` | um item que não existe na Gold | 0 de 1, 1 sem linha na Gold, `REPROVADO` |

Os `assert` da célula confirmaram os três resultados e o veredito geral `REPROVADO`.

- **432 testes passam** (33 a mais que antes da RECON-42), numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos, nem no notebook). O resultado do CI está no Pull Request.
- **Alterações propositais pegas pelos testes:** 16 no próprio módulo (por exemplo trocar `<` por `<=` no limite, ignorar o ponto de quebra do item, deixar de contar a falha inválida como injetada, aceitar chave repetida na Gold) e 7 estragos no gabarito e na Gold de mentira (status trocado, ponto de quebra errado, linhas apagadas, chave inexistente). Nenhuma passou batida.

## O que foi testado

1. No `dev` (serverless), pelo notebook, rodado com Run all: o código do projeto é achado a partir da pasta do notebook na Git folder; a leitura das três tabelas (0 falhas, 90.000 itens, 1.200 pagamentos); a medição real (`SEM_DADOS`); a prova com falhas de mentira, acima.
2. Na execução fora do CI, sem Spark: o recall no limite exato (99 de 100 aprova, 98 de 100 reprova, e o limite é parâmetro); um tipo que reprova derruba o veredito geral sem afetar os outros; a classificação errada, a linha ausente e o ponto de quebra nulo comparado como nulo; o pagamento achado só pelo `payment_id`, sem contar os itens que herdam o status como falso positivo; as falhas inválidas (sem chave, item sem parcela, item com ponto de quebra `S3_PAYMENT`, pagamento com outro ponto), que contam como não detectadas e aparecem listadas; a soma `detectadas + classificação errada + sem linha + inválidas = injetadas` em um mundo embaralhado; a precisão com falso positivo, com e sem limite de precisão; dois tipos com o mesmo formato de status sem um punir o outro; o relatório em texto; a recusa de chave repetida na Gold e de limite fora de 0 a 1.
3. Com Spark local (tabelas Parquet): `load_inputs` lê o gabarito e as duas tabelas da Gold criadas pelo DDL real, só com as colunas que a validação usa.

## Decisões e premissas

- **O limite de 99% vale para o recall** (decisão de 29/12, na RECON-42). O Charter pede detectar 99% das falhas; a precisão é calculada e mostrada, e só reprova se `precision_limit` for informado.
- **Sem falha injetada, o veredito é `SEM_DADOS`**, nunca `APROVADO`.
- **O tipo é o `failure_type` do gabarito.** Falha com tipo nulo vai para o grupo `(SEM_TIPO)`.
- **Uma falha é detectada se a linha-alvo da Gold tem o status e o ponto de quebra esperados** (nulo vale como nulo). Falha de item é achada por `transaction_key` e `installment_number`; falha de pagamento, por `payment_id`, e a `payment_reconciliation` não tem `break_point`: o do pagamento é sempre `S3_PAYMENT`.
- **Contrato do gabarito para as fatias de cenário** (decisão minha, para o alvo ser achável): falha de item traz `transaction_key` e `installment_number`; falha de pagamento traz o `payment_id` (também no crédito sem pagamento, onde ele é a referência do crédito) e ponto de quebra `S3_PAYMENT`. Item com ponto de quebra `S3_PAYMENT` herda o resultado do pagamento (decisão 1.5 do modelo), então a falha desse nível se injeta pelo pagamento. Quem foge disso é falha inválida, e conta como não detectada.
- **Precisão por tipo:** entre as linhas sinalizadas (status fora de `CONCILIADO` e `PENDENTE_LIQUIDACAO`) com o formato de status do tipo, a parte que corresponde a uma falha injetada. Linha sinalizada sem falha que a explique é falso positivo de todos os tipos com aquele formato; se nenhum tipo tem aquele formato, vai para `unattributed_flags` e não derruba o veredito. Dois tipos com o mesmo formato (por exemplo duas causas de `DIVERGENTE_VALOR` em `S2_ITEM`) não se punem pelas linhas um do outro. Itens com ponto de quebra `S3_PAYMENT` não entram na precisão: a unidade ali é o pagamento.
- **O módulo é Python puro e o notebook só chama a função**, no mesmo desenho do ADR-0008 (a lógica em `src/recon/`, testada no CI). As linhas vão para o driver com `collect`.

## Achados

1. **A Gold do `dev` só tem os dois status que a Gold mínima grava** (`CONCILIADO` e `PENDENTE_LIQUIDACAO`). Nenhuma linha está sinalizada, então a precisão real não é medida em nada hoje; só os testes com Gold de mentira exercitam a precisão.
2. **O Databricks marca o notebook como modificado depois de executá-lo na Git folder** (`M`), mesmo sem mudar nenhuma linha de código (a aba Code do diff não mostrou nenhuma linha alterada, e o administrador do workspace não permite commitar saídas). Antes de trocar de branch ou fazer Pull, a alteração tem de ser descartada (`Discard changes`), senão a pasta fica suja.
3. **A diferença de valor (`expected_difference_amount`) não é conferida.** O sinal e o nível em que ela fica registrada na Gold ainda não estão definidos para cada cenário; cada fatia pode acrescentar essa checagem quando definir o seu.
4. **O CI não prova o Delta.** O teste de `load_inputs` usa Spark local com tabelas Parquet; a leitura de tabelas Delta foi provada só no `dev`, pelo notebook.

## O que não foi testado

- A medição real do critério 2, com falhas injetadas pelo gerador: ainda não há falha injetada.
- A medição com dados do `dev` no CI (fora da história).
- O tempo do `collect` das 90.000 linhas no `dev` e o comportamento com volume maior (o notebook traz as linhas para o driver; para volume muito maior a contagem teria de ir para o Spark).
- A precisão sobre linhas sinalizadas reais da Gold (não há nenhuma hoje) e as falhas de pagamento com tabelas reais.
- Rodar o notebook fora da Git folder (por exemplo por um job): ele acha o código a partir da pasta do notebook.
