# V-04 e V-05: jobs, dashboards e limites de compute

**Jira:** RECON-15 · **Testado em:** 12 e 13/11/2026 · **Spike:** `spikes/v04-v05-jobs/`

## Resultado

**Jobs e agendamento (V-04)**
- Job com 2 tarefas e `depends_on` funciona: as tarefas rodam em sequência (24 s e 6 s) e a execução mostra o grafo de dependência.
- Tarefas de notebook sem configuração de cluster rodam em serverless. Um job trivial leva de 20 a 50 s, incluindo a partida.
- Agendamento por cron a cada minuto é aceito e dispara a cada minuto (target `qa`, modo `production`).
- No modo `development`, os agendamentos ficam sempre pausados. A opção `presets.trigger_pause_status: UNPAUSED` é rejeitada nesse modo.
- Jobs implantados por bundle ficam bloqueados na interface (somente leitura). Não dá para despausar pela interface.

**Limites (V-04 e V-05)**
- Máximo de 5 tarefas concorrentes por conta: 8 tarefas paralelas rodaram em ondas de 5 e 3, e a documentação oficial confirma o limite. Ele vale para a conta toda (inferência: outros projetos dividem as 5 vagas).
- Um único SQL warehouse, Serverless Starter Warehouse, tamanho 2X-Small, como na documentação.
- Um pipeline Lakeflow ativo por tipo: só pela documentação, não testado.
- Dados de consumo: `system.billing.usage` tem histórico desde 08/08/2025 e cobre o workspace inteiro. O maior consumo diário foi 38,47 DBUs. Esses números não medem a cota do Free.

**Dashboards (V-04)**
- Dashboard criado pela interface funciona: dataset sobre `system.billing.usage`, gráfico de barras e publicação com "Share data permission" (padrão). A janela também oferece "Individual data permission", "Notify viewers" e "Materialize datasets" (Beta, não testado).
- Dashboard como código funciona: `databricks bundle generate dashboard --existing-id` gera `resources/*.dashboard.yml` e `src/*.lvdash.json`. É preciso adicionar `include: resources/*.yml` ao `databricks.yml`.
- O deploy criou `[dev <usuário>] teste-v04` e já o publicou (revisão publicada criada menos de 1 s depois), com `embed_credentials: false`. A definição retornada pela API é igual ao arquivo versionado.
- O `warehouse_id` fica fixo no YAML e é específico do workspace. A consulta usa o nome completo da tabela, sem parâmetro de catálogo.

## Implicações para o projeto

- Jobs e dashboard podem ser versionados e implantados por bundle em dev, qa e prod.
- O dashboard do R1 (K1 a K6) pode ser gerenciado pelo bundle. É preciso parametrizar `warehouse_id` e catálogo por target (a verificar).
- Nos jobs de produção, o nome deve incluir o target, porque o prefixo automático só existe em dev.
- O desenho de paralelismo deve respeitar o limite de 5 tarefas concorrentes, compartilhado com os outros projetos do workspace.
- É preciso etiquetar (tags) os jobs do RECON, porque as tabelas de consumo cobrem o workspace inteiro.

## Não testado

- Cota diária de compute (valor desconhecido; pela documentação, ao exceder, o compute fica indisponível pelo resto do dia).
- Um pipeline ativo por tipo; agendamentos abaixo de 1 minuto; efeito da verificação de identidade pelo LinkedIn nos limites.
- Aparência do dashboard criado pelo bundle na interface (renderização e bloqueio de edição), por indisponibilidade do login em 13/11/2026.
- Opção `embed_credentials` por target, deploy do dashboard em qa e prod, e o efeito do `bundle destroy` sobre o dashboard.
- Agendamento e materialização de dashboards; tags de custo nos jobs.

## Evidência

- Código: `spikes/v04-v05-jobs/` (`databricks.yml`, `src/`, `resources/`).
- Limites oficiais: [Databricks Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations).