# V-10: autenticação sem navegador e GitHub Actions

Registro do teste feito em 25/11/2026 (RECON-24), com o ajuste e a nova execução do workflow em 26/11/2026. A conferência no log de auditoria de 26/11/2026 e os fatos restaurados foram acrescentados na RECON-28. Responde à V-10 do Charter: o CLI e o bundle autenticam sem navegador (token ou service principal), e o GitHub Actions executa `validate` e `deploy` do bundle no Free?

## Resultado

- **Sim.** Um service principal (SP) com secret OAuth (M2M) autentica a CLI do Databricks sem navegador, na máquina local e no GitHub Actions.
- O workflow `.github/workflows/v10-databricks-auth.yml` executou `validate`, `deploy` e `destroy` do spike `spikes/v01-bundle` no target `dev`, como o SP. O run #1 (25/11, gatilho `push`, commit `7c90938`) terminou com sucesso em 16 s e imprimiu o nome do SP no passo de identidade. O run #2 (26/11, commit `aa76d5c`, já com `shell: bash` e `checkout@v5`) também terminou com sucesso em 16 s, sem avisos (Annotations), e o passo de identidade imprimiu `finrisk-recon-ci`. O run #3 (26/11, gatilho `workflow_dispatch` a partir da `main`, commit `9217ade`) terminou com sucesso em 21 s, sem avisos; o nome da identidade não foi conferido nesse run, e o passo roda com `pipefail` e ficou verde.
- O spike só tem um recurso `job`. O que não foi coberto está em "O que não foi testado".
- **As 3 execuções foram apagadas do GitHub em 29/12/2026 (RECON-74), antes de o repositório ficar público.** Os logs imprimiam o host do workspace e o Application ID do SP. Os números, os tempos e os horários deste registro continuam valendo como a anotação dessas execuções, mas os logs não podem mais ser abertos.

## O que foi testado

1. **Local (PowerShell):** SP criado no workspace, secret OAuth, variáveis de ambiente, autenticação pela CLI e `bundle validate` do spike. O log de auditoria registra também um `deploy` e um `destroy` do spike como o SP, feitos localmente em 25/11 (ver "Evidências do log de auditoria").
2. **GitHub Actions:** secret e variáveis do repositório e um workflow com os passos de versão da CLI, identidade, `validate`, `deploy` e `destroy`.

## Configuração que funcionou

| Item | Valor |
|---|---|
| Identidade | SP `finrisk-recon-ci`, sem permissão de admin, no grupo `users` |
| Credencial | Secret OAuth sem escopos (`all-apis`), validade de 90 dias, criado em 25/11/2026, **vence em 23/02/2027**. Há um só secret ativo. Segundo a documentação do Databricks, um secret sem uso por 90 dias é apagado |
| Variáveis de ambiente | `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` e `DATABRICKS_AUTH_TYPE=oauth-m2m`, sem `--profile` |
| GitHub | Secret `DATABRICKS_CLIENT_SECRET` (aba Secrets) e variáveis `DATABRICKS_HOST` e `DATABRICKS_CLIENT_ID` (aba Variables, texto puro). No workflow, o secret só entra nos passos que usam a CLI |
| CLI | v1.26.0 na máquina local e v1.28.0 no Actions (`databricks/setup-cli@main` instala a mais recente) |

## Achados

**Fatos**

1. A CLI em M2M pede o escopo `all-apis`. Um secret com 7 escopos restritos foi rejeitado com `access_denied: Scopes 'all-apis' are not assigned to the client`, e a variável `DATABRICKS_SCOPES` foi ignorada. Os escopos ficam fixos depois da criação do secret. Por isso o secret precisa ser sem escopos, e a restrição de poder fica nas permissões do SP.
2. Na máquina local, com o `~/.databrickscfg` presente, `bundle validate` falhou mesmo com `DATABRICKS_AUTH_TYPE=oauth-m2m`. Apontar `DATABRICKS_CONFIG_FILE` para um arquivo inexistente resolveu. No runner do Actions, que não tem o arquivo, funcionou sem nenhum ajuste. Os erros observados localmente foram um erro de keyring e, depois, `no cached credentials` (o texto exato do erro de keyring não foi preservado).
3. No target `dev`, o `databricks.yml` não define `root_path`, então vale o padrão da CLI (`~/.bundle/<bundle>/<target>`, na pasta do usuário autenticado), que para o SP é a pasta dele. O deploy do SP gravou os arquivos em `/Workspace/Users/<Application ID do SP>/.bundle/finrisk-recon-v01/dev` (registrado em 25/11/2026; o caminho não foi conferido no log do run). Os targets `qa` e `prod` usam `${workspace.current_user.userName}` no `root_path` e cairiam na mesma pasta do SP; também não foi testado.
4. O `run` do Actions sem `shell` usa `bash -e {0}`, sem `pipefail`, e só com `shell: bash` passa a usar `-eo pipefail` (documentação do GitHub). Sem isso, `databricks current-user me | jq ...` poderia passar mesmo com a CLI falhando. Correção: `shell: bash` nos `defaults` do job (commit `aa76d5c`).
5. A CLI do Actions (v1.28.0) é mais nova que a local (v1.26.0). Fixar as versões fica para o épico E2.
6. O run #1 trouxe o aviso de que o Node.js 20 está obsoleto no `actions/checkout@v4`. Trocado por `@v5`, que usa Node 24.
7. A CLI gravou o arquivo `token-cache.json` em `%USERPROFILE%\.databricks` durante os testes locais. Foi removido ao fim.
8. Na interface de criação do secret, o acesso escolhido gera o escopo assim: Read gera `<escopo>:read`; Read + Write gera o escopo sem sufixo; `sql` com "Restricted query + Write" gera `sql`; o escopo `authentication` deve ser evitado. Só vale para um futuro secret com escopo, que a CLI hoje rejeita (item 1).

**Suposições**

- A causa da falha local do item 2 é o arquivo de perfil interferindo na escolha do método de autenticação. O que se observou foi só a correção e o funcionamento sem o arquivo.
- A federação `github-oidc` (sem secret de longa duração) pode exigir uma política de federação no nível da conta, indisponível na Free.

## O que não foi testado

- `bundle run` como SP.
- Targets `qa` e `prod` (modo production).
- Recursos do Unity Catalog (catálogos, schemas e Volumes) e dashboards.
- Federação `github-oidc`.

## Evidências do log de auditoria

Conferência feita em 26/11/2026 (RECON-28) na tabela `system.access.audit` (`service_name = 'jobs'`, `event_date` a partir de 25/11), filtrando pelo Application ID do SP. A consulta está no runbook, seção 3.

**Fatos**

1. O SP aparece em `user_identity.email` pelo Application ID, e não pelo nome.
2. O `user_agent` traz o comando (`cmd/bundle_deploy` ou `cmd/bundle_destroy`), o modo (`interactive/none` no CI e `interactive/full` na máquina local), o método de autenticação (`auth/oauth-m2m`) e, no GitHub Actions, `cicd/github`. O campo é informado pelo cliente: serve como indício da origem, não como prova.
3. Foram 4 ciclos do SP, cada um com os eventos `changeJobAcl`, `create` e `delete` (horários em UTC; no horário de Brasília, subtrair 3 horas):

| Data e hora (UTC) | Origem | CLI | Run |
|---|---|---|---|
| 25/11, 19:48 | Local (Windows) | v1.26.0 | Não é um run |
| 25/11, 20:40 | GitHub Actions | v1.28.0 | #1 |
| 26/11, 17:25 | GitHub Actions | v1.28.0 | #2 |
| 26/11, 17:57 | GitHub Actions | v1.28.0 | #3 |

4. Todo `create` tem um `delete` em seguida. Isso bate com a busca por `hello-recon` em Jobs & Pipelines, que veio vazia em 26/11: o `destroy` não deixou o job do spike no workspace.
5. A diferença de versão da CLI (v1.26.0 local, v1.28.0 no CI) também aparece no log (S03-06).

**Suposições**

- A coluna "Run" foi preenchida por data e ordem: o run #1 foi em 25/11, e os runs #2 e #3, em 26/11. O log não traz o número do run.

**Em aberto**

- Só o ciclo local traz `engine/direct` no `user_agent`. Não se sabe se o motor de deploy é diferente nem por quê. Verificar antes de fixar a versão da CLI no épico E2.

## Como repetir e manter

**Teste local (PowerShell, na pasta do bundle):**

```powershell
$env:DATABRICKS_HOST = "<URL do workspace>"
$env:DATABRICKS_CLIENT_ID = "<Application ID do SP>"
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_CONFIG_FILE = "$env:TEMP\databricks-vazio.cfg"
$s = Read-Host "Cole o secret e tecle Enter" -AsSecureString
$env:DATABRICKS_CLIENT_SECRET = [System.Net.NetworkCredential]::new('', $s).Password; Remove-Variable s
databricks bundle validate
```

Ao terminar, limpar as variáveis (`Remove-Item Env:DATABRICKS_*`) e apagar `%USERPROFILE%\.databricks\token-cache.json`, se existir.

**Rotação do secret (antes de 23/02/2027):**

1. No Databricks, na página do service principal `finrisk-recon-ci`, aba Secrets, gerar um novo secret sem escopos, com 90 dias.
2. Copiar o valor direto para o formulário **Update secret** do GitHub, na aba **Secrets** (nunca em Variables), sem passar por arquivo nem chat. Limpar o clipboard.
3. Conferir o "Last updated" do secret passando o mouse para ver a hora exata.
4. Rodar o workflow. Só depois apagar o secret antigo no Databricks.

## Riscos

- O secret `all-apis` dá amplo acesso à API dentro do que o SP pode fazer. Manter o SP sem admin e usá-lo só em `dev`.
- A aba Variables mostra o valor em texto puro. Em 25/11 um secret foi colado nela por engano e apareceu em um print; foi apagado e substituído por outro. A lição S03-01 detalha o caso.

## Referências

- Workflow: `.github/workflows/v10-databricks-auth.yml`.
- Charter: V-10, na seção 11.
- Jira: RECON-24 e RECON-28 (fatos restaurados e evidências do log de auditoria).
- Lições da Sprint 3: `docs/lessons-learned/sprint-03.md`.
