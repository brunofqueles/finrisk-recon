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

## Premissas de negócio

Valem para a Gold mínima (conciliação de itens e pagamentos). Cada uma é uma **[PREMISSA]** do projeto, não um fato verificado no mundo real.

- **Captura 24x7, liquidação em dia útil.** O cartão é capturado a qualquer hora e em qualquer dia (S1). A liquidação, o arquivo da adquirente (S2) e o extrato bancário (S3) só existem em dia útil: uma captura de sexta, sábado ou domingo liquida na segunda-feira, e por isso fica PENDENTE_LIQUIDACAO no fim de semana.
- **Prazo do débito: D+1 dia útil**, contado a partir do último dia útil até o dia da captura (RN-03 do Charter). O pagamento só passa a ser considerado atrasado depois de mais 1 dia útil sem crédito no extrato (RN-06).
- **O dia da captura é o dia UTC do `event_time`.** Não há horário de corte nem conversão para o horário de Brasília. Uma captura de quinta às 22h (Brasília) já é sexta em UTC e liquida na segunda, não na sexta. É uma simplificação assumida; a conversão de fuso fica para uma fatia futura.
- **Tolerância de R$ 0,01**, por item e por pagamento (RN-04).
- **A data de referência é parâmetro do job**, nunca a data do relógio. As datas rodam em ordem, sem pular dia útil. A execução diária agendada fica no R2 (RECON-81).

## Status

Em desenvolvimento. Entrega do MVP (R1) prevista para **29/01/2027**, após o replanejamento de 14/12/2026 (a data-base original era 11/12/2026).

## Documentação

- [Charter de negócio](docs/business/charter.md): objetivo, fontes de dados, regras de conciliação, indicadores, escopo e decisões.
- [Como contribuir](CONTRIBUTING.md): estrutura do repositório e convenções de branch, commit e PR.
- [Guia do dia a dia](docs/runbook/guia-do-dia-a-dia.md): ciclo Git, ciclo do bundle e armadilhas já vividas.
- [Validações](docs/validation/): evidência das validações V-NN feitas no Databricks Free Edition.
- [Arquitetura](docs/architecture/arquitetura.md): diagrama, ambientes e layout de catálogos, schemas e Volumes.
- [Modelo de dados](docs/architecture/modelo-de-dados.md): tabelas, chaves e colunas de cada camada e as decisões do modelo.
- [ADRs](docs/architecture/adr/): decisões de arquitetura.
- [Lições aprendidas](docs/lessons-learned/): o que deu certo e o que deu errado em cada sprint, com a regra que passamos a seguir.
