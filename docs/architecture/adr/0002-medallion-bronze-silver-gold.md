# ADR-0002: Arquitetura Medallion (Bronze, Silver e Gold)

- **Status:** Aceita
- **Data:** 2026-11-26
- **História no Jira:** RECON-19
- **Decisão relacionada no Charter:** nenhuma (D-NN); regras de negócio RN-05, RN-09 e RN-10

## Contexto

O Charter (seção 10) coloca a arquitetura Medallion (Bronze, Silver e Gold) em Delta Lake, com governança no Unity Catalog, dentro do escopo do R1. Três regras de negócio condicionam o desenho:

- RN-09: a Bronze é append-only; correções geram uma nova versão na Silver, sem update destrutivo, preservando a trilha de auditoria.
- RN-10: registros inválidos vão para a quarentena com o motivo e não interrompem o pipeline.
- RN-05: com a mesma chave de transação, mantém-se o primeiro registro e os demais são marcados como duplicados; um valor nunca é somado duas vezes.

Verificado: Delta, Volumes e streaming incremental com checkpoint em Volume funcionam no Free Edition (V-02 e V-03, `docs/validation/v-02-v-03-catalogos-volumes-streaming.md`). O layout de schemas (`bronze`, `silver`, `gold` e os de apoio) foi definido na RECON-17 (`docs/architecture/arquitetura.md`).

Segundo a documentação do Databricks (não testado no projeto): o `VACUUM` remove os arquivos de dados que deixaram de ser referenciados depois da retenção, de 7 dias por padrão (`delta.deletedFileRetentionDuration`), e com isso se perde o time travel além desse prazo.

Premissa: o histórico de versões na Silver cresce com as correções, mas as taxas de falha do Charter (seção 8) são de poucos por cento. O volume de versões não foi medido.

## Decisão

Três camadas em Delta Lake no Unity Catalog, uma por schema, em cada catálogo de ambiente:

| Camada | O que guarda | Regras |
|---|---|---|
| Bronze | O que chegou, como chegou | Append-only (RN-09). Cada campo entra como texto (no JSON do S1, o payload inteiro), com metadados da ingestão: arquivo de origem, data e hora da ingestão e identificador da execução. Não valida, não converte tipos e não remove repetições. |
| Silver | O dado tratado, com tipos e versões | Converte os tipos e valida. O registro inválido vai para a quarentena, no schema `silver`, com o valor original e o motivo (RN-10). Mantém o primeiro registro de cada chave e marca os demais como duplicados (RN-05). Uma correção entra como linha nova, com número de versão e data de vigência, e nenhuma linha existente é alterada (RN-09). A versão atual é a mais recente, exposta por view ou filtro. |
| Gold | O resultado da conciliação 3 vias | Um status por item, entre os da seção 7 do Charter. O status `DUPLICADO` e o indicador K7 partem do marcador de duplicidade da Silver. O dashboard lê a Gold. |

Como a Silver e a Gold são regravadas sem duplicar (RN-11 e RN-08) fica para o ADR-0003. Os nomes e tipos dos metadados da Bronze, das colunas de versão e vigência, do marcador de duplicidade e o critério de "primeiro" registro (hora de chegada ou hora do evento) ficam para o modelo de dados (RECON-18).

## Alternativas consideradas

- Bronze já tipada pelo contrato de dados: não foi escolhida porque um valor que não converte (texto num campo numérico) pode virar nulo ou ficar fora da coluna tipada, e a quarentena teria de reconstruir o valor original. O comportamento exato com tipo inválido não foi testado.
- Silver em SCD tipo 2, com MERGE e colunas `valid_from`, `valid_to` e `is_current`: não foi escolhida porque o MERGE altera a linha anterior (as colunas de vigência), uma leitura mais frouxa da RN-09. A vantagem, consultar o estado atual com facilidade, vem de uma view sobre a Silver que só acrescenta.
- Time travel do Delta como trilha de auditoria: descartada, porque a trilha passaria a depender da retenção e da manutenção das tabelas (o `VACUUM` apaga as versões antigas depois de 7 dias, por padrão), em vez de estar nos próprios dados.
- Duplicidade tratada na Gold: não foi escolhida porque qualquer outro uso da Silver (qualidade, volumes) enxergaria duplicados sem aviso, e a RN-05 diz que um valor nunca é somado duas vezes.

## Consequências

- Positivas: a Bronze preserva o que chegou, o que permite reconstruir a Silver e a Gold e quarentenar com o valor original. A trilha de auditoria da RN-09 está nos dados (as versões), e não numa configuração de retenção. A regra de duplicidade fica num ponto só.
- Negativas ou custos: a Silver ganha um passo de conversão de tipos, e a Bronze, com tudo em texto, é menos prática de consultar. Toda consulta do estado atual precisa da view ou do filtro de versão. A Silver cresce com o histórico de versões.
- Em aberto: os nomes e tipos das colunas e o critério de "primeiro" registro (RECON-18); o tratamento do S4 quando vier em Delta, que já chega tipado (a regra de texto cru foi pensada para CSV e JSON), também na RECON-18; a regravação idempotente da Silver e da Gold (ADR-0003); o volume do histórico de versões, ainda não medido.

## Evidência

- Charter (`docs/business/charter.md`): seção 10 (Medallion no R1), seção 6 (RN-05, RN-09 e RN-10) e seção 7 (status).
- `docs/architecture/arquitetura.md`: layout de schemas e Volumes.
- `docs/validation/v-02-v-03-catalogos-volumes-streaming.md`: Delta, Volumes e streaming com checkpoint no Free Edition.
- Documentação do Databricks sobre `VACUUM` e retenção (7 dias por padrão): https://docs.databricks.com/sql/language-manual/delta-vacuum.html e https://docs.databricks.com/en/delta/vacuum
