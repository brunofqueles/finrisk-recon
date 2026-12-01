# Catálogos dos ambientes e privilégios do service principal da CI

Registro da RECON-33 (H2), feito em 01/12/2026. Cria os catálogos `recon_dev`, `recon_qa` e `recon_prod` e dá ao service principal (SP) da CI o mínimo para criar schemas neles. Responde à incerteza da história: o Free Edition permite privilégios por catálogo para um SP?

## Resultado

- **Sim.** O Free Edition aceita `GRANT USE CATALOG` e `GRANT CREATE SCHEMA` em catálogo para um SP, e os privilégios funcionam (prova de comportamento na seção "Evidência").
- Os três catálogos existem, com comentário e tags.
- **Antes do grant,** o SP foi negado ao criar um schema em `recon_dev`. **Depois,** criou e apagou um schema nos três catálogos e um Volume gerenciado em `recon_dev`. Em todos os casos o dono do objeto criado era o SP.
- O SP **não enxerga** os schemas criados por outro usuário (o `default` de cada catálogo, por exemplo).
- **Não foi testado,** entre outros pontos, criar tabelas pelo SP e se o dono do catálogo enxerga o que o SP cria (seção "O que não foi testado").

## Estado depois da H2

| Item | Valor |
|---|---|
| Catálogos | `recon_dev`, `recon_qa`, `recon_prod`, criados por SQL sem local de armazenamento próprio (a CLI os mostra como `MANAGED_CATALOG`), com o comentário "RECON (FinRisk) - ambiente DEV", "... QA" ou "... PROD" |
| Tags | `projeto=finrisk`, `plataforma=recon` e `ambiente=dev`, `qa` ou `prod` |
| Dono dos catálogos | O usuário que os criou (Bruno) |
| Privilégios do SP `finrisk-recon-ci` | `USE CATALOG` e `CREATE SCHEMA` nos três catálogos, concedidos diretamente (`inherited_from` = `NONE`) e sem poder repassar (`is_grantable` = `NO`) |
| Schemas existentes | `default` (criado sozinho pelo Databricks; dono: quem criou o catálogo) e `information_schema` (do sistema), em cada catálogo. Os schemas do layout (`landing`, `bronze`, `silver`, `gold`, `ops`, `ground_truth`) ainda não existem: nascem por DDL idempotente em cada história |

## Decisões (01/12/2026)

1. **Privilégios mínimos para o SP:** só `USE CATALOG` e `CREATE SCHEMA` em cada catálogo (decisão do Bruno). Consequência: o SP é dono do que cria e não enxerga o que outros criam.
2. **Catálogos sem "pasta" acima deles.** No Unity Catalog o catálogo é o nível mais alto abaixo do metastore (metastore, catálogo, schema, tabela ou Volume), então a organização do projeto vai em tags nos catálogos. Segundo a documentação de tags, a busca do workspace encontra catálogos por tag (valor exato).
3. **Provar antes e depois:** controle negativo (SP sem grant, negado) antes de conceder e teste positivo depois.
4. **SP com acesso também ao `qa` e ao `prod`,** por causa da promoção (P1, RECON-60). A V-10 recomendava usar o SP só no `dev`. Efeito: o secret do SP (`all-apis`) passa a alcançar os três catálogos. O impacto foi avaliado como baixo, porque tudo é simulado no mesmo workspace.

## Procedimento

Os passos 1 a 3, 6, 7 e 9 rodam no SQL Editor do navegador, logado como o dono dos catálogos. Os passos 4, 5, 8 e 10 rodam no PowerShell, numa janela só para o SP, na raiz do repositório.

**1. Criar os catálogos**

```sql
CREATE CATALOG IF NOT EXISTS recon_dev COMMENT 'RECON (FinRisk) - ambiente DEV';
CREATE CATALOG IF NOT EXISTS recon_qa COMMENT 'RECON (FinRisk) - ambiente QA';
CREATE CATALOG IF NOT EXISTS recon_prod COMMENT 'RECON (FinRisk) - ambiente PROD';
```

**2. Marcar com tags**

```sql
ALTER CATALOG recon_dev SET TAGS ('projeto' = 'finrisk', 'plataforma' = 'recon', 'ambiente' = 'dev');
ALTER CATALOG recon_qa SET TAGS ('projeto' = 'finrisk', 'plataforma' = 'recon', 'ambiente' = 'qa');
ALTER CATALOG recon_prod SET TAGS ('projeto' = 'finrisk', 'plataforma' = 'recon', 'ambiente' = 'prod');
```

**3. Conferir as tags.** Esperado: 9 linhas (3 catálogos × 3 tags).

```sql
SELECT * FROM system.information_schema.catalog_tags WHERE catalog_name LIKE 'recon%' ORDER BY catalog_name, tag_name;
```

**4. Abrir a sessão do SP.** Janela nova do PowerShell, só para o SP (as variáveis valem só nela). Seguir o "Teste local" da V-10 (`docs/validation/v-10-autenticacao-e-github-actions.md`, seção "Como repetir e manter") até a linha do secret, **sem** o `databricks bundle validate`. O Application ID e a URL do workspace ficam fora do repositório (nota de estado do projeto).

O secret é um **novo, só para este teste**: Databricks, Settings, Identity and access, Service principals, `finrisk-recon-ci`, aba Secrets, Generate secret, **sem escopos** (a CLI exige `all-apis`). Ele aparece uma única vez. Colar só no prompt mascarado do PowerShell (`Read-Host -AsSecureString`) e limpar a área de transferência (Win+V, Limpar tudo). Nunca em chat, print ou arquivo.

Provar que a CLI autentica como o SP:

```powershell
databricks current-user me
```

Esperado: `displayName` `finrisk-recon-ci`, `userName` igual ao Application ID, grupo `users` e nenhum e-mail pessoal.

**5. Controle negativo (antes do grant)**

```powershell
databricks schemas create h2_teste recon_dev
```

Esperado: erro de permissão, sem criar nada.

**6. Conceder os privilégios.** O `GRANT` não devolve linhas.

```sql
GRANT USE CATALOG, CREATE SCHEMA ON CATALOG recon_dev TO `<Application ID do SP>`;
GRANT USE CATALOG, CREATE SCHEMA ON CATALOG recon_qa TO `<Application ID do SP>`;
GRANT USE CATALOG, CREATE SCHEMA ON CATALOG recon_prod TO `<Application ID do SP>`;
```

**7. Conferir por leitura.** Esperado: 6 linhas (3 catálogos × 2 privilégios).

```sql
SELECT * FROM system.information_schema.catalog_privileges WHERE grantee = '<Application ID do SP>';
SHOW GRANTS `<Application ID do SP>` ON CATALOG recon_dev;
```

**8. Teste positivo (como SP)** e limpeza do que foi criado. O Volume antes do schema, porque o schema só pode ser apagado vazio (a CLI recusa sem `--force`).

```powershell
databricks schemas create h2_teste recon_dev
databricks volumes create recon_dev h2_teste h2_volume MANAGED
databricks schemas list recon_dev
databricks volumes delete recon_dev.h2_teste.h2_volume
databricks schemas delete recon_dev.h2_teste
databricks schemas create h2_teste recon_qa
databricks schemas delete recon_qa.h2_teste
databricks schemas create h2_teste recon_prod
databricks schemas delete recon_prod.h2_teste
```

Rodar um comando por vez e conferir a saída de cada um. Esperado nos `create`: JSON com `owner` igual ao Application ID do SP.

**9. Conferir a limpeza (como dono).** Esperado: 6 linhas (`default` e `information_schema` em cada catálogo) e nenhum `h2_teste`.

```sql
SELECT catalog_name, schema_name FROM system.information_schema.schemata WHERE catalog_name LIKE 'recon%' ORDER BY catalog_name, schema_name;
```

**10. Limpar a sessão do SP**

```powershell
Remove-Item Env:DATABRICKS_*; Get-ChildItem Env:DATABRICKS_*
```

Esperado: nenhuma saída (o `Get-ChildItem` roda depois do `Remove-Item`; antes dele, mostraria o secret em texto puro). Depois, na aba Secrets do SP, apagar o secret temporário, conferindo a data de criação para **não apagar o do GitHub Actions**. A V-10 manda apagar o `%USERPROFILE%\.databricks\token-cache.json`; antes, conferir se ele existe e quando foi escrito, porque nele ficam os tokens do login de usuário (`databricks auth login`).

## Evidência (01/12/2026, CLI 1.26.0 no Windows)

| Passo | Resultado observado |
|---|---|
| Tags (3) | 9 linhas, as esperadas |
| Identidade (4) | `displayName` `finrisk-recon-ci`, `userName` = Application ID, grupo `users`, sem papel de admin |
| Controle negativo (5) | `Error: Principal 'finrisk-recon-ci' does not have CREATE SCHEMA and USE CATALOG on Catalog 'recon_dev'.` |
| Grants (7) | 6 linhas em `catalog_privileges` (`CREATE_SCHEMA` e `USE_CATALOG` em cada catálogo), `is_grantable` `NO`, `inherited_from` `NONE`; `SHOW GRANTS` em `recon_dev` mostrou `CREATE SCHEMA` e `USE CATALOG` |
| Positivo em `recon_dev` (8) | Schema `recon_dev.h2_teste` criado, com `owner` e `created_by` iguais ao Application ID do SP; Volume `recon_dev.h2_teste.h2_volume`, tipo `MANAGED`, com o SP como dono |
| Isolamento (8) | `schemas list recon_dev` como SP: só `h2_teste` e `information_schema`; o `default` não apareceu |
| Positivo em `recon_qa` e `recon_prod` (8) | Schema criado e apagado nos dois, com o SP como dono; Volume não testado nesses dois |
| Limpeza (9) | 6 linhas (`default` e `information_schema` em cada catálogo), nenhum `h2_teste` |
| Secrets (10) | A aba Secrets do SP lista um único secret (criado em 25/11/2026, vence em 23/02/2027, escopo `all-apis`), que é o do GitHub Actions; a conferência foi por print |
| Cache de token (10) | `token-cache.json` não existia nesta máquina; nada foi apagado |

## O que não foi testado

- **Criar tabelas pelo SP.** A história cita "schemas, Volumes e tabelas". O SP é dono dos schemas que cria e, segundo a documentação do Unity Catalog, o dono tem todos os privilégios sobre o objeto, mas nenhum SQL foi executado como o SP.
- **Visibilidade nos dois sentidos.** Não foi testado se o dono do catálogo (Bruno) enxerga, consulta e apaga os schemas criados pelo SP. Dashboards e consultas manuais dependem disso.
- **Quem executa a DDL.** O dono do schema é quem o cria. Se o Bruno criar `landing`, o SP não o enxerga e a CI não consegue usá-lo; se o SP criar, vale o ponto anterior. A F1 e a P1 precisam decidir isso.
- **Negar um schema específico** (por exemplo `ground_truth` ao motor): só o nível do catálogo foi testado.
- **Herança de privilégios** (grant no catálogo valendo para os schemas): o SP só usa o que cria, então não foi exercitada.
- **Usar compute como o SP** (SQL warehouse ou job): o SP tem a permissão `databricks-sql-access`, mas nenhuma consulta foi executada por ele.
- **Remover o schema `default`:** mantido por ora. Não foi verificado como o Databricks se comporta quando uma sessão seleciona só o catálogo e o `default` não existe; avaliar na F1, com o primeiro job que recebe o catálogo por parâmetro.

## Armadilhas

- **Login de usuário expirado.** `databricks catalogs list` falhou com "A new access token could not be retrieved because the refresh token is invalid". Resolvido com `databricks auth login --profile finrisk-free`.
- **Catálogo novo já vem com um schema `default`** (dono: quem criou o catálogo), que o SP não enxerga.
- **`GRANT` é silencioso.** "Rodou sem erro" não prova nada: conferir por leitura (passo 7) e por comportamento (passo 8).
- **Listar as variáveis na janela do SP depois do secret** (`Get-ChildItem Env:DATABRICKS_*`) mostra o secret em texto puro. Limpar primeiro (passo 10).
- **`~/.databrickscfg` presente** faz a autenticação do SP falhar; a V-10 resolve com `DATABRICKS_CONFIG_FILE` apontando para um arquivo que não existe.
