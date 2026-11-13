# Como contribuir

Convenções de trabalho do repositório `finrisk-recon` (plataforma de conciliação de pagamentos da AlfaPay). O escopo e as regras de negócio estão em `docs/business/charter.md`.

## Estrutura do repositório

| Caminho | Conteúdo | Situação |
|---|---|---|
| `docs/business/` | Charter e documentos de negócio | Existe |
| `docs/architecture/adr/` | Decisões de arquitetura (ADRs) | Existe |
| `docs/validation/` | Evidência das validações (V-NN) | Existe |
| `docs/runbook/` | Procedimentos de trabalho e de operação | Criada na RECON-20 |
| `docs/data/` | Dicionário de dados | Planejada |
| `spikes/` | Experimentos que viram evidência | Existe |
| `src/recon/` | Código PySpark da plataforma | Planejada |
| `tests/unit/` | Testes unitários | Planejada |
| `data_contracts/` | Contratos de dados das fontes S1 a S4 | Planejada |
| `resources/` e `databricks.yml` | Bundle: jobs, pipelines e dashboards | Planejada (épico E2) |
| `.github/` | Modelo de PR e, depois, workflows de CI | Modelo criado na RECON-20 |

Uma pasta planejada só é criada quando chega o primeiro arquivo da história que a usa.

## Convenções

- **Uma história, uma branch, um PR.** A chave do Jira é a da própria história.
- **Branch:** `feat/RECON-NN-descricao-curta`, em minúsculas e com hífens.
- **Commit:** em português, começando por um verbo (`Registra`, `Cria`, `Corrige`) e terminando com a chave: `Registra validação V-04 e V-05 (RECON-15)`. Sem linhas de atribuição.
- **Pull Request:** título igual ao do commit principal e descrição pelo modelo de `.github/pull_request_template.md`. O merge é feito no GitHub e a branch é apagada em seguida.
- **Spikes:** depois do merge viram evidência e não são editados. Mudanças vão em um spike novo.
- **Idioma:** documentação em português do Brasil; código e identificadores em inglês (D-04).
- **Segredos:** nunca versionar tokens, senhas ou o arquivo `~/.databrickscfg`.
- **Documentos oficiais:** o repositório guarda os documentos; o Confluence apenas referencia.

## Ciclo de uma história

1. Mover a história para "Em andamento" no Jira.
2. Criar a branch a partir do `main` atualizado.
3. Trabalhar, com commits pequenos.
4. Dar `git push`, abrir o PR, fazer o merge e apagar a branch.
5. Sincronizar o `main` local (`git switch main`, `git pull --prune`, `git branch -d`).
6. Comentar o resultado no Jira, registrar `Real: Xh` (1 ponto = 1 hora estimada, D-09) e mover para "Concluído".

O Jira vincula branches, commits e PRs pela chave `RECON-NN`. Os comandos passo a passo estão em `docs/runbook/`.