# Como contribuir

Convenções de trabalho do repositório `finrisk-recon` (plataforma de conciliação de pagamentos da AlfaPay). O escopo e as regras de negócio estão em `docs/business/charter.md`.

## Estrutura do repositório

| Caminho | Conteúdo | Situação |
|---|---|---|
| `docs/business/` | Charter e documentos de negócio | Existe |
| `docs/architecture/arquitetura.md` | Diagrama da arquitetura, ambientes e layout do Unity Catalog | Criado na RECON-17 |
| `docs/architecture/modelo-de-dados.md` | Tabelas, chaves e colunas de cada camada e as decisões do modelo | Criado na RECON-18 |
| `docs/architecture/adr/` | Decisões de arquitetura (ADRs) | Existe |
| `docs/validation/` | Evidência das validações (V-NN) | Existe |
| `docs/runbook/` | Procedimentos de trabalho e de operação | Criada na RECON-20 |
| `docs/lessons-learned/` | Lições aprendidas por sprint: o que deu certo, o que deu errado e a regra que passamos a seguir | Criada na RECON-26 |
| `docs/data/` | Dicionário de dados | Planejada |
| `spikes/` | Experimentos que viram evidência | Existe |
| `src/recon/` | Código PySpark da plataforma | Criada na RECON-34 |
| `tests/unit/` | Testes unitários | Criada na RECON-34 |
| `pyproject.toml` e `requirements-dev.txt` | Configuração e versões do lint (ruff) e dos testes (pytest) | Criados na RECON-34 |
| `data_contracts/` | Contratos de dados das fontes S1 a S4 | Criada na RECON-53 |
| `notebooks/` | Notebook de entrada dos jobs, o único do projeto, sem lógica de negócio (ADR-0008) | Criada na RECON-35 |
| `resources/` e `databricks.yml` | Bundle: jobs, pipelines e dashboards | Criados na RECON-35 (só o target `dev`); `qa` e `prod` no épico E2 |
| `.github/` | Modelo de PR e workflows | Modelo criado na RECON-20; workflow da V-10 na RECON-24; workflow de CI (lint e testes) na RECON-34 |

Uma pasta planejada só é criada quando chega o primeiro arquivo da história que a usa.

## Convenções

- **Uma história, uma branch, um PR.** A chave do Jira é a da própria história.
- **Branch:** `feat/RECON-NN-descricao-curta`, em minúsculas e com hífens.
- **Commit:** em português, começando por um verbo (`Registra`, `Cria`, `Corrige`) e terminando com a chave: `Registra validação V-04 e V-05 (RECON-15)`. Sem linhas de atribuição.
- **Pull Request:** título igual ao do commit principal e descrição pelo modelo de `.github/pull_request_template.md`. O merge é feito no GitHub e a branch é apagada em seguida.
- **Spikes:** depois do merge viram evidência e não são editados. Mudanças vão em um spike novo.
- **Idioma:** documentação em português do Brasil; código e identificadores em inglês (D-04).
- **Lint e testes:** o CI roda `ruff check .`, `ruff format --check .` e `pytest` em cada PR e em cada merge na `main`. Para rodar na própria máquina: `pip install -r requirements-dev.txt` e os mesmos três comandos. Sem proteção de branch (plano gratuito), o CI vermelho não bloqueia o merge, então o merge só é feito com o CI verde.
- **Segredos:** nunca versionar tokens, senhas ou o arquivo `~/.databrickscfg`. No GitHub, segredo só na aba Secrets, nunca em Variables (S03-01).
- **Lições aprendidas:** na retrospectiva de sexta, registrar o que deu certo e o que deu errado em `docs/lessons-learned/sprint-NN.md`, pelo modelo do `README.md` da pasta.
- **Documentos oficiais:** o repositório guarda os documentos; o Confluence apenas referencia.

## Ciclo de uma história

1. Mover a história para "Em andamento" no Jira.
2. Criar a branch a partir do `main` atualizado.
3. Trabalhar, com commits pequenos.
4. Dar `git push`, abrir o PR, fazer o merge e apagar a branch.
5. Sincronizar o `main` local (`git switch main`, `git pull --prune`, `git branch -d`).
6. Comentar o resultado no Jira, registrar `Real: Xh` (1 ponto = 1 hora estimada, D-09) e mover para "Concluído".

O Jira vincula branches, commits e PRs pela chave `RECON-NN`. Os comandos passo a passo estão em `docs/runbook/`.