# Guia do dia a dia

Como operar o repositório no dia a dia: onde fazer cada coisa, o ciclo Git, o ciclo do bundle no Databricks, a rotina de atualização e as armadilhas já vividas. As regras de nome (branch, commit, PR) estão em [CONTRIBUTING.md](../../CONTRIBUTING.md); aqui está o passo a passo.

## 1. Onde fazer cada coisa

| Onde | Para quê |
|---|---|
| PowerShell | Comandos Git, Databricks CLI (`databricks bundle ...`) e navegação entre pastas |
| VS Code | Criar e editar arquivos; conferir o texto antes de salvar |
| Databricks (navegador) | Conferir o resultado: jobs, execuções, dashboards e tabelas |
| GitHub | Abrir o PR, fazer o merge e apagar a branch |
| Jira | Status da história e comentário final com o tempo real (`Real: Xh`) |
| Confluence | Vitrine para leitura: status na Home e retrospectivas das sprints. Não guarda cópia dos documentos oficiais |
| claude.ai | Orientação passo a passo; com o conector Atlassian, também atualiza o Jira |

Cada passo do projeto começa informando o "Onde". Se o passo diz PowerShell, o comando não vale no VS Code.

## 2. Ciclo Git de uma história

Regra: uma história, uma branch, um PR. Todos os comandos rodam na **raiz do repositório** (o prompt termina em `finrisk-recon>`).

1. Atualizar a main e criar a branch. A chave da branch é a da história no Jira:
```powershell
git switch main
git pull
git switch -c feat/RECON-NN-descricao-curta
```
2. Trabalhar nos arquivos e conferir o estado com `git status`.
3. Preparar e registrar. A mensagem é em PT-BR, começa com um verbo e termina com a chave da história:
```powershell
git add <arquivos>
git commit -m "Descrever o que mudou (RECON-NN)"
```
4. Enviar. O primeiro push da branch mostra no terminal o link para abrir o PR:
```powershell
git push -u origin feat/RECON-NN-descricao-curta
```
5. No GitHub: abrir o PR (título = commit principal, preencher o modelo), fazer o merge e apagar a branch.
6. Sincronizar o local e apagar a branch local:
```powershell
git switch main
git pull --prune
git branch -d feat/RECON-NN-descricao-curta
```
7. No Jira: comentar com `Real: Xh` e mover a história para "Concluído".

## 3. Ciclo do bundle (Databricks)

Os comandos `databricks bundle` precisam rodar **na pasta que contém o `databricks.yml`**. Fora dela, o erro é `Unable to locate the bundle root: databricks.yml not found`. Hoje os bundles são os dos spikes (`spikes/v01-bundle` e `spikes/v04-v05-jobs`), cada um com o seu `databricks.yml`; o bundle oficial, na raiz do repositório, está previsto no épico E2.

Sequência, sempre com o perfil:
```powershell
databricks bundle validate --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run <chave-do-job> --target dev --profile finrisk-free
databricks bundle destroy --target dev --profile finrisk-free
```

| Comando | Altera o Databricks? | O que faz |
|---|---|---|
| `validate` | Não | Confere a configuração (só lê) |
| `summary` | Não | Mostra os recursos do bundle (só lê) |
| `deploy` | Sim | Cria ou atualiza jobs, dashboards e demais recursos do bundle |
| `run` | Sim | Executa um job e consome compute (há limites na Free Edition) |
| `destroy` | Sim | Remove os recursos criados pelo bundle; pede confirmação |

Pontos de atenção:

- No target `dev` (modo development), os nomes ganham o prefixo `[dev <usuário>]` e os agendamentos nascem pausados.
- O deploy de um dashboard cria e publica o dashboard. O `destroy` envia o dashboard para a lixeira do Databricks, e não o apaga de vez.
- Limites da Free Edition e itens não testados: ver `docs/validation/v-04-v-05-jobs-dashboards-limites.md`.
- A frase `Deployment complete!` pode não aparecer (na CLI v1.26.0 não apareceu). Confirme o efeito, como o job criado, e o código de saída (S03-08).

**Sem navegador (GitHub Actions ou service principal).** A CLI lê `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` e `DATABRICKS_AUTH_TYPE=oauth-m2m`, sem `--profile`. O workflow é `.github/workflows/v10-databricks-auth.yml`; o teste local e a rotação do secret estão em `docs/validation/v-10-autenticacao-e-github-actions.md`. Na máquina local, o `~/.databrickscfg` atrapalhou o teste, e apontar `DATABRICKS_CONFIG_FILE` para um arquivo que não existe resolveu (S03-04). Nos workflows, defina `shell: bash` em `defaults.run`, para que o `pipefail` valha (S03-05).

**Conferir no log de auditoria o que o service principal fez.** No SQL Editor, a tabela `system.access.audit` registra as ações de jobs. O SP aparece em `user_identity.email` pelo **Application ID**, e não pelo nome. O `user_agent` indica o comando e a origem: `cmd/bundle_deploy` ou `cmd/bundle_destroy`, `interactive/none` (CI) ou `interactive/full` (máquina local) e, no Actions, `cicd/github`. O campo é informado pelo cliente, então serve de indício, não de prova.

```sql
SELECT event_time, action_name, user_agent
FROM system.access.audit
WHERE event_date >= DATE'<data inicial>'
  AND service_name = 'jobs'
  AND user_identity.email = '<Application ID do SP>'
ORDER BY event_time DESC
```

A leitura dos 4 ciclos de 25 e 26/11 está no registro da V-10.

## 4. Rotina de atualização

Só o GitHub é atualizado pelo `git push`. Os outros lugares são atualizados à mão, nos momentos abaixo.

| Quando | O que atualizar |
|---|---|
| História concluída (PR mergeado) | Sincronizar o local (`git switch main`, `git pull --prune`, `git branch -d`). No Jira, comentar `Real: Xh` e mover para "Concluído" |
| O que mudou roda ou será aberto no Databricks | **Pull** na Git folder `finrisk-recon`: clicar no botão da branch (`main`), no topo da pasta, e depois em **Pull**. A pasta é uma cópia do repositório e não se atualiza sozinha |
| Fim da sprint (sexta) | Confluence: retrospectiva da sprint e status na Home. Jira: encerrar a sprint e iniciar a seguinte |
| Toda segunda | Revisão curta do plano. Recalibrar se valer o gatilho do Charter (seção Cronograma, linha "Gatilho de recalibração") |
| Charter ou decisão relevante mudou | Atualizar a cópia do Charter no Project do claude.ai. O repositório é a cópia oficial |

## 5. Armadilhas já vividas

Causas e detalhes em `docs/lessons-learned/`; cada armadilha cita o número da lição.

- **Copiar a saída antes do prompt voltar.** Espere aparecer de novo `PS C:\...>` e só então copie o resultado.
- **Comando na pasta errada.** O prompt mostra a pasta atual. O Git exige a raiz do repositório; o bundle exige a pasta do `databricks.yml`. Já aconteceu de criar arquivos na pasta pessoal em vez do repositório.
- **Mais de uma janela do VS Code.** Mantenha uma só, aberta no repositório; com várias, é fácil editar o arquivo na janela errada.
- **Pastas compactadas no VS Code.** O Explorer mostra pastas de um único filho em uma linha só (ex.: `docs / runbook`), e o clique direito pode apontar para uma pasta diferente da esperada. Na dúvida, crie pelo PowerShell com `New-Item` e confira o caminho na barra acima do editor.
- **Segredos.** Nunca versionar tokens, senhas ou o arquivo `~/.databrickscfg`.
- **Secret na tela errada do GitHub.** A aba Variables mostra o valor em texto puro; segredo só vai na aba Secrets. Ao salvar, confira o título do formulário ("Update secret") e a hora em "Last updated". Se um secret aparecer em tela, print ou chat, gere outro e apague o antigo (S03-01).
- **Colar mais de um comando de uma vez.** Sem o Enter entre eles, o terminal junta tudo numa linha só. Cole um comando por vez (S03-07).
- **VS Code com a árvore desatualizada.** Se o Explorer parecer desatualizado ou o `code <arquivo>` não abrir o arquivo, abra o repositório inteiro com `code .`, na raiz (S03-09).
- **Avisos de LF/CRLF do Git no Windows** (`LF will be replaced by CRLF`) são inofensivos e não exigem ação.
- **Databricks aparentemente desatualizado.** A Git folder é uma cópia que não se atualiza sozinha. Se o conteúdo difere do GitHub, falta o **Pull** (seção 4).
