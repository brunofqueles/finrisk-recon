# finrisk-recon

Plataforma de conciliação financeira de pagamentos, construída no Databricks. É a **Plataforma 1 de 6** do programa **FinRisk**.

> **Dados fictícios.** A AlfaPay é uma subadquirente de cartões **fictícia** e todos os dados são **100% sintéticos**, gerados por um gerador deste repositório, em Python. Não há dados, clientes ou sistemas reais aqui.

## O que é

Plataforma de dados que integra eventos do gateway, arquivos de liquidação da adquirente, extrato bancário e cadastros de contratos para identificar divergências entre transações **autorizadas, capturadas, liquidadas e efetivamente recebidas** (conciliação em 3 vias).

## O que a plataforma detecta (escopo)

- valores não recebidos;
- transações duplicadas;
- divergências de taxa (MDR);
- estornos e cancelamentos;
- atrasos nos repasses.

A lista é o escopo definido no Charter. O que já está implementado está em "Estado atual", abaixo.

## Estado atual

Em 29/12/2026, o repositório tem:

- **Gerador de dados sintéticos** (`src/recon/generator/`), que produz as quatro fontes coerentes entre si: S1 (eventos do gateway), S2 (arquivo de liquidação da adquirente), S3 (extrato bancário) e S4 (cadastros e contratos).
- **Camadas Bronze e Silver** das quatro fontes (`src/recon/pipeline/`). O S1 entra em streaming; o S2, o S3 e o S4 entram em batch.
- **Gold mínima**: conciliação de itens e de pagamentos (`item_reconciliation` e `payment_reconciliation`). Por enquanto ela só grava os status `CONCILIADO` e `PENDENTE_LIQUIDACAO`; os demais status e as demais detecções ficam para as próximas fatias.
- **Um job no bundle** (`resources/recon_pipeline.job.yml`), com 7 tarefas, do teste de fumaça à Gold, e o **registro de cada tarefa executada** na tabela `ops.executions`.
- **CI no GitHub Actions**: `ruff check`, `ruff format --check` e `pytest` em cada PR e em cada merge na `main`.

## Arquitetura

- Dados em **batch e streaming**.
- Arquitetura **Medallion** (Bronze, Silver e Gold) em Delta Lake, com governança no Unity Catalog.
- Código em **PySpark** (DataFrame API), com o job descrito em um **Databricks Asset Bundle** (`databricks.yml`). Hoje só existe o target `dev`.
- Plataforma de execução: Databricks Free Edition.
- Decisões de arquitetura registradas em ADRs (`docs/architecture/adr/`).
- Gestão: GitHub (código e documentação), Jira (projeto RECON) e Confluence (espaço FINRISK). As chaves `RECON-NN` nos commits e nos PRs são as histórias do Jira.

## Como rodar

- **Lint e testes, na sua máquina:** `pip install -r requirements-dev.txt` e, em seguida, `ruff check .`, `ruff format --check .` e `pytest`.
- **Pipeline:** exige um workspace Databricks e a Databricks CLI autenticada. O projeto foi construído e validado na Free Edition e não foi testado em outros ambientes. O ciclo `validate`, `deploy`, `run` e `destroy` do bundle está em [docs/runbook/guia-do-dia-a-dia.md](docs/runbook/guia-do-dia-a-dia.md), seção 3. O catálogo, a semente do gerador e o volume diário de transações ficam em `databricks.yml`.

## Premissas de negócio

Valem para a Gold mínima (conciliação de itens e pagamentos). Cada uma é uma **[PREMISSA]** do projeto, não um fato verificado no mundo real.

- **Captura 24x7, liquidação em dia útil.** O cartão é capturado a qualquer hora e em qualquer dia (S1). A liquidação, o arquivo da adquirente (S2) e o extrato bancário (S3) só existem em dia útil: uma captura de sexta, sábado ou domingo liquida na segunda-feira, e por isso fica PENDENTE_LIQUIDACAO no fim de semana.
- **Prazo do débito: D+1 dia útil**, contado a partir do último dia útil até o dia da captura (RN-03 do Charter). O pagamento só passa a ser considerado atrasado depois de mais 1 dia útil sem crédito no extrato (RN-06).
- **O dia da captura é o dia UTC do `event_time`.** Não há horário de corte nem conversão para o horário de Brasília. Uma captura de quinta às 22h (Brasília) já é sexta em UTC e liquida na segunda, não na sexta. É uma simplificação assumida; a conversão de fuso fica para uma fatia futura.
- **Tolerância de R$ 0,01**, por item e por pagamento (RN-04).
- **A data de referência é parâmetro do job**, nunca a data do relógio. As datas rodam em ordem, sem pular dia útil. A execução diária agendada fica no R2 (RECON-81).

## Status

Em desenvolvimento. Entrega do MVP (R1) prevista para **29/01/2027**.

## Documentação

- [Charter de negócio](docs/business/charter.md): objetivo, fontes de dados, regras de conciliação, indicadores, escopo e decisões.
- [Como contribuir](CONTRIBUTING.md): estrutura do repositório e convenções de branch, commit e PR.
- [Guia do dia a dia](docs/runbook/guia-do-dia-a-dia.md): ciclo Git, ciclo do bundle e armadilhas já vividas.
- [Validações](docs/validation/): evidência das validações V-NN feitas no Databricks Free Edition.
- [Arquitetura](docs/architecture/arquitetura.md): diagrama, ambientes e layout de catálogos, schemas e Volumes.
- [Modelo de dados](docs/architecture/modelo-de-dados.md): tabelas, chaves e colunas de cada camada e as decisões do modelo.
- [ADRs](docs/architecture/adr/): decisões de arquitetura.
- [Lições aprendidas](docs/lessons-learned/): o que deu certo e o que deu errado em cada sprint, com a regra que passamos a seguir.

## Licença

[MIT](LICENSE).

## Autor

Bruno Queles ([@brunofqueles](https://github.com/brunofqueles)).
