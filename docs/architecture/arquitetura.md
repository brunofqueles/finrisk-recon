# Arquitetura da plataforma RECON

Registro da RECON-17 (26/11/2026): diagrama da arquitetura, ambientes DEV, QA e PROD e layout de catálogos, schemas e Volumes. Parte das decisões do [ADR-0001](adr/0001-ambientes-catalogo-por-ambiente.md) (um catálogo por ambiente), que não é editado: a confirmação dos nomes e o layout, que o ADR deixou para esta história, ficam aqui. As validações usadas estão em `docs/validation/`.

## Visão geral

```mermaid
flowchart LR
    GER["Gerador de dados"]
    subgraph FONTES["Fontes sintéticas"]
        S1["S1 Eventos do gateway<br/>JSON, streaming"]
        S2["S2 Liquidação da adquirente<br/>CSV, batch diário"]
        S3["S3 Extrato bancário<br/>CSV, batch diário"]
        S4["S4 Cadastros e contratos<br/>CSV, batch"]
    end
    subgraph CAT["Catálogo do ambiente (recon_dev, recon_qa ou recon_prod)"]
        LAND["landing<br/>Volumes por fonte"]
        BRZ["bronze<br/>append-only"]
        SLV["silver<br/>versionada e quarentena"]
        GLD["gold<br/>conciliação 3 vias"]
        OPS["ops<br/>execuções e checkpoints"]
        GT["ground_truth<br/>gabarito das falhas"]
    end
    DASH["Dashboard K1 a K6"]
    GER --> S1
    GER --> S2
    GER --> S3
    GER --> S4
    GER -.->|registra as falhas injetadas| GT
    S1 --> LAND
    S2 --> LAND
    S3 --> LAND
    S4 --> LAND
    LAND --> BRZ --> SLV --> GLD --> DASH
    BRZ -.->|checkpoint do streaming| OPS
```

- O gerador escreve os arquivos das 4 fontes nos Volumes de `landing` e registra as falhas injetadas na `ground_truth`. O motor de conciliação nunca lê a `ground_truth` (Charter, seção 8).
- S1 chega em streaming por micro-lotes, com `Trigger.AvailableNow` e checkpoint em Volume (V-03). S2, S3 e S4 chegam em batch.
- A Bronze é append-only (RN-09). Os registros inválidos vão para a quarentena, no `silver`, com o motivo (RN-10).

## Ambientes

| | DEV | QA | PROD |
|---|---|---|---|
| Catálogo | `recon_dev` | `recon_qa` | `recon_prod` |
| Como recebe o código | `bundle deploy --target dev`, à mão | Promoção (épico E2) | Promoção, após aprovação (épico E2) |
| Transações por dia | 10 mil | 10 mil | Começa em 10 mil e sobe para 100 mil (alvo do Charter) depois de medir o consumo de compute |
| Histórico | Livre | 30 dias | 30 dias no alvo |
| Semente do gerador | Livre | Fixa (reproduzível) | A definir no épico E3 |
| `ground_truth` | Preenchida | Preenchida | Preenchida |

- Os três catálogos ficam no mesmo workspace, e o código usa os mesmos nomes de schema e tabela em todos: só o catálogo muda, por variável do bundle em cada target (ADR-0001, V-01).
- O volume de dados e a semente são parâmetros do bundle por ambiente.
- O que sobe de ambiente é código, definição de jobs, dashboards e parâmetros. Dados, tabelas e checkpoints não sobem: cada ambiente gera os seus (ADR-0001).
- Os catálogos são criados uma vez, no setup. Os schemas e as tabelas nascem por código, com DDL idempotente (ADR-0001).

Fluxo de promoção de referência (ADR-0001; a mecânica detalhada fica no épico E2):

```mermaid
flowchart LR
    PR["Pull request<br/>lint e testes automáticos"] --> MERGE["Merge na main"]
    MERGE --> DEV["Deploy no DEV<br/>recon_dev"]
    DEV --> QA["Validação no QA<br/>recon_qa"]
    QA --> APR{"Aprovação"}
    APR --> PROD["Deploy na PROD<br/>recon_prod"]
```

Verificado até aqui (V-10): o GitHub Actions executou `validate`, `deploy` e `destroy` de um spike no target `dev`. A promoção para QA e PROD não foi testada.

## Layout no Unity Catalog

Em cada catálogo (`recon_dev`, `recon_qa` e `recon_prod`) existem os mesmos schemas:

| Schema | Conteúdo |
|---|---|
| `landing` | Volumes com os arquivos brutos, como chegam, um por fonte: `s1_gateway`, `s2_liquidacao`, `s3_extrato` e `s4_cadastros` |
| `bronze` | Tabelas das 4 fontes, append-only (RN-09) |
| `silver` | Tabelas tratadas e versionadas (RN-09) e a quarentena dos registros inválidos, com o motivo (RN-10) |
| `gold` | Resultado da conciliação 3 vias, com os status da seção 7 do Charter |
| `ops` | Tabela de execuções (observabilidade mínima do R1) e o Volume `checkpoints` do streaming |
| `ground_truth` | Gabarito das falhas injetadas pelo gerador |

Os nomes, as chaves e as colunas das tabelas de cada schema estão em [`modelo-de-dados.md`](modelo-de-dados.md) (RECON-18).

## Decisões desta história (26/11/2026)

1. **Nomes dos catálogos:** `recon_dev`, `recon_qa` e `recon_prod`, os mesmos já testados na V-01. Alternativa descartada: prefixo do programa (`finrisk_recon_*`), que evitaria colisão se outras plataformas dividissem o workspace, mas reabriria os nomes da V-01 e alongaria todos.
2. **Um schema por camada** (`bronze`, `silver` e `gold`), em vez de um schema por fonte. Segue o Medallion e permite controlar acesso por camada, quando houver permissões.
3. **Schemas de apoio:** `landing`, `ops` e `ground_truth`, com a quarentena dentro do `silver`. O gabarito fica em schema próprio para poder negar acesso ao motor no futuro. Alternativas descartadas: um único schema `control` para gabarito, execuções e checkpoints, e um schema `quarantine` separado.
4. **Volumes de dados por ambiente** como na tabela de Ambientes, com um degrau na PROD: ela começa em 10 mil transações por dia e só sobe para 100 mil depois de medir o consumo de compute.
5. **`ground_truth` preenchida nos três ambientes:** o mesmo código do gerador em todos, e é possível medir recall e precisão também no volume da PROD. É uma simplificação, porque uma produção real não teria gabarito.

## Premissas, riscos e itens em aberto

**Premissas**

- O dashboard lê a Gold.
- Os Volumes também nascem por código, com DDL idempotente, como os schemas e as tabelas (o ADR-0001 cita só schemas e tabelas).
- Os valores do QA (10 mil por dia, por 30 dias) foram propostos nesta história e ainda não foram testados.

**Riscos**

- A cota diária de compute do Free nunca foi testada (V-05). É o motivo do degrau na PROD.
- Permissões por catálogo ou schema não foram testadas: a conta tem um único usuário (V-02 e V-03). Negar o `ground_truth` ao motor, por exemplo, hoje vale só por convenção.
- Os três ambientes dividem o workspace e o compute serverless, com limite de 5 tarefas concorrentes e um SQL warehouse 2X-Small (V-05). Uma carga no QA pode atrasar o DEV e a PROD.
- O deploy de dashboard em `qa` e `prod` não foi testado (V-04 e ADR-0001).

**Em aberto**

- Janela de liquidação: **fechada na RECON-18** (decisão 1.7 de [`modelo-de-dados.md`](modelo-de-dados.md)). Pela RN-03, a parcela *n* liquida em D+30·n, e com 30 dias de histórico de transações a liquidação das parcelas a partir da segunda cai fora da janela. A janela passa a vir do contrato (S4), com os valores do Charter em QA e PROD e um perfil comprimido no DEV.
- A semente do gerador na PROD fica para o épico E3.
- Papel da Git folder do Databricks: **fechado no [ADR-0006](adr/0006-git-folder-credencial-e-papel.md)** (credencial própria e papel de conveniência). O código chega aos ambientes por `bundle deploy` (ADR-0001 e [ADR-0008](adr/0008-empacotamento-do-codigo.md)), e a Git folder fica fora do caminho de execução dos jobs.

## Referências

- ADR-0001: `adr/0001-ambientes-catalogo-por-ambiente.md`.
- ADR-0002: `adr/0002-medallion-bronze-silver-gold.md`.
- Charter: seções 4 a 8 (fontes, regras e gabarito) e 10 (escopo).
- Validações: V-01 a V-05 e V-10, em `docs/validation/`.
- Jira: RECON-17.
