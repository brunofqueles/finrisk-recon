# finrisk-recon

Plataforma de conciliação financeira de pagamentos — **Plataforma 1 de 6** do programa **FinRisk**.

## O que é

Plataforma de dados que integra eventos do gateway, arquivos de liquidação da adquirente, extrato bancário e cadastros de contratos para identificar divergências entre transações **autorizadas, capturadas, liquidadas e efetivamente recebidas** (conciliação em 3 vias).

O contexto é a **AlfaPay**, uma subadquirente de cartões **fictícia**. Todos os dados são **100% sintéticos** (gerados com Faker).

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

Em desenvolvimento. Entrega do MVP prevista para **11/12/2026**.

## Documentação

- [Charter de negócio](docs/business/charter.md): objetivo, fontes de dados, regras de conciliação, indicadores, escopo e decisões.
