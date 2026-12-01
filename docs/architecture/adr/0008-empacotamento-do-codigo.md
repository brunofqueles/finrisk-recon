# ADR-0008: Empacotamento do código: arquivos-fonte sincronizados pelo bundle

- **Status:** Aceita
- **Data:** 2026-12-01
- **História no Jira:** RECON-32
- **Decisão relacionada no Charter:** nenhuma (D-NN); o Charter (seção 14, passo 3) pede esta decisão por ADR antes do épico E2

## Contexto

O Charter (seção 14, passo 3) manda decidir a forma de empacotar o código por ADR antes do épico E2, e o ADR-0004 deixou essa decisão em aberto. Duas histórias dependem dela: a H3 (RECON-34), para saber onde ficam o `pyproject.toml` e o código, e a F1 (RECON-35), que traz o primeiro `databricks.yml` e a primeira prova real.

Verificado nos documentos e nos spikes do projeto:

- O ADR-0001 define que código, definição de jobs, dashboards e parâmetros chegam aos ambientes pelo bundle, e que o DEV recebe o código por `bundle deploy --target dev`, feito à mão. O ADR-0006 define que nenhum job de produção roda a partir da Git folder.
- O `CONTRIBUTING.md` planeja `src/recon/`, `tests/unit/`, `resources/` e `databricks.yml` na raiz do repositório, e só cria uma pasta quando chega o primeiro arquivo da história que a usa.
- Os spikes V-01 e V-04 rodaram em compute serverless apenas com `notebook_task`: um arquivo-notebook em `./src/` e `base_parameters`. Na V-01, `${var.catalog}` em `base_parameters` escolheu o catálogo nos três targets. Na V-04, um mesmo notebook serviu a várias tarefas, diferenciadas pelo parâmetro `etapa`. Nenhum spike testou wheel, `python_wheel_task`, `spark_python_task`, `environments` nem `import` de um pacote do projeto.
- O `deployment.json` dos dois spikes lista todos os arquivos que estavam sob a raiz do bundle, inclusive os que nenhuma tarefa lê (o `databricks.yml` e os arquivos do dashboard); a pasta `.databricks` ficou de fora. Os arquivos com o cabeçalho `# Databricks notebook source` aparecem com `is_notebook: true`.

Segundo a documentação do Databricks (páginas lidas em 01/12/2026; nada disso foi testado no projeto):

- O serverless suporta tarefas de notebook, script Python, dbt, wheel e JAR. O `environment_key` é obrigatório para tarefas de script Python, wheel e dbt em serverless; um job com tarefa de notebook pode omitir a configuração de cluster.
- Task libraries não são suportadas em tarefas de notebook em serverless.
- Caminhos relativos e imports relativos podem falhar em serverless, porque o diretório de trabalho não é garantido. A página recomenda importar código compartilhado como arquivos de workspace, com caminho absoluto.
- Se um pacote custom usado em um job muda, é preciso atualizar o número de versão dele.
- Nos exemplos de bundle, nenhum combina um wheel construído por `artifacts` com dependências de ambiente serverless.
- A página de `sync` não define o que o deploy envia por padrão, nem como `include`, `exclude` e `paths` se combinam. A página de variáveis usa `${workspace.file_path}` sem defini-lo. Variáveis do bundle valem no deploy e não mudam por execução; para valores de cada execução, a página recomenda parâmetros de job.

Premissas (análise, não testadas): a vantagem principal do wheel, um artefato versionado e imutável, pesa pouco numa promoção simulada no mesmo workspace; e trocar a forma de empacotar depois custa um ADR novo e ajustes no `pyproject.toml` e no `databricks.yml`.

## Decisão

O código de `src/recon/` chega aos jobs como arquivos-fonte sincronizados pelo bundle e importados por `sys.path`. Não há wheel no R1. A decisão tem cinco partes, tomadas pelo Bruno em 01/12/2026, uma de cada vez (forma, layout e entrada):

1. **Forma.** `bundle deploy` sincroniza o código, e as tarefas o importam por `sys.path`. O `pyproject.toml` não precisa declarar build.
2. **Layout.** `databricks.yml`, `pyproject.toml`, `src/recon/`, `tests/unit/` e `resources/` ficam na raiz do repositório, e a raiz do bundle é a raiz do repositório. O `pyproject.toml` guarda a configuração das ferramentas (lint e testes, escolhidas na H3). Nenhum módulo de `src/recon/` começa com `# Databricks notebook source`, para o Databricks não tratá-lo como notebook.
3. **Entrada.** Cada tarefa do job é um `notebook_task` que aponta para um único notebook de entrada, sem lógica de negócio. O notebook recebe por `base_parameters` o nome da tarefa, o catálogo e o caminho absoluto do código (`${workspace.file_path}/src`), acrescenta esse caminho ao `sys.path` e chama `recon.tasks.<tarefa>.run(...)`. Cada história nova acrescenta uma função em `recon` e uma tarefa no YAML, sem notebook novo. A pasta e o nome do notebook de entrada ficam para a F1, que cria o primeiro arquivo.
4. **Parâmetros.** Valores que dependem do ambiente (catálogo, semente, volume de dados) vêm de variáveis do bundle por target, resolvidas no deploy. A data de referência, que muda a cada execução (ADR-0003, regra comum 1), vem de parâmetro do job.
5. **Evolução.** O wheel fica como caminho de evolução, por um ADR novo que substitua este (ADR-0000). Dois gatilhos para reavaliar: a prova da F1 falhar em algum ponto de "Em aberto", ou o projeto passar a precisar de um artefato versionado.

## Alternativas consideradas

- Wheel construído pelo bundle (`artifacts`, `python_wheel_task` e `environments`): não foi escolhida. Nenhum exemplo de bundle que li combina um wheel construído por `artifacts` com dependências de ambiente serverless, então o caminho do `.whl` no ambiente não está documentado. A documentação exige um número de versão novo a cada mudança do pacote, o que é atrito a cada mudança de código. E a vantagem principal do wheel pesa pouco numa promoção simulada (premissa). Em contrário: o template padrão da Databricks constrói um wheel com `uv` e `pyproject.toml`, e é o padrão que um ambiente corporativo costuma esperar (premissa).
- `spark_python_task`, um script por tarefa: não foi escolhida. Em serverless exige `environment_key` e um bloco `environments`, que o projeto nunca testou, e cada script repetiria o trecho do `sys.path`. O notebook roda em serverless sem `environments` (V-01 e V-04).
- Um notebook de entrada por tarefa: não foi escolhida. Repete o trecho do `sys.path` em cada notebook, e o notebook único o deixa em um lugar só (análise).
- Wheel enviado à mão a um Volume: não foi escolhida, porque tira o bundle do caminho do código (ADR-0001). A documentação aceita caminhos `/Volumes/` e `/Workspace/` para dependências em serverless, mas isso não foi testado.
- Git folder ou jobs direto do Git como origem do código: descartadas no ADR-0006 e no ADR-0001, e não foram reavaliadas aqui.

## Consequências

- Positivas: o ciclo de desenvolvimento no DEV é `bundle deploy`, sem etapa de build nem de versão. O código de `src/recon/` pode ser testado no CI sem passar pelo Databricks (análise; a H3 e a F2 provam), e o notebook de entrada não tem lógica para testar. A primeira prova usa um tipo de tarefa já provado em serverless (`notebook_task`), sem `environment_key` nem `environments`.
- Negativas ou custos: o uso de `sys.path` em job serverless não está documentado. Sem artefato versionado, a promoção é o deploy do mesmo commit em outro target, e a imutabilidade vem do commit. Com a raiz do bundle na raiz do repositório, `docs/`, `tests/` e `spikes/` também podem subir em cada target (inferência do que os spikes mostraram; não medido). O notebook de entrada fica numa pasta nova, que o `CONTRIBUTING.md` ainda não lista.
- Em aberto, a F1 prova e registra o resultado no PR:
  1. `import recon` a partir de `/Workspace/...` numa tarefa de job em serverless.
  2. `${workspace.file_path}` sendo resolvido dentro de `base_parameters`.
  3. Um parâmetro de job (a data de referência) chegando ao notebook como widget. A documentação consultada não mostra a sintaxe da referência dinâmica nem diz se ela vale em `base_parameters`.
  4. O que o deploy envia com a raiz do bundle na raiz do repositório (conferir pelo `deployment.json`).
  5. Como o código importado por `sys.path` chega aos executores em serverless. A documentação consultada não diz; só importa se algum código rodar em UDF.
  Se algum ponto falhar, a F1 registra o resultado e um ADR novo substitui este.

## Evidência

- Charter (`docs/business/charter.md`), seção 14, passo 3: o ADR é pedido antes do épico E2. ADR-0004, "Em aberto": o empacotamento não está nele.
- `spikes/v01-bundle/` e `spikes/v04-v05-jobs/`: `databricks.yml`, notebooks em `src/` e `.databricks/bundle/dev/deployment.json`. `docs/validation/v-01-asset-bundles.md` e `docs/validation/v-04-v-05-jobs-dashboards-limites.md`: execução em serverless sem configuração de cluster.
- `CONTRIBUTING.md`: estrutura planejada do repositório e a regra de criar a pasta só com o primeiro arquivo.
- Documentação (páginas lidas em 01/12/2026; nenhuma afirmação foi testada no projeto):
  - Tipos de tarefa suportados em serverless: https://docs.databricks.com/aws/en/jobs/run-serverless-jobs
  - `environment_key`, `python_wheel_task` e `spark_python_task` em bundles: https://docs.databricks.com/aws/en/dev-tools/bundles/job-task-types
  - Dependências, versão de pacote custom e caminhos `/Workspace/` e `/Volumes/`: https://docs.databricks.com/aws/en/compute/serverless/dependencies
  - Limitações do serverless (imports relativos, task libraries): https://docs.databricks.com/aws/en/compute/serverless/limitations
  - Módulos de arquivos de workspace e diretório de trabalho: https://docs.databricks.com/aws/en/files/workspace-modules
  - Exemplos de bundle com serverless e wheel: https://docs.databricks.com/aws/en/dev-tools/bundles/examples
  - Wheel com bundle e template padrão: https://docs.databricks.com/aws/en/dev-tools/bundles/python-wheel
  - `sync` do bundle: https://docs.databricks.com/aws/en/dev-tools/bundles/settings
  - Substituições e variáveis do bundle: https://docs.databricks.com/aws/en/dev-tools/bundles/variables
  - Parâmetros de job: https://docs.databricks.com/aws/en/jobs/parameters
