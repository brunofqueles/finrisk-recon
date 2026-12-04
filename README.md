# finrisk-recon

Plataforma de conciliação financeira de pagamentos — **Plataforma 1 de 6** do programa **FinRisk**.

## O que é

Plataforma de dados que integra eventos do gateway, arquivos de liquidação da adquirente, extrato bancário e cadastros de contratos para identificar divergências entre transações **autorizadas, capturadas, liquidadas e efetivamente recebidas** (conciliação em 3 vias).

O contexto é a **AlfaPay**, uma subadquirente de cartões **fictícia**. Todos os dados são **100% sintéticos** (gerados por um gerador do projeto, em Python).

## O que a plataforma detecta

- valores não recebidos;
- transações duplicadas;
- divergências de taxa (MDR);
- estornos e cancelamentos;
- atrasos nos repasses.

## Abordagem prevista

- Dados em **batch e streaming**.
- Arquitetura **Medallion** (Bronze, Silver e Gold) em Delta Lake, com governança no Unity Catalog.
- Plataforma de execução: Databricks Free Edition.
- Gestão: GitHub (código e documentação), Jira (projeto RECON) e Confluence (espaço FINRISK).

## Status

Em desenvolvimento. Entrega do MVP (R1) prevista para **15/01/2027**, após o re-baseline de 23/11/2026. A data-base original era 11/12/2026.

## Documentação

- [Charter de negócio](docs/business/charter.md): objetivo, fontes de dados, regras de conciliação, indicadores, escopo e decisões.
- [Como contribuir](CONTRIBUTING.md): estrutura do repositório e convenções de branch, commit e PR.
- [Guia do dia a dia](docs/runbook/guia-do-dia-a-dia.md): ciclo Git, ciclo do bundle e armadilhas já vividas.
- [Validações](docs/validation/): evidência das validações V-NN feitas no Databricks Free Edition.
- [Arquitetura](docs/architecture/arquitetura.md): diagrama, ambientes e layout de catálogos, schemas e Volumes.
- [Modelo de dados](docs/architecture/modelo-de-dados.md): tabelas, chaves e colunas de cada camada e as decisões do modelo.
- [ADRs](docs/architecture/adr/): decisões de arquitetura.
- [Lições aprendidas](docs/lessons-learned/): o que deu certo e o que deu errado em cada sprint, com a regra que passamos a seguir.
