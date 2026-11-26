# V-10: autenticação sem navegador e GitHub Actions

Registro do teste feito em 25/11/2026 (RECON-24), com o ajuste e a nova execução do workflow em 26/11/2026. Responde à V-10 do Charter: o CLI e o bundle autenticam sem navegador (token ou service principal), e o GitHub Actions executa `validate` e `deploy` do bundle no Free?

## Resultado

- **Sim.** Um service principal (SP) com secret OAuth (M2M) autentica a CLI do Databricks sem navegador, na máquina local e no GitHub Actions.
- O workflow `.github/workflows/v10-databricks-auth.yml` executou `validate`, `deploy` e `destroy` do spike `spikes/v01-bundle` no target `dev`, como o SP. O run #1 (25/11, gatilho `push`, commit `7c90938`) terminou com sucesso em 16 s e imprimiu o nome do SP no passo de identidade. O run #2 (26/11, commit `aa76d5c`, já com `shell: bash` e `checkout@v5`) também terminou com sucesso em 16 s, sem avisos (Annotations), e o passo de identidade imprimiu `finrisk-recon-ci`. O run #3 (26/11, gatilho `workflow_dispatch` a partir da `main`, commit `9217ade`) terminou com sucesso em 21 s, sem avisos; o nome da identidade não foi conferido nesse run, e o passo roda com `pipefail` e ficou verde.
- O spike só tem um recurso `job`. O que não foi coberto está em "O que não foi testado".

## O que foi testado

1. **Local (PowerShell):** SP criado no workspace, secret OAuth, variáveis de ambiente, autenticação pela CLI e `bundle validate` do spike.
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
2. Na máquina local, com o `~/.databrickscfg` presente, `bundle validate` falhou mesmo com `DATABRICKS_AUTH_TYPE=oauth-m2m`. Apontar `DATABRICKS_CONFIG_FILE` para um arquivo inexistente resolveu. No runner do Actions, que não tem o arquivo, funcionou sem nenhum ajuste.
3. No target `dev`, o `databricks.yml` não define `root_path`, então vale o padrão da CLI (`~/.bundle/<bundle>/<target>`, na pasta do usuário autenticado), que para o SP é a pasta dele. Isso não foi conferido no log do run. Os targets `qa` e `prod` usam `${workspace.current_user.userName}` no `root_path` e cairiam na mesma pasta do SP; também não foi testado.
4. O `run` do Actions sem `shell` usa `bash -e {0}`, sem `pipefail`, e só com `shell: bash` passa a usar `-eo pipefail` (documentação do GitHub). Sem isso, `databricks current-user me | jq ...` poderia passar mesmo com a CLI falhando. Correção: `shell: bash` nos `defaults` do job (commit `aa76d5c`).
5. A CLI do Actions (v1.28.0) é mais nova que a local (v1.26.0). Fixar as versões fica para o épico E2.
6. O run #1 trouxe o aviso de que o Node.js 20 está obsoleto no `actions/checkout@v4`. Trocado por `@v5`, que usa Node 24.
7. A CLI gravou o arquivo `token-cache.json` em `%USERPROFILE%\.databricks` durante os testes locais. Foi removido ao fim.

**Suposições**

- A causa da falha local do item 2 é o arquivo de perfil interferindo na escolha do método de autenticação. O que se observou foi só a correção e o funcionamento sem o arquivo.
- A federação `github-oidc` (sem secret de longa duração) pode exigir uma política de federação no nível da conta, indisponível na Free.

## O que não foi testado

- `bundle run` como SP.
- Targets `qa` e `prod` (modo production).
- Recursos do Unity Catalog (catálogos, schemas e Volumes) e dashboards.
- Federação `github-oidc`.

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
- Jira: RECON-24.
- Lições da Sprint 3: `docs/lessons-learned/sprint-03.md`.
